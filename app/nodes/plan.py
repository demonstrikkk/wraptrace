"""Plan gate and replan (design section 6).

``plan_gate`` builds the rule-based plan after classification, optionally merges
a clamped LLM strategy proposal (live LLM only, so fixture runs stay
deterministic), classifies the plan and pauses complex runs for human approval
when ``settings.plan_approval_required`` is set.

``replan`` runs after the debate only when ``replan_reason`` is set. It keeps the
previous plan as a Plan_Revision, re-applies the same classification and
re-interrupts only for added or changed steps of a complex run.
"""

from __future__ import annotations

import logging
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from app.config.providers import LayerMode
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.observability import utcnow
from app.planner import (
    Plan,
    PlanRevision,
    apply_strategy_proposal,
    build_plan,
    classify,
    diff_steps,
    propose_strategy,
)
from app.planner.heuristic import ORCHESTRATOR

log = logging.getLogger(__name__)

PLAN_INTERRUPT_KIND = "plan_approval"


# -- helpers ---------------------------------------------------------------
def _incident(state: WarpTraceState) -> dict[str, Any]:
    """Planner input from extracted fields, classifier metadata and the request text."""
    extracted = dict(state.get("extracted_fields") or {})
    metadata = dict(state.get("incident_metadata") or {})
    incident: dict[str, Any] = {**extracted, **metadata}
    incident["request_text"] = str(
        state.get("incident_text_sanitized") or state.get("incident_text") or ""
    )
    return incident


def _strategy_enabled(ctx: RunContext) -> bool:
    return getattr(ctx.modes, "llm", None) is LayerMode.LIVE


def _strategy_context(ctx: RunContext, state: WarpTraceState, extra: str = "") -> tuple[str, list[str]]:
    try:
        from app.context.run import build_prompt_context

        text, included = build_prompt_context(ctx, state)
    except Exception:  # noqa: BLE001 - context is optional for the strategy
        log.warning("plan context unavailable for run %s", ctx.run_id, exc_info=True)
        text, included = "", []
    if extra:
        text = f"{text}\n\n{extra}".strip()
    return text, included


def _record_influence(ctx: RunContext, base: Plan, merged: Plan, memory_ids: list[str]) -> None:
    """Mark memory that reached the strategy prompt as influencing what it changed."""
    record = ctx.memory_influence
    if record is None or not memory_ids:
        return
    added = diff_steps(base, merged)
    if not added:
        return
    by_id = {step.id: step for step in merged.steps}
    try:
        for memory_id in memory_ids:
            record.set_influence(memory_id, "plan", target=added[0])
            for step_id in added:
                agent = by_id[step_id].assigned_agent
                if agent and agent != ORCHESTRATOR:
                    record.set_influence(memory_id, "specialist_selection", target=agent)
                    break
    except Exception:  # noqa: BLE001 - influence bookkeeping never fails a run
        log.warning("failed to record plan memory influence for run %s", ctx.run_id, exc_info=True)


def _compose_plan(ctx: RunContext, state: WarpTraceState, *, extra_context: str = "") -> Plan:
    incident = _incident(state)
    base = build_plan(incident, state.get("change_map"), ctx.capability_registry)
    if not _strategy_enabled(ctx):
        return base
    context_text, included = _strategy_context(ctx, state, extra_context)
    proposal = propose_strategy(ctx.llm, incident, context_text)
    merged = apply_strategy_proposal(base, proposal)
    _record_influence(ctx, base, merged, included)
    return merged


def _validated_plan(raw: Any, fallback: Plan) -> Plan:
    if not isinstance(raw, dict):
        return fallback
    try:
        candidate = Plan.from_dict(raw)
    except Exception:  # noqa: BLE001 - a malformed edit falls back to the proposed plan
        return fallback
    candidate.steps = [step for step in candidate.steps if step.id and step.description]
    return candidate if candidate.steps else fallback


def _decision(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"approved": False, "edits": [], "reason": "malformed decision"}
    return raw


def _mirror(ctx: RunContext, plan: dict[str, Any], run_type: str, revisions: list[dict[str, Any]] | None = None) -> None:
    with ctx._event_lock:
        ctx.plan = plan
        ctx.run_type = run_type
        if revisions is not None:
            ctx.plan_revisions = list(revisions)


