"""Memory_Influence_Record: how each retrieved memory entry changed a run.

One record per run. Every retrieved entry starts as ``none`` and can be marked
as having influenced the plan, the specialist selection or an avoided
experiment, naming the affected target. Every change is reported through
``on_change`` (the run's SSE emitter); at run end the record is persisted to
``memory_influence_records`` together with the retrieved ids.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

from app.memory.models import ScoredMemoryEntry
from app.memory.store import MemoryStore

Influence = Literal["plan", "specialist_selection", "avoided_experiment", "none"]
INFLUENCES: tuple[str, ...] = get_args(Influence)


@dataclass
class MemoryInfluenceRecord:
    run_id: str
    project_id: str | None = None
    notice: str | None = None
    on_change: Callable[[dict[str, Any]], None] | None = field(default=None, repr=False, compare=False)
    _entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    _written: list[str] = field(default_factory=list)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    # -- mutation -------------------------------------------------------------
    def add_retrieved(self, memory_ids: list[str]) -> None:
        """Register retrieved entries (``none`` until an influence is recorded)."""
        changed = False
        with self._lock:
            for memory_id in memory_ids:
                if memory_id not in self._entries:
                    self._entries[memory_id] = {"memory_id": memory_id, "influence": "none", "target": None}
                    changed = True
        if changed:
            self._changed()

    def set_influence(self, memory_id: str, influence: str, target: str | None = None) -> None:
        """Record how ``memory_id`` influenced the run; non-``none`` needs a target."""
        if influence not in INFLUENCES:
            raise ValueError(f"influence must be one of {', '.join(INFLUENCES)}")
        if influence != "none" and not (target and target.strip()):
            raise ValueError(f"influence {influence!r} must name the affected step, specialist or experiment")
        with self._lock:
            self._entries[memory_id] = {
                "memory_id": memory_id,
                "influence": influence,
                "target": target.strip() if influence != "none" and target else None,
            }
        self._changed()

    def add_written(self, memory_id: str) -> None:
        with self._lock:
            if memory_id in self._written:
                return
            self._written.append(memory_id)
        self._changed()

    # -- views ----------------------------------------------------------------
    @property
    def retrieved_ids(self) -> list[str]:
        with self._lock:
            return list(self._entries)

    @property
    def written_ids(self) -> list[str]:
        with self._lock:
            return list(self._written)

    def entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._entries.values()]

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "project_id": self.project_id,
            "notice": self.notice,
            "entries": self.entries(),
            "retrieved_ids": self.retrieved_ids,
            "written_ids": self.written_ids,
        }

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change(self.as_dict())


def build_influence_record(
    run_id: str,
    retrieved: list[ScoredMemoryEntry] | None = None,
    *,
    project_id: str | None = None,
    notice: str | None = None,
    on_change: Callable[[dict[str, Any]], None] | None = None,
) -> MemoryInfluenceRecord:
    record = MemoryInfluenceRecord(run_id=run_id, project_id=project_id, notice=notice, on_change=on_change)
    if retrieved:
        record.add_retrieved([hit.entry.id for hit in retrieved if hit.entry.id])
    return record


def persist_influence(store: MemoryStore, record: MemoryInfluenceRecord) -> int:
    """Write one row per retrieved entry (idempotent). Returns the row count."""
    rows = record.entries()
    stamp = store.now()
    with store.transaction() as conn:
        conn.executemany(
            """
            INSERT INTO memory_influence_records(run_id, memory_id, influence, target, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(run_id, memory_id) DO UPDATE SET
                influence = excluded.influence,
                target = excluded.target,
                recorded_at = excluded.recorded_at
            """,
            [(record.run_id, row["memory_id"], row["influence"], row["target"], stamp) for row in rows],
        )
    return len(rows)


def load_influence(store: MemoryStore, run_id: str) -> list[dict[str, Any]]:
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT memory_id, influence, target FROM memory_influence_records WHERE run_id = ? "
            "ORDER BY recorded_at, memory_id",
            (run_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def retrieve_for_run(
    store: MemoryStore | None,
    record: MemoryInfluenceRecord,
    query: str,
    *,
    limit: int | None = None,
) -> list[ScoredMemoryEntry]:
    """Project-scoped retrieval for a run; every hit is added to the record."""
    if store is None:
        return []
    hits = store.search(query, project_id=record.project_id, scoped=True, limit=limit, touch=True)
    record.add_retrieved([hit.entry.id for hit in hits if hit.entry.id])
    return hits


__all__ = [
    "INFLUENCES",
    "Influence",
    "MemoryInfluenceRecord",
    "build_influence_record",
    "load_influence",
    "persist_influence",
    "retrieve_for_run",
]
