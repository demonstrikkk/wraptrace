"""Active_Project identification, explicit selection and switching.

Resolution order for a run:

1. an explicit ``project_id`` on the request;
2. the project the user last selected (a switch applies to every later run);
3. the project derived from the workspace (repository root).

When none of these yields a project, retrieval is limited to ``user``-category
entries and the run reports that no project was identified.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.memory.store import MemoryStore

ACTIVE_PROJECT_KEY = "active_project"
NO_PROJECT_NOTICE = "no project identified; only user memory is used for this run"
_PROJECT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,199}$")


def valid_project_id(value: str) -> bool:
    return bool(_PROJECT_ID.match(value or ""))


def derive_project_id(repo_root: Path | str | None) -> str | None:
    """A stable id for a workspace: ``<slug>-<8 hex of the resolved path>``."""
    if repo_root is None or str(repo_root).strip() == "":
        return None
    try:
        root = Path(repo_root).expanduser().resolve()
    except OSError:
        return None
    if not root.is_dir():
        return None
    slug = re.sub(r"[^a-z0-9_-]+", "-", root.name.lower()).strip("-")
    if not slug:
        return None
    digest = hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{digest}"


@dataclass(frozen=True)
class ActiveProject:
    project_id: str | None
    source: str  # "explicit" | "selected" | "workspace" | "none"
    name: str | None = None
    notice: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "source": self.source,
            "name": self.name,
            "notice": self.notice,
        }


class ProjectRegistry:
    """Known projects and the persisted user selection, stored in the memory DB."""

    def __init__(self, store: MemoryStore):
        self.store = store

    def ensure(self, project_id: str, *, name: str | None = None, root: str | None = None) -> None:
        stamp = self.store.now()
        with self.store.transaction() as conn:
            conn.execute(
                """
                INSERT INTO memory_projects(id, name, root, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    last_seen_at = excluded.last_seen_at,
                    root = COALESCE(excluded.root, memory_projects.root)
                """,
                (project_id, name or project_id, root, stamp, stamp),
            )

    def list(self) -> list[dict[str, Any]]:
        with self.store.transaction() as conn:
            rows = conn.execute(
                "SELECT id, name, root, created_at, last_seen_at FROM memory_projects ORDER BY last_seen_at DESC"
            ).fetchall()
            # Projects only referenced by entries are listed too.
            extra = conn.execute(
                "SELECT DISTINCT project_id FROM memory_entries WHERE project_id IS NOT NULL "
                "AND project_id NOT IN (SELECT id FROM memory_projects)"
            ).fetchall()
        projects = [dict(row) for row in rows]
        projects.extend(
            {"id": row["project_id"], "name": row["project_id"], "root": None, "created_at": None, "last_seen_at": None}
            for row in extra
        )
        return projects

    def selected(self) -> str | None:
        return self.store.get_meta(ACTIVE_PROJECT_KEY)

    def select(self, project_id: str | None) -> str | None:
        """Switch the Active_Project for later runs; ``None`` clears the selection."""
        if project_id is not None:
            if not valid_project_id(project_id):
                raise ValueError("project_id must be 1-200 letters, digits, '.', '_', ':' or '-'")
            self.ensure(project_id)
        self.store.set_meta(ACTIVE_PROJECT_KEY, project_id)
        return project_id


def identify_active_project(
    store: MemoryStore | None,
    *,
    explicit: str | None = None,
    repo_root: Path | str | None = None,
) -> ActiveProject:
    """Resolve the Active_Project for a run (see the module docstring for order)."""
    if explicit:
        if not valid_project_id(explicit):
            raise ValueError("project_id must be 1-200 letters, digits, '.', '_', ':' or '-'")
        if store is not None:
            ProjectRegistry(store).ensure(explicit)
        return ActiveProject(project_id=explicit, source="explicit", name=explicit)

    if store is not None:
        chosen = ProjectRegistry(store).selected()
        if chosen:
            return ActiveProject(project_id=chosen, source="selected", name=chosen)

    derived = derive_project_id(repo_root)
    if derived is not None:
        name = Path(repo_root).name if repo_root is not None else derived  # type: ignore[arg-type]
        if store is not None:
            ProjectRegistry(store).ensure(derived, name=name, root=str(Path(repo_root).resolve()))  # type: ignore[arg-type]
        return ActiveProject(project_id=derived, source="workspace", name=name)

    return ActiveProject(project_id=None, source="none", notice=NO_PROJECT_NOTICE)


__all__ = [
    "ACTIVE_PROJECT_KEY",
    "ActiveProject",
    "NO_PROJECT_NOTICE",
    "ProjectRegistry",
    "derive_project_id",
    "identify_active_project",
    "valid_project_id",
]
