"""Evidence-gated learning loop (design section 9).

``promote(ctx, final_report)`` turns resolved hypotheses and Agent_Result memory
candidates into memory entries, each on its own supporting evidence:

* confirmed hypothesis -> ``verified``; failed hypothesis -> ``failed`` with its
  conditions; ``proposed``/``unresolved`` hypotheses are never written;
* Agent_Result candidates -> ``observed`` (their own evidence only);
* a candidate with no evidence references is discarded;
* a candidate whose normalized content matches an existing entry in the same
  project and category updates that entry in place, merging run IDs and
  evidence references (no duplicate).

Runs that were cancelled or exhausted their budget learn nothing. Writes use
origin ``orchestrator``. Any memory failure is logged and swallowed.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

from app.memory.models import CATEGORIES, MemoryEntry
from app.orchestration.delegation import require_orchestrator

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.graph.context import RunContext

logger = logging.getLogger(__name__)

ORIGIN = "orchestrator"
NOT_COMPLETED = frozenset({"cancelled", "budget_exhausted"})
HYPOTHESIS_CATEGORY = "investigation_history"
CANDIDATE_CATEGORY = "engineering"
_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WS.sub(" ", str(text or "")).strip().lower()


def _merge_unique(*lists: Any) -> list[str]:
    out: list[str] = []
    for items in lists:
        for item in items or []:
            value = str(item)
            if value not in out:
                out.append(value)
    return out


def _run_completed(ctx: RunContext, final_report: dict[str, Any]) -> bool:
    status = str(final_report.get("run_status") or final_report.get("status") or "").lower()
    if status in NOT_COMPLETED:
        return False
    if getattr(ctx, "budget_exhausted", False):
        return False
    cancellation = getattr(ctx, "cancellation", None)
    return not (cancellation is not None and cancellation.is_cancelled())


def _find_existing(ctx: RunContext, content: str, category: str, project_id: str | None) -> MemoryEntry | None:
    assert ctx.memory is not None
    wanted = normalize(content)
    hits = ctx.memory.search(
        content, project_id=project_id, scoped=False, category=category, limit=None, touch=False
    )
    for hit in hits:
        entry = hit.entry
        if entry.project_id == project_id and entry.category == category and normalize(entry.content) == wanted:
            return entry
    return None


def _upsert(
    ctx: RunContext,
    *,
    content: str,
    category: str,
    status: str,
    evidence_refs: list[str],
    conditions: dict[str, Any] | None,
    source: str,
) -> MemoryEntry | None:
    assert ctx.memory is not None
    project_id = ctx.active_project.project_id if ctx.active_project is not None else None
    if category != "user" and not project_id:
        return None
    existing = _find_existing(ctx, content, category, project_id)
    if existing is not None and existing.id:
        provenance = dict(existing.provenance)
        provenance["run_ids"] = _merge_unique(provenance.get("run_ids"), [ctx.run_id])
        provenance["evidence_refs"] = _merge_unique(provenance.get("evidence_refs"), evidence_refs)
        provenance.setdefault("origin", ORIGIN)
        changes: dict[str, Any] = {"provenance": provenance, "verification_status": status}
        if conditions:
            changes["conditions"] = {**existing.conditions, **conditions}
        return ctx.memory.update(existing.id, changes, origin=ORIGIN)
    entry = MemoryEntry(
        category=category,  # type: ignore[arg-type]
        content=content,
        verification_status=status,  # type: ignore[arg-type]
        project_id=project_id,
        conditions=dict(conditions or {}),
        provenance={
            "run_ids": [ctx.run_id],
            "evidence_refs": list(evidence_refs),
            "origin": ORIGIN,
            "source": source,
        },
    )
    return ctx.memory.write(entry, origin=ORIGIN)


def _agent_candidates(final_report: dict[str, Any]) -> list[dict[str, Any]]:
    aggregate = final_report.get("agent_aggregate") or {}
    out: list[dict[str, Any]] = []
    for result in aggregate.get("results") or []:
        for candidate in result.get("memory_candidates") or []:
            if isinstance(candidate, dict):
                out.append({**candidate, "_agent": result.get("agent_name")})
    return out


def _safe(ctx: RunContext, created: list[MemoryEntry], **kwargs: Any) -> None:
    try:
        entry = _upsert(ctx, **kwargs)
    except Exception as exc:  # noqa: BLE001 - one bad candidate never blocks the others
        logger.warning("memory promotion skipped for run %s: %s", ctx.run_id, exc)
        return
    if entry is not None:
        created.append(entry)


def promote(ctx: RunContext, final_report: dict[str, Any]) -> list[MemoryEntry]:
    """Promote evidence-backed findings of a completed run. Never raises."""
    try:
        if ctx.memory is None or not _run_completed(ctx, final_report or {}):
            return []
        require_orchestrator(0, "memory write")
        created: list[MemoryEntry] = []
        ledger = ctx.hypothesis_ledger

        for hyp in ledger.confirmed_for(ctx.run_id):
            refs = list(hyp.get("evidence_refs") or [])
            if refs and str(hyp.get("content") or "").strip():
                _safe(
                    ctx, created, content=str(hyp["content"]), category=HYPOTHESIS_CATEGORY,
                    status="verified", evidence_refs=refs, conditions=hyp.get("conditions"),
                    source=f"hypothesis:{hyp.get('id')}",
                )
        for hyp in ledger.failed_for(ctx.run_id):
            refs = list(hyp.get("evidence_refs") or [])
            if refs and str(hyp.get("content") or "").strip():
                _safe(
                    ctx, created, content=str(hyp["content"]), category=HYPOTHESIS_CATEGORY,
                    status="failed", evidence_refs=refs, conditions=hyp.get("conditions") or {},
                    source=f"hypothesis:{hyp.get('id')}",
                )
        for candidate in _agent_candidates(final_report or {}):
            refs = [str(r) for r in candidate.get("evidence_refs") or []]
            content = str(candidate.get("content") or "").strip()
            if not refs or not content:
                continue  # no supporting evidence of its own: discarded
            category = str(candidate.get("category") or CANDIDATE_CATEGORY)
            if category not in CATEGORIES or category == "user":
                category = CANDIDATE_CATEGORY
            conditions = candidate.get("conditions") if isinstance(candidate.get("conditions"), dict) else None
            _safe(
                ctx, created, content=content, category=category, status="observed",
                evidence_refs=refs, conditions=conditions, source=f"agent:{candidate.get('_agent')}",
            )

        record = ctx.memory_influence
        if record is not None:
            for entry in created:
                if entry.id:
                    record.add_written(entry.id)
        return created
    except Exception:  # noqa: BLE001 - memory is never allowed to fail a run
        logger.warning("learning loop failed for run %s", getattr(ctx, "run_id", "?"), exc_info=True)
        return []


__all__ = ["promote", "normalize"]
