"""Build Context_Builder inputs for a run's model call.

Combines the request, the Change_Map, the relevant Repo_Index entries and the
project-scoped memory retrieved through ``retrieve_for_run`` (which also adds
every hit to the run's Memory_Influence_Record), then calls ``assemble``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.context.builder import ContextItem, assemble

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.graph.context import RunContext

logger = logging.getLogger(__name__)

MAX_MEMORY_ITEMS = 8


def repo_context_items(state: Mapping[str, Any], repo_root: Path | str | None = None) -> list[ContextItem]:
    """Repo items from the Change_Map, enriched with symbols from the cached index."""
    from app.repo.cache import INDEX_CACHE

    change_map = state.get("change_map") or {}
    index_summary = (state.get("repo_metadata") or {}).get("repo_index") or {}
    root = repo_root or state.get("repo_root") or index_summary.get("root")
    index = INDEX_CACHE.get(root) if root else None
    items: list[ContextItem] = []

    for rank, path in enumerate(change_map.get("relevant_files") or []):
        entry = index.entry(path) if index is not None else None
        symbols = ", ".join(entry.symbols[:15]) if entry is not None and entry.symbols else "-"
        items.append(
            ContextItem(source="repo", text=f"relevant file {path} (symbols: {symbols})", relevance=1.0 - 0.02 * rank)
        )
    if change_map.get("risky_areas"):
        items.append(
            ContextItem(source="repo", text="risky areas: " + "; ".join(change_map["risky_areas"]), relevance=0.7)
        )
    if change_map.get("covering_tests"):
        items.append(
            ContextItem(source="repo", text="covering tests: " + ", ".join(change_map["covering_tests"]), relevance=0.6)
        )
    if change_map.get("dependent_modules"):
        items.append(
            ContextItem(
                source="repo", text="dependent modules: " + ", ".join(change_map["dependent_modules"]), relevance=0.5
            )
        )
    if index_summary:
        languages = ", ".join(f"{k}={v}" for k, v in (index_summary.get("languages") or {}).items())
        commands = ", ".join(index_summary.get("test_commands") or []) or "-"
        items.append(
            ContextItem(
                source="repo",
                text=f"repository: {index_summary.get('file_count', 0)} files; languages {languages or '-'}; "
                f"test commands {commands}",
                relevance=0.3,
            )
        )
    return items


def memory_context_items(ctx: RunContext, query: str) -> list[ContextItem]:
    """Project-scoped retrieval via ``retrieve_for_run``; empty when memory is off."""
    if ctx.memory is None or ctx.memory_influence is None or not query.strip():
        return []
    from app.memory.influence import retrieve_for_run

    try:
        hits = retrieve_for_run(ctx.memory, ctx.memory_influence, query, limit=MAX_MEMORY_ITEMS)
    except Exception:  # noqa: BLE001 - memory never fails a model call
        logger.warning("memory retrieval failed for run %s", ctx.run_id, exc_info=True)
        return []
    return [
        ContextItem(
            source="memory",
            text=hit.entry.content,
            relevance=0.9 - 0.05 * rank,
            memory_id=hit.entry.id,
            memory_status=hit.entry.verification_status,
            memory_conditions=dict(hit.entry.conditions),
        )
        for rank, hit in enumerate(hits)
    ]


def build_prompt_context(
    ctx: RunContext, state: Mapping[str, Any], *, request_text: str | None = None
) -> tuple[str, list[str]]:
    """Assemble the context block and record the included memory IDs on ``ctx``."""
    request = request_text if request_text is not None else str(
        state.get("incident_text_sanitized") or state.get("incident_text") or ""
    )
    text, included = assemble(
        request,
        repo_context_items(state, ctx.repo_root),
        memory_context_items(ctx, request),
        token_limit=int(getattr(ctx.settings, "context_token_limit", 2_000)),
    )
    ctx.record_included_memory(included)
    return text, included


__all__ = ["build_prompt_context", "memory_context_items", "repo_context_items"]
