"""The three specialist agents, their cross-critique turn, and their response turn.

Round 1 is a real ReAct loop: the model chooses tools, the tools run, the model
sees the results and produces hypotheses.

Round 2 is two separate turns per agent:

1. ``run_critique`` — every agent reviews the *other* agents' hypotheses. No
   agent may rewrite its own hypothesis in this turn.
2. ``run_response`` — every agent answers the critiques aimed at its hypotheses
   and then revises them.

All three turns share one output contract and one evidence ledger. A critique or
response that cites an unobserved name keeps zero evidential weight.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.prebuilt import create_react_agent
from langgraph.runtime import Runtime

from app.context.run import build_prompt_context
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.models.errors import BudgetExhausted
from app.models.schemas import AgentOpinion, CritiqueResponse, Hypothesis
from app.nodes.common import parse_tool_message, record_tool_result
from app.nodes.debate.parsing import OutputParseError, content_text, parse_model
from app.nodes.debate.turns import CrossCritiqueTurn, SpecialistResponseTurn, SpecialistTurn
from app.prompts import (
    critique_system,
    critique_user,
    response_system,
    response_user,
    specialist_system,
    specialist_user,
)

ROLE_TO_AGENT = {
    "gpu_specialist": "gpu_specialist",
    "ml_specialist": "ml_specialist",
    "code_specialist": "code_specialist",
}
ROLE_ORDER = ("gpu_specialist", "ml_specialist", "code_specialist")

_MAX_REPAIR = 1


def _record_tool_messages(ctx: RunContext, messages: list[Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        payload = parse_tool_message(message.content)
        name = message.name or "unknown_tool"
        record_tool_result(ctx, name, payload)
        events.append({"tool": name, "status": payload.get("status", "unknown")})
    return events


def _hypotheses_from_drafts(
    drafts: list[Any],
    *,
    agent_id: str,
    ctx: RunContext,
) -> list[Hypothesis]:
    hypotheses: list[Hypothesis] = []
    for draft in drafts:
        supporting_ids = ctx.ledger.resolve(draft.supporting_observations)
        contradicting_ids = ctx.ledger.resolve(draft.contradicting_observations)
        hypotheses.append(
            Hypothesis(
                hypothesis_id=draft.hypothesis_id,
                agent_id=agent_id,
                claim=draft.claim,
                confidence=draft.confidence,
                supporting_observations=draft.supporting_observations,
                contradicting_observations=draft.contradicting_observations,
                supporting_evidence_ids=supporting_ids,
                contradicting_evidence_ids=contradicting_ids,
                proposed_experiments=draft.proposed_experiments,
                status="PROPOSED",
            )
        )
    return hypotheses


def _repair(
    *,
    model: Any,
    original_messages: list[Any],
    bad_output: str,
    schema_name: str,
) -> str:
    repair_instruction = (
        f"Your previous output could not be parsed as {schema_name}. "
        "Return only the JSON object, with no prose and no code fences."
    )
    messages = [
        *original_messages,
        AIMessage(content=bad_output[:4000]),
        HumanMessage(content=repair_instruction),
    ]
    response = model.invoke(messages)
    return content_text(response.content)


def _opinions_for_round(opinions: list[dict[str, Any]], round_number: int) -> list[dict[str, Any]]:
    return [opinion for opinion in opinions if int(opinion.get("round_number", 0)) == round_number]


def _hypothesis_owners(opinions: list[dict[str, Any]]) -> dict[str, str]:
    owners: dict[str, str] = {}
    for opinion in opinions:
        for hypothesis in opinion.get("hypotheses", []):
            owners[str(hypothesis.get("hypothesis_id"))] = str(opinion.get("agent_id"))
    return owners


def resolve_critique_drafts(
    drafts: list[Any],
    *,
    role: str,
    round_number: int,
    opinions: list[dict[str, Any]],
    ctx: RunContext,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Turn critique drafts into grounded records.

    Deterministic checks, not prompt instructions:

    * the target hypothesis must have been proposed by another agent;
    * an agent may not critique its own hypothesis;
    * observation names resolve to ledger IDs, and unknown names contribute zero.
    """
    owners = _hypothesis_owners(opinions)
    records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for index, draft in enumerate(drafts, start=1):
        target = str(draft.target_hypothesis_id)
        owner = owners.get(target)
        if owner is None:
            errors.append(
                {
                    "node": "cross_agent_critique",
                    "agent": role,
                    "error": f"critique targets unknown hypothesis {target!r}",
                }
            )
            continue
        if owner == role:
            errors.append(
                {
                    "node": "cross_agent_critique",
                    "agent": role,
                    "error": f"agent attempted to critique its own hypothesis {target!r}",
                }
            )
            continue

        evidence_ids = ctx.ledger.resolve(draft.observations)
        records.append(
            {
                "critique_id": f"C-{role}-{round_number}-{index}",
                "round_number": round_number,
                "agent_id": role,
                "target_agent_id": owner,
                "target_hypothesis_id": target,
                "stance": draft.stance,
                "reason": draft.reason,
                "observations": list(draft.observations),
                "evidence_ids": evidence_ids,
                "evidence_weight": ctx.ledger.support_score(evidence_ids),
                "grounded": bool(evidence_ids),
            }
        )

    return records, errors


