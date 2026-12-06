"""Agent_Result schema, validation at the aggregation boundary, and aggregation.

Invalid results are excluded and listed in ``invalid_results``. Agents whose
status is ``error`` or ``timeout`` contribute zero findings and are listed in
``failed_agents``. No finding is ever fabricated for a failed or invalid agent.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

AgentStatus = Literal["ok", "error", "timeout"]


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    agent_name: str = Field(min_length=1)
    agent_id: str | None = None
    depth: int = Field(default=1, ge=0)
    status: AgentStatus
    findings: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    memory_candidates: list[dict[str, Any]] = Field(default_factory=list)
    capability_gap: str | None = None


def validate_result(raw: Any) -> tuple[AgentResult | None, list[str]]:
    """Validate one raw result. Returns (result, []) or (None, errors)."""
    if isinstance(raw, AgentResult):
        return raw, []
    if not isinstance(raw, dict):
        return None, [f"expected object, got {type(raw).__name__}"]
    try:
        return AgentResult.model_validate(raw), []
    except ValidationError as exc:
        errors = [
            f"{'.'.join(str(p) for p in err.get('loc', ())) or '<root>'}: {err.get('msg', '')}"
            for err in exc.errors()
        ]
        return None, errors or [str(exc)]


def _claim_key(finding: str) -> tuple[str, str] | None:
    """Split a finding into (normalized subject, normalized value).

    Returns None when the finding has no ``subject: value`` form; such
    findings never participate in conflict detection.
    """
    text = finding.strip().lower()
    if ":" not in text:
        return None
    subject, _, value = text.partition(":")
    subject, value = subject.strip(), value.strip()
    if not subject or not value:
        return None
    return subject, value


def aggregate_results(raw_results: list[Any]) -> dict[str, Any]:
    """Aggregate raw agent results.

    Returns a dict with:
      - ``results``: valid ``ok`` results, each finding tagged with its source
        agent and evidence references
      - ``invalid_results``: index, agent name (if recoverable) and errors
      - ``failed_agents``: agents with status error/timeout (zero findings)
      - ``conflicts``: claim keys with more than one distinct value
    """
    results: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    claims: dict[str, dict[str, list[dict[str, Any]]]] = {}

    for index, raw in enumerate(raw_results or []):
        result, errors = validate_result(raw)
        if result is None:
            name = raw.get("agent_name") if isinstance(raw, dict) else None
            invalid.append({"index": index, "agent_name": name, "errors": errors})
            continue
        if result.status != "ok":
            failed.append(
                {
                    "agent_name": result.agent_name,
                    "agent_id": result.agent_id,
                    "depth": result.depth,
                    "status": result.status,
                }
            )
            continue

        findings = [
            {
                "finding": f,
                "agent_name": result.agent_name,
                "agent_id": result.agent_id,
                "evidence_refs": list(result.evidence_refs),
            }
            for f in result.findings
        ]
        results.append(
            {
                "agent_name": result.agent_name,
                "agent_id": result.agent_id,
                "depth": result.depth,
                "status": result.status,
                "findings": findings,
                "evidence_refs": list(result.evidence_refs),
                "memory_candidates": [dict(c) for c in result.memory_candidates],
                "capability_gap": result.capability_gap,
            }
        )
        for f in result.findings:
            key = _claim_key(f)
            if key is None:
                continue
            subject, value = key
            claims.setdefault(subject, {}).setdefault(value, []).append(
                {"agent_name": result.agent_name, "agent_id": result.agent_id, "finding": f}
            )

    conflicts = [
        {
            "claim": subject,
            "values": [
                {"value": value, "sources": sources} for value, sources in values.items()
            ],
        }
        for subject, values in claims.items()
        if len(values) > 1
    ]

    return {
        "results": results,
        "invalid_results": invalid,
        "failed_agents": failed,
        "conflicts": conflicts,
    }
