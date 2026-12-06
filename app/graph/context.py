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
from app.evidence.hypothesis_ledger import HypothesisLedger
from app.evidence.ledger import EvidenceLedger
from app.graph.cancellation import RunCancellation
from app.models.errors import BudgetExhausted
from app.models.ports import LLMFactory, SIEPort
from app.observability import EventLog, RunMetrics, utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.graph.artifacts import ArtifactEmitter
    from app.memory.influence import MemoryInfluenceRecord
    from app.memory.projects import ActiveProject
    from app.memory.store import MemoryStore
    from app.orchestration.delegation import ParallelCapScheduler
    from app.orchestration.registry import CapabilityRegistry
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
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def consume(self, name: str, amount: int = 1) -> None:
        """Add ``amount`` to ``name`` unless that would pass the limit.

        The check happens before the commit: a rejected consumption leaves
        ``used`` unchanged and raises ``BudgetExhausted``. Consumption is
        additive per name, so sub-agents sharing this tracker are charged to the
        parent run.
        """
        with self._lock:
            projected = self.used.get(name, 0) + amount
            limit = self.limits.get(name)
            if limit is not None and projected > limit:
                raise BudgetExhausted(name, limit)
            self.used[name] = projected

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
    cancellation: RunCancellation = field(default_factory=RunCancellation)
    budget_exhausted: bool = False
    # Memory is optional: ``None`` when the store could not be opened.
    memory: MemoryStore | None = None
    active_project: ActiveProject | None = None
    memory_influence: MemoryInfluenceRecord | None = None
    # Memory IDs the Context_Builder included in a prompt (run record field).
    context_included_memory_ids: list[str] = field(default_factory=list)
    # Planner / delegation / learning (adaptive intelligence).
    capability_registry: CapabilityRegistry | None = None
    scheduler: ParallelCapScheduler | None = None
    hypothesis_ledger: HypothesisLedger = field(default_factory=HypothesisLedger)
    # Run-record mirrors of the plan and sub-agents (exposed in snapshots).
    plan: dict[str, Any] | None = None
    plan_revisions: list[dict[str, Any]] = field(default_factory=list)
    run_type: str | None = None
    agents: list[dict[str, Any]] = field(default_factory=list)
    agent_aggregate: dict[str, Any] | None = None
    _elapsed_acc: float = field(default=0.0, repr=False)
    _elapsed_charged: int = field(default=0, repr=False)
    _event_lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    def close(self) -> None:
        """Close application-owned providers once, without blocking on failures."""
        if self._closed:
            return
        self._closed = True
        try:
            self.cancellation.terminate_all()
        except Exception:  # noqa: BLE001 - shutdown must finish for every resource
            logger.warning("failed to terminate live handles for run %s", self.run_id, exc_info=True)
        self.persist_memory_influence()
        for name, resource in (("mcp", self.mcp), ("sie", self.sie), ("memory", self.memory)):
            close = getattr(resource, "close", None)
            if not callable(close):
                continue
            try:
                close()
            except Exception:  # noqa: BLE001 - shutdown must finish for every resource
                logger.warning("failed to close %s resource for run %s", name, self.run_id, exc_info=True)

    def memory_snapshot(self) -> dict[str, Any]:
        """Run-record view of memory use (additive, optional fields)."""
        record = self.memory_influence
        return {
            "memory_available": self.memory is not None,
            "active_project": self.active_project.as_dict() if self.active_project else None,
            "memory_influence": record.as_dict() if record is not None else None,
            "memory_retrieved_ids": record.retrieved_ids if record is not None else [],
            "memory_written_ids": record.written_ids if record is not None else [],
            "memory_included_ids": list(self.context_included_memory_ids),
        }

    def plan_snapshot(self) -> dict[str, Any]:
        """Run-record view of the plan, sub-agents and hypotheses (additive fields)."""
        with self._event_lock:
            return {
                "plan": self.plan,
                "plan_revisions": list(self.plan_revisions),
                "run_type": self.run_type,
                "agents": list(self.agents),
                "agent_aggregate": self.agent_aggregate,
                "hypotheses": self.hypothesis_ledger.as_list(),
            }

    def record_included_memory(self, memory_ids: list[str]) -> None:
        """Add Context_Builder-included memory IDs (thread-safe, deduplicated)."""
        with self._event_lock:
            for memory_id in memory_ids:
                if memory_id not in self.context_included_memory_ids:
                    self.context_included_memory_ids.append(memory_id)

    def persist_memory_influence(self) -> None:
        """Persist the influence record and retrieved ids. Failures only warn."""
        if self.memory is None or self.memory_influence is None:
            return
        try:
            from app.memory.influence import persist_influence

            persist_influence(self.memory, self.memory_influence)
        except Exception:  # noqa: BLE001 - memory is never allowed to fail a run
            logger.warning("failed to persist memory influence for run %s", self.run_id, exc_info=True)

    def charge_elapsed(self, seconds: float) -> None:
        """Charge ``seconds`` of node execution time to the ``elapsed_s`` budget.

        Only time spent inside nodes counts, so a run paused at an approval gate
        is not charged for the human's wait. Parallel nodes each add their own
        duration. Raises ``BudgetExhausted`` past the limit.
        """
        with self._event_lock:
            self._elapsed_acc += max(0.0, seconds)
            whole = int(self._elapsed_acc)
            delta = whole - self._elapsed_charged
            if delta <= 0:
                return
            self._elapsed_charged = whole
        self.budgets.consume("elapsed_s", delta)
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
