"""Plan data model (design section 6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PlanStep:
    id: str
    description: str
    assigned_agent: str = "orchestrator"
    capability: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "assigned_agent": self.assigned_agent,
            "capability": self.capability,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanStep:
        return cls(
            id=str(data.get("id", "")),
            description=str(data.get("description", "")),
            assigned_agent=str(data.get("assigned_agent") or "orchestrator"),
            capability=str(data.get("capability") or ""),
        )


@dataclass
class Plan:
    steps: list[PlanStep] = field(default_factory=list)
    requires_patch: bool = False
    requires_verification: bool = False
    specialist_count: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "steps": [s.as_dict() for s in self.steps],
            "requires_patch": self.requires_patch,
            "requires_verification": self.requires_verification,
            "specialist_count": self.specialist_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Plan:
        return cls(
            steps=[PlanStep.from_dict(s) for s in data.get("steps") or [] if isinstance(s, dict)],
            requires_patch=bool(data.get("requires_patch", False)),
            requires_verification=bool(data.get("requires_verification", False)),
            specialist_count=int(data.get("specialist_count", 0) or 0),
        )


@dataclass
class PlanRevision:
    previous_plan: Plan
    reason: str
    revised_at: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "previous_plan": self.previous_plan.as_dict(),
            "reason": self.reason,
            "revised_at": self.revised_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanRevision:
        return cls(
            previous_plan=Plan.from_dict(data.get("previous_plan") or {}),
            reason=str(data.get("reason", "")),
            revised_at=str(data.get("revised_at", "")),
        )


__all__ = ["Plan", "PlanStep", "PlanRevision"]
