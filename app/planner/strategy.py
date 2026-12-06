"""Optional LLM strategy proposal, clamped to the deterministic plan (Req 10.3, 10.4).

A proposal can only add to a plan. It can never lower ``requires_patch``,
``requires_verification``, ``specialist_count`` or the step count, so
``classify`` run on the merged plan can expand but never shrink the
classification of the rule-based plan.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from pydantic import BaseModel, Field

from app.planner.heuristic import ORCHESTRATOR
from app.planner.models import Plan, PlanStep

log = logging.getLogger(__name__)

STRATEGY_ROLE = "planner"
_MAX_EXTRA_STEPS = 6
_MAX_CONTEXT_CHARS = 6000


class ProposedStep(BaseModel):
    id: str = ""
    description: str = ""
    assigned_agent: str = ORCHESTRATOR
    capability: str = ""


class StrategyProposal(BaseModel):
    steps: list[ProposedStep] = Field(default_factory=list)
    requires_patch: bool = False
    requires_verification: bool = False
    specialist_count: int = 0
    rationale: str = ""


_PROMPT = (
    "You are the planning assistant for an incident investigation. Propose a short plan "
    "(steps with id, description, assigned_agent, capability), whether a patch is needed, "
    "whether verification is needed, and how many specialists to involve. Be concise.\n\n"
    "Incident:\n{incident}\n\nContext:\n{context}"
)


def propose_strategy(llm: Any, incident: Any, context: str = "") -> StrategyProposal | None:
    """Ask the LLM for a strategy. Returns ``None`` when ``llm`` is ``None`` or on any failure."""
    if llm is None:
        return None
    try:
        model = llm.for_role(STRATEGY_ROLE) if hasattr(llm, "for_role") else llm
        structured = model.with_structured_output(StrategyProposal)
        prompt = _PROMPT.format(incident=str(incident)[:_MAX_CONTEXT_CHARS], context=(context or "")[:_MAX_CONTEXT_CHARS])
        result = structured.invoke(prompt)
        if isinstance(result, StrategyProposal):
            return result
        if isinstance(result, dict):
            return StrategyProposal.model_validate(result)
        return None
    except Exception as exc:  # noqa: BLE001 - the proposal is optional by design
        log.warning("strategy proposal unavailable: %s", exc)
        return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", text.strip().lower()).strip("_")[:40]


def _coerce(proposal: Any) -> StrategyProposal | None:
    if proposal is None:
        return None
    if isinstance(proposal, StrategyProposal):
        return proposal
    try:
        data = proposal if isinstance(proposal, dict) else proposal.model_dump()
        return StrategyProposal.model_validate(data)
    except Exception:  # noqa: BLE001
        return None


def apply_strategy_proposal(base_plan: Plan, proposal: Any) -> Plan:
    """Merge ``proposal`` into ``base_plan`` additively; never downgrade any field."""
    prop = _coerce(proposal)
    if prop is None:
        return base_plan

    steps = [PlanStep(s.id, s.description, s.assigned_agent, s.capability) for s in base_plan.steps]
    known = {s.id for s in steps}
    added = 0
    for p in prop.steps:
        if added >= _MAX_EXTRA_STEPS:
            break
        sid = _slug(p.id) or _slug(p.description)
        if not sid or sid in known or not p.description.strip():
            continue
        new_step = PlanStep(
            id=sid,
            description=p.description.strip(),
            assigned_agent=(p.assigned_agent or ORCHESTRATOR).strip() or ORCHESTRATOR,
            capability=(p.capability or "").strip(),
        )
        # Keep the final "report" step last when present.
        if steps and steps[-1].id == "report":
            steps.insert(len(steps) - 1, new_step)
        else:
            steps.append(new_step)
        known.add(sid)
        added += 1

    merged = Plan(
        steps=steps,
        requires_patch=base_plan.requires_patch or prop.requires_patch,
        requires_verification=base_plan.requires_verification or prop.requires_verification,
        specialist_count=max(base_plan.specialist_count, max(0, int(prop.specialist_count))),
    )
    assert merged.requires_patch or not base_plan.requires_patch
    assert merged.requires_verification or not base_plan.requires_verification
    assert merged.specialist_count >= base_plan.specialist_count
    assert len(merged.steps) >= len(base_plan.steps)
    return merged


__all__ = ["StrategyProposal", "ProposedStep", "STRATEGY_ROLE", "propose_strategy", "apply_strategy_proposal"]