def validate_response_drafts(
    drafts: list[Any],
    *,
    role: str,
    round_number: int,
    critiques: list[dict[str, Any]],
    own_hypotheses: list[dict[str, Any]],
    ctx: RunContext,
) -> tuple[list[CritiqueResponse], list[dict[str, Any]]]:
    """Reject responses that answer someone else's critique or hypothesis."""
    own_ids = {str(h.get("hypothesis_id")) for h in own_hypotheses}
    addressed = {
        str(critique.get("critique_id")): critique
        for critique in critiques
        if critique.get("target_agent_id") == role and str(critique.get("target_hypothesis_id")) in own_ids
    }

    responses: list[CritiqueResponse] = []
    errors: list[dict[str, Any]] = []
    for index, draft in enumerate(drafts, start=1):
        critique = addressed.get(str(draft.critique_id))
        if critique is None:
            errors.append(
                {
                    "node": "specialist_response",
                    "agent": role,
                    "error": f"response references a critique not addressed to this agent: {draft.critique_id!r}",
                }
            )
            continue
        evidence_ids = ctx.ledger.resolve(draft.observations)
        responses.append(
            CritiqueResponse(
                critique_response_id=f"CR-{role}-{round_number}-{index}",
                critique_id=str(draft.critique_id),
                target_hypothesis_id=str(critique["target_hypothesis_id"]),
                response=draft.response,
                justification=draft.justification,
                evidence_ids=evidence_ids,
            )
        )
    return responses, errors


def _safe_tool(tool: BaseTool) -> BaseTool:
    """Turn tool errors into structured results the ReAct loop can observe.

    A policy violation or fixture miss is data for the agent, not a reason to
    abort the entire debate round with a traceback.
    """

    def _call(**kwargs: Any) -> Any:
        try:
            return tool.invoke(kwargs)
        except Exception as exc:  # noqa: BLE001 - report the failure to the model
            return {
                "status": "error",
                "tool": tool.name,
                "reason": f"{type(exc).__name__}: {exc}",
            }

    return StructuredTool.from_function(
        func=_call,
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
    )