# -- nodes -----------------------------------------------------------------
def plan_gate(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    plan = _compose_plan(ctx, state)
    run_type = classify(plan)
    proposed = plan.as_dict()

    if run_type == "simple" or not ctx.settings.plan_approval_required:
        _mirror(ctx, proposed, run_type)
        ctx.emit(
            "plan_gate",
            f"{run_type} plan with {len(plan.steps)} step(s)",
            kind="plan",
            plan=proposed,
            run_type=run_type,
            approval="not_required",
        )
        return {
            "plan": proposed,
            "plan_edits": [],
            "run_type": run_type,
            "plan_approval_status": "NOT_REQUIRED",
            "current_node": "plan_gate",
        }

    # Expose the proposed plan on the run record while the run waits for approval.
    _mirror(ctx, proposed, run_type)
    ctx.emit(
        "plan_gate",
        f"complex plan with {len(plan.steps)} step(s) awaiting approval",
        kind="plan",
        plan=proposed,
        run_type=run_type,
        approval="pending",
    )
    decision = _decision(
        interrupt(
            {
                "kind": PLAN_INTERRUPT_KIND,
                "run_id": ctx.run_id,
                "plan": proposed,
                "run_type": run_type,
            }
        )
    )
    approved = bool(decision.get("approved"))
    final = _validated_plan(decision.get("edited_plan"), plan)
    final_dict = final.as_dict()
    edits = list(decision.get("edits") or [])
    final_type = classify(final)
    _mirror(ctx, final_dict, final_type)
    ctx.emit(
        "plan_gate",
        f"plan {'approved' if approved else 'rejected'}",
        kind="plan",
        plan=final_dict,
        run_type=final_type,
        approval="approved" if approved else "rejected",
        plan_edits=edits,
    )
    return {
        "plan": final_dict,
        "plan_edits": edits,
        "run_type": final_type,
        "plan_approval_status": "APPROVED" if approved else "REJECTED",
        "current_node": "plan_gate",
    }


def after_plan_gate(state: WarpTraceState) -> str:
    return "final_report" if state.get("plan_approval_status") == "REJECTED" else "route_incident"


def replan_check(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Set ``replan_reason`` when the debate left the plan in doubt; otherwise pass through."""
    if not state.get("plan"):
        return {"replan_reason": None, "current_node": "replan_check"}
    reason: str | None = None
    if state.get("consensus_status") == "UNRESOLVED":
        reason = "debate ended UNRESOLVED"
    else:
        conflicts = (state.get("agent_aggregate") or {}).get("conflicts") or []
        if conflicts:
            reason = f"sub-agents reported {len(conflicts)} contradicting finding(s)"
    return {"replan_reason": reason, "current_node": "replan_check"}


def after_replan_check(state: WarpTraceState) -> str:
    return "replan" if state.get("replan_reason") else "recommend"


def replan(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    reason = str(state.get("replan_reason") or "plan invalidated by new evidence")
    previous = Plan.from_dict(state.get("plan") or {})
    revision = PlanRevision(previous_plan=previous, reason=reason, revised_at=utcnow())
    revisions = [*(state.get("plan_revisions") or []), revision.as_dict()]

    new_plan = _compose_plan(ctx, state, extra_context=f"Replan reason: {reason}")
    run_type = classify(new_plan)
    changed = diff_steps(previous, new_plan)
    proposed = new_plan.as_dict()

    status = "NOT_REQUIRED"
    final_dict = proposed
    edits: list[Any] = []
    if run_type == "complex" and changed and ctx.settings.plan_approval_required:
        ctx.emit(
            "replan",
            f"plan revision awaiting approval for {len(changed)} step(s)",
            kind="plan_revision",
            plan=proposed,
            revision=revision.as_dict(),
            steps_needing_approval=changed,
        )
        decision = _decision(
            interrupt(
                {
                    "kind": PLAN_INTERRUPT_KIND,
                    "run_id": ctx.run_id,
                    "plan": proposed,
                    "run_type": run_type,
                    "revision": revision.as_dict(),
                    "steps_needing_approval": changed,
                }
            )
        )
        approved = bool(decision.get("approved"))
        final = _validated_plan(decision.get("edited_plan"), new_plan)
        final_dict = final.as_dict()
        run_type = classify(final)
        edits = list(decision.get("edits") or [])
        status = "APPROVED" if approved else "REJECTED"

    _mirror(ctx, final_dict, run_type, revisions)
    ctx.emit(
        "replan",
        f"plan revised: {reason}",
        kind="plan_revision",
        plan=final_dict,
        revision=revision.as_dict(),
        run_type=run_type,
        changed_steps=changed,
        approval=status.lower(),
    )
    update: dict[str, Any] = {
        "plan": final_dict,
        "plan_revisions": revisions,
        "run_type": run_type,
        "replan_reason": None,
        "plan_approval_status": status if status != "NOT_REQUIRED" else state.get("plan_approval_status"),
        "current_node": "replan",
    }
    if edits:
        update["plan_edits"] = [*(state.get("plan_edits") or []), *edits]
    return update


def after_replan(state: WarpTraceState) -> str:
    return "final_report" if state.get("plan_approval_status") == "REJECTED" else "recommend"


__all__ = [
    "PLAN_INTERRUPT_KIND",
    "after_plan_gate",
    "after_replan",
    "after_replan_check",
    "plan_gate",
    "replan",
    "replan_check",
]
