"""Hypothesis_Ledger: thread-safe hypothesis status state machine.

proposed -> confirmed (PASS) | failed (FAIL, conditions recorded) | unresolved (INCONCLUSIVE).
Only ``proposed`` hypotheses can be resolved; resolved ones are immutable.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

HypothesisStatus = Literal["proposed", "confirmed", "failed", "unresolved"]

_VERDICT_TO_STATUS: dict[str, HypothesisStatus] = {
    "PASS": "confirmed",
    "FAIL": "failed",
    "INCONCLUSIVE": "unresolved",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _verdict_name(verdict: Any) -> str:
    value = getattr(verdict, "value", verdict)
    return str(value).strip().upper()


class HypothesisLedger:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}

    def propose(
        self,
        content: str,
        run_id: str,
        evidence_refs: list[str] | None = None,
        source: str | None = None,
    ) -> str:
        hid = f"hyp-{uuid.uuid4().hex[:12]}"
        record = {
            "id": hid,
            "content": content,
            "run_id": run_id,
            "status": "proposed",
            "evidence_refs": list(evidence_refs or []),
            "source": source,
            "conditions": None,
            "verdict": None,
            "created_at": _now(),
            "resolved_at": None,
        }
        with self._lock:
            self._items[hid] = record
        return hid

    def resolve(self, hypothesis_id: str, verdict: Any, conditions: dict | None = None) -> None:
        """Resolve a proposed hypothesis. Raises KeyError if unknown,
        ValueError on an unknown verdict. Already-resolved ones are left alone."""
        name = _verdict_name(verdict)
        if name not in _VERDICT_TO_STATUS:
            raise ValueError(f"unknown verdict: {verdict!r}")
        with self._lock:
            record = self._items[hypothesis_id]
            if record["status"] != "proposed":
                return
            status = _VERDICT_TO_STATUS[name]
            record["status"] = status
            record["verdict"] = name
            record["conditions"] = dict(conditions or {}) if status == "failed" else (
                dict(conditions) if conditions else None
            )
            record["resolved_at"] = _now()

    def resolve_all(self, verdict: Any, conditions: dict | None = None) -> int:
        """Resolve every proposed hypothesis. Returns the count resolved."""
        with self._lock:
            pending = [hid for hid, r in self._items.items() if r["status"] == "proposed"]
            for hid in pending:
                self.resolve(hid, verdict, conditions)
            return len(pending)

    def get(self, hypothesis_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._items.get(hypothesis_id)
            return _copy(record) if record else None

    def _by(self, run_id: str, status: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                _copy(r)
                for r in self._items.values()
                if r["run_id"] == run_id and r["status"] == status
            ]

    def confirmed_for(self, run_id: str) -> list[dict[str, Any]]:
        return self._by(run_id, "confirmed")

    def failed_for(self, run_id: str) -> list[dict[str, Any]]:
        return self._by(run_id, "failed")

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [_copy(r) for r in self._items.values()]

    def as_list(self) -> list[dict[str, Any]]:
        return self.all()

    def to_json(self) -> str:
        return json.dumps(self.as_list(), default=str)

    @classmethod
    def from_list(cls, items: list[dict[str, Any]] | None) -> HypothesisLedger:
        ledger = cls()
        for raw in items or []:
            if not isinstance(raw, dict) or "id" not in raw:
                continue
            status = raw.get("status", "proposed")
            if status not in ("proposed", "confirmed", "failed", "unresolved"):
                continue
            record = {
                "id": str(raw["id"]),
                "content": raw.get("content", ""),
                "run_id": raw.get("run_id", ""),
                "status": status,
                "evidence_refs": list(raw.get("evidence_refs") or []),
                "source": raw.get("source"),
                "conditions": raw.get("conditions"),
                "verdict": raw.get("verdict"),
                "created_at": raw.get("created_at") or _now(),
                "resolved_at": raw.get("resolved_at"),
            }
            ledger._items[record["id"]] = record
        return ledger


def _copy(record: dict[str, Any]) -> dict[str, Any]:
    out = dict(record)
    out["evidence_refs"] = list(record.get("evidence_refs") or [])
    if isinstance(record.get("conditions"), dict):
        out["conditions"] = dict(record["conditions"])
    return out