def run_specialist(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Round-one investigation. Rounds after the first use the two split turns."""
    ctx = runtime.context
    role = state.get("active_role") or ""
    if role not in ROLE_TO_AGENT:
        return {
            "errors": [{"node": "specialist", "error": f"unknown role {role!r}"}],
        }

    round_number = int(state.get("debate_round") or 1)
    if round_number > 1:
        return {
            "errors": [
                {
                    "node": "specialist",
                    "agent": role,
                    "error": "round > 1 must use cross_agent_critique + specialist_response",
                }
            ],
        }

    observations = ctx.ledger.all()

    try:
        ctx.budgets.consume("specialist_calls")
    except BudgetExhausted as exc:
        return {
            "errors": [{"node": "specialist", "agent": role, "error": str(exc)}],
        }

    tool_events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    model = ctx.llm.for_role(role)
    model_name = str(getattr(model, "_llm_type", "unknown"))
    tools = [_safe_tool(tool) for tool in ctx.tools.for_agent(role)]
    system = specialist_system(role)
    user = specialist_user(
        role=role,
        state=state,
        observations=observations,
        round_number=1,
    )
    included_memory_ids: list[str] = []
    try:
        context_text, included_memory_ids = build_prompt_context(ctx, state)
    except Exception as exc:  # noqa: BLE001 - context assembly is an aid, never a failure
        context_text = ""
        errors.append({"node": "specialist", "agent": role, "error": f"context assembly failed: {exc}"})
    if context_text.strip():
        user = f"{user}\n\nASSEMBLED REPOSITORY AND MEMORY CONTEXT (redacted, relevance-trimmed)\n{context_text}"
    agent = create_react_agent(
        model=model,
        tools=tools,
        prompt=SystemMessage(content=system),
    )
    ctx.metric("llm_calls", role=role, turn="specialist")
    ctx.metric("react_tools_available", value=len(tools), role=role, model=model_name)
    try:
        result = agent.invoke(
            {"messages": [HumanMessage(content=user)]},
            config={
                "recursion_limit": 2 * ctx.settings.max_investigation_tool_steps + 6,
            },
        )
    except Exception as exc:  # noqa: BLE001 - model/tool failure is recorded
        errors.append({"node": "specialist", "agent": role, "error": f"{type(exc).__name__}: {exc}"})
        return {
            "errors": errors,
        }

    messages = result.get("messages", [])
    tool_events.extend(_record_tool_messages(ctx, messages))
    final = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    if final is None:
        errors.append({"node": "specialist", "agent": role, "error": "no model message produced"})
        return {"errors": errors}

    raw = content_text(final.content)
    try:
        turn = parse_model(raw, SpecialistTurn)
    except OutputParseError as first_error:
        try:
            raw = _repair(
                model=model,
                original_messages=[SystemMessage(content=system), HumanMessage(content=user)],
                bad_output=raw,
                schema_name="SpecialistTurn",
            )
            turn = parse_model(raw, SpecialistTurn)
        except Exception as exc:  # noqa: BLE001
            errors.append(
                {
                    "node": "specialist",
                    "agent": role,
                    "error": f"{first_error}; repair failed: {exc}",
                }
            )
            return {
                "errors": errors,
                "tool_events": tool_events,
                "evidence_refs": ctx.ledger.all(),
            }

    opinion = AgentOpinion(
        agent_id=role,
        round_number=round_number,
        hypotheses=_hypotheses_from_drafts(turn.hypotheses, agent_id=role, ctx=ctx),
        requested_evidence=turn.requested_evidence,
        proposed_next_actions=turn.proposed_next_actions,
    )

    ctx.emit(
        role,
        f"{role} produced {len(opinion.hypotheses)} hypothesis(es) in round {round_number}",
        agent=role,
        round=round_number,
    )

    return {
        "opinions": [opinion.model_dump()],
        "tool_events": tool_events,
        "errors": errors,
        "evidence_refs": ctx.ledger.all(),
        "context_included_memory_ids": included_memory_ids,
    }


def run_critique(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Every agent critiques the other agents' latest hypotheses."""
    ctx = runtime.context
    round_number = int(state.get("debate_round") or 1)
    previous = _opinions_for_round(state.get("opinions", []), round_number - 1)
    if not previous:
        return {
            "errors": [
                {
                    "node": "cross_agent_critique",
                    "error": f"no round {round_number - 1} opinions to critique",
                }
            ],
            "current_node": "cross_agent_critique",
        }

    observations = ctx.ledger.all()
    all_critiques: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for role in ROLE_ORDER:
        other_opinions = [opinion for opinion in previous if opinion.get("agent_id") != role]
        try:
            ctx.budgets.consume("specialist_calls")
        except BudgetExhausted as exc:
            errors.append({"node": "cross_agent_critique", "agent": role, "error": str(exc)})
            continue

        model = ctx.llm.for_role(f"{role}.critique")
        system = critique_system(role)
        user = critique_user(
            role=role,
            state=state,
            observations=observations,
            other_opinions=other_opinions,
            round_number=round_number,
        )
        ctx.metric("llm_calls", role=role, turn="critique")
        try:
            response = model.invoke([SystemMessage(content=system), HumanMessage(content=user)])
            turn = parse_model(content_text(response.content), CrossCritiqueTurn)
        except OutputParseError as first_error:
            try:
                raw = _repair(
                    model=model,
                    original_messages=[SystemMessage(content=system), HumanMessage(content=user)],
                    bad_output=content_text(response.content),
                    schema_name="CrossCritiqueTurn",
                )
                turn = parse_model(raw, CrossCritiqueTurn)
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "node": "cross_agent_critique",
                        "agent": role,
                        "error": f"{first_error}; repair failed: {exc}",
                    }
                )
                continue
        except Exception as exc:  # noqa: BLE001
            errors.append(
                {"node": "cross_agent_critique", "agent": role, "error": f"{type(exc).__name__}: {exc}"}
            )
            continue

        role_critiques, role_errors = resolve_critique_drafts(
            turn.critique_of_others,
            role=role,
            round_number=round_number,
            opinions=previous,
            ctx=ctx,
        )
        all_critiques.extend(role_critiques)
        errors.extend(role_errors)
        ctx.emit(
            "cross_agent_critique",
            f"{role} filed {len(role_critiques)} critique(s) in round {round_number}",
            agent=role,
            round=round_number,
            grounded=sum(1 for item in role_critiques if item["grounded"]),
        )

    return {
        "critiques": all_critiques,
        "errors": errors,
        "current_node": "cross_agent_critique",
        "evidence_refs": ctx.ledger.all(),
    }


