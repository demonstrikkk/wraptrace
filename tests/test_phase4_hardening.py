"""Phase 4 hardening contracts.

These tests cover the failure paths that are easy to miss in the happy-path
fixture run: malformed model-turn collections, transient tool failures,
agent-tool exceptions, CUDA-only repositories, parallel evidence insertion, and
repair attempts that change nothing.
"""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from langchain_core.tools import StructuredTool
from langgraph.runtime import Runtime

from app.config.providers import LayerMode
from app.evidence.ledger import EvidenceLedger
from app.graph.context import BudgetTracker
from app.models.errors import PolicyViolation
from app.nodes.classify import classify_incident
from app.nodes.common import call_tool
from app.nodes.debate.consensus import consensus_round
from app.nodes.debate.specialist import _safe_tool
from app.nodes.debate.turns import (
    ConsensusTurn,
    CritiqueDraft,
    CrossCritiqueTurn,
    HypothesisDraft,
    PatchTurn,
    ResponseDraft,
    SpecialistResponseTurn,
    SpecialistTurn,
)
from app.nodes.diagnostics import source_inspection
from app.nodes.verify import retry_router


def test_null_collections_are_treated_as_empty() -> None:
    hypothesis = HypothesisDraft(
        hypothesis_id="H-1",
        claim="claim",
        confidence=0.5,
        supporting_observations=None,
        contradicting_observations=None,
        proposed_experiments=None,
    )
    assert hypothesis.supporting_observations == []
    assert hypothesis.contradicting_observations == []
    assert hypothesis.proposed_experiments == []

    specialist = SpecialistTurn.model_validate(
        {"hypotheses": None, "requested_evidence": None, "proposed_next_actions": None}
    )
    assert specialist.hypotheses == []

    critique = CritiqueDraft(
        target_hypothesis_id="H-2", stance="DISPUTES", reason="no", observations=None
    )
    assert critique.observations == []
    cross = CrossCritiqueTurn.model_validate(
        {"critique_of_others": None, "requested_evidence": None, "proposed_next_actions": None}
    )
    assert cross.critique_of_others == []

    response = ResponseDraft(
        critique_id="C-1", response="ACCEPT", justification="yes", observations=None
    )
    assert response.observations == []
    specialist_response = SpecialistResponseTurn.model_validate(
        {
            "responses": None,
            "revised_hypotheses": None,
            "requested_evidence": None,
            "proposed_next_actions": None,
        }
    )
    assert specialist_response.responses == []

    consensus = ConsensusTurn.model_validate(
        {
            "status": "CONSENSUS",
            "supporting_observations": None,
            "dissent": None,
            "missing_evidence": None,
            "experiment_overrides": None,
        }
    )
    assert consensus.supporting_observations == []
    assert consensus.experiment_overrides == {}

    patch = PatchTurn.model_validate({"diff": "x", "changed_existing_files": None})
    assert patch.changed_existing_files == []


class _ToolStub:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    def invoke(self, name: str, **kwargs: Any) -> Any:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _ToolContext:
    def __init__(self, outcomes: list[Any], *, attempts: int = 2) -> None:
        self.settings = SimpleNamespace(max_tool_attempts=attempts)
        self.tools = _ToolStub(outcomes)
        self.emitted: list[dict[str, Any]] = []
        self.metrics: list[tuple[str, dict[str, Any]]] = []

    def emit(self, node: str, message: str, **payload: Any) -> None:
        self.emitted.append({"node": node, "message": message, **payload})

    def metric(self, name: str, value: int = 1, **labels: Any) -> None:
        self.metrics.append((name, labels))


def test_call_tool_retries_transient_failures_and_reports_attempts() -> None:
    ctx = _ToolContext([OSError("temporary"), {"status": "ok", "value": 7}])

    result = call_tool(ctx, "flaky", run_id="run-1")

    assert result["status"] == "ok"
    assert result["value"] == 7
    assert result["_event"]["attempts"] == 2
    assert ctx.tools.calls == 2
    assert ctx.metrics[0][0] == "tool_retries"


