"""Bounded delegation of plan steps to Sub_Agents (design sections 7 and 8).

Runs after ``investigation_debate``. Plan steps assigned to an agent that is not
one of the three debate specialists and not the Orchestrator get a Sub_Agent:

* ``request_delegation`` validates depth and charges ``sub_agents`` on the run's
  shared ``BudgetTracker``;
* the Sub_Agent receives only a ``TaskContext`` (no RunContext, no state);
* it makes one LLM call through ``ctx.llm.for_role(agent_name)`` and returns an
  ``AgentResult`` dict;
* any exception, missing fixture or timeout becomes ``error``/``timeout`` with
  zero findings. Nothing is fabricated.

Capability gaps reported by depth-1 agents are evaluated by the Orchestrator
(``evaluate_capability_gap``); a permitted gap starts one depth-2 specialist.
With no delegable steps the node returns immediately.
"""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import Future, wait
from typing import TYPE_CHECKING, Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from app.evidence.agent_result import aggregate_results
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.models.errors import BudgetExhausted

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.orchestration.delegation import ParallelCapScheduler
    from app.orchestration.lifecycle import AgentLifecycleRecord
    from app.orchestration.task_context import TaskContext

# ``app.orchestration`` imports app.runtime, which imports the graph builder and
# therefore this module; orchestration helpers are imported inside functions.

log = logging.getLogger(__name__)

ORCHESTRATOR_AGENT = "orchestrator"
DEBATE_SPECIALISTS = frozenset({"gpu_specialist", "ml_specialist", "code_specialist"})
MAX_WAIT_S = 120.0
MAX_EVIDENCE_EXCERPTS = 15

_SYSTEM = (
    "You are a {agent} sub-agent in an incident investigation. Work only from the "
    "excerpts you are given. Reply with exactly one JSON object: "
    '{{"findings": ["subject: value", ...], "evidence_refs": ["<evidence id>", ...], '
    '"capability_gap": null or "<capability you lack>", "memory_candidates": []}}. '
    "Cite only evidence ids that appear in the excerpts. If you cannot conclude "
    "anything, return an empty findings list."
)
_JSON_RE = re.compile(r"\{[\s\S]*\}")


# -- Sub_Agent (runs on a scheduler thread; sees only its TaskContext) -------
def _parse_reply(text: str) -> dict[str, Any]:
    match = _JSON_RE.search(text or "")
    if not match:
        raise ValueError("sub-agent reply contained no JSON object")
    payload = json.loads(match.group(0))
    if not isinstance(payload, dict):
        raise ValueError("sub-agent reply was not a JSON object")
    return payload


def run_sub_agent(
    model: Any,
    agent_name: str,
    agent_id: str,
    task: TaskContext,
    known_evidence_ids: frozenset[str],
) -> dict[str, Any]:
    from app.nodes.debate.parsing import content_text

    prompt = "\n".join(
        [
            f"Objective: {task.objective}",
            f"Assigned step: {task.step}",
            "Excerpts:",
            *[f"- {item}" for item in task.excerpts],
            *(["Memory:", *[f"- {item}" for item in task.memory_excerpts]] if task.memory_excerpts else []),
        ]
    )
    response = model.invoke([SystemMessage(content=_SYSTEM.format(agent=agent_name)), HumanMessage(content=prompt)])
    payload = _parse_reply(content_text(response.content))
    findings = [str(item).strip() for item in payload.get("findings") or [] if str(item).strip()]
    refs = [str(ref) for ref in payload.get("evidence_refs") or [] if str(ref) in known_evidence_ids]
    candidates = [
        {**item, "evidence_refs": [r for r in item.get("evidence_refs") or [] if str(r) in known_evidence_ids]}
        for item in payload.get("memory_candidates") or []
        if isinstance(item, dict)
    ]
    gap = payload.get("capability_gap")
    return {
        "agent_name": agent_name,
        "agent_id": agent_id,
        "depth": task.depth,
        "status": "ok",
        "findings": findings,
        "evidence_refs": refs,
        "memory_candidates": candidates,
        "capability_gap": str(gap).strip() if isinstance(gap, str) and gap.strip() else None,
    }