def run_response(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Every agent answers critiques of its own hypotheses and revises them."""
    ctx = runtime.context
    round_number = int(state.get("debate_round") or 1)
    previous = _opinions_for_round(state.get("opinions", []), round_number - 1)
    critiques = [
        critique
        for critique in state.get("critiques", [])
        if int(critique.get("round_number", 0)) == round_number
    ]

    observations = ctx.ledger.all()
    opinions: list[dict[str, Any]] = []
    all_responses: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for role in ROLE_ORDER:
        own = next((opinion for opinion in previous if opinion.get("agent_id") == role), None)
        own_hypotheses = list((own or {}).get("hypotheses", []))
        addressed = [critique for critique in critiques if critique.get("target_agent_id") == role]

        try:
            ctx.budgets.consume("specialist_calls")
        except BudgetExhausted as exc:
            errors.append({"node": "specialist_response", "agent": role, "error": str(exc)})
            continue

        model = ctx.llm.for_role(f"{role}.response")
        system = response_system(role)
        user = response_user(
            role=role,
            state=state,
            observations=observations,
            own_opinion=own,
            critiques=addressed,
            round_number=round_number,
        )
        ctx.metric("llm_calls", role=role, turn="response")
        try:
            response = model.invoke([SystemMessage(content=system), HumanMessage(content=user)])
            turn = parse_model(content_text(response.content), SpecialistResponseTurn)
        except OutputParseError as first_error:
            try:
                raw = _repair(
                    model=model,
                    original_messages=[SystemMessage(content=system), HumanMessage(content=user)],
                    bad_output=content_text(response.content),
                    schema_name="SpecialistResponseTurn",
                )
                turn = parse_model(raw, SpecialistResponseTurn)
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "node": "specialist_response",
                        "agent": role,
                        "error": f"{first_error}; repair failed: {exc}",
                    }
                )
                continue
        except Exception as exc:  # noqa: BLE001
            errors.append(
                {"node": "specialist_response", "agent": role, "error": f"{type(exc).__name__}: {exc}"}
            )
            continue

        validated, response_errors = validate_response_drafts(
            turn.responses,
            role=role,
            round_number=round_number,
            critiques=critiques,
            own_hypotheses=own_hypotheses,
            ctx=ctx,
        )
        errors.extend(response_errors)

        opinion = AgentOpinion(
            agent_id=role,
            round_number=round_number,
            hypotheses=_hypotheses_from_drafts(turn.revised_hypotheses, agent_id=role, ctx=ctx),
            critique_responses=validated,
            requested_evidence=turn.requested_evidence,
            proposed_next_actions=turn.proposed_next_actions,
        )
        opinions.append(opinion.model_dump())
        all_responses.extend(item.model_dump() for item in validated)

        ctx.emit(
            "specialist_response",
            f"{role} answered {len(validated)} critique(s) and revised its hypotheses",
            agent=role,
            round=round_number,
            accepted=sum(1 for item in validated if item.response == "ACCEPT"),
            rejected=sum(1 for item in validated if item.response == "REJECT"),
        )

    return {
        "opinions": opinions,
        "critique_responses": all_responses,
        "errors": errors,
        "current_node": "specialist_response",
        "evidence_refs": ctx.ledger.all(),
    }


__all__ = [
    "run_specialist",
    "run_critique",
    "run_response",
    "resolve_critique_drafts",
    "validate_response_drafts",
    "ROLE_TO_AGENT",
    "ROLE_ORDER",
]
