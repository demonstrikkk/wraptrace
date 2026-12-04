"""Persistent historical incident index.

The index stores three kinds of history:

* the incident corpus and its fixes;
* the structural log templates observed in each historical run;
* the embedding used for semantic retrieval.

It lives in SQLite under the artifact root. Seeding is idempotent and keyed by a
corpus fingerprint, so a run never re-indexes the same corpus and a changed
corpus is visible rather than silently stale.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.logs.fetch import fetch_log_directory, local_redactor, resolve_log_dir
from app.logs.grouping import group_lines, structural_overlap
from app.logs.segment import segment_bursts

SCHEMA_VERSION = 2
_TOKEN = re.compile(r"[a-z0-9_]+")
_LOCK = threading.Lock()

_DDL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    incident_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    fix TEXT NOT NULL,
    fix_verified INTEGER NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]',
    metrics TEXT NOT NULL DEFAULT '{}',
    logs_path TEXT,
    source TEXT NOT NULL DEFAULT 'corpus',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incident_embeddings (
    incident_id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    vector TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incident_runs (
    incident_id TEXT PRIMARY KEY,
    log_files TEXT NOT NULL DEFAULT '[]',
    burst_count INTEGER NOT NULL DEFAULT 0,
    group_count INTEGER NOT NULL DEFAULT 0,
    fetch_errors TEXT NOT NULL DEFAULT '[]',
    seeded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incident_log_groups (
    incident_id TEXT NOT NULL,
    template_hash TEXT NOT NULL,
    group_id TEXT NOT NULL,
    template TEXT NOT NULL,
    level TEXT NOT NULL,
    count INTEGER NOT NULL,
    first_ts TEXT,
    last_ts TEXT,
    sample TEXT NOT NULL DEFAULT '[]',
    files TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (incident_id, template_hash)
);
CREATE INDEX IF NOT EXISTS idx_log_groups_hash ON incident_log_groups(template_hash);
CREATE TABLE IF NOT EXISTS incident_log_bursts (
    incident_id TEXT NOT NULL,
    burst_id TEXT NOT NULL,
    file TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    line_count INTEGER NOT NULL,
    start_ts TEXT,
    end_ts TEXT,
    duration_s REAL,
    level_counts TEXT NOT NULL DEFAULT '{}',
    template_hash TEXT NOT NULL,
    signature TEXT NOT NULL,
    sample TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (incident_id, burst_id, file)
);
CREATE INDEX IF NOT EXISTS idx_log_bursts_hash ON incident_log_bursts(template_hash);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def lexical_similarity(query: str, text: str) -> float:
    left = _tokens(query)
    right = _tokens(text)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _metric_similarity(current: dict[str, Any], historical: dict[str, Any]) -> float:
    keys = [key for key in current if key in historical]
    if not keys:
        return 0.0
    scores = []
    for key in keys:
        left = current.get(key)
        right = historical.get(key)
        if not isinstance(left, int | float) or not isinstance(right, int | float):
            continue
        if left == 0 or right == 0:
            scores.append(1.0 if left == right else 0.0)
            continue
        ratio = max(abs(float(left)), abs(float(right))) / min(abs(float(left)), abs(float(right)))
        scores.append(1.0 / ratio if ratio else 1.0)
    return round(sum(scores) / len(scores), 4) if scores else 0.0


_HIGHER_IS_BETTER = {"samples_per_second", "val_accuracy"}
_LOWER_IS_BETTER = {"peak_vram_mb", "final_loss", "loss", "val_loss"}


def compare_metrics(current: dict[str, Any], historical: dict[str, Any]) -> dict[str, Any]:
    """Compare the current episode with a historical one per metric."""
    comparisons: dict[str, Any] = {}
    for key in sorted(set(current) & set(historical)):
        left = current.get(key)
        right = historical.get(key)
        if not isinstance(left, int | float) or not isinstance(right, int | float):
            continue
        delta = float(left) - float(right)
        pct = (delta / float(right) * 100.0) if right else None
        if key in _HIGHER_IS_BETTER:
            direction = "better" if delta > 0 else ("worse" if delta < 0 else "same")
        elif key in _LOWER_IS_BETTER:
            direction = "better" if delta < 0 else ("worse" if delta > 0 else "same")
        else:
            # Configuration values (batch size, worker count, precision) have no
            # universal better/worse direction; report the change, not a verdict.
            direction = "same" if delta == 0 else "changed"
        comparisons[key] = {
            "current": left,
            "historical": right,
            "delta": round(delta, 4),
            "delta_pct": round(pct, 2) if pct is not None else None,
            "direction": direction,
        }
    regressions = [key for key, item in comparisons.items() if item["direction"] == "worse"]
    improvements = [key for key, item in comparisons.items() if item["direction"] == "better"]
    return {
        "metrics": comparisons,
        "regressions": regressions,
        "improvements": improvements,
        "shared_metrics": sorted(comparisons),
    }


class HistoricalIndex:
    """SQLite-backed incident and log-template corpus."""

    def __init__(
        self,
        db_path: Path,
        incidents_path: Path,
        logs_root: Path,
    ) -> None:
        self.db_path = db_path
        self.incidents_path = incidents_path
        self.logs_root = logs_root

    # -- connection and schema -------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.db_path), timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        connection.executescript(_DDL)

    def _meta(self, connection: sqlite3.Connection, key: str) -> str | None:
        row = connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None

    def _set_meta(self, connection: sqlite3.Connection, key: str, value: str) -> None:
        connection.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # -- corpus ----------------------------------------------------------
    def _records(self) -> list[dict[str, Any]]:
        if not self.incidents_path.is_file():
            return []
        try:
            payload = json.loads(self.incidents_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        return [record for record in payload if isinstance(record, dict)] if isinstance(payload, list) else []

    def _log_files(self, record: dict[str, Any]) -> tuple[Path | None, list[Path]]:
        fixture_root = self.incidents_path.parents[1] if len(self.incidents_path.parents) > 1 else self.logs_root
        project_root = fixture_root.parent
        roots = [self.logs_root.resolve(), fixture_root.resolve()]
        candidate_bases = [project_root, fixture_root, self.logs_root]

        configured = record.get("logs_path")
        if configured:
            try:
                directory = resolve_log_dir(configured, roots=roots, candidate_bases=candidate_bases)
            except (FileNotFoundError, ValueError):
                directory = None
        else:
            directory = None

        if directory is None:
            fallback = self.logs_root / str(record.get("incident_id", "")) / "logs"
            directory = fallback if fallback.is_dir() else None
        if directory is None:
            return None, []

        files = sorted(
            path for path in directory.rglob("*") if path.is_file() and path.suffix.lower() in {".log", ".txt", ".jsonl"}
        )
        return directory, files

    def corpus_fingerprint(self) -> str:
        digest = hashlib.sha256()
        digest.update(f"schema:{SCHEMA_VERSION}".encode())
        if self.incidents_path.is_file():
            digest.update(self.incidents_path.read_bytes())
        for record in self._records():
            directory, files = self._log_files(record)
            digest.update(str(record.get("incident_id", "")).encode())
            digest.update(str(directory or "").encode())
            for path in files[:24]:
                digest.update(path.name.encode())
                try:
                    digest.update(path.read_bytes()[:250_000])
                except OSError:
                    continue
        return digest.hexdigest()

    def ensure_seeded(
        self,
        *,
        embed: Callable[[list[dict[str, Any]]], list[list[float]]] | None = None,
        embedding_model: str = "",
        max_files: int = 24,
        max_file_bytes: int = 1_000_000,
        max_total_bytes: int = 4_000_000,
        burst_max_lines: int = 200,
        burst_max_gap_s: float = 5.0,
        max_bursts: int = 200,
        max_groups: int = 500,
    ) -> bool:
        """Seed once per corpus fingerprint. Returns True when work was done."""
        records = self._records()
        fingerprint = self.corpus_fingerprint()
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                if self._meta(connection, "fingerprint") == fingerprint:
                    return False
                connection.execute("BEGIN IMMEDIATE")
                if self._meta(connection, "fingerprint") == fingerprint:
                    connection.rollback()
                    return False

                tables = (
                    "incidents",
                    "incident_embeddings",
                    "incident_runs",
                    "incident_log_groups",
                    "incident_log_bursts",
                )
                for table in tables:
                    connection.execute(f"DELETE FROM {table}")

                vectors: list[list[float]] = []
                if embed is not None and records:
                    try:
                        vectors = embed(
                            [
                                {
                                    "id": str(record.get("incident_id", "")),
                                    "text": self._incident_text(record),
                                }
                                for record in records
                            ]
                        )
                    except Exception:  # noqa: BLE001 - retrieval can fall back to lexical
                        vectors = []

                for index, record in enumerate(records):
                    self._seed_incident(
                        connection,
                        record,
                        vector=vectors[index] if index < len(vectors) else None,
                        embedding_model=embedding_model,
                        max_files=max_files,
                        max_file_bytes=max_file_bytes,
                        max_total_bytes=max_total_bytes,
                        burst_max_lines=burst_max_lines,
                        burst_max_gap_s=burst_max_gap_s,
                        max_bursts=max_bursts,
                        max_groups=max_groups,
                    )

                self._set_meta(connection, "fingerprint", fingerprint)
                self._set_meta(connection, "seeded_at", _now())
                self._set_meta(connection, "incidents_path", str(self.incidents_path))
                self._set_meta(connection, "logs_root", str(self.logs_root))
                connection.commit()
                return True
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    @staticmethod
    def _incident_text(record: dict[str, Any]) -> str:
        tags = " ".join(str(tag) for tag in record.get("tags") or [])
        return "\n".join(
            str(record.get(key, ""))
            for key in ("title", "summary", "root_cause", "fix")
        ) + f"\n{tags}"

    def _seed_incident(
        self,
        connection: sqlite3.Connection,
        record: dict[str, Any],
        *,
        vector: list[float] | None,
        embedding_model: str,
        max_files: int,
        max_file_bytes: int,
        max_total_bytes: int,
        burst_max_lines: int,
        burst_max_gap_s: float,
        max_bursts: int,
        max_groups: int,
    ) -> None:
        incident_id = str(record.get("incident_id", "")).strip()
        if not incident_id:
            return
        fix = str(record.get("fix") or "")
        fix_verified = bool(record.get("fix_verified", bool(fix)))
        connection.execute(
            "INSERT OR REPLACE INTO incidents("
            "incident_id, title, summary, root_cause, fix, fix_verified, tags, metrics, "
            "logs_path, source, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                incident_id,
                str(record.get("title") or incident_id),
                str(record.get("summary") or ""),
                str(record.get("root_cause") or ""),
                fix,
                1 if fix_verified else 0,
                _json(record.get("tags") or []),
                _json(record.get("metrics") or {}),
                str(record.get("logs_path") or ""),
                str(record.get("source") or "corpus"),
                _now(),
            ),
        )
        if vector:
            connection.execute(
                "INSERT OR REPLACE INTO incident_embeddings(incident_id, model, vector) VALUES(?,?,?)",
                (incident_id, embedding_model, _json(vector)),
            )

        directory, _ = self._log_files(record)
        if directory is None:
            return
        fetched = fetch_log_directory(
            directory,
            roots=[self.logs_root.resolve(), self.incidents_path.parents[1].resolve()],
            source="historical",
            run_id=incident_id,
            redact=local_redactor,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
        )
        bursts, _ = segment_bursts(
            fetched.lines,
            max_lines=burst_max_lines,
            max_gap_s=burst_max_gap_s,
            max_bursts=max_bursts,
        )
        groups, _ = group_lines(fetched.lines, bursts=bursts, max_groups=max_groups)

        for burst in bursts:
            connection.execute(
                "INSERT OR REPLACE INTO incident_log_bursts("
                "incident_id, burst_id, file, start_line, end_line, line_count, "
                "start_ts, end_ts, duration_s, level_counts, template_hash, signature, sample) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    incident_id,
                    burst.burst_id,
                    burst.file,
                    burst.start_line,
                    burst.end_line,
                    burst.line_count,
                    burst.start_ts,
                    burst.end_ts,
                    burst.duration_s,
                    _json(burst.level_counts),
                    burst.template_hash,
                    burst.signature,
                    _json(burst.sample),
                ),
            )
        for group in groups:
            connection.execute(
                "INSERT OR REPLACE INTO incident_log_groups("
                "incident_id, template_hash, group_id, template, level, count, "
                "first_ts, last_ts, sample, files) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    incident_id,
                    group.template_hash,
                    group.group_id,
                    group.template,
                    group.level,
                    group.count,
                    group.first_ts,
                    group.last_ts,
                    _json(group.sample),
                    _json(group.files),
                ),
            )
        connection.execute(
            "INSERT OR REPLACE INTO incident_runs("
            "incident_id, log_files, burst_count, group_count, fetch_errors, seeded_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                incident_id,
                _json([file.model_dump() for file in fetched.files]),
                len(bursts),
                len(groups),
                _json([error.model_dump() for error in fetched.errors]),
                _now(),
            ),
        )

    # -- reads -----------------------------------------------------------
    def incidents(self) -> list[dict[str, Any]]:
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute("SELECT * FROM incidents ORDER BY incident_id").fetchall()
            finally:
                connection.close()
        return [self._incident_row(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                incidents = connection.execute("SELECT COUNT(*) AS n FROM incidents").fetchone()["n"]
                groups = connection.execute("SELECT COUNT(*) AS n FROM incident_log_groups").fetchone()["n"]
                bursts = connection.execute("SELECT COUNT(*) AS n FROM incident_log_bursts").fetchone()["n"]
                runs = connection.execute("SELECT COUNT(*) AS n FROM incident_runs").fetchone()["n"]
                seeded_at = self._meta(connection, "seeded_at")
            finally:
                connection.close()
        return {
            "incidents": int(incidents),
            "log_groups": int(groups),
            "log_bursts": int(bursts),
            "runs_with_logs": int(runs),
            "seeded_at": seeded_at,
            "db_path": str(self.db_path),
        }

    def incident_groups(self, incident_id: str) -> list[dict[str, Any]]:
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute(
                    "SELECT * FROM incident_log_groups WHERE incident_id = ? ORDER BY count DESC",
                    (incident_id,),
                ).fetchall()
            finally:
                connection.close()
        return [
            {
                "group_id": row["group_id"],
                "template_hash": row["template_hash"],
                "template": row["template"],
                "level": row["level"],
                "count": int(row["count"]),
                "first_ts": row["first_ts"],
                "last_ts": row["last_ts"],
                "sample": _loads(row["sample"], []),
                "files": _loads(row["files"], []),
            }
            for row in rows
        ]

    def incident_bursts(self, incident_id: str) -> list[dict[str, Any]]:
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute(
                    "SELECT * FROM incident_log_bursts WHERE incident_id = ? ORDER BY burst_id",
                    (incident_id,),
                ).fetchall()
            finally:
                connection.close()
        return [
            {
                "burst_id": row["burst_id"],
                "file": row["file"],
                "start_line": int(row["start_line"]),
                "end_line": int(row["end_line"]),
                "line_count": int(row["line_count"]),
                "start_ts": row["start_ts"],
                "end_ts": row["end_ts"],
                "duration_s": row["duration_s"],
                "level_counts": _loads(row["level_counts"], {}),
                "template_hash": row["template_hash"],
                "signature": row["signature"],
                "sample": _loads(row["sample"], []),
            }
            for row in rows
        ]

    def template_index(self) -> dict[str, list[str]]:
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute(
                    "SELECT template_hash, incident_id FROM incident_log_groups"
                ).fetchall()
            finally:
                connection.close()
        mapping: dict[str, list[str]] = {}
        for row in rows:
            mapping.setdefault(str(row["template_hash"]), []).append(str(row["incident_id"]))
        return {key: sorted(value) for key, value in mapping.items()}

    def run_log_summary(self) -> list[dict[str, Any]]:
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute(
                    "SELECT incident_id, log_files, burst_count, group_count, fetch_errors "
                    "FROM incident_runs ORDER BY incident_id"
                ).fetchall()
            finally:
                connection.close()
        return [
            {
                "incident_id": row["incident_id"],
                "log_files": _loads(row["log_files"], []),
                "burst_count": int(row["burst_count"]),
                "group_count": int(row["group_count"]),
                "fetch_errors": _loads(row["fetch_errors"], []),
            }
            for row in rows
        ]

    def _vector(self, connection: sqlite3.Connection, incident_id: str) -> list[float]:
        row = connection.execute(
            "SELECT vector FROM incident_embeddings WHERE incident_id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return []
        vector = _loads(row["vector"], [])
        return [float(value) for value in vector if isinstance(value, int | float)]

    def retrieve(
        self,
        *,
        query_text: str,
        query_vector: Sequence[float] | None = None,
        current_metrics: dict[str, Any] | None = None,
        current_templates: Sequence[str] | None = None,
        limit: int = 3,
        score: Callable[[dict[str, Any], Sequence[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    ) -> list[dict[str, Any]]:
        """Rank incidents by semantic, structural and metric evidence."""
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                rows = connection.execute("SELECT * FROM incidents ORDER BY incident_id").fetchall()
                group_rows = connection.execute(
                    "SELECT incident_id, template_hash, group_id, template, level, count "
                    "FROM incident_log_groups ORDER BY count DESC"
                ).fetchall()
                vectors = {
                    str(row["incident_id"]): self._vector(connection, str(row["incident_id"])) for row in rows
                }
            finally:
                connection.close()

        groups_by_incident: dict[str, list[dict[str, Any]]] = {}
        for row in group_rows:
            groups_by_incident.setdefault(str(row["incident_id"]), []).append(
                {
                    "group_id": row["group_id"],
                    "template_hash": row["template_hash"],
                    "template": row["template"],
                    "level": row["level"],
                    "count": int(row["count"]),
                }
            )

        candidates = []
        for row in rows:
            incident = self._incident_row(row)
            incident_id = incident["incident_id"]
            vector = vectors.get(incident_id) or []
            semantic = (
                sum(a * b for a, b in zip(query_vector, vector, strict=True))
                if query_vector and len(query_vector) == len(vector)
                else lexical_similarity(query_text, self._incident_text(incident))
            )
            historical_groups = groups_by_incident.get(incident_id, [])
            overlap = structural_overlap(
                list(current_templates or []),
                [group["template_hash"] for group in historical_groups],
            )
            metric_similarity = _metric_similarity(current_metrics or {}, incident.get("metrics") or {})
            combined = 0.5 * max(-1.0, min(1.0, semantic)) + 0.3 * overlap["containment"] + 0.2 * metric_similarity
            shared = (set(current_templates or []) & {g["template_hash"] for g in historical_groups})
            incident.update(
                {
                    "similarity": round(semantic, 4),
                    "structural_overlap": overlap,
                    "metric_similarity": metric_similarity,
                    "score": round(combined, 4),
                    "log_group_matches": [
                        group for group in historical_groups if group["template_hash"] in shared
                    ][:5],
                    "log_groups": historical_groups[:10],
                    "metric_comparison": compare_metrics(current_metrics or {}, incident.get("metrics") or {}),
                    "rank_components": {
                        "semantic": round(semantic, 4),
                        "structural": overlap["containment"],
                        "metric": metric_similarity,
                    },
                }
            )
            candidates.append(incident)

        candidates.sort(key=lambda item: (-float(item["score"]), str(item["incident_id"])))
        shortlist = candidates[: max(limit * 2, limit)]

        if score is not None and shortlist:
            try:
                scored = score(
                    {"id": "query", "text": query_text},
                    [
                        {
                            "id": item["incident_id"],
                            "text": f"{item.get('title', '')}\n{item.get('root_cause', '')}",
                        }
                        for item in shortlist
                    ],
                )
                if not isinstance(scored, list) or not scored:
                    for item in shortlist:
                        item.setdefault("rerank_score", None)
                else:
                    by_id = {
                        str(entry.get("item_id")): float(entry.get("score") or 0.0)
                        for entry in scored
                        if isinstance(entry, dict)
                    }
                    if not by_id:
                        for item in shortlist:
                            item.setdefault("rerank_score", None)
                    else:
                        for item in shortlist:
                            rerank = by_id.get(str(item["incident_id"]), 0.0)
                            item["rerank_score"] = round(rerank, 4)
                            normalized = max(0.0, min(1.0, (rerank + 1.0) / 2.0))
                            item["score"] = round(
                                0.7 * float(item["score"]) + 0.3 * normalized, 4
                            )
                        shortlist.sort(
                            key=lambda item: (-float(item["score"]), str(item["incident_id"]))
                        )
            except Exception:  # noqa: BLE001 - reranking is an enhancement, not a gate
                for item in shortlist:
                    item.setdefault("rerank_score", None)

        return shortlist[:limit]

    # -- write-back ------------------------------------------------------
    def record_verified_fix(
        self,
        *,
        incident_id: str,
        title: str,
        summary: str,
        root_cause: str,
        fix: str,
        metrics: dict[str, Any] | None = None,
        tags: Sequence[str] | None = None,
        groups: Sequence[dict[str, Any]] | None = None,
        vector: Sequence[float] | None = None,
        embedding_model: str = "",
    ) -> bool:
        """Append a run whose fix was verified by the deterministic verifier.

        This is how the corpus grows without training anything: a verification
        result is the label, and the evidence-linked record is the sample.
        """
        if not incident_id or not fix.strip():
            return False
        with _LOCK:
            connection = self._connect()
            try:
                self._ensure_schema(connection)
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "INSERT OR REPLACE INTO incidents("
                    "incident_id, title, summary, root_cause, fix, fix_verified, tags, metrics, "
                    "logs_path, source, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        incident_id,
                        title,
                        summary,
                        root_cause,
                        fix,
                        1,
                        _json(list(tags or [])),
                        _json(metrics or {}),
                        "",
                        "verified-run",
                        _now(),
                    ),
                )
                if vector:
                    connection.execute(
                        "INSERT OR REPLACE INTO incident_embeddings(incident_id, model, vector) "
                        "VALUES(?,?,?)",
                        (incident_id, embedding_model, _json(list(vector))),
                    )
                for group in groups or []:
                    connection.execute(
                        "INSERT OR REPLACE INTO incident_log_groups("
                        "incident_id, template_hash, group_id, template, level, count, "
                        "first_ts, last_ts, sample, files) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (
                            incident_id,
                            str(group.get("template_hash", "")),
                            str(group.get("group_id", "")),
                            str(group.get("template", "")),
                            str(group.get("level", "INFO")),
                            int(group.get("count", 0)),
                            group.get("first_ts"),
                            group.get("last_ts"),
                            _json(group.get("sample") or []),
                            _json(group.get("files") or []),
                        ),
                    )
                connection.execute(
                    "INSERT OR REPLACE INTO incident_runs("
                    "incident_id, log_files, burst_count, group_count, fetch_errors, seeded_at) "
                    "VALUES(?,?,?,?,?,?)",
                    (incident_id, "[]", 0, len(groups or []), "[]", _now()),
                )
                connection.commit()
                return True
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    @staticmethod
    def _incident_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "incident_id": str(row["incident_id"]),
            "title": str(row["title"]),
            "summary": str(row["summary"]),
            "root_cause": str(row["root_cause"]),
            "fix": str(row["fix"]),
            "fix_verified": bool(row["fix_verified"]),
            "tags": _loads(row["tags"], []),
            "metrics": _loads(row["metrics"], {}),
            "logs_path": row["logs_path"],
            "source": row["source"],
        }


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True))


__all__ = [
    "HistoricalIndex",
    "SCHEMA_VERSION",
    "compare_metrics",
    "cosine",
    "lexical_similarity",
]
