"""Artifact envelope construction and lifecycle management.

Producer nodes emit typed, versioned **Artifacts** through :class:`ArtifactEmitter`
instead of writing ad-hoc payloads onto events. Each artifact update becomes one
Event (``node == "artifact"``) on the owning :class:`~app.graph.context.RunContext`
and is forwarded to the Chat_Stream. See design.md sections 1.1 and 1.2 for the
full specification this module implements.

``app/evidence/artifacts.py`` already exists and is an unrelated evidence store
(``FileArtifactStore``). Do not confuse the two modules.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids an import cycle
    from app.graph.context import RunContext

log = logging.getLogger(__name__)

ArtifactStatus = Literal["pending", "streaming", "complete", "failed"]
Provenance = Literal["live", "fixture", "mixed", "unknown"]

SCHEMA_VERSIONS: dict[str, int] = {
    "finding": 1,
    "execution": 1,
    "code_diff": 1,
    "verification_summary": 1,
    "approval": 1,
    "gpu_telemetry": 1,
    "benchmark": 1,
}

STATUSES = ("pending", "streaming", "complete", "failed")
TERMINAL = frozenset({"complete", "failed"})
PROVENANCES = ("live", "fixture", "mixed", "unknown")

ALLOWED_ACTION_ENDPOINTS = (
    re.compile(r"^/api/runs/[A-Za-z0-9_\-]+/approval$"),
    re.compile(r"^/api/patches/[A-Za-z0-9_\-]+/approval$"),
)


def artifact_id(run_id: str, type_: str, key: str) -> str:
    """Deterministic Artifact_ID derived from ``run_id``, ``type_`` and ``key``.

    When ``key`` is longer than 48 characters it is replaced by a stable hash so
    the id stays bounded in length.
    """
    if len(key) > 48:
        key = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return f"art_{run_id}_{type_}_{key}"


def candidate_key(candidate: str) -> str:
    """Stable key for patch candidates: ``sha256(candidate)[:16]``."""
    return hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:16]


def redact(text: str) -> str:
    """Redact known secret patterns and configured secret values from ``text``.

    This is the single implementation shared by producer nodes and
    ``app/chat/stream.py``. It must not import anything from ``app.chat`` to
    avoid a circular import.
    """
    from app.config.settings import get_settings
    from app.tools.redaction import redact_text

    out = redact_text(text).text
    settings = get_settings()
    for secret in (settings.sie_api_key, settings.frontier_api_key):
        value = secret.get_secret_value() if hasattr(secret, "get_secret_value") else secret
        if isinstance(value, str) and value:
            out = out.replace(value, "[REDACTED]")
    return out


def redact_payload(obj: Any) -> Any:
    """Recursively redact every ``str`` value found within ``obj``.

    Dict keys, list structure and non-string scalars are left untouched.
    """
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: redact_payload(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_payload(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(redact_payload(v) for v in obj)
    return obj


@dataclass
class _Record:
    envelope: dict[str, Any]
    revision: int


@dataclass
class ArtifactEmitter:
    """Builds Artifact_Envelopes and writes them to the owning RunContext."""

    ctx: "RunContext"
    owner_call_id: str | None = None
    _records: dict[str, _Record] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)

    def upsert(
        self,
        type_: str,
        key: str,
        *,
        status: ArtifactStatus,
        payload: dict[str, Any],
        provenance: Provenance = "live",
        related_event_ids: list[int] | None = None,
        actions: list[dict[str, str]] | None = None,
    ) -> dict[str, Any] | None:
        """Create or update an Artifact and emit it on the owning RunContext.

        Returns the stored envelope, or ``None`` when the update is rejected
        because the existing Artifact is already terminal.
        """
        with self._lock:
            if not isinstance(type_, str) or not type_:
                raise ValueError("type_ must be a non-empty str")
            if status not in STATUSES:
                raise ValueError(f"invalid status: {status!r}")
            if provenance not in PROVENANCES:
                raise ValueError(f"invalid provenance: {provenance!r}")

            aid = artifact_id(self.ctx.run_id, type_, key)
            prev = self._records.get(aid)

            if prev is not None and prev.envelope["status"] in TERMINAL:
                log.warning(
                    "artifact transition rejected run_id=%s artifact_id=%s from=%s to=%s",
                    self.ctx.run_id,
                    aid,
                    prev.envelope["status"],
                    status,
                )
                return None

            revision = (prev.revision + 1) if prev is not None else 1

            redacted_payload = redact_payload(payload)
            if prev is not None:
                merged_payload = {**prev.envelope["payload"], **redacted_payload}
            else:
                merged_payload = redacted_payload

            prev_related = set(prev.envelope["related_event_ids"]) if prev is not None else set()
            incoming_related = set(related_event_ids or [])
            event_count = len(self.ctx.emitted_events)
            related = sorted(
                seq
                for seq in (prev_related | incoming_related)
                if isinstance(seq, int) and 0 <= seq < event_count
            )

            allowed_actions: list[dict[str, str]] = []
            for action in actions or []:
                endpoint = action.get("endpoint", "")
                if any(pattern.match(endpoint) for pattern in ALLOWED_ACTION_ENDPOINTS):
                    allowed_actions.append(action)
                else:
                    log.warning(
                        "artifact action endpoint rejected run_id=%s artifact_id=%s endpoint=%s",
                        self.ctx.run_id,
                        aid,
                        endpoint,
                    )

            envelope: dict[str, Any] = {
                "id": aid,
                "type": type_,
                "schema_version": SCHEMA_VERSIONS.get(type_, 1),
                "run_id": self.ctx.run_id,
                "status": status,
                "provenance": provenance,
                "related_event_ids": related,
                "payload": merged_payload,
                "actions": allowed_actions,
                "revision": revision,
                "owner_call_id": self.owner_call_id,
            }

            self._records[aid] = _Record(envelope=envelope, revision=revision)
            self.ctx.emit("artifact", f"{type_} {status}", artifact=envelope)
            return envelope

    def complete(self, type_: str, key: str, payload: dict[str, Any], **kw: Any) -> dict[str, Any] | None:
        return self.upsert(type_, key, status="complete", payload=payload, **kw)

    def fail(
        self,
        type_: str,
        key: str,
        error: str,
        payload: dict[str, Any] | None = None,
        **kw: Any,
    ) -> dict[str, Any] | None:
        return self.upsert(
            type_,
            key,
            status="failed",
            payload={**(payload or {}), "error": redact(error)},
            **kw,
        )

    def fail_open(self, reason: str) -> list[dict[str, Any]]:
        """Mark every currently pending/streaming artifact as failed (Req 4.4).

        Returns the envelopes that were actually emitted; records already
        terminal are skipped.
        """
        with self._lock:
            pending_items = [
                (aid, record)
                for aid, record in self._records.items()
                if record.envelope["status"] not in TERMINAL
            ]

        emitted: list[dict[str, Any]] = []
        for aid, record in pending_items:
            envelope = record.envelope
            result = self.upsert(
                envelope["type"],
                _key_from_envelope(envelope),
                status="failed",
                payload={"error": redact(reason)},
                provenance=envelope["provenance"],
            )
            if result is not None:
                emitted.append(result)
        return emitted

    def get(self, artifact_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(artifact_id)
            return record.envelope if record is not None else None


def _key_from_envelope(envelope: dict[str, Any]) -> str:
    """Recover the ``key`` portion of an Artifact_ID for re-upserting via fail_open.

    Artifact_ID has the shape ``art_{run_id}_{type}_{key}``. ``run_id`` and
    ``type`` are known from the envelope, so the remainder after stripping
    those two prefixes is the key (which may itself be a hash, but that is
    fine: ``artifact_id`` is idempotent on an already-hashed, <=48-char key).
    """
    prefix = f"art_{envelope['run_id']}_{envelope['type']}_"
    aid = envelope["id"]
    if aid.startswith(prefix):
        return aid[len(prefix) :]
    return aid


__all__ = [
    "SCHEMA_VERSIONS",
    "STATUSES",
    "TERMINAL",
    "PROVENANCES",
    "ALLOWED_ACTION_ENDPOINTS",
    "ArtifactStatus",
    "Provenance",
    "artifact_id",
    "candidate_key",
    "redact",
    "redact_payload",
    "ArtifactEmitter",
]