def _failure(agent_name: str, agent_id: str | None, depth: int, status: str) -> dict[str, Any]:
    return {
        "agent_name": agent_name,
        "agent_id": agent_id,
        "depth": depth,
        "status": status,
        "findings": [],
        "evidence_refs": [],
        "memory_candidates": [],
        "capability_gap": None,
    }


# -- Orchestrator side -------------------------------------------------------
def _delegable_steps(state: WarpTraceState) -> list[dict[str, Any]]:
    steps = (state.get("plan") or {}).get("steps") or []
    return [
        step
        for step in steps
        if isinstance(step, dict)
        and step.get("assigned_agent")
        and step["assigned_agent"] not in DEBATE_SPECIALISTS
        and step["assigned_agent"] != ORCHESTRATOR_AGENT
    ]


def _excerpts(ctx: RunContext, state: WarpTraceState, step: dict[str, Any]) -> tuple[list[str], frozenset[str]]:
    evidence = ctx.ledger.all()[-MAX_EVIDENCE_EXCERPTS:]
    items = [f"[{item['evidence_id']}] {item.get('summary', '')}" for item in evidence]
    consensus = state.get("consensus_plan") or {}
    if consensus.get("agreed_diagnosis"):
        items.insert(0, f"Debate diagnosis: {consensus['agreed_diagnosis']}")
    try:
        from app.context.run import repo_context_items

        items.extend(item.text for item in repo_context_items(state, ctx.repo_root)[:5])
    except Exception:  # noqa: BLE001 - repo excerpts are optional
        pass
    return items, frozenset(str(item["evidence_id"]) for item in ctx.ledger.all())


class _Spawn:
    def __init__(self, record: AgentLifecycleRecord, future: Future[Any] | None, result: dict[str, Any] | None):
        self.record = record
        self.future = future
        self.result = result


def _spawn(
    ctx: RunContext,
    scheduler: ParallelCapScheduler,
    state: WarpTraceState,
    *,
    agent_name: str,
    step: dict[str, Any],
    current_depth: int,
    reason: str,
    spawned_by: str,
) -> _Spawn | None:
    from app.orchestration.delegation import DelegationError, request_delegation
    from app.orchestration.lifecycle import AgentLifecycleRecord
    from app.orchestration.task_context import build_task_context

    objective = str(state.get("incident_text_sanitized") or state.get("incident_text") or "")[:2000]
    descriptor = ctx.capability_registry.get(agent_name) if ctx.capability_registry else None
    try:
        depth = request_delegation(current_depth, ctx.budgets)
    except (DelegationError, BudgetExhausted) as exc:
        ctx.emit("delegate_specialists", f"delegation to {agent_name} refused: {exc}", kind="agent", refused=True)
        return None

    def _on_change(snapshot: dict[str, Any]) -> None:
        ctx.emit("delegate_specialists", f"{snapshot['agent_name']} {snapshot['change']}", kind="agent", agent=snapshot)

    record = AgentLifecycleRecord(
        agent_name=agent_name,
        spawned_reason=reason,
        spawned_by=spawned_by,
        objective=str(step.get("description") or objective),
        tools=descriptor.permitted_tools if descriptor else (),
        depth=depth,
        on_change=_on_change,
    )
    excerpts, known = _excerpts(ctx, state, step)
    task = build_task_context(
        objective=objective,
        step=str(step.get("description") or step.get("id") or ""),
        excerpts=excerpts,
        depth=depth,
        parent=spawned_by,
        metadata={"step_id": step.get("id", ""), "capability": step.get("capability", "")},
    )
    try:
        ctx.budgets.consume("llm_calls")
        model = ctx.llm.for_role(agent_name)
    except Exception as exc:  # noqa: BLE001 - missing fixture / provider / budget -> recorded failure
        record.finish(f"could not start: {type(exc).__name__}: {exc}", status="failed", usefulness="none")
        return _Spawn(record, None, _failure(agent_name, record.agent_id, depth, "error"))
    future = scheduler.submit(run_sub_agent, model, agent_name, record.agent_id, task, known)
    return _Spawn(record, future, None)


