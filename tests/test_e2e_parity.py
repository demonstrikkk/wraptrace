"""One pipeline, two tool modes.

This is the parity proof the project exists to make: the fixture run and the
live-tool run traverse the same graph, produce the same consensus and the same
patch, and differ only in the provenance of the measurements — which is exactly
what decides PASS versus INCONCLUSIVE.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.runtime import RunRequest, build_runtime, initial_state, run_config
from tests.helpers import FIXTURES, incident_payload, make_fixture_repo

pytestmark = pytest.mark.slow

_CORE_EVIDENCE_KEYS = {
    "repo.metadata",
    "gpu.telemetry",
    "gpu.profile",
    "repro.benchmark",
    "repro.baseline",
    "training.metrics",
    "training.nan_scan",
    "training.validation",
    "code.git_history",
    "code.diff",
    "code.config",
    "experiment.num_workers_4",
    "patch.applied",
    "verify.build",
    "verify.correctness",
    "verify.quality",
    "verify.performance",
    "log.files",
    "log.bursts",
    "log.groups",
    "log.history",
}

# Nodes the demo incident must actually execute, not merely contain in the
# compiled graph. The branch tests cover the paths this incident does not take.
_EXPECTED_NODES = {
    "intake",
    "preprocess_logs",
    "extract_incident",
    "classify_incident",
    "plan_gate",
    "route_incident",
    "retrieve_history",
    "reproduce_incident",
    "gpu_diagnostics",
    "training_diagnostics",
    "source_inspection",
    "analyze_logs",
    "debate_entry",
    "gpu_specialist",
    "ml_specialist",
    "code_specialist",
    "aggregate_opinions",
    "cross_agent_critique",
    "specialist_response",
    "increment_round",
    "consensus_round",
    "run_experiment",
    "debate_exit",
    "delegate_specialists",
    "recommend",
    "patch_proposal",
    "apply_patch",
    "verify",
    "approval_gate",
    "promote_patch",
    "final_report",
}


def _run(settings_factory, payload: dict, repo: Path, tmp_path: Path, tools: str):
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / f"artifacts-{tools}",
        fixture_root=FIXTURES,
        warptrace_tools=tools,
        approval_required=False,
        enable_nsight_profiling=False,
        verification_seed_count=2,
    )
    request = RunRequest.from_incident(payload, settings)
    graph, context = build_runtime(settings, request, checkpointer=InMemorySaver())
    result = graph.invoke(
        initial_state(request),
        config=run_config(request.run_id),
        context=context,
    )
    return result, context


def test_fixture_and_live_tools_share_the_same_pipeline(settings_factory, tmp_path: Path) -> None:
    repo_fixture, base_f, target_f = make_fixture_repo(tmp_path / "repo-fixture")
    repo_live, base_l, target_l = make_fixture_repo(tmp_path / "repo-live")

    payload_fixture = incident_payload()
    payload_fixture.update(
        repo_root=str(repo_fixture),
        base_sha=base_f,
        target_sha=target_f,
        incident_id="WT-001",
    )
    payload_live = incident_payload()
    payload_live.update(
        repo_root=str(repo_live),
        base_sha=base_l,
        target_sha=target_l,
        incident_id="WT-001",
    )

    fixture_result, fixture_context = _run(
        settings_factory, payload_fixture, repo_fixture, tmp_path, "fixture"
    )
    live_result, live_context = _run(settings_factory, payload_live, repo_live, tmp_path, "live")

    fixture_report = fixture_result["final_report"]
    live_report = live_result["final_report"]

    # Same investigation, same conclusion, same repair.
    for report in (fixture_report, live_report):
        assert report["diagnosis"]["consensus_status"] == "QUALIFIED_CONSENSUS"
        assert report["patch"]["changed_existing_files"] == ["configs/train.yaml"]
        assert report["patch"]["applied"] is True
        assert report["patch"]["approval"] == "APPROVED"
        assert report["patch"]["promoted_to_repo"] is True
        assert report["profiling"]["comparison"]
        assert [gate["gate"] for gate in report["verification"]["gates"]] == [
            "build",
            "correctness",
            "quality",
            "performance",
        ]
        assert all(gate["passed"] for gate in report["verification"]["gates"])
        assert len(report["hypotheses"]) == 9
        assert len(report["experiments"]) == 1
        assert report["log_intelligence"]["provided"] is True
        assert report["log_intelligence"]["group_statistics"]["group_count"] > 0
        assert report["log_intelligence"]["artifact"].endswith("log_analysis.json")
        assert report["historical_intelligence"]["matches"]

    assert fixture_report["experiments"][0]["metrics"]["samples_per_second"] == pytest.approx(
        live_report["experiments"][0]["metrics"]["samples_per_second"]
    )

    # The experiment record must be reproducible: artifact, generated config and
    # the exact command for a live run; the fixture record names its recording.
    fixture_experiment = fixture_report["experiments"][0]
    live_experiment = live_report["experiments"][0]
    assert fixture_experiment["artifact_path"] == "WT-001/experiment_num_workers_4.json"
    assert fixture_experiment["source_mode"] == "fixture"
    assert live_experiment["source_mode"] == "live"
    assert live_experiment["artifact_path"]
    assert live_experiment["config_path"]
    assert live_experiment["command"][1] == "train.py"
    assert live_experiment["exit_code"] == 0

    # Provenance is the only difference that matters.
    assert fixture_report["layer_modes"] == {
        "run_mode": "fixture",
        "sie": "fixture",
        "llm": "fixture",
        "tools": "fixture",
    }
    assert live_report["layer_modes"] == {
        "run_mode": "mixed",
        "sie": "fixture",
        "llm": "fixture",
        "tools": "live",
    }
    assert fixture_report["verification"]["status"] == "INCONCLUSIVE"
    assert fixture_report["verification"]["blocked_by_fixture"] is True
    assert fixture_report["status"] == "inconclusive"
    assert {gate["source_mode"] for gate in fixture_report["verification"]["gates"]} == {
        "live",
        "fixture",
    }

    assert live_report["verification"]["status"] == "PASS"
    assert live_report["verification"]["blocked_by_fixture"] is False
    assert live_report["status"] == "completed"
    assert {gate["source_mode"] for gate in live_report["verification"]["gates"]} == {"live"}

    fixture_keys = {item["key"] for item in fixture_report["evidence"] if item["key"]}
    live_keys = {item["key"] for item in live_report["evidence"] if item["key"]}
    assert _CORE_EVIDENCE_KEYS <= fixture_keys
    assert _CORE_EVIDENCE_KEYS <= live_keys

    # The live run must have measured the repository, not degraded to
    # "unavailable" because a metrics file was missing from the temp checkout.
    for report in (fixture_report, live_report):
        metrics = next(item for item in report["evidence"] if item["key"] == "training.metrics")
        assert "unavailable" not in metrics["summary"].lower()

    assert fixture_context.budgets.used["experiments"] == 1
    assert live_context.budgets.used["experiments"] == 1
    assert live_context.budgets.used["specialist_calls"] == fixture_context.budgets.used["specialist_calls"]

    # The diagram is only honest if these nodes ran, not merely if they exist.
    fixture_nodes = {event["node"] for event in fixture_context.emitted_events}
    live_nodes = {event["node"] for event in live_context.emitted_events}
    assert _EXPECTED_NODES <= fixture_nodes
    assert _EXPECTED_NODES <= live_nodes

    # Round two is two real model turns per agent, and both are persisted.
    for result, context in (
        (fixture_result, fixture_context),
        (live_result, live_context),
    ):
        assert len(result["critiques"]) == 6
        assert len(result["critique_responses"]) == 6
        assert all(critique["evidence_ids"] for critique in result["critiques"])
        assert {response["response"] for response in result["critique_responses"]} <= {
            "ACCEPT",
            "REJECT",
            "PARTIAL",
        }

        assert context.manifest_path is not None
        manifest = json.loads(
            Path(context.artifacts.path_for(context.manifest_path)).read_text(encoding="utf-8")
        )
        assert "cross_agent_critique" in {node.rsplit(":", 1)[-1] for node in manifest["graph_nodes"]}
        assert "specialist_response" in {node.rsplit(":", 1)[-1] for node in manifest["graph_nodes"]}
        assert manifest["config"]["mcp"]["server"] is None

        assert context.event_log is not None
        events = context.event_log.read()
        assert events
        assert {"cross_agent_critique", "specialist_response"} <= {event["node"] for event in events}
        assert Path(context.artifacts.path_for(f"{context.run_id}/metrics.json")).is_file()
