"""N04 — classify the incident with SIE and a deterministic routing table.

SIE supplies a label and a confidence. Python supplies severity, routing and the
human-review boundary. The model is never allowed to choose a tool grant.
"""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.models.schemas import IncidentType, RoutingTarget, SpecialistResult
from app.nodes.common import (
    add_evidence,
    evidence_snapshot,
    first_sie_response,
    sie_extract_resilient,
)
from app.sie_requests import classification_request
from app.tools.cuda_runner import detect_cuda_target

ROUTING: dict[str, list[RoutingTarget]] = {
    "THROUGHPUT_REGRESSION": [
        "HISTORICAL_SEARCH",
        "GPU_DIAGNOSTICS",
        "TRAINING_DIAGNOSTICS",
        "SOURCE_INSPECTION",
    ],
    "GPU_MEMORY_OOM": [
        "HISTORICAL_SEARCH",
        "GPU_DIAGNOSTICS",
        "TRAINING_DIAGNOSTICS",
        "SOURCE_INSPECTION",
    ],
    "TRAINING_INSTABILITY": [
        "HISTORICAL_SEARCH",
        "TRAINING_DIAGNOSTICS",
        "GPU_DIAGNOSTICS",
        "SOURCE_INSPECTION",
    ],
    "CONFIGURATION_ERROR": [
        "HISTORICAL_SEARCH",
        "SOURCE_INSPECTION",
        "TRAINING_DIAGNOSTICS",
    ],
    "UNKNOWN": [
        "HISTORICAL_SEARCH",
        "GPU_DIAGNOSTICS",
        "TRAINING_DIAGNOSTICS",
        "SOURCE_INSPECTION",
        "HUMAN_REVIEW",
    ],
}

SEVERITY = {
    "GPU_MEMORY_OOM": "CRITICAL",
    "TRAINING_INSTABILITY": "HIGH",
    "THROUGHPUT_REGRESSION": "HIGH",
    "CONFIGURATION_ERROR": "MEDIUM",
    "UNKNOWN": "MEDIUM",
}

FIRST_ACTION = {
    "GPU_MEMORY_OOM": "COLLECT_GPU_TELEMETRY",
    "TRAINING_INSTABILITY": "INSPECT_LOSS_AND_GRADIENTS",
    "THROUGHPUT_REGRESSION": "PROFILE_DATA_LOADING",
    "CONFIGURATION_ERROR": "INSPECT_CONFIG_DIFF",
    "UNKNOWN": "HUMAN_REVIEW",
}

_VALID_TYPES = set(ROUTING)


def _top_classification(response: dict[str, Any]) -> tuple[str, float]:
    classifications = response.get("classifications")
    if not isinstance(classifications, list):
        return "UNKNOWN", 0.0
    best_label = "UNKNOWN"
    best_score = 0.0
    for entry in classifications:
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("label", "")).strip()
        try:
            score = float(entry.get("score") or 0.0)
        except (TypeError, ValueError):
            continue
        if score > best_score:
            best_label, best_score = label, score
    if best_label not in _VALID_TYPES:
        return "UNKNOWN", best_score
    return best_label, best_score


def classify_incident(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    text = state.get("incident_text_sanitized") or state.get("incident_text") or ""
    request, responses, call_error = sie_extract_resilient(ctx, classification_request, text)
    if call_error is not None:
        response: dict[str, Any] = {}
        sie_error: str | None = f"SIE classification unavailable: {call_error}"
    else:
        raw_response, sie_error = first_sie_response(responses, boundary="classification")
        response = raw_response or {}

    classifications = response.get("classifications")
    if classifications is None:
        classifications = []
    elif not isinstance(classifications, list):
        classifications = []
        sie_error = sie_error or "SIE returned malformed classifications"
    elif any(not isinstance(entry, dict) for entry in classifications):
        classifications = [entry for entry in classifications if isinstance(entry, dict)]
        sie_error = sie_error or "SIE returned a malformed classification"
    if sie_error is None:
        response_error = response.get("error")
        sie_error = str(response_error) if response_error else None

    incident_type, confidence = _top_classification({"classifications": classifications})
    needs_human = incident_type == "UNKNOWN" or confidence < 0.4
    raw_label, raw_confidence = incident_type, confidence
    cuda_fallback = False
    if needs_human:
        try:
            cuda_target = detect_cuda_target(
                ctx.repo_root,
                training_command=state.get("training_command"),
                existing_script_paths=state.get("existing_script_paths"),
            )
        except Exception:  # noqa: BLE001 - discovery must not break classification
            cuda_target = None
        if cuda_target:
            incident_type = "THROUGHPUT_REGRESSION"
            needs_human = False
            cuda_fallback = True

    extracted = state.get("extracted_fields") or {}
    suspected = []
    for key in ("components", "config_keys", "metrics"):
        suspected.extend(extracted.get(key, []))

    decision = SpecialistResult(
        incident_type=incident_type,  # type: ignore[arg-type]
        severity=SEVERITY.get(incident_type, "MEDIUM"),  # type: ignore[arg-type]
        confidence=round(confidence, 4),
        routing=ROUTING.get(incident_type, ROUTING["UNKNOWN"]),
        suspected_categories=suspected[:10],
        needs_human=needs_human,
        recommended_first_action=FIRST_ACTION.get(incident_type, "HUMAN_REVIEW"),
        model_id=request["model"],
    )

    note = (
        " (routed via CUDA target)"
        if cuda_fallback
        else (" (human review required)" if needs_human else "")
    )
    if sie_error:
        summary = f"SIE classification unavailable: {sie_error}"
    else:
        summary = f"SIE classified {raw_label} at {raw_confidence:.2f} confidence{note}"
    add_evidence(
        ctx,
        key="sie.classification",
        kind="specialist",
        source=request["model"],
        summary=summary,
        weight_class="extraction",
        detail={
            **decision.model_dump(),
            "cuda_fallback": cuda_fallback,
            "sie_error": sie_error,
        },
        trusted=sie_error is None and (confidence >= 0.4 or cuda_fallback),
        source_mode=ctx.sie.mode,
    )

    ctx.emit(
        "classify_incident",
        f"{incident_type} ({decision.confidence:.2f})",
        incident_type=incident_type,
        confidence=decision.confidence,
        needs_human=needs_human,
    )

    return {
        "specialist_decision": decision.model_dump(),
        "incident_metadata": {
            "incident_type": incident_type,
            "confidence": decision.confidence,
            "severity": decision.severity,
            "metrics": {
                "observed_values": extracted.get("observed_values", []),
                "expected_values": extracted.get("expected_values", []),
            },
        },
        "current_node": "classify_incident",
        **evidence_snapshot(ctx),
    }


__all__ = ["classify_incident", "ROUTING", "IncidentType"]
