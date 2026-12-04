"""Durable patch lifecycle state.

The graph still owns execution, but the lifecycle record owns the audit trail.
Every transition is validated against an explicit state machine and written in a
single SQLite transaction, so a crash cannot leave an impossible state behind.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class PatchLifecycleState(StrEnum):
    CANDIDATE_CREATED = "CANDIDATE_CREATED"
    APPLIED_TO_COPY = "APPLIED_TO_COPY"
    APPLICATION_FAILED = "APPLICATION_FAILED"
    VERIFYING = "VERIFYING"
    VERIFICATION_PASSED = "VERIFICATION_PASSED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    VERIFICATION_INCONCLUSIVE = "VERIFICATION_INCONCLUSIVE"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PROMOTING = "PROMOTING"
    PROMOTED = "PROMOTED"
    PROMOTION_FAILED = "PROMOTION_FAILED"


_TRANSITIONS: dict[PatchLifecycleState, frozenset[PatchLifecycleState]] = {
    PatchLifecycleState.CANDIDATE_CREATED: frozenset(
        {
            PatchLifecycleState.APPLIED_TO_COPY,
            PatchLifecycleState.APPLICATION_FAILED,
        }
    ),
    PatchLifecycleState.APPLIED_TO_COPY: frozenset(
        {
            PatchLifecycleState.VERIFYING,
            PatchLifecycleState.APPLICATION_FAILED,
        }
    ),
    PatchLifecycleState.VERIFYING: frozenset(
        {
            PatchLifecycleState.VERIFICATION_PASSED,
            PatchLifecycleState.VERIFICATION_FAILED,
            PatchLifecycleState.VERIFICATION_INCONCLUSIVE,
        }
    ),
    PatchLifecycleState.VERIFICATION_PASSED: frozenset({PatchLifecycleState.AWAITING_APPROVAL}),
    PatchLifecycleState.VERIFICATION_FAILED: frozenset({PatchLifecycleState.CANDIDATE_CREATED}),
    PatchLifecycleState.VERIFICATION_INCONCLUSIVE: frozenset(
        {PatchLifecycleState.AWAITING_APPROVAL}
    ),
    PatchLifecycleState.AWAITING_APPROVAL: frozenset(
        {PatchLifecycleState.APPROVED, PatchLifecycleState.REJECTED}
    ),
    PatchLifecycleState.APPROVED: frozenset(
        {PatchLifecycleState.PROMOTING, PatchLifecycleState.PROMOTION_FAILED}
    ),
    PatchLifecycleState.REJECTED: frozenset(),
    PatchLifecycleState.PROMOTING: frozenset(
        {PatchLifecycleState.PROMOTED, PatchLifecycleState.PROMOTION_FAILED}
    ),
    PatchLifecycleState.PROMOTION_FAILED: frozenset({PatchLifecycleState.PROMOTING}),
    PatchLifecycleState.PROMOTED: frozenset(),
    PatchLifecycleState.APPLICATION_FAILED: frozenset({PatchLifecycleState.CANDIDATE_CREATED}),
}

_TERMINAL = frozenset(
    {
        PatchLifecycleState.REJECTED,
        PatchLifecycleState.PROMOTED,
    }
)


class PatchLifecycleError(RuntimeError):
    pass


class PatchLifecycleNotFound(PatchLifecycleError):
    pass


class IllegalPatchTransition(PatchLifecycleError):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, default=str, sort_keys=True)


def _state(value: str | PatchLifecycleState) -> PatchLifecycleState:
    try:
        return PatchLifecycleState(value)
    except ValueError as exc:
        raise IllegalPatchTransition(f"unknown patch lifecycle state: {value}") from exc


def _derive_columns(
    state: PatchLifecycleState,
    details: dict[str, Any],
) -> dict[str, Any]:
    columns: dict[str, Any] = {}
    if state in {
        PatchLifecycleState.VERIFICATION_PASSED,
        PatchLifecycleState.VERIFICATION_FAILED,
        PatchLifecycleState.VERIFICATION_INCONCLUSIVE,
    }:
        columns["verification_status"] = str(details.get("status") or state.value.removeprefix("VERIFICATION_"))
    if state is PatchLifecycleState.AWAITING_APPROVAL:
        columns["approval_status"] = "PENDING"
    elif state is PatchLifecycleState.APPROVED:
        columns["approval_status"] = "APPROVED"
    elif state is PatchLifecycleState.REJECTED:
        columns["approval_status"] = "REJECTED"
    if state is PatchLifecycleState.PROMOTING:
        columns["promotion_status"] = "PROMOTING"
    elif state is PatchLifecycleState.PROMOTED:
        columns["promotion_status"] = "PROMOTED"
    elif state is PatchLifecycleState.PROMOTION_FAILED:
        columns["promotion_status"] = "FAILED"
    if state is PatchLifecycleState.APPLICATION_FAILED:
        columns["promotion_status"] = "NOT_APPLICABLE"
    return columns


class PatchLifecycleStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialise()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.db_path), timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialise(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS patch_lifecycle (
                    run_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    candidate_id TEXT,
                    candidate_sha256 TEXT,
                    verification_status TEXT,
                    approval_status TEXT,
                    promotion_status TEXT,
                    details_json TEXT NOT NULL,
                    history_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def start_candidate(
        self,
        run_id: str,
        *,
        candidate_id: str,
        candidate_sha256: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = dict(details or {})
        payload.setdefault("candidate_id", candidate_id)
        payload.setdefault("candidate_sha256", candidate_sha256)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM patch_lifecycle WHERE run_id = ?", (run_id,)
            ).fetchone()
            now = _now()
            if row is None:
                history = [
                    {
                        "from": None,
                        "to": PatchLifecycleState.CANDIDATE_CREATED.value,
                        "at": now,
                        "details": payload,
                    }
                ]
                connection.execute(
                    """
                    INSERT INTO patch_lifecycle (
                        run_id, state, candidate_id, candidate_sha256,
                        verification_status, approval_status, promotion_status,
                        details_json, history_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        PatchLifecycleState.CANDIDATE_CREATED.value,
                        candidate_id,
                        candidate_sha256,
                        _json(payload),
                        _json(history),
                        now,
                        now,
                    ),
                )
            else:
                previous = _state(row["state"])
                can_restart = (
                    previous is PatchLifecycleState.CANDIDATE_CREATED
                    or PatchLifecycleState.CANDIDATE_CREATED in _TRANSITIONS[previous]
                )
                if not can_restart:
                    raise IllegalPatchTransition(
                        f"cannot create a new candidate from {previous.value}"
                    )
                previous_details = json.loads(row["details_json"] or "{}")
                merged = {**previous_details, **payload}
                history = json.loads(row["history_json"] or "[]")
                history.append(
                    {
                        "from": previous.value,
                        "to": PatchLifecycleState.CANDIDATE_CREATED.value,
                        "at": now,
                        "details": payload,
                    }
                )
                connection.execute(
                    """
                    UPDATE patch_lifecycle
                    SET state = ?, candidate_id = ?, candidate_sha256 = ?,
                        verification_status = NULL, approval_status = NULL,
                        promotion_status = NULL, details_json = ?, history_json = ?,
                        updated_at = ?
                    WHERE run_id = ?
                    """,
                    (
                        PatchLifecycleState.CANDIDATE_CREATED.value,
                        candidate_id,
                        candidate_sha256,
                        _json(merged),
                        _json(history),
                        now,
                        run_id,
                    ),
                )
            connection.commit()
        return self.require(run_id)

    def transition(
        self,
        run_id: str,
        to_state: str | PatchLifecycleState,
        *,
        details: dict[str, Any] | None = None,
        expected: str | PatchLifecycleState | None = None,
    ) -> dict[str, Any]:
        target = _state(to_state)
        expected_state = _state(expected) if expected is not None else None
        payload = dict(details or {})
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM patch_lifecycle WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise PatchLifecycleNotFound(run_id)
            current = _state(row["state"])
            if expected_state is not None and current is not expected_state:
                raise IllegalPatchTransition(
                    f"{run_id} is {current.value}, expected {expected_state.value}"
                )
            if target not in _TRANSITIONS[current]:
                raise IllegalPatchTransition(f"{run_id}: {current.value} -> {target.value} is not allowed")

            previous_details = json.loads(row["details_json"] or "{}")
            merged = {**previous_details, **payload}
            columns = _derive_columns(target, merged)
            history = json.loads(row["history_json"] or "[]")
            now = _now()
            history.append(
                {
                    "from": current.value,
                    "to": target.value,
                    "at": now,
                    "details": payload,
                }
            )
            connection.execute(
                """
                UPDATE patch_lifecycle
                SET state = ?, verification_status = COALESCE(?, verification_status),
                    approval_status = COALESCE(?, approval_status),
                    promotion_status = COALESCE(?, promotion_status),
                    details_json = ?, history_json = ?, updated_at = ?
                WHERE run_id = ?
                """,
                (
                    target.value,
                    columns.get("verification_status"),
                    columns.get("approval_status"),
                    columns.get("promotion_status"),
                    _json(merged),
                    _json(history),
                    now,
                    run_id,
                ),
            )
            connection.commit()
        return self.require(run_id)

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM patch_lifecycle WHERE run_id = ?", (run_id,)
            ).fetchone()
        return self._row(row) if row is not None else None

    def require(self, run_id: str) -> dict[str, Any]:
        record = self.get(run_id)
        if record is None:
            raise PatchLifecycleNotFound(run_id)
        return record

    def list_records(self, *, limit: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM patch_lifecycle ORDER BY updated_at DESC"
        params: tuple[Any, ...] = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (max(0, limit),)
        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [self._row(row) for row in rows]

    def reset_run(self, run_id: str) -> bool:
        """Delete one run's lifecycle record.

        This is deliberately explicit and narrow. Production runs use unique
        ids; disposable demos may reuse an id and need to clear the prior audit
        record before starting a fresh candidate.
        """
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "DELETE FROM patch_lifecycle WHERE run_id = ?", (run_id,)
            )
            connection.commit()
        return cursor.rowcount > 0

    def reconcile_incomplete(self) -> list[dict[str, Any]]:
        """Mark operations that cannot be safely resumed after a restart."""
        changed: list[dict[str, Any]] = []
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT run_id, state FROM patch_lifecycle WHERE state IN (?, ?)",
                (
                    PatchLifecycleState.VERIFYING.value,
                    PatchLifecycleState.PROMOTING.value,
                ),
            ).fetchall()
        for row in rows:
            state = _state(row["state"])
            if state is PatchLifecycleState.VERIFYING:
                changed.append(
                    self.transition(
                        row["run_id"],
                        PatchLifecycleState.VERIFICATION_INCONCLUSIVE,
                        details={"reason": "verification was interrupted by a restart"},
                    )
                )
            else:
                changed.append(
                    self.transition(
                        row["run_id"],
                        PatchLifecycleState.PROMOTION_FAILED,
                        details={"reason": "promotion was interrupted by a restart"},
                    )
                )
        return changed

    def is_terminal(self, run_id: str) -> bool:
        record = self.require(run_id)
        return _state(record["state"]) in _TERMINAL

    def _row(self, row: sqlite3.Row) -> dict[str, Any]:
        details = json.loads(row["details_json"] or "{}")
        history = json.loads(row["history_json"] or "[]")
        return {
            "run_id": row["run_id"],
            "state": row["state"],
            "candidate_id": row["candidate_id"],
            "candidate_sha256": row["candidate_sha256"],
            "verification_status": row["verification_status"],
            "approval_status": row["approval_status"],
            "promotion_status": row["promotion_status"],
            "details": details,
            "history": history,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


__all__ = [
    "IllegalPatchTransition",
    "PatchLifecycleError",
    "PatchLifecycleNotFound",
    "PatchLifecycleState",
    "PatchLifecycleStore",
]
