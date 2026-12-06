"""Validated domain contracts.

Pydantic models guard every boundary: SIE output, LLM output, tool output and
verifier output. Graph state stores ``model_dump()`` results, because the
checkpointer must be able to serialise everything it holds.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.choices import RESPONSE_ALIASES, STANCE_ALIASES, normalized_choice

IncidentType = Literal[
    "THROUGHPUT_REGRESSION",
    "GPU_MEMORY_OOM",
    "TRAINING_INSTABILITY",
    "CONFIGURATION_ERROR",
    "UNKNOWN",
]

Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]

RoutingTarget = Literal[
    "GPU_DIAGNOSTICS",
    "TRAINING_DIAGNOSTICS",
    "SOURCE_INSPECTION",
    "HISTORICAL_SEARCH",
    "HUMAN_REVIEW",
]

RepairDecision = Literal["RECOMMEND_ONLY", "PROPOSE_PATCH", "NEEDS_HUMAN"]

Verdict = Literal["PASS", "REJECT", "INCONCLUSIVE"]

ConsensusStatus = Literal["CONSENSUS", "QUALIFIED_CONSENSUS", "UNRESOLVED"]

HypothesisStatus = Literal["PROPOSED", "SUPPORTED", "CONTRADICTED", "UNRESOLVED"]

EvidenceWeight = int  # 0 = unsupported assertion, 3 = reproducible measurement


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class SpecialistResult(_Base):
    """The narrow contract the specialist classifier may produce."""

    incident_type: IncidentType
    severity: Severity = "MEDIUM"
    confidence: float = Field(ge=0.0, le=1.0)
    routing: list[RoutingTarget] = Field(default_factory=list)
    suspected_categories: list[str] = Field(default_factory=list)
    needs_human: bool = False
    recommended_first_action: str = "COLLECT_EVIDENCE"
    model_id: str = ""


class Hypothesis(_Base):
    hypothesis_id: str
    agent_id: str
    claim: str
    confidence: float = Field(ge=0.0, le=1.0)
    # The model cites *named observations* (e.g. "gpu.profile"), never opaque
    # runtime IDs. Code resolves names to ledger entries, so an invented name
    # contributes zero weight instead of accidentally matching a real ID.
    supporting_observations: list[str] = Field(default_factory=list)
    contradicting_observations: list[str] = Field(default_factory=list)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    proposed_experiments: list[str] = Field(default_factory=list)
    status: HypothesisStatus = "PROPOSED"


class Critique(_Base):
    target_hypothesis_id: str
    stance: Literal["SUPPORTS", "DISPUTES", "UNDECIDED"]
    reason: str
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("stance", mode="before")
    @classmethod
    def _normalise_stance(cls, value: object) -> object:
        return normalized_choice(value, STANCE_ALIASES)


class CritiqueResponse(_Base):
    """An agent's explicit answer to a critique of its own hypothesis.

    A response may accept, reject or partially accept the critique. The
    justification is checked against the ledger like every other claim; a
    response that cites nothing is preserved as an assertion, not upgraded.
    """

    critique_response_id: str
    critique_id: str
    target_hypothesis_id: str
    response: Literal["ACCEPT", "REJECT", "PARTIAL"]
    justification: str
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("response", mode="before")
    @classmethod
    def _normalise_response(cls, value: object) -> object:
        return normalized_choice(value, RESPONSE_ALIASES)


class AgentOpinion(_Base):
    agent_id: str
    round_number: int
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    critique_of_others: list[Critique] = Field(default_factory=list)
    critique_responses: list[CritiqueResponse] = Field(default_factory=list)
    requested_evidence: list[str] = Field(default_factory=list)
    proposed_next_actions: list[str] = Field(default_factory=list)


class ToolProposal(_Base):
    proposal_id: str
    requested_by: str
    name: str
    purpose: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    risk_level: Literal["low", "medium", "high"] = "low"
    execution_type: Literal["pure", "read_only"] = "pure"
    status: Literal["PROPOSED", "BUILT", "VALIDATED", "SANDBOXED", "REGISTERED", "REJECTED", "EXPIRED"] = (
        "PROPOSED"
    )
    attempts: int = 0
    rejection_reason: str | None = None
    # Toolforge only synthesises pure numeric expressions. Arbitrary Python is
    # never executed: the expression tree is compiled from a fixed grammar and
    # then run in an isolated subprocess.
    expression: dict[str, Any] = Field(default_factory=dict)
    input_bindings: dict[str, str] = Field(default_factory=dict)


class ConsensusPlan(_Base):
    status: ConsensusStatus
    agreed_diagnosis: str | None = None
    root_cause_hypothesis_id: str | None = None
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    dissent: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    next_action: Literal[
        "EXPERIMENT",
        "FORGE_TOOL",
        "RECOMMEND",
        "PROPOSE_PATCH",
        "HUMAN_REVIEW",
        "STOP",
    ] = "RECOMMEND"
    selected_experiment: str | None = None
    experiment_overrides: dict[str, Any] = Field(default_factory=dict)
    requested_tool: ToolProposal | None = None
    rationale: str = ""


class Recommendation(_Base):
    finding: str
    evidence_ids: list[str] = Field(default_factory=list)
    affected_files: list[str] = Field(default_factory=list)
    expected_benefit: str = ""
    risks: list[str] = Field(default_factory=list)
    patch_justified: bool = False


class GateResult(_Base):
    gate: str
    passed: bool
    mandatory: bool = True
    detail: str = ""
    artifact_path: str | None = None
    source_mode: Literal["live", "fixture"] = "live"
    metrics: dict[str, Any] = Field(default_factory=dict)


class VerificationResult(_Base):
    status: Verdict
    gates: list[GateResult] = Field(default_factory=list)
    reason: str = ""
    blocked_by_fixture: bool = False
    failure_category: str | None = None
    failed_gates: list[str] = Field(default_factory=list)
    failure_evidence_ids: list[str] = Field(default_factory=list)
    patched_metrics: dict[str, Any] = Field(default_factory=dict)
    seed_count: int | None = None
    seeds: list[int] = Field(default_factory=list)
    seed_verdicts: list[str] = Field(default_factory=list)

    @property
    def failed_gate_names(self) -> list[str]:
        return [g.gate for g in self.gates if g.mandatory and not g.passed]


class PatchProposal(_Base):
    diff: str
    changed_existing_files: list[str] = Field(default_factory=list)
    rationale: str = ""
    base_sha: str | None = None


class EvidenceItem(_Base):
    evidence_id: str
    key: str = ""
    run_id: str
    source: str
    source_mode: Literal["live", "fixture"]
    kind: str
    summary: str
    artifact_path: str | None = None
    git_sha: str | None = None
    observed_at: str = ""
    weight: EvidenceWeight = 1
    trusted: bool = True
    detail: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_citable(self) -> bool:
        """An assertion with no supporting evidence cannot be cited as support."""
        return self.weight > 0
