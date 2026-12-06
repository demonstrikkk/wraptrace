"""Memory Intelligence routes: entries, search, projects and per-run memory."""

from __future__ import annotations

import threading
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.deps import RunServiceDep
from app.api.schemas import MemoryCreateBody, MemoryUpdateBody, ProjectSelectBody
from app.memory.models import MemoryEntry
from app.memory.projects import ProjectRegistry
from app.memory.store import MemoryStore, open_or_none
from app.models.errors import MemoryEntryNotFound, MemoryWriteRejected

router = APIRouter(prefix="/api", tags=["memory"])

_OPEN_LOCK = threading.Lock()


def get_memory_store(request: Request) -> MemoryStore:
    """Open the app's memory store on first use; 503 when it cannot be opened."""
    state = request.app.state
    store = getattr(state, "memory_store", None)
    if store is None:
        with _OPEN_LOCK:
            store = getattr(state, "memory_store", None)
            if store is None:
                settings = state.settings
                store = open_or_none(settings.memory_db, default_limit=settings.memory_search_max_results)
                state.memory_store = store
    if store is None:
        raise HTTPException(status_code=503, detail="memory store is unavailable")
    return store


MemoryStoreDep = Annotated[MemoryStore, Depends(get_memory_store)]


def _optional_store(request: Request) -> MemoryStore | None:
    try:
        return get_memory_store(request)
    except HTTPException:
        return None


@router.get("/memory")
def list_memory(
    store: MemoryStoreDep,
    q: str = "",
    project_id: str | None = None,
    category: str | None = None,
    scoped: bool = False,
    limit: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    """List or FTS-search entries. ``scoped=true`` applies Active_Project scoping."""
    hits = store.search(
        q,
        project_id=project_id,
        scoped=scoped,
        category=category,
        limit=limit,
        touch=False,
    )
    return {
        "query": q,
        "entries": [hit.entry.model_dump() for hit in hits],
        "scores": [hit.score for hit in hits],
        "total": len(hits),
    }


@router.post("/memory", status_code=201)
def create_memory(body: MemoryCreateBody, store: MemoryStoreDep) -> dict[str, Any]:
    try:
        entry = MemoryEntry(**body.model_dump())
    except ValueError as exc:
        raise MemoryWriteRejected("invalid", f"invalid memory entry: {_first_error(exc)}") from None
    return store.write(entry, origin="user").model_dump()


@router.get("/memory/projects")
def list_projects(store: MemoryStoreDep) -> dict[str, Any]:
    registry = ProjectRegistry(store)
    return {"projects": registry.list(), "active_project": registry.selected()}


@router.post("/memory/projects/select")
def select_project(body: ProjectSelectBody, store: MemoryStoreDep) -> dict[str, Any]:
    try:
        selected = ProjectRegistry(store).select(body.project_id or None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"active_project": selected}


@router.get("/memory/{entry_id}")
def get_memory(entry_id: str, store: MemoryStoreDep) -> dict[str, Any]:
    entry = store.get(entry_id)
    if entry is None:
        raise MemoryEntryNotFound(entry_id)
    return entry.model_dump()


@router.patch("/memory/{entry_id}")
@router.put("/memory/{entry_id}")
def update_memory(entry_id: str, body: MemoryUpdateBody, store: MemoryStoreDep) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise MemoryWriteRejected("invalid", "no fields to update")
    return store.update(entry_id, changes, origin="user").model_dump()


@router.delete("/memory/{entry_id}")
def delete_memory(entry_id: str, store: MemoryStoreDep) -> dict[str, Any]:
    if not store.delete(entry_id):
        raise MemoryEntryNotFound(entry_id)
    return {"id": entry_id, "deleted": True}


@router.get("/investigations/{run_id}/memory")
@router.get("/runs/{run_id}/memory")
def run_memory(run_id: str, request: Request, service: RunServiceDep) -> dict[str, Any]:
    return service.memory_record(run_id, _optional_store(request))


def _first_error(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        items = errors()
        if items:
            return str(items[0].get("msg"))
    return str(exc)


__all__ = ["get_memory_store", "router"]