def _collect(spawns: list[_Spawn], timeout_s: float) -> list[dict[str, Any]]:
    pending = [s.future for s in spawns if s.future is not None]
    if pending:
        wait(pending, timeout=timeout_s)
    results: list[dict[str, Any]] = []
    for spawn in spawns:
        record = spawn.record
        if spawn.result is not None:
            results.append(spawn.result)
            continue
        future = spawn.future
        assert future is not None
        if not future.done():
            future.cancel()
            record.finish("timed out", status="failed", usefulness="none")
            results.append(_failure(record.agent_name, record.agent_id, record.depth, "timeout"))
            continue
        if future.cancelled():
            record.finish("cancelled", status="cancelled", usefulness="none")
            results.append(_failure(record.agent_name, record.agent_id, record.depth, "error"))
            continue
        exc = future.exception()
        if exc is not None:
            record.finish(f"{type(exc).__name__}: {exc}", status="failed", usefulness="none")
            results.append(_failure(record.agent_name, record.agent_id, record.depth, "error"))
            continue
        result = future.result()
        for finding in result.get("findings") or []:
            record.add_discovery(finding)
        record.finish(
            "completed",
            status="finished",
            usefulness="useful" if result.get("findings") else "no findings",
        )
        results.append(result)
    return results


def delegate_specialists(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    steps = _delegable_steps(state)
    if not steps or ctx.scheduler is None or ctx.capability_registry is None:
        return {"current_node": "delegate_specialists"}

    scheduler = ctx.scheduler
    timeout_s = min(MAX_WAIT_S, float(getattr(ctx.settings, "subprocess_timeout_s", MAX_WAIT_S)))

    first_wave = [
        spawn
        for step in steps
        if (
            spawn := _spawn(
                ctx,
                scheduler,
                state,
                agent_name=str(step["assigned_agent"]),
                step=step,
                current_depth=0,
                reason=f"plan step {step.get('id')} assigned to {step['assigned_agent']}",
                spawned_by=ORCHESTRATOR_AGENT,
            )
        )
        is not None
    ]
    results = _collect(first_wave, timeout_s)
    records = [spawn.record for spawn in first_wave]

    # Orchestrator-mediated capability gaps (depth 1 -> depth 2, never further).
    second_wave: list[_Spawn] = []
    for result in results:
        gap = result.get("capability_gap")
        if result.get("status") != "ok" or not gap:
            continue
        from app.orchestration.gap_policy import evaluate_capability_gap

        decision = evaluate_capability_gap(
            int(result.get("depth") or 1), gap, ctx.capability_registry, scheduler, ctx.budgets
        )
        ctx.emit(
            "delegate_specialists",
            f"capability gap {gap!r} from {result.get('agent_name')}: {decision.reason}",
            kind="agent",
            capability_gap=decision.as_dict(),
        )
        if not decision.allowed or decision.agent is None:
            continue
        spawn = _spawn(
            ctx,
            scheduler,
            state,
            agent_name=decision.agent.name,
            step={"id": f"gap_{gap}", "description": f"Cover missing capability: {gap}", "capability": gap},
            current_depth=int(result.get("depth") or 1),
            reason=f"capability gap {gap!r} reported by {result.get('agent_name')}",
            spawned_by=str(result.get("agent_id") or result.get("agent_name")),
        )
        if spawn is not None:
            second_wave.append(spawn)
    if second_wave:
        results.extend(_collect(second_wave, timeout_s))
        records.extend(spawn.record for spawn in second_wave)

    aggregate = aggregate_results(results)
    agents = sorted((record.as_dict() for record in records), key=lambda item: item["depth"])
    with ctx._event_lock:
        ctx.agents = [*ctx.agents, *agents]
        ctx.agent_aggregate = aggregate
    ctx.emit(
        "delegate_specialists",
        f"{len(aggregate['results'])} sub-agent result(s), {len(aggregate['failed_agents'])} failed, "
        f"{len(aggregate['conflicts'])} conflict(s)",
        kind="agent",
        agent_aggregate=aggregate,
    )
    return {
        "agents": [*(state.get("agents") or []), *agents],
        "agent_aggregate": aggregate,
        "current_node": "delegate_specialists",
    }


__all__ = ["DEBATE_SPECIALISTS", "delegate_specialists", "run_sub_agent"]
