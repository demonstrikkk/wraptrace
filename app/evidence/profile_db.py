"""SQLite storage for CUDA, Nsight and benchmark profiles.

The database is an optional comparison aid. It is never on the critical path:
callers must treat an unavailable or unwritable database as missing evidence,
not as a run failure.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PHASES = ("current", "patched")


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def normalise_phase(phase: str) -> str:
    value = phase.strip().lower()
    if value not in PHASES:
        raise ValueError(f"phase must be one of {PHASES}, got {phase!r}")
    return value


@dataclass(frozen=True)
class ProfileRecord:
    run_id: str
    phase: str
    source: str
    created_at: str
    payload: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "phase": self.phase,
            "source": self.source,
            "created_at": self.created_at,
            "payload": self.payload,
        }


class ProfileDatabase:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as connection:
            self._ensure_schema(connection)

    @staticmethod
    def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
        return {
            str(row["name"])
            for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
        }

    @staticmethod
    def _create_tables(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS run_profiles (
                run_id TEXT NOT NULL,
                phase TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (run_id, phase, source)
            );
            CREATE TABLE IF NOT EXISTS run_comparisons (
                run_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                payload TEXT NOT NULL,
                baseline_profile_id TEXT,
                patched_profile_id TEXT,
                verdict TEXT,
                approved INTEGER NOT NULL DEFAULT 0,
                promoted_to_repo INTEGER NOT NULL DEFAULT 0,
                promoted_files_json TEXT NOT NULL DEFAULT '[]',
                approver TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_run_profiles_run
                ON run_profiles (run_id, phase, created_at);
            """
        )

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        prof_cols = self._table_columns(connection, "run_profiles")
        if prof_cols and "payload" not in prof_cols:
            legacy_rows = connection.execute("SELECT * FROM run_profiles").fetchall()
            connection.execute("DROP INDEX IF EXISTS idx_run_profiles_run")
            connection.execute("DROP INDEX IF EXISTS idx_run_profiles_repo")
            connection.execute("ALTER TABLE run_profiles RENAME TO run_profiles_legacy")
            self._create_tables(connection)
            for row in legacy_rows:
                keys = set(row.keys())
                metrics_raw = str(row["metrics_json"]) if "metrics_json" in keys else "{}"
                nsys_sum_raw = str(row["nsys_summary_json"]) if "nsys_summary_json" in keys else "{}"
                ncu_sum_raw = str(row["ncu_summary_json"]) if "ncu_summary_json" in keys else "{}"
                try:
                    metrics = json.loads(metrics_raw or "{}")
                except json.JSONDecodeError:
                    metrics = {}
                try:
                    nsys_summary = json.loads(nsys_sum_raw or "{}")
                except json.JSONDecodeError:
                    nsys_summary = {}
                try:
                    ncu_summary = json.loads(ncu_sum_raw or "{}")
                except json.JSONDecodeError:
                    ncu_summary = {}
                profile_id = str(row["profile_id"]) if "profile_id" in keys else f"PROF-{uuid.uuid4().hex[:12]}"
                payload = {
                    "profile_id": profile_id,
                    "repo_root": str(row["repo_root"]) if "repo_root" in keys else "",
                    "target_sha": row["target_sha"] if "target_sha" in keys else None,
                    "command": row["command"] if "command" in keys else None,
                    "source_mode": str(row["source_mode"]) if "source_mode" in keys else "live",
                    "metrics": metrics if isinstance(metrics, dict) else {},
                    "nsys": {
                        "status": str(row["nsys_status"]) if "nsys_status" in keys else "unavailable",
                        "summary": nsys_summary if isinstance(nsys_summary, dict) else {},
                        "artifact_path": row["nsys_artifact_path"] if "nsys_artifact_path" in keys else None,
                    },
                    "ncu": {
                        "status": str(row["ncu_status"]) if "ncu_status" in keys else "unavailable",
                        "summary": ncu_summary if isinstance(ncu_summary, dict) else {},
                        "artifact_path": row["ncu_artifact_path"] if "ncu_artifact_path" in keys else None,
                    },
                }
                connection.execute(
                    """
                    INSERT OR REPLACE INTO run_profiles (run_id, phase, source, created_at, payload)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        str(row["run_id"]),
                        str(row["phase"]),
                        profile_id,
                        str(row["created_at"]) if "created_at" in keys else _utcnow(),
                        json.dumps(payload, sort_keys=True, default=str),
                    ),
                )
            connection.execute("DROP TABLE run_profiles_legacy")

        comp_cols = self._table_columns(connection, "run_comparisons")
        if comp_cols and "payload" not in comp_cols:
            legacy_comps = connection.execute("SELECT * FROM run_comparisons").fetchall()
            connection.execute("ALTER TABLE run_comparisons RENAME TO run_comparisons_legacy")
            self._create_tables(connection)
            for row in legacy_comps:
                keys = set(row.keys())
                comp_raw = str(row["comparison_json"] or "{}") if "comparison_json" in keys else "{}"
                now = _utcnow()
                connection.execute(
                    """
                    INSERT OR REPLACE INTO run_comparisons (
                        run_id, created_at, payload, baseline_profile_id, patched_profile_id,
                        verdict, approved, promoted_to_repo, promoted_files_json, approver, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(row["run_id"]),
                        str(row["created_at"]) if "created_at" in keys else now,
                        comp_raw,
                        row["baseline_profile_id"] if "baseline_profile_id" in keys else None,
                        row["patched_profile_id"] if "patched_profile_id" in keys else None,
                        row["verdict"] if "verdict" in keys else None,
                        int(row["approved"]) if "approved" in keys else 0,
                        int(row["promoted_to_repo"]) if "promoted_to_repo" in keys else 0,
                        str(row["promoted_files_json"] or "[]") if "promoted_files_json" in keys else "[]",
                        row["approver"] if "approver" in keys else None,
                        str(row["updated_at"]) if "updated_at" in keys else now,
                    ),
                )
            connection.execute("DROP TABLE run_comparisons_legacy")

        self._create_tables(connection)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        return connection

    def record(self, run_id: str, phase: str, source: str, payload: dict[str, Any]) -> None:
        phase = normalise_phase(phase)
        if not run_id.strip():
            raise ValueError("run_id is required")
        if not source.strip():
            raise ValueError("source is required")
        created_at = _utcnow()
        body = json.dumps(payload, sort_keys=True, default=str)
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO run_profiles (run_id, phase, source, created_at, payload)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (run_id, phase, source)
                DO UPDATE SET created_at = excluded.created_at, payload = excluded.payload
                """,
                (run_id, phase, source, created_at, body),
            )

    def record_comparison(
        self,
        run_id: str,
        payload: dict[str, Any] | None = None,
        *,
        baseline_profile_id: str | None = None,
        patched_profile_id: str | None = None,
        verdict: str | None = None,
        comparison: Mapping[str, Any] | None = None,
    ) -> None:
        if not run_id.strip():
            raise ValueError("run_id is required")
        body_payload = dict(comparison if comparison is not None else (payload or {}))
        body = json.dumps(body_payload, sort_keys=True, default=str)
        now = _utcnow()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO run_comparisons (
                    run_id, created_at, payload, baseline_profile_id,
                    patched_profile_id, verdict, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (run_id)
                DO UPDATE SET
                    created_at = excluded.created_at,
                    payload = excluded.payload,
                    baseline_profile_id = excluded.baseline_profile_id,
                    patched_profile_id = excluded.patched_profile_id,
                    verdict = excluded.verdict,
                    updated_at = excluded.updated_at
                """,
                (
                    run_id,
                    now,
                    body,
                    baseline_profile_id,
                    patched_profile_id,
                    verdict,
                    now,
                ),
            )

    def record_profile(
        self,
        *,
        run_id: str,
        phase: str,
        repo_root: str | Path,
        target_sha: str | None = None,
        command: str | None = None,
        source_mode: str = "live",
        metrics: Mapping[str, Any] | None = None,
        nsys: Mapping[str, Any] | None = None,
        ncu: Mapping[str, Any] | None = None,
    ) -> str:
        profile_id = f"PROF-{uuid.uuid4().hex[:12]}"
        payload = {
            "profile_id": profile_id,
            "repo_root": str(repo_root),
            "target_sha": target_sha,
            "command": command,
            "source_mode": source_mode,
            "metrics": dict(metrics or {}),
            "nsys": dict(nsys or {}),
            "ncu": dict(ncu or {}),
        }
        self.record(run_id, phase, profile_id, payload)
        return profile_id

    def mark_promoted(
        self,
        *,
        run_id: str,
        approved: bool,
        promoted: bool,
        files: list[str] | None = None,
        approver: str | None = None,
    ) -> None:
        now = _utcnow()
        promoted_files = json.dumps(list(files or []))
        with self._lock, self._connect() as connection:
            existing = connection.execute(
                "SELECT run_id FROM run_comparisons WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if existing is None:
                connection.execute(
                    """
                    INSERT INTO run_comparisons (
                        run_id, created_at, payload, approved, promoted_to_repo,
                        promoted_files_json, approver, updated_at
                    )
                    VALUES (?, ?, '{}', ?, ?, ?, ?, ?)
                    """,
                    (run_id, now, int(approved), int(promoted), promoted_files, approver, now),
                )
            else:
                connection.execute(
                    """
                    UPDATE run_comparisons
                    SET approved = ?, promoted_to_repo = ?, promoted_files_json = ?,
                        approver = ?, updated_at = ?
                    WHERE run_id = ?
                    """,
                    (int(approved), int(promoted), promoted_files, approver, now, run_id),
                )

    def profiles_for_run(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM run_profiles WHERE run_id = ? ORDER BY created_at ASC",
                (run_id,),
            ).fetchall()
        return [
            self._compat_profile(record)
            for row in rows
            if (record := self._record(row)) is not None
        ]

    def latest_profiles(
        self,
        *,
        repo_root: str | Path | None = None,
        exclude_run_id: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM run_profiles ORDER BY created_at DESC",
            ).fetchall()
        profiles = [
            self._compat_profile(record)
            for row in rows
            if (record := self._record(row)) is not None
        ]
        if repo_root is not None:
            profiles = [
                item for item in profiles if item.get("repo_root") == str(repo_root)
            ]
        if exclude_run_id is not None:
            profiles = [item for item in profiles if item.get("run_id") != exclude_run_id]
        return profiles[: max(1, int(limit))]

    def get_comparison(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM run_comparisons WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        try:
            comparison = json.loads(str(row["payload"] or "{}"))
        except json.JSONDecodeError:
            comparison = {}
        try:
            promoted_files = json.loads(str(row["promoted_files_json"] or "[]"))
        except json.JSONDecodeError:
            promoted_files = []
        return {
            "run_id": str(row["run_id"]),
            "baseline_profile_id": row["baseline_profile_id"],
            "patched_profile_id": row["patched_profile_id"],
            "verdict": row["verdict"],
            "comparison": comparison if isinstance(comparison, dict) else {},
            "approved": bool(row["approved"]),
            "promoted_to_repo": bool(row["promoted_to_repo"]),
            "promoted_files": promoted_files if isinstance(promoted_files, list) else [],
            "approver": row["approver"],
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def latest(self, run_id: str, phase: str | None = None) -> ProfileRecord | None:
        query = "SELECT * FROM run_profiles WHERE run_id = ?"
        params: list[Any] = [run_id]
        if phase is not None:
            query += " AND phase = ?"
            params.append(normalise_phase(phase))
        query += " ORDER BY created_at DESC LIMIT 1"
        with self._connect() as connection:
            row = connection.execute(query, params).fetchone()
        return self._record(row)

    def history(self, run_id: str, limit: int = 20) -> list[ProfileRecord]:
        bounded = max(0, min(int(limit), 100))
        if bounded == 0:
            return []
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM run_profiles
                WHERE run_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (run_id, bounded),
            ).fetchall()
        return [record for row in rows if (record := self._record(row)) is not None]

    def comparison(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM run_comparisons WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(str(row["payload"]))
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _compat_profile(record: ProfileRecord) -> dict[str, Any]:
        payload = record.payload
        nsys = payload.get("nsys")
        nsys = nsys if isinstance(nsys, dict) else {}
        ncu = payload.get("ncu")
        ncu = ncu if isinstance(ncu, dict) else {}
        metrics = payload.get("metrics")
        metrics = metrics if isinstance(metrics, dict) else {}
        return {
            "profile_id": payload.get("profile_id") or record.source,
            "run_id": record.run_id,
            "phase": record.phase,
            "repo_root": payload.get("repo_root", ""),
            "target_sha": payload.get("target_sha"),
            "command": payload.get("command"),
            "source_mode": payload.get("source_mode", record.source),
            "metrics": metrics,
            "nsys_status": str(nsys.get("status", "unavailable")),
            "nsys": nsys,
            "nsys_artifact_path": nsys.get("artifact_path"),
            "ncu_status": str(ncu.get("status", "unavailable")),
            "ncu": ncu,
            "ncu_artifact_path": ncu.get("artifact_path"),
            "created_at": record.created_at,
        }

    @staticmethod
    def _record(row: sqlite3.Row | None) -> ProfileRecord | None:
        if row is None:
            return None
        try:
            payload = json.loads(str(row["payload"]))
        except json.JSONDecodeError:
            payload = {}
        return ProfileRecord(
            run_id=str(row["run_id"]),
            phase=str(row["phase"]),
            source=str(row["source"]),
            created_at=str(row["created_at"]),
            payload=payload if isinstance(payload, dict) else {},
        )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _nested_number(payload: dict[str, Any], *keys: str) -> float | None:
    value: Any = payload
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return _number(value)


def _pct_change(current: float | None, patched: float | None) -> float | None:
    if current is None or patched is None or current == 0:
        return None
    return round((patched - current) / abs(current), 6)


def _metric(
    current: float | None,
    patched: float | None,
    *,
    lower_is_better: bool = False,
) -> dict[str, Any]:
    change = _pct_change(current, patched)
    improvement = None
    if change is not None:
        improvement = round(-change if lower_is_better else change, 6)
    return {
        "current": current,
        "patched": patched,
        "change_pct": change,
        "improvement_pct": improvement,
    }


def _extract_metrics(payload: dict[str, Any]) -> dict[str, float | None]:
    metrics = payload.get("metrics")
    metrics = metrics if isinstance(metrics, dict) else {}
    summary = payload.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    timings = payload.get("timings")
    timings = timings if isinstance(timings, dict) else {}

    return {
        "samples_per_second": _number(
            metrics.get("samples_per_second", summary.get("samples_per_second"))
        ),
        "median_step_time_ms": _number(
            metrics.get("median_step_time_ms", summary.get("median_step_time_ms"))
        ),
        "dataloader_wait_ms": _number(
            metrics.get("dataloader_wait_ms", summary.get("dataloader_wait_ms"))
        ),
        "peak_vram_mb": _number(
            metrics.get("peak_vram_mb", summary.get("peak_vram_mb"))
        ),
        "val_loss": _number(metrics.get("val_loss", summary.get("val_loss"))),
        "val_accuracy": _number(
            metrics.get("val_accuracy", summary.get("val_accuracy"))
        ),
        "cpu_time_ms": _number(timings.get("cpu_time_ms")),
        "gpu_time_ms": _number(timings.get("gpu_time_ms")),
        "speedup": _number(payload.get("speedup", timings.get("speedup"))),
        "kernel_time_ms": _nested_number(
            payload, "nsys", "summary", "kernel_time_ms"
        ),
        "sm_throughput_percent": _nested_number(
            payload, "ncu", "summary", "sm_throughput_percent"
        ),
        "dram_throughput_percent": _nested_number(
            payload, "ncu", "summary", "dram_throughput_percent"
        ),
        "occupancy_percent": _nested_number(
            payload, "ncu", "summary", "occupancy_percent"
        ),
    }


def _metric_delta(
    before: float | None,
    after: float | None,
    *,
    higher_is_better: bool,
) -> dict[str, Any]:
    if before is None and after is None:
        return {
            "before": None,
            "after": None,
            "delta": None,
            "delta_pct": None,
            "improved": None,
        }
    delta = round(after - before, 4) if before is not None and after is not None else None
    delta_pct = (
        round(((after - before) / before) * 100.0, 2)
        if before is not None and after is not None and before != 0
        else None
    )
    improved: bool | None = None
    if delta is not None:
        improved = delta > 0 if higher_is_better else delta < 0
    return {
        "before": round(before, 4) if before is not None else None,
        "after": round(after, 4) if after is not None else None,
        "delta": delta,
        "delta_pct": delta_pct,
        "improved": improved,
    }


def compute_profile_comparison(
    before_metrics: Mapping[str, Any] | None,
    after_metrics: Mapping[str, Any] | None,
    *,
    before_nsight: Mapping[str, Any] | None = None,
    after_nsight: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    before = dict(before_metrics or {})
    after = dict(after_metrics or {})
    metrics_diff = {
        "samples_per_second": _metric_delta(
            _number(before.get("samples_per_second")),
            _number(after.get("samples_per_second")),
            higher_is_better=True,
        ),
        "median_step_time_ms": _metric_delta(
            _number(before.get("median_step_time_ms")),
            _number(after.get("median_step_time_ms")),
            higher_is_better=False,
        ),
        "peak_vram_mb": _metric_delta(
            _number(before.get("peak_vram_mb")),
            _number(after.get("peak_vram_mb")),
            higher_is_better=False,
        ),
        "val_loss": _metric_delta(
            _number(before.get("val_loss")),
            _number(after.get("val_loss")),
            higher_is_better=False,
        ),
        "val_accuracy": _metric_delta(
            _number(before.get("val_accuracy")),
            _number(after.get("val_accuracy")),
            higher_is_better=True,
        ),
    }

    before_sps = metrics_diff["samples_per_second"]["before"]
    after_sps = metrics_diff["samples_per_second"]["after"]
    speedup_x = round(after_sps / before_sps, 3) if before_sps and after_sps else None

    b_nsys = ((before_nsight or {}).get("nsys") or {}) if before_nsight else {}
    a_nsys = ((after_nsight or {}).get("nsys") or {}) if after_nsight else {}
    b_ncu = ((before_nsight or {}).get("ncu") or {}) if before_nsight else {}
    a_ncu = ((after_nsight or {}).get("ncu") or {}) if after_nsight else {}

    nsys_diff = {
        "before_status": b_nsys.get("status", "unavailable"),
        "after_status": a_nsys.get("status", "unavailable"),
        "total_kernel_time_ms": _metric_delta(
            _number((b_nsys.get("summary") or {}).get("total_kernel_time_ms")),
            _number((a_nsys.get("summary") or {}).get("total_kernel_time_ms")),
            higher_is_better=False,
        ),
    }
    ncu_diff = {
        "before_status": b_ncu.get("status", "unavailable"),
        "after_status": a_ncu.get("status", "unavailable"),
        "avg_sm_throughput_pct": _metric_delta(
            _number((b_ncu.get("summary") or {}).get("avg_sm_throughput_pct")),
            _number((a_ncu.get("summary") or {}).get("avg_sm_throughput_pct")),
            higher_is_better=True,
        ),
        "avg_dram_throughput_pct": _metric_delta(
            _number((b_ncu.get("summary") or {}).get("avg_dram_throughput_pct")),
            _number((a_ncu.get("summary") or {}).get("avg_dram_throughput_pct")),
            higher_is_better=True,
        ),
        "avg_occupancy_pct": _metric_delta(
            _number((b_ncu.get("summary") or {}).get("avg_occupancy_pct")),
            _number((a_ncu.get("summary") or {}).get("avg_occupancy_pct")),
            higher_is_better=True,
        ),
    }

    highlights: list[str] = []
    sps_pct = metrics_diff["samples_per_second"]["delta_pct"]
    if before_sps is not None and after_sps is not None:
        highlights.append(
            f"Throughput: {before_sps:.2f} -> {after_sps:.2f} samples/s "
            f"({sps_pct:+.1f}%, {speedup_x:.2f}x)"
            if sps_pct is not None and speedup_x is not None
            else f"Throughput: {before_sps:.2f} -> {after_sps:.2f} samples/s"
        )
    step = metrics_diff["median_step_time_ms"]
    if step["before"] is not None and step["after"] is not None:
        highlights.append(
            f"Step time: {step['before']:.2f} -> {step['after']:.2f} ms "
            f"({step['delta_pct']:+.1f}%)"
        )
    vloss = metrics_diff["val_loss"]
    if vloss["before"] is not None and vloss["after"] is not None:
        highlights.append(f"Val loss: {vloss['before']:.4f} -> {vloss['after']:.4f}")
    vacc = metrics_diff["val_accuracy"]
    if vacc["before"] is not None and vacc["after"] is not None:
        highlights.append(
            f"Val accuracy: {vacc['before']:.4f} -> {vacc['after']:.4f}"
        )
    kern = nsys_diff["total_kernel_time_ms"]
    if kern["before"] is not None and kern["after"] is not None:
        highlights.append(
            f"nsys kernel time: {kern['before']:.3f} -> {kern['after']:.3f} ms "
            f"({kern['delta_pct']:+.1f}%)"
        )
    sm = ncu_diff["avg_sm_throughput_pct"]
    if sm["before"] is not None and sm["after"] is not None:
        highlights.append(
            f"ncu SM throughput: {sm['before']:.1f}% -> {sm['after']:.1f}%"
        )

    return {
        "speedup_x": speedup_x,
        "metrics": metrics_diff,
        "nsys": nsys_diff,
        "ncu": ncu_diff,
        "highlights": highlights,
    }


def compare_profiles(
    current: dict[str, Any],
    patched: dict[str, Any],
    *,
    current_source: str = "current",
    patched_source: str = "patched",
) -> dict[str, Any]:
    current_metrics = _extract_metrics(current)
    patched_metrics = _extract_metrics(patched)

    return {
        "sources": {"current": current_source, "patched": patched_source},
        "metrics": {
            "samples_per_second": _metric(
                current_metrics["samples_per_second"],
                patched_metrics["samples_per_second"],
            ),
            "median_step_time_ms": _metric(
                current_metrics["median_step_time_ms"],
                patched_metrics["median_step_time_ms"],
                lower_is_better=True,
            ),
            "dataloader_wait_ms": _metric(
                current_metrics["dataloader_wait_ms"],
                patched_metrics["dataloader_wait_ms"],
                lower_is_better=True,
            ),
            "peak_vram_mb": _metric(
                current_metrics["peak_vram_mb"],
                patched_metrics["peak_vram_mb"],
                lower_is_better=True,
            ),
            "val_loss": _metric(
                current_metrics["val_loss"],
                patched_metrics["val_loss"],
                lower_is_better=True,
            ),
            "val_accuracy": _metric(
                current_metrics["val_accuracy"],
                patched_metrics["val_accuracy"],
            ),
            "cpu_time_ms": _metric(
                current_metrics["cpu_time_ms"],
                patched_metrics["cpu_time_ms"],
                lower_is_better=True,
            ),
            "gpu_time_ms": _metric(
                current_metrics["gpu_time_ms"],
                patched_metrics["gpu_time_ms"],
                lower_is_better=True,
            ),
            "speedup": _metric(
                current_metrics["speedup"],
                patched_metrics["speedup"],
            ),
            "kernel_time_ms": _metric(
                current_metrics["kernel_time_ms"],
                patched_metrics["kernel_time_ms"],
                lower_is_better=True,
            ),
            "sm_throughput_percent": _metric(
                current_metrics["sm_throughput_percent"],
                patched_metrics["sm_throughput_percent"],
            ),
            "dram_throughput_percent": _metric(
                current_metrics["dram_throughput_percent"],
                patched_metrics["dram_throughput_percent"],
            ),
            "occupancy_percent": _metric(
                current_metrics["occupancy_percent"],
                patched_metrics["occupancy_percent"],
            ),
        },
        "correctness": {
            "current": current.get("correctness", current.get("cuda_correct")),
            "patched": patched.get("correctness", patched.get("cuda_correct")),
        },
    }


__all__ = [
    "PHASES",
    "ProfileDatabase",
    "ProfileRecord",
    "compare_profiles",
    "compute_profile_comparison",
    "normalise_phase",
]