def test_call_tool_does_not_retry_a_policy_rejection() -> None:
    ctx = _ToolContext([PolicyViolation("denied"), {"status": "ok"}])

    result = call_tool(ctx, "forbidden")

    assert result["status"] == "error"
    assert result["attempts"] == 1
    assert ctx.tools.calls == 1
    assert "PolicyViolation" in result["reason"]


def test_call_tool_wraps_non_mapping_tool_output() -> None:
    ctx = _ToolContext(["raw-output"])

    result = call_tool(ctx, "legacy")

    assert result["status"] == "ok"
    assert result["value"] == "raw-output"
    assert result["_event"]["status"] == "ok"


def test_agent_tool_errors_are_returned_to_the_model() -> None:
    def failing() -> dict[str, Any]:
        raise PolicyViolation("outside the repository")

    tool = StructuredTool.from_function(
        func=failing,
        name="failing_tool",
        description="always fails",
    )

    result = _safe_tool(tool).invoke({})

    assert result["status"] == "error"
    assert result["tool"] == "failing_tool"
    assert "PolicyViolation" in result["reason"]


class _SequenceModel:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls = 0

    def invoke(self, _messages: Any) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(content=self.outputs.pop(0))


def _consensus_context(tmp_path: Path, model: _SequenceModel) -> SimpleNamespace:
    ledger = EvidenceLedger("WT-PHASE4", LayerMode.FIXTURE)
    events: list[dict[str, Any]] = []

    def emit(node: str, message: str, **payload: Any) -> None:
        events.append({"node": node, "message": message, **payload})

    return SimpleNamespace(
        run_id="WT-PHASE4",
        settings=SimpleNamespace(max_experiments=1, debate_quorum=1),
        modes=SimpleNamespace(tools=LayerMode.FIXTURE),
        llm=SimpleNamespace(for_role=lambda _role: model),
        tools=None,
        policy=None,
        artifacts=None,
        ledger=ledger,
        budgets=BudgetTracker(limits={"experiments": 1}),
        repo_root=tmp_path,
        events=events,
        emit=emit,
        metric=lambda *_args, **_kwargs: None,
    )


def test_consensus_retries_after_a_schema_failure(
    monkeypatch: Any, tmp_path: Path
) -> None:
    model = _SequenceModel(
        [
            "this is not JSON",
            '{"status": "UNRESOLVED", "next_action": "HUMAN_REVIEW"}',
        ]
    )
    ctx = _consensus_context(tmp_path, model)
    monkeypatch.setattr(
        "app.nodes.debate.consensus.consensus_user",
        lambda **_kwargs: "consensus prompt",
    )

    # One valid opinion satisfies the debate quorum, so the model is consulted.
    opinions = [
        {
            "agent_id": "gpu_specialist",
            "round_number": 1,
            "hypotheses": [{"hypothesis_id": "H-1", "claim": "claim", "confidence": 0.5}],
        }
    ]
    result = consensus_round(
        {"debate_round": 2, "opinions": opinions, "critiques": [], "critique_responses": []},
        Runtime(context=ctx),  # type: ignore[arg-type]
    )

    assert model.calls == 2
    assert result["consensus_status"] == "UNRESOLVED"
    assert result.get("errors", []) == []
    assert any("retrying once" in event["message"] for event in ctx.events)


def _classify_context(tmp_path: Path) -> SimpleNamespace:
    mode = LayerMode.FIXTURE
    return SimpleNamespace(
        run_id="WT-CUDA-CLASSIFY",
        settings=SimpleNamespace(sie_model_classifier="test-classifier"),
        modes=SimpleNamespace(tools=mode),
        sie=SimpleNamespace(
            mode=mode,
            extract=lambda *_args, **_kwargs: [
                {"classifications": [{"label": "UNKNOWN", "score": 0.1}]}
            ],
        ),
        ledger=EvidenceLedger("WT-CUDA-CLASSIFY", mode),
        repo_root=tmp_path,
        emitted=[],
        emit=lambda node, message, **payload: None,
    )


