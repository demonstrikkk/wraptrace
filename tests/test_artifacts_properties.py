"""Property-based tests for app/graph/artifacts.py (ArtifactEmitter).

Feature: conversation-first-genui, Property 1: Envelope well-formedness

See design.md sections 1.1 and 1.2 and requirements.md Requirement 1 for the
exact Artifact_Envelope contract this file validates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.graph.artifacts import PROVENANCES, STATUSES, ArtifactEmitter

REQUIRED_ENVELOPE_FIELDS = {
    "id",
    "type",
    "schema_version",
    "run_id",
    "status",
    "provenance",
    "related_event_ids",
    "payload",
    "actions",
    "revision",
}

OPTIONAL_ENVELOPE_FIELDS = {"owner_call_id"}


@dataclass
class FakeRunContext:
    """Minimal stand-in for RunContext exposing only what ArtifactEmitter uses.

    ArtifactEmitter.upsert reads ``ctx.run_id`` and ``ctx.emitted_events``, and
    calls ``ctx.emit(node, message, **payload)``. This fake mirrors the real
    RunContext.emit behavior: it appends a dict with an incrementing ``seq``
    to ``emitted_events`` and returns that same dict.
    """

    run_id: str
    emitted_events: list[dict[str, Any]] = field(default_factory=list)

    def emit(self, node: str, message: str, **payload: Any) -> dict[str, Any]:
        event = {
            "ts": "2026-01-01T00:00:00Z",
            "run_id": self.run_id,
            "node": node,
            "message": message,
            "seq": len(self.emitted_events),
            **payload,
        }
        self.emitted_events.append(event)
        return event


# Keep type_/key strings non-empty and reasonably sized; ArtifactEmitter raises
# ValueError on empty type_, and artifact_id() hashes keys longer than 48 chars
# (covered by Property 4), so arbitrary text is fine here.
type_strategy = st.text(min_size=1, max_size=40).filter(lambda s: s.strip() != "")
key_strategy = st.text(min_size=1, max_size=40)
status_strategy = st.sampled_from(STATUSES)
provenance_strategy = st.sampled_from(PROVENANCES)
run_id_strategy = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_-"),
    min_size=1,
    max_size=20,
)

json_scalar = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-1000, max_value=1000),
    st.text(max_size=30),
)
payload_strategy = st.dictionaries(
    st.text(min_size=1, max_size=15), json_scalar, max_size=5
)


@given(
    run_id=run_id_strategy,
    type_=type_strategy,
    key=key_strategy,
    status=status_strategy,
    payload=payload_strategy,
    provenance=provenance_strategy,
)
@settings(max_examples=25, suppress_health_check=[HealthCheck.too_slow])
def test_envelope_well_formedness(run_id, type_, key, status, payload, provenance):
    # Feature: conversation-first-genui, Property 1: Envelope well-formedness
    # Validates: Requirements 1.1, 1.2, 1.3, 1.4
    ctx = FakeRunContext(run_id=run_id)
    emitter = ArtifactEmitter(ctx=ctx)

    envelope = emitter.upsert(type_, key, status=status, payload=payload, provenance=provenance)

    if envelope is None:
        # A single upsert on a fresh emitter is never rejected: rejection only
        # happens when a prior record for the same Artifact_ID is terminal.
        raise AssertionError("first upsert on a fresh ArtifactEmitter must not be rejected")

    # Requirement 1.1: exactly the required fields (plus optional owner_call_id).
    actual_fields = set(envelope.keys())
    assert REQUIRED_ENVELOPE_FIELDS <= actual_fields
    assert actual_fields - REQUIRED_ENVELOPE_FIELDS <= OPTIONAL_ENVELOPE_FIELDS

    # Requirement 1.2: schema_version is a positive integer.
    assert isinstance(envelope["schema_version"], int)
    assert envelope["schema_version"] > 0

    # Requirement 1.3: status is one of the four valid statuses.
    assert envelope["status"] in STATUSES
    assert envelope["status"] == status

    # Requirement 1.4: provenance is one of the four valid provenances.
    assert envelope["provenance"] in PROVENANCES
    assert envelope["provenance"] == provenance
