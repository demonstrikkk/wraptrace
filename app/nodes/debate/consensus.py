"""Consensus, the decision router, and the discriminating experiment.

The consensus orchestrator may *propose* a conclusion. This module decides
whether the evidence permits it. A model cannot upgrade an unsupported claim into
a patch request.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.logs.intelligence import enrich_historical_intelligence
from app.models.errors import BudgetExhausted
from app.models.schemas import ConsensusPlan, ToolProposal
from app.nodes.common import call_tool, record_tool_result
from app.nodes.debate.aggregate import (
    SUPPORT_THRESHOLD,
    build_support_table,
    latest_opinions,
    quorum_shortfall,
    valid_opinion_count,
)
from app.nodes.debate.parsing import OutputParseError, content_text, parse_model
from app.nodes.debate.turns import ConsensusTurn
from app.observability import utcnow
from app.prompts import CONSENSUS_SYSTEM, consensus_user

log = logging.getLogger(__name__)

_ALLOWED_EXPERIMENTS = {"benchmark_config_override"}
_EMPTY_RETRY_NOTE = (
    "Your previous reply was empty. Reply with exactly one JSON object that "
    "matches the requested schema and no other text."
)

UNIT_HINTS = {
    "samples_per_second": "samples/s",
    "latency_ms": "ms",
    "elapsed_s": "s",
}

_OUTPUT_EXCERPT_LIMIT = 2000


def _output_excerpt(result: dict[str, Any]) -> str:
    """Short, bounded summary of a tool result for the execution artifact."""
    parts = []
    status = result.get("status")
    if status is not None:
        parts.append(f"status={status}")
    reason = result.get("reason")
    if reason:
        parts.append(f"reason={reason}")
    metrics = result.get("metrics")
    if metrics:
        parts.append(f"metrics={metrics}")
    text = "; ".join(parts) if parts else str(result)
    return text[:_OUTPUT_EXCERPT_LIMIT]


def _provenance_from_source_mode(source_mode: Any) -> str:
    if source_mode == "fixture":
        return "fixture"
    if source_mode == "live":
        return "live"
    if source_mode == "mixed":
        return "mixed"
    return "unknown"


def _consensus_text(model: Any, system: str, user: str) -> str | None:
    response = model.invoke([SystemMessage(content=system), HumanMessage(content=user)])
    text = content_text(response.content)
    return text if text.strip() else None


def debate_entry(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    ctx.budgets.consume("debate_rounds")
    ctx.emit("debate_entry", "debate opened with three specialists")
    enrichment = enrich_historical_intelligence(dict(state), ctx)
    return {
        "debate_round": 1,
        "dissent": [],
        "critiques": [],
        "critique_responses": [],
        "investigation_experiments": [],
        "current_node": "debate_entry",
        **enrichment,
    }


def fan_out(state: WarpTraceState) -> list[Any]:
    from langgraph.types import Send

    round_number = int(state.get("debate_round") or 1)
    return [
        Send(
            "gpu_specialist",
            {**state, "active_role": "gpu_specialist", "debate_round": round_number},
        ),
        Send(
            "ml_specialist",
            {**state, "active_role": "ml_specialist", "debate_round": round_number},
        ),
        Send(
            "code_specialist",
            {**state, "active_role": "code_specialist", "debate_round": round_number},
        ),
    ]


def increment_round(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    current = int(state.get("debate_round") or 1)
    try:
        ctx.budgets.consume("debate_rounds")
    except BudgetExhausted:
        return {
            "debate_exit_reason": "debate round budget exhausted",
            "current_node": "increment_round",
        }
    ctx.emit("increment_round", f"advancing to debate round {current + 1}", round=current + 1)
    return {"debate_round": current + 1, "current_node": "increment_round"}


def after_aggregate(state: WarpTraceState, runtime: Runtime[RunContext]) -> str:
    round_number = int(state.get("debate_round") or 1)
    if round_number < runtime.context.settings.max_debate_rounds:
        return "increment_round"
    return "consensus_round"


def consensus_round(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    opinions = state.get("opinions", [])

    required = int(getattr(ctx.settings, "debate_quorum", 1))
    shortfall = quorum_shortfall(opinions, required)
    if shortfall:
        valid = valid_opinion_count(opinions)
        message = (
            f"debate quorum not met: {valid} valid specialist opinion(s), {required} required "
            f"(short by {shortfall}); no conclusion was drawn"
        )
        ctx.emit("consensus_round", message, quorum_required=required, quorum_valid=valid)
        return {
            "consensus_status": "UNRESOLVED",
            "consensus_plan": ConsensusPlan(
                status="UNRESOLVED",
                next_action="HUMAN_REVIEW",
                rationale=message,
            ).model_dump(),
            "errors": [{"node": "consensus_round", "error": message}],
            "current_node": "consensus_round",
        }

    support_table = build_support_table(opinions, ctx)
    observations = ctx.ledger.all()

    model = ctx.llm.for_role("consensus")
    system = CONSENSUS_SYSTEM
    user = consensus_user(
        state=state,
        observations=observations,
        opinions=latest_opinions(opinions),
        support_table=support_table,
        round_number=int(state.get("debate_round") or 1),
        remaining_experiments=ctx.budgets.remaining("experiments"),
        critiques=state.get("critiques", []),
        critique_responses=state.get("critique_responses", []),
    )

    try:
        text = _consensus_text(model, system, user)
        if text is None:
            ctx.emit("consensus_round", "empty consensus output; retrying once")
            text = _consensus_text(model, system, f"{user}\n\n{_EMPTY_RETRY_NOTE}")
        if text is None:
            raise OutputParseError("empty model output")
        try:
            turn = parse_model(text, ConsensusTurn)
        except OutputParseError as parse_exc:
            ctx.emit("consensus_round", f"invalid consensus schema; retrying once: {parse_exc}")
            repair_prompt = (
                f"{user}\n\n"
                f"Your previous output could not be parsed as ConsensusTurn ({parse_exc}). "
                "Reply with exactly one valid JSON object matching the schema and use {} "
                "(not null) for objects/lists."
            )
            repaired = _consensus_text(model, system, repair_prompt)
            if repaired is None:
                raise parse_exc
            turn = parse_model(repaired, ConsensusTurn)
    except OutputParseError as exc:
        parse_fail_event = ctx.emit("consensus_round", f"consensus output rejected: {exc}")
        try:
            ctx.artifact_emitter.upsert(
                "finding",
                "consensus",
                status="streaming",
                payload={
                    "title": "Consensus",
                    "consensus_status": "UNRESOLVED",
                    "next_action": "HUMAN_REVIEW",
                    "summary": f"consensus output could not be parsed: {exc}",
                },
                related_event_ids=[parse_fail_event["seq"]],
            )
        except Exception:
            log.exception("failed to emit consensus finding artifact for run %s", ctx.run_id)
        return {
            "consensus_status": "UNRESOLVED",
            "consensus_plan": ConsensusPlan(
                status="UNRESOLVED",
                next_action="HUMAN_REVIEW",
                rationale=f"consensus output could not be parsed: {exc}",
            ).model_dump(),
            "errors": [{"node": "consensus_round", "error": str(exc)}],
            "current_node": "consensus_round",
        }
    except Exception as exc:  # noqa: BLE001
        try:
            ctx.artifact_emitter.upsert(
                "finding",
                "consensus",
                status="streaming",
                payload={
                    "title": "Consensus",
                    "consensus_status": "UNRESOLVED",
                    "next_action": "HUMAN_REVIEW",
                    "summary": f"consensus model failed: {exc}",
                },
            )
        except Exception:
            log.exception("failed to emit consensus finding artifact for run %s", ctx.run_id)
        return {
            "consensus_status": "UNRESOLVED",
            "consensus_plan": ConsensusPlan(
                status="UNRESOLVED",
                next_action="HUMAN_REVIEW",
                rationale=f"consensus model failed: {exc}",
            ).model_dump(),
            "errors": [{"node": "consensus_round", "error": str(exc)}],
            "current_node": "consensus_round",
        }

    supporting_ids = ctx.ledger.resolve(turn.supporting_observations)
    support_weight = ctx.ledger.support_score(supporting_ids)

    by_id = {entry["hypothesis_id"]: entry for entry in support_table}
    root = by_id.get(turn.root_cause_hypothesis_id or "")
    root_weight = int(root["support_weight"]) if root else 0
    root_contradiction = int(root["contradiction_weight"]) if root else 0

    status = turn.status
    next_action = turn.next_action
    reason_suffix = ""

    # Enforce the support floor in code. The prompt asks; this guarantees.
    if turn.root_cause_hypothesis_id and root_weight < SUPPORT_THRESHOLD:
        if status == "CONSENSUS":
            status = "QUALIFIED_CONSENSUS"
        reason_suffix = f" root hypothesis support {root_weight} is below the {SUPPORT_THRESHOLD} floor."
        if next_action == "PROPOSE_PATCH":
            next_action = "RECOMMEND"

    if root_contradiction > root_weight:
        status = "UNRESOLVED"
        next_action = "HUMAN_REVIEW"
        reason_suffix += " Contradicting evidence outweighs support."

    if status == "CONSENSUS" and (state.get("dissent") or turn.dissent):
        status = "QUALIFIED_CONSENSUS"
        reason_suffix += " Dissent is preserved."

    if next_action == "EXPERIMENT":
        if turn.selected_experiment not in _ALLOWED_EXPERIMENTS:
            next_action = "RECOMMEND"
            reason_suffix += " No permitted discriminating experiment was selected."
        elif ctx.budgets.exhausted("experiments"):
            status = "UNRESOLVED"
            next_action = "RECOMMEND"
            reason_suffix += " Experiment budget is exhausted."

    if next_action == "FORGE_TOOL" and ctx.budgets.exhausted("forged_tools"):
        next_action = "RECOMMEND"
        reason_suffix += " Forge budget is exhausted."

    requested_tool: ToolProposal | None = None
    if next_action == "FORGE_TOOL":
        if turn.requested_tool is None:
            next_action = "RECOMMEND"
            reason_suffix += " FORGE_TOOL was requested without a tool proposal."
        else:
            try:
                requested_tool = ToolProposal.model_validate(turn.requested_tool)
            except Exception as exc:  # noqa: BLE001 - untrusted model output
                next_action = "RECOMMEND"
                reason_suffix += f" Tool proposal was invalid: {exc}."

    plan = ConsensusPlan(
        status=status,  # type: ignore[arg-type]
        agreed_diagnosis=turn.agreed_diagnosis,
        root_cause_hypothesis_id=turn.root_cause_hypothesis_id,
        supporting_evidence_ids=supporting_ids,
        dissent=[*turn.dissent, *[str(item.get("reason", "")) for item in state.get("dissent", [])]],
        missing_evidence=turn.missing_evidence,
        next_action=next_action,  # type: ignore[arg-type]
        selected_experiment=turn.selected_experiment,
        experiment_overrides=turn.experiment_overrides,
        requested_tool=requested_tool,
        rationale=(turn.rationale + reason_suffix).strip(),
    )

    consensus_event = ctx.emit(
        "consensus_round",
        f"{plan.status}: {plan.next_action}",
        status=plan.status,
        next_action=plan.next_action,
        support_weight=support_weight,
    )

    artifact_status = "streaming" if plan.next_action in {"EXPERIMENT", "FORGE_TOOL"} else "complete"
    try:
        ctx.artifact_emitter.upsert(
            "finding",
            "consensus",
            status=artifact_status,
            payload={
                "title": "Consensus",
                "consensus_status": plan.status,
                "next_action": plan.next_action,
                "summary": plan.rationale,
            },
            related_event_ids=[consensus_event["seq"]],
        )
    except Exception:
        log.exception("failed to emit consensus finding artifact for run %s", ctx.run_id)

    return {
        "consensus_status": plan.status,
        "consensus_plan": plan.model_dump(),
        "current_node": "consensus_round",
    }


def decide_next(state: WarpTraceState, runtime: Runtime[RunContext]) -> str:
    ctx = runtime.context
    plan = state.get("consensus_plan") or {}
    action = plan.get("next_action")

    if action == "EXPERIMENT" and not ctx.budgets.exhausted("experiments"):
        return "run_experiment"
    if action == "FORGE_TOOL" and not ctx.budgets.exhausted("forged_tools"):
        return "toolforge"
    return "debate_exit"


def run_experiment(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    plan = state.get("consensus_plan") or {}
    experiment = plan.get("selected_experiment")

    if experiment != "benchmark_config_override":
        return {
            "errors": [{"node": "run_experiment", "error": f"unsupported experiment {experiment!r}"}],
            "current_node": "run_experiment",
        }

    experiment_n = ctx.budgets.used.get("experiments", 0)
    experiment_key = f"experiment:{experiment_n}"

    try:
        ctx.budgets.consume("experiments")
    except BudgetExhausted as exc:
        return {
            "errors": [{"node": "run_experiment", "error": str(exc)}],
            "current_node": "run_experiment",
        }

    try:
        ctx.artifact_emitter.upsert(
            "execution",
            experiment_key,
            status="pending",
            payload={
                "command": "benchmark_config_override",
                "started_at": utcnow(),
            },
        )
    except Exception:
        log.exception("failed to emit experiment execution artifact for run %s", ctx.run_id)

    result = call_tool(
        ctx,
        "benchmark_config_override",
        run_id=ctx.run_id,
        overrides=plan.get("experiment_overrides") or {},
        max_steps=ctx.settings.max_benchmark_steps,
    )
    result.pop("_event", None)
    evidence = record_tool_result(ctx, "benchmark_config_override", result)

    tool_ok = result.get("status") == "ok"
    try:
        if tool_ok:
            ctx.artifact_emitter.complete(
                "execution",
                experiment_key,
                {
                    "command": "benchmark_config_override",
                    "elapsed_s": result.get("elapsed_s"),
                    "exit_code": result.get("exit_code"),
                    "status": result.get("status"),
                    "output_excerpt": _output_excerpt(result),
                },
            )
        else:
            ctx.artifact_emitter.fail(
                "execution",
                experiment_key,
                str(result.get("reason") or result.get("status") or "experiment failed"),
                payload={
                    "command": "benchmark_config_override",
                    "elapsed_s": result.get("elapsed_s"),
                    "exit_code": result.get("exit_code"),
                    "status": result.get("status"),
                    "output_excerpt": _output_excerpt(result),
                },
            )
    except Exception:
        log.exception("failed to emit experiment execution artifact for run %s", ctx.run_id)

    metrics = {
        k: v
        for k, v in (result.get("metrics") or {}).items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    }
    if metrics:
        measurements = [
            {"name": k, "value": v, "unit": UNIT_HINTS.get(k)} for k, v in metrics.items()
        ]
        try:
            ctx.artifact_emitter.upsert(
                "benchmark",
                experiment_key,
                status="complete" if tool_ok else "failed",
                payload={
                    "experiment": experiment_n,
                    "measurements": measurements,
                    "source_mode": evidence.get("source_mode"),
                },
                provenance=_provenance_from_source_mode(evidence.get("source_mode")),
            )
        except Exception:
            log.exception("failed to emit experiment benchmark artifact for run %s", ctx.run_id)

    record = {
        "experiment": experiment,
        "overrides": plan.get("experiment_overrides") or {},
        "status": result.get("status"),
        "metrics": result.get("metrics"),
        "evidence_id": evidence["evidence_id"],
        "source_mode": evidence["source_mode"],
        "artifact_path": result.get("artifact_path"),
        "config_path": result.get("config_path"),
        "command": result.get("command"),
        "exit_code": result.get("exit_code"),
        "elapsed_s": result.get("elapsed_s"),
    }

    ctx.emit(
        "run_experiment",
        f"{experiment} -> {result.get('status')}",
        overrides=record["overrides"],
        samples_per_second=(result.get("metrics") or {}).get("samples_per_second"),
    )

    return {
        "investigation_experiments": [record],
        "current_node": "run_experiment",
        "evidence_refs": ctx.ledger.all(),
    }


def debate_exit(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    plan = state.get("consensus_plan") or {}
    ctx = runtime.context
    ctx.emit(
        "debate_exit",
        f"debate closed: {plan.get('status', 'UNRESOLVED')} -> {plan.get('next_action', 'RECOMMEND')}",
    )
    update: dict[str, Any] = {"current_node": "debate_exit"}
    # Record the agreed root cause as a proposed hypothesis; verify resolves it.
    diagnosis = str(plan.get("agreed_diagnosis") or "").strip()
    ledger = getattr(ctx, "hypothesis_ledger", None)
    if diagnosis and ledger is not None:
        try:
            ledger.propose(
                diagnosis,
                ctx.run_id,
                evidence_refs=list(plan.get("supporting_evidence_ids") or []),
                source=f"consensus:{plan.get('root_cause_hypothesis_id') or 'debate'}",
            )
            update["hypotheses"] = ledger.as_list()
            ctx.emit("debate_exit", "root cause recorded as a proposed hypothesis", kind="hypothesis",
                     hypotheses=update["hypotheses"])
        except Exception:  # noqa: BLE001 - bookkeeping must not break the debate
            log.exception("failed to record hypothesis for run %s", ctx.run_id)
    return update


__all__ = [
    "debate_entry",
    "fan_out",
    "increment_round",
    "after_aggregate",
    "consensus_round",
    "decide_next",
    "run_experiment",
    "debate_exit",
]
