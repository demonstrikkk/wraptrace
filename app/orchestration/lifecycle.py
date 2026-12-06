"""Agent_Lifecycle_Record: why a Sub_Agent was started, what it found, how it ended."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

LifecycleStatus = Literal["running", "finished", "failed", "cancelled"]
_TERMINAL = {"finished", "failed", "cancelled"}


@dataclass
class AgentLifecycleRecord:
    agent_name: str
    spawned_reason: str
    spawned_by: str
    objective: str
    tools: tuple[str, ...] = ()
    depth: int = 1
    agent_id: str = field(default_factory=lambda: f"agent-{uuid.uuid4().hex[:12]}")
    discoveries: list[str] = field(default_factory=list)
    usefulness: str | None = None
    end_reason: str | None = None
    status: LifecycleStatus = "running"
    on_change: Callable[[dict[str, Any]], None] | None = field(default=None, repr=False, compare=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.tools = tuple(self.tools)
        self._emit("spawned")

    def add_discovery(self, discovery: str) -> None:
        with self._lock:
            if self.status in _TERMINAL:
                return
            self.discoveries.append(str(discovery))
        self._emit("discovery")

    def finish(
        self,
        end_reason: str,
        *,
        status: LifecycleStatus = "finished",
        usefulness: str | None = None,
    ) -> None:
        if status not in _TERMINAL:
            raise ValueError(f"finish status must be one of {sorted(_TERMINAL)}")
        with self._lock:
            if self.status in _TERMINAL:
                return
            self.status = status
            self.end_reason = end_reason
            self.usefulness = usefulness
        self._emit(status)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "agent_id": self.agent_id,
                "agent_name": self.agent_name,
                "spawned_reason": self.spawned_reason,
                "spawned_by": self.spawned_by,
                "objective": self.objective,
                "tools": list(self.tools),
                "depth": self.depth,
                "discoveries": list(self.discoveries),
                "usefulness": self.usefulness,
                "end_reason": self.end_reason,
                "status": self.status,
            }

    def _emit(self, change: str) -> None:
        if self.on_change is None:
            return
        payload = self.as_dict()
        payload["change"] = change
        self.on_change(payload)


__all__ = ["AgentLifecycleRecord", "LifecycleStatus"]
