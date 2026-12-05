"""N03 — extract incident facts with SIE.

The model produces *fields*, not conclusions. Everything downstream can see
exactly which facts were extracted and which were absent.
"""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.nodes.common import (
    add_evidence,
    evidence_snapshot,
    first_sie_response,
    sie_extract_resilient,
)
from app.sie_requests import extraction_request

_LABEL_TO_FIELD = {
    "symptom": "symptoms",
    "metric": "metrics",
    "component": "components",
    "config_key": "config_keys",
    "observed_value": "observed_values",
    "expected_value": "expected_values",
    "timeframe": "timeframes",
}


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        key = value.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(value.strip())
    return out


def extract_incident(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    text = state.get("incident_text_sanitized") or state.get("incident_text") or ""

    log_ref = state.get("sanitized_log_ref")
    if log_ref:
        try:
            log_excerpt = ctx.artifacts.read_text(log_ref)[:2000]
            text = f"{text}\n\nLOG EXCERPT:\n{log_excerpt}"
        except Exception:  # noqa: BLE001 - a missing log is not fatal to extraction
            pass

    request, responses, call_error = sie_extract_resilient(ctx, extraction_request, text)
    if call_error is not None:
        response: dict[str, Any] = {}
        error: str | None = f"SIE extraction unavailable: {call_error}"
    else:
        raw_response, error = first_sie_response(responses, boundary="extraction")
        response = raw_response or {}

    entities = response.get("entities")
    if entities is None:
        entities = []
    elif not isinstance(entities, list):
        entities = []
        error = error or "SIE returned malformed entities"
    if error is None:
        error = response.get("error")

    fields: dict[str, list[str]] = {name: [] for name in _LABEL_TO_FIELD.values()}
    raw_entities: list[dict[str, Any]] = []

    for entity in entities:
        if not isinstance(entity, dict):
            error = error or "SIE returned a malformed entity"
            continue
        label = str(entity.get("label", "")).strip().lower()
        value = str(entity.get("text", "")).strip()
        if not value:
            continue
        raw_entities.append(
            {
                "text": value,
                "label": label,
                "score": entity.get("score"),
            }
        )
        target = _LABEL_TO_FIELD.get(label)
        if target:
            fields[target].append(value)

    extracted: dict[str, Any] = {name: _dedupe(values) for name, values in fields.items()}
    extracted["raw_entities"] = raw_entities
    extracted["model"] = request["model"]
    extracted["error"] = error

    summary_bits = []
    for name in ("symptoms", "config_keys", "observed_values"):
        if extracted[name]:
            summary_bits.append(f"{name}: {', '.join(extracted[name][:3])}")

    add_evidence(
        ctx,
        key="sie.extraction",
        kind="specialist",
        source=request["model"],
        summary=("SIE extraction: " + ("; ".join(summary_bits) if summary_bits else "no entities found")),
        weight_class="extraction" if raw_entities else "assertion",
        detail={"entities": raw_entities, "error": error},
        trusted=error is None,
        source_mode=ctx.sie.mode,
    )

    ctx.emit(
        "extract_incident",
        f"extracted {len(raw_entities)} entities",
        config_keys=extracted["config_keys"],
    )

    return {
        "extracted_fields": extracted,
        "current_node": "extract_incident",
        **evidence_snapshot(ctx),
    }


__all__ = ["extract_incident"]
