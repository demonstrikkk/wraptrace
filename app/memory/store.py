"""SQLite + FTS5 memory store.

One local database file holds the memory entries, their FTS5 index (kept in
sync by triggers), the per-run influence records and the known projects.
Schema evolution is additive only: a ``schema_version`` row in ``memory_meta``
gates ``ALTER TABLE ... ADD COLUMN`` style migrations.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.memory.models import WRITE_ORIGINS, MemoryEntry, ScoredMemoryEntry
from app.memory.secrets import secret_kinds_in
from app.models.errors import MemoryEntryNotFound, MemoryWriteRejected

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

_BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_entries (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    project_id TEXT,
    conditions TEXT NOT NULL DEFAULT '{}',
    provenance TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_used_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_memory_project ON memory_entries(project_id);
CREATE INDEX IF NOT EXISTS idx_memory_category ON memory_entries(category);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    content, content='memory_entries', content_rowid='seq'
);

CREATE TRIGGER IF NOT EXISTS memory_entries_ai AFTER INSERT ON memory_entries BEGIN
    INSERT INTO memory_fts(rowid, content) VALUES (new.seq, new.content);
END;
CREATE TRIGGER IF NOT EXISTS memory_entries_ad AFTER DELETE ON memory_entries BEGIN
    INSERT INTO memory_fts(memory_fts, rowid, content) VALUES ('delete', old.seq, old.content);
END;
CREATE TRIGGER IF NOT EXISTS memory_entries_au AFTER UPDATE ON memory_entries BEGIN
    INSERT INTO memory_fts(memory_fts, rowid, content) VALUES ('delete', old.seq, old.content);
    INSERT INTO memory_fts(rowid, content) VALUES (new.seq, new.content);
END;

CREATE TABLE IF NOT EXISTS memory_influence_records (
    run_id TEXT NOT NULL,
    memory_id TEXT NOT NULL,
    influence TEXT NOT NULL,
    target TEXT,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (run_id, memory_id)
);

CREATE TABLE IF NOT EXISTS memory_projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root TEXT,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
"""

# version -> statements that bring a database from ``version - 1`` to ``version``.
# Additive only (new nullable columns, new indexes, new tables).
_MIGRATIONS: dict[int, list[str]] = {}

_UPDATABLE = frozenset(
    {"category", "content", "verification_status", "project_id", "conditions", "provenance"}
)
_TOKEN = re.compile(r"\w+", re.UNICODE)


def fts_query(text: str) -> str | None:
    """Turn free text into a safe FTS5 query (quoted terms joined by OR)."""
    tokens = _TOKEN.findall(text or "")
    if not tokens:
        return None
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)


