"""Capability-gap policy.

A Sub_Agent reports a missing capability on its result; the Orchestrator asks
this policy whether to start a specialist for it. The policy only decides; it
consumes no budget and starts nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.orchestration.delegation import (
    MAX_DELEGATION_DEPTH,
    SUB_AGENT_BUDGET,
    ParallelCapScheduler,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.graph.context import BudgetTracker
    from app.orchestration.registry import AgentDescriptor, CapabilityRegistry


@dataclass(frozen=True)
class GapDecision:
    allowed: bool
    agent: AgentDescriptor | None
    reason: str
    child_depth: int | None = None
    queued: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "agent": self.agent.name if self.agent is not None else None,
            "reason": self.reason,
            "child_depth": self.child_depth,
            "queued": self.queued,
        }


def evaluate_capability_gap(
    current_depth: int,
    requested_capability: str | None,
    registry: CapabilityRegistry | None,
    scheduler_or_cap: ParallelCapScheduler | int | None = None,
    budgets: BudgetTracker | None = None,
    *,
    running: int = 0,
) -> GapDecision:
    """Decide whether the Orchestrator may start a specialist for a reported gap.

    ``current_depth`` is the depth of the agent that reported the gap. With a
    scheduler, a full cap means the request is allowed but queued (FIFO). With a
    plain int cap, ``running`` is compared against it and a full cap is refused.
    """
    if current_depth < 0 or current_depth >= MAX_DELEGATION_DEPTH:
        return GapDecision(False, None, f"delegation depth {current_depth} is at the maximum")
    if not requested_capability or not str(requested_capability).strip():
        return GapDecision(False, None, "no capability requested")
    if registry is None:
        return GapDecision(False, None, "no capability registry")
    agent = registry.match(str(requested_capability))
    if agent is None:
        return GapDecision(False, None, f"no agent provides capability {requested_capability!r}")
    if budgets is not None and budgets.exhausted(SUB_AGENT_BUDGET):
        return GapDecision(False, agent, "sub_agents budget exhausted")

    queued = False
    if isinstance(scheduler_or_cap, ParallelCapScheduler):
        queued = not scheduler_or_cap.has_capacity()
    elif isinstance(scheduler_or_cap, int):
        if running >= scheduler_or_cap:
            return GapDecision(False, agent, f"parallel cap {scheduler_or_cap} reached")

    return GapDecision(
        True,
        agent,
        "queued behind parallel cap" if queued else "permitted",
        child_depth=current_depth + 1,
        queued=queued,
    )


__all__ = ["GapDecision", "evaluate_capability_gap"]
