"""Runtime context.

Ports, policy and budgets are injected here rather than stored in graph state.
Two reasons that matter:

* credentials must never enter a checkpoint or a trace;
* a checkpoint that survives a restart must not contain live client objects.

Nodes receive this through LangGraph's ``Runtime`` argument.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.config.providers import ProviderModes
from app.config.settings import Settings
from app.evidence.artifacts import FileArtifactStore
from app.evidence.ledger import EvidenceLedger
from app.models.errors import BudgetExhausted
from app.models.ports import LLMFactory, SIEPort
from app.observability import EventLog, RunMetrics, utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.graph.artifacts import ArtifactEmitter
    from app.tools.policy import PathPolicy
    from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


@dataclass
class BudgetTracker:
    """Separate budgets for separate resources.

    Investigation tool calls, debate rounds, forged tools and repair attempts are
    different currencies and must not share a single counter.
    """

    limits: dict[str, int] = field(default_factory=dict)
    used: dict[str, int] = field(default_factory=dict)

    def consume(self, name: str, amount: int = 1) -> None:
        total = self.used.get(name, 0) + amount
        self.used[name] = total
        limit = self.limits.get(name)
        if limit is not None and total > limit:
            raise BudgetExhausted(name, limit)

    def remaining(self, name: str) -> int | None:
        limit = self.limits.get(name)
        if limit is None:
            return None
        return max(0, limit - self.used.get(name, 0))

    def exhausted(self, name: str) -> bool:
        remaining = self.remaining(name)
        return remaining is not None and remaining <= 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "limits": dict(self.limits),
            "used": dict(self.used),
            "remaining": {name: self.remaining(name) for name in self.limits},
        }


@dataclass
class RunContext:
    run_id: str
    settings: Settings
    modes: ProviderModes

    sie: SIEPort
    llm: LLMFactory
    tools: ToolRegistry
    policy: PathPolicy

    artifacts: FileArtifactStore
    ledger: EvidenceLedger
    budgets: BudgetTracker

    repo_root: Path
    emitted_events: list[dict[str, Any]] = field(default_factory=list)
    event_log: EventLog | None = None
    metrics: RunMetrics = field(default_factory=RunMetrics)
    manifest: dict[str, Any] = field(default_factory=dict)
    manifest_path: str | None = None
    mcp: Any = None
    _event_lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    def close(self) -> None:
        """Close application-owned providers once, without blocking on failures."""
        if self._closed:
            return
        self._closed = True
        for name, resource in (("mcp", self.mcp), ("sie", self.sie)):
            close = getattr(resource, "close", None)
            if not callable(close):
                continue
            try:
                close()
            except Exception:  # noqa: BLE001 - shutdown must finish for every resource
                logger.warning("failed to close %s resource for run %s", name, self.run_id, exc_info=True)

    def emit(self, node: str, message: str, **payload: Any) -> dict[str, Any]:
        """Record a human-readable progress event for the SSE stream and JSONL log."""
        with self._event_lock:
            event = {
                "ts": utcnow(),
                "run_id": self.run_id,
                "node": node,
                "message": message,
                "seq": len(self.emitted_events),
                **payload,
            }
            self.emitted_events.append(event)
            if self.event_log is not None:
                self.event_log.append(event)
            return event

    @property
    def artifact_emitter(self) -> "ArtifactEmitter":
        """Lazily construct and cache the ArtifactEmitter bound to this context."""
        em = self.__dict__.get("_artifact_emitter")
        if em is None:
            from app.graph.artifacts import ArtifactEmitter  # avoid import cycle

            em = ArtifactEmitter(ctx=self)
            self.__dict__["_artifact_emitter"] = em
        return em

    def metric(self, name: str, value: int = 1, **labels: Any) -> None:
        self.metrics.increment(name, value, **labels)

    def observe(self, name: str, value: float, **labels: Any) -> None:
        self.metrics.observe(name, value, **labels)