class MemoryStore:
    """Thread-safe access to the memory database."""

    def __init__(self, path: Path, *, default_limit: int = 20):
        self.path = Path(path)
        self.default_limit = max(1, int(default_limit))
        self._lock = threading.RLock()
        self._last_ts: datetime | None = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._migrate()
        except Exception:
            self._conn.close()
            raise

    # -- connection -----------------------------------------------------------
    def _migrate(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(_BASE_SCHEMA)
            row = self._conn.execute(
                "SELECT value FROM memory_meta WHERE key = 'schema_version'"
            ).fetchone()
            current = int(row["value"]) if row else 0
            if current == 0:
                current = 1  # the base schema is version 1
            for version in sorted(_MIGRATIONS):
                if version > current:
                    for statement in _MIGRATIONS[version]:
                        self._conn.execute(statement)
                    current = version
            self._conn.execute(
                "INSERT OR REPLACE INTO memory_meta(key, value) VALUES ('schema_version', ?)",
                (str(max(current, SCHEMA_VERSION)),),
            )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield the connection inside one locked transaction."""
        with self._lock, self._conn:
            yield self._conn

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:  # pragma: no cover - close is best effort
                logger.warning("failed to close memory store %s", self.path, exc_info=True)

    def schema_version(self) -> int:
        row = self._conn.execute(
            "SELECT value FROM memory_meta WHERE key = 'schema_version'"
        ).fetchone()
        return int(row["value"]) if row else 0

    def get_meta(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM memory_meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str | None) -> None:
        with self.transaction() as conn:
            if value is None:
                conn.execute("DELETE FROM memory_meta WHERE key = ?", (key,))
            else:
                conn.execute("INSERT OR REPLACE INTO memory_meta(key, value) VALUES (?, ?)", (key, value))

    def now(self) -> str:
        """Strictly increasing UTC timestamp, so ``updated_at`` always moves forward."""
        with self._lock:
            current = datetime.now(timezone.utc)
            if self._last_ts is not None and current <= self._last_ts:
                current = self._last_ts + timedelta(microseconds=1)
            self._last_ts = current
            return current.isoformat()

    # -- validation -----------------------------------------------------------
    @staticmethod
    def _check_origin(origin: str) -> None:
        if origin not in WRITE_ORIGINS:
            raise MemoryWriteRejected(
                "origin",
                f"memory writes are accepted only from the orchestrator or an explicit user action, "
                f"not {origin!r}",
            )

    @staticmethod
    def _check_secrets(entry: MemoryEntry) -> None:
        kinds = secret_kinds_in(entry.content, entry.conditions)
        if kinds:
            raise MemoryWriteRejected(
                "secret",
                "memory entry rejected: content contains a secret or sensitive value "
                f"({', '.join(kinds)})",
            )

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> MemoryEntry:
        return MemoryEntry(
            id=row["id"],
            category=row["category"],
            content=row["content"],
            verification_status=row["verification_status"],
            project_id=row["project_id"],
            conditions=json.loads(row["conditions"] or "{}"),
            provenance=json.loads(row["provenance"] or "{}"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_used_at=row["last_used_at"],
        )

    # -- CRUD -----------------------------------------------------------------
    def write(self, entry: MemoryEntry, *, origin: str) -> MemoryEntry:
        """Persist a new entry. Raises ``MemoryWriteRejected`` before any write."""
        self._check_origin(origin)
        self._check_secrets(entry)
        entry_id = uuid.uuid4().hex
        stamp = self.now()
        provenance = dict(entry.provenance)
        provenance.setdefault("origin", origin)
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO memory_entries(
                    id, category, content, verification_status, project_id,
                    conditions, provenance, created_at, updated_at, last_used_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    entry_id,
                    entry.category,
                    entry.content,
                    entry.verification_status,
                    entry.project_id,
                    json.dumps(entry.conditions, sort_keys=True, default=str),
                    json.dumps(provenance, sort_keys=True, default=str),
                    stamp,
                    stamp,
                ),
            )
        stored = self.get(entry_id)
        assert stored is not None
        return stored

    def get(self, entry_id: str) -> MemoryEntry | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_entries WHERE id = ?", (entry_id,)).fetchone()
        return self._row_to_entry(row) if row else None

    def update(self, entry_id: str, changes: dict[str, Any], *, origin: str = "user") -> MemoryEntry:
        """Apply ``changes`` and set ``updated_at``. Rejected changes leave the entry as it was."""
        self._check_origin(origin)
        unknown = sorted(set(changes) - _UPDATABLE)
        if unknown:
            raise MemoryWriteRejected("invalid", f"fields cannot be updated: {', '.join(unknown)}")
        current = self.get(entry_id)
        if current is None:
            raise MemoryEntryNotFound(entry_id)
        try:
            merged = MemoryEntry.model_validate({**current.model_dump(), **changes})
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {"msg": str(exc)}
            raise MemoryWriteRejected("invalid", f"invalid memory update: {first.get('msg')}") from None
        self._check_secrets(merged)
        stamp = self.now()
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE memory_entries SET
                    category = ?, content = ?, verification_status = ?, project_id = ?,
                    conditions = ?, provenance = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    merged.category,
                    merged.content,
                    merged.verification_status,
                    merged.project_id,
                    json.dumps(merged.conditions, sort_keys=True, default=str),
                    json.dumps(merged.provenance, sort_keys=True, default=str),
                    stamp,
                    entry_id,
                ),
            )
        updated = self.get(entry_id)
        assert updated is not None
        return updated

    def delete(self, entry_id: str) -> bool:
        """Remove the entry; the delete trigger removes its FTS5 row."""
        with self.transaction() as conn:
            cursor = conn.execute("DELETE FROM memory_entries WHERE id = ?", (entry_id,))
        return cursor.rowcount > 0

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM memory_entries").fetchone()[0])

    def fts_count(self, query: str) -> int:
        """Number of FTS5 rows matching ``query`` (used to check index sync)."""
        match = fts_query(query)
        if match is None:
            return 0
        with self._lock:
            return int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM memory_fts WHERE memory_fts MATCH ?", (match,)
                ).fetchone()[0]
            )

    # -- search ---------------------------------------------------------------
    def search(
        self,
        query: str = "",
        *,
        project_id: str | None = None,
        scoped: bool = True,
        category: str | None = None,
        limit: int | None = None,
        touch: bool = True,
    ) -> list[ScoredMemoryEntry]:
        """Relevance-ranked search, capped at ``limit`` (default: the store's cap).

        With ``scoped=True`` the results are the entries of ``project_id`` plus
        every ``user``-category entry; with no project only ``user`` entries are
        returned. ``touch`` updates ``last_used_at`` on every returned row.
        """
        cap = self.default_limit if limit is None else max(1, min(int(limit), self.default_limit))
        clauses: list[str] = []
        params: list[Any] = []
        if scoped:
            if project_id:
                clauses.append("(e.project_id = ? OR e.category = 'user')")
                params.append(project_id)
            else:
                clauses.append("e.category = 'user'")
        elif project_id:
            clauses.append("e.project_id = ?")
            params.append(project_id)
        if category:
            clauses.append("e.category = ?")
            params.append(category)

        match = fts_query(query)
        if match is not None:
            where = " AND ".join(["memory_fts MATCH ?", *clauses])
            sql = (
                "SELECT e.*, bm25(memory_fts) AS score FROM memory_fts "
                "JOIN memory_entries e ON e.seq = memory_fts.rowid "
                f"WHERE {where} ORDER BY score ASC, e.updated_at DESC LIMIT ?"
            )
            args = [match, *params, cap]
        else:
            where = " AND ".join(clauses) if clauses else "1 = 1"
            sql = (
                "SELECT e.*, 0.0 AS score FROM memory_entries e "
                f"WHERE {where} ORDER BY e.updated_at DESC LIMIT ?"
            )
            args = [*params, cap]

        with self.transaction() as conn:
            rows = conn.execute(sql, args).fetchall()
            if touch and rows:
                stamp = self.now()
                conn.executemany(
                    "UPDATE memory_entries SET last_used_at = ? WHERE id = ?",
                    [(stamp, row["id"]) for row in rows],
                )
            else:
                stamp = None
        hits: list[ScoredMemoryEntry] = []
        for row in rows:
            entry = self._row_to_entry(row)
            if stamp is not None:
                entry.last_used_at = stamp
            hits.append(ScoredMemoryEntry(entry=entry, score=float(row["score"])))
        return hits


def open_or_none(
    path: Path,
    *,
    default_limit: int = 20,
    warn: Callable[[str], None] | None = None,
) -> MemoryStore | None:
    """Open the store, or return ``None`` (and report why) when it cannot be opened."""
    try:
        return MemoryStore(path, default_limit=default_limit)
    except (sqlite3.Error, OSError) as exc:
        message = f"memory store unavailable, continuing without memory: {type(exc).__name__}: {exc}"
        logger.warning(message)
        if warn is not None:
            warn(message)
        return None


__all__ = ["MemoryStore", "SCHEMA_VERSION", "fts_query", "open_or_none"]