def test_classify_routes_cuda_only_repo_past_unknown(
    monkeypatch: Any, tmp_path: Path
) -> None:
    ctx = _classify_context(tmp_path)
    monkeypatch.setattr(
        "app.nodes.classify.detect_cuda_target",
        lambda *_args, **_kwargs: "csrc/kernel.cu",
    )

    result = classify_incident(
        {"incident_text": "kernel is slow", "extracted_fields": {}},
        Runtime(context=ctx),  # type: ignore[arg-type]
    )

    decision = result["specialist_decision"]
    assert decision["incident_type"] == "THROUGHPUT_REGRESSION"
    assert decision["needs_human"] is False
    assert ctx.ledger.by_key("sie.classification")["detail"]["cuda_fallback"] is True


class _DiagnosticsTools:
    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.calls: list[str] = []

    def invoke(self, name: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(name)
        if name == "inspect_git_history":
            return {"status": "ok", "head": "abc", "commits": []}
        if name == "inspect_existing_script":
            path = str(kwargs.get("path"))
            target = self.repo / path
            if target.is_file():
                return {"status": "ok", "path": path, "content": target.read_text(encoding="utf-8")}
            return {"status": "unavailable", "reason": "missing"}
        return {"status": "unavailable"}


def test_source_inspection_reads_a_cuda_candidate(tmp_path: Path) -> None:
    source = tmp_path / "csrc" / "kernel.cu"
    source.parent.mkdir()
    source.write_text("__global__ void k() {}", encoding="utf-8")
    tools = _DiagnosticsTools(tmp_path)
    ctx = SimpleNamespace(
        settings=SimpleNamespace(max_tool_attempts=1),
        modes=SimpleNamespace(tools=LayerMode.LIVE),
        tools=tools,
        ledger=EvidenceLedger("WT-CUDA-SOURCE", LayerMode.LIVE),
        repo_root=tmp_path,
        emit=lambda *_args, **_kwargs: None,
    )

    result = source_inspection(
        {
            "routing_decision": {"branches": ["SOURCE_INSPECTION"]},
            "existing_script_paths": ["csrc/kernel.cu"],
        },
        Runtime(context=ctx),  # type: ignore[arg-type]
    )

    assert "csrc/kernel.cu" in result["code_context"]["files"]
    assert "inspect_existing_script" in tools.calls


def test_ledger_parallel_adds_get_unique_ids(tmp_path: Path) -> None:
    ledger = EvidenceLedger("WT-PARALLEL", LayerMode.FIXTURE)

    def add(index: int) -> None:
        ledger.add(
            key=f"observation.{index}",
            source="parallel",
            kind="gpu",
            summary=str(index),
            weight_class="measurement",
        )

    threads = [threading.Thread(target=add, args=(index,)) for index in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    items = ledger.all()
    assert len(items) == 40
    assert len({item["evidence_id"] for item in items}) == 40


def _retry_context() -> SimpleNamespace:
    events: list[dict[str, Any]] = []

    def emit(node: str, message: str, **payload: Any) -> None:
        events.append({"node": node, "message": message, **payload})

    return SimpleNamespace(
        settings=SimpleNamespace(max_repair_attempts=2),
        emitted=events,
        emit=emit,
    )


def test_retry_router_stops_when_the_patch_did_not_change() -> None:
    ctx = _retry_context()
    state = {
        "verification_result": {"status": "REJECT", "failure_category": "BUILD_FAILURE"},
        "repair_attempt": 0,
        "candidate_patch": {"diff": "same diff"},
        "retry_context": {"previous_patch": {"diff": "same diff"}},
    }

    assert retry_router(state, Runtime(context=ctx)) == "final_report"  # type: ignore[arg-type]
    assert ctx.emitted[-1]["node"] == "retry_router"


def test_retry_router_allows_a_new_patch() -> None:
    ctx = _retry_context()
    state = {
        "verification_result": {"status": "REJECT", "failure_category": "BUILD_FAILURE"},
        "repair_attempt": 0,
        "candidate_patch": {"diff": "new diff"},
        "retry_context": {"previous_patch": {"diff": "old diff"}},
    }

    assert retry_router(state, Runtime(context=ctx)) == "retry_prepare"  # type: ignore[arg-type]
