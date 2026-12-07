"""Verifier contracts.

The verifier is the only component allowed to say PASS. These tests pin the
matrix: live evidence can pass, recorded evidence cannot, and a hard failure is
a REJECT in either mode.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.config.providers import LayerMode
from app.graph.context import RunContext
from app.models.schemas import GateResult
from app.runtime import RunRequest, build_context
from app.verification.verifier import (
    build_gate,
    correctness_gate,
    decide,
    performance_gate,
    quality_gate,
    run_verification,
)
from tests.helpers import FIXTURES, make_fixture_repo


def _context(
    settings_factory,
    repo: Path,
    *,
    tools: str = "fixture",
    fixture_root: Path = FIXTURES,
) -> RunContext:
    settings = settings_factory(
        repository_root=repo,
        artifact_root=repo.parent / "artifacts",
        fixture_root=fixture_root,
        warptrace_tools=tools,
        approval_required=False,
    )
    request = RunRequest(
        run_id="WT-001",
        incident_text="throughput dropped after a configuration commit",
        repo_root=repo,
        existing_script_paths=["train.py"],
        training_command="python train.py --config configs/train.yaml",
    )
    return build_context(settings, request)


def _gate(
    name: str,
    *,
    passed: bool = True,
    mode: str = "live",
    noisy: bool = False,
    mandatory: bool = True,
) -> GateResult:
    return GateResult(
        gate=name,
        passed=passed,
        source_mode=mode,
        mandatory=mandatory,
        metrics={"noisy": True} if noisy else {},
    )


# ---------------------------------------------------------------------------
# The decision matrix
# ---------------------------------------------------------------------------


def test_all_live_gates_pass() -> None:
    assert decide([_gate("build"), _gate("correctness")]) == ("PASS", False)


def test_a_fixture_gate_blocks_pass() -> None:
    verdict, blocked = decide([_gate("build"), _gate("performance", mode="fixture")])
    assert verdict == "INCONCLUSIVE"
    assert blocked is True


def test_a_hard_failure_is_rejected() -> None:
    assert decide([_gate("build", passed=False)]) == ("REJECT", False)


def test_a_hard_failure_wins_over_fixture_provenance() -> None:
    verdict, blocked = decide([_gate("build", passed=False, mode="fixture")])
    assert verdict == "REJECT"
    assert blocked is False


def test_noise_is_inconclusive_not_a_pass() -> None:
    verdict, blocked = decide([_gate("performance", passed=False, noisy=True)])
    assert verdict == "INCONCLUSIVE"
    assert blocked is False


def test_non_mandatory_fixture_evidence_does_not_block() -> None:
    assert decide([_gate("diagnostic", mode="fixture", mandatory=False)]) == ("PASS", False)


# ---------------------------------------------------------------------------
# Individual gates
# ---------------------------------------------------------------------------


def test_performance_gate_requires_improvement_beyond_the_noise_band(
    settings_factory, tmp_path: Path
) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)

    baseline = {"samples_per_second": 1000.0}
    current = {"samples_per_second": 1000.0}

    assert performance_gate(ctx, {"samples_per_second": 1100.0}, baseline, current, LayerMode.LIVE).passed

    noisy = performance_gate(ctx, {"samples_per_second": 1030.0}, baseline, current, LayerMode.LIVE)
    assert noisy.passed is False
    assert noisy.metrics["noisy"] is True

    regression = performance_gate(ctx, {"samples_per_second": 900.0}, baseline, current, LayerMode.LIVE)
    assert regression.passed is False
    assert regression.metrics["noisy"] is False


def test_performance_gate_rejects_missing_measurements(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    gate = performance_gate(
        ctx, None, {"samples_per_second": 1.0}, {"samples_per_second": 1.0}, LayerMode.LIVE
    )
    assert gate.passed is False


def test_quality_gate_allows_only_the_configured_tolerance(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    baseline = {"val_accuracy": 0.60, "val_loss": 1.80}

    assert quality_gate(ctx, {"val_accuracy": 0.59, "val_loss": 1.81}, baseline, LayerMode.LIVE).passed
    assert not quality_gate(ctx, {"val_accuracy": 0.57, "val_loss": 1.80}, baseline, LayerMode.LIVE).passed
    assert not quality_gate(ctx, {"val_accuracy": 0.60, "val_loss": 1.83}, baseline, LayerMode.LIVE).passed


def test_build_gate_rejects_a_missing_config(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    broken = tmp_path / "broken"
    (broken / "configs").mkdir(parents=True)
    (broken / "train.py").write_text("print('train')\n", encoding="utf-8")

    gate = build_gate(ctx, broken)
    assert gate.passed is False
    assert "missing" in gate.detail


def test_build_gate_rejects_a_syntax_error(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    broken = tmp_path / "broken"
    (broken / "configs").mkdir(parents=True)
    (broken / "configs" / "train.yaml").write_text("batch_size: 64\n", encoding="utf-8")
    (broken / "train.py").write_text("def broken(:\n", encoding="utf-8")

    gate = build_gate(ctx, broken)
    assert gate.passed is False
    assert "SyntaxError" in gate.detail or "invalid syntax" in gate.detail


def test_correctness_gate_reads_recorded_metrics_with_fixture_provenance(
    settings_factory, tmp_path: Path
) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    baseline = json.loads((FIXTURES / "runs" / "WT-001" / "baseline_metrics.json").read_text())

    gate, patched = correctness_gate(ctx, repo, baseline)

    assert gate.passed is True
    assert gate.source_mode == "fixture"
    assert patched is not None


def test_correctness_gate_fails_on_a_non_finite_loss(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    fixture_root = tmp_path / "fixtures"
    run_dir = fixture_root / "runs" / "WT-001"
    run_dir.mkdir(parents=True)
    (run_dir / "verify.json").write_text(
        json.dumps({"loss": [1.0, float("nan")], "grad_norm": [1.0], "val_loss": 1.0, "val_accuracy": 0.5}),
        encoding="utf-8",
    )
    ctx = _context(settings_factory, repo, fixture_root=fixture_root)

    gate, _ = correctness_gate(ctx, repo, {"loss": [1.0]})
    assert gate.passed is False
    assert "finite=False" in gate.detail


# ---------------------------------------------------------------------------
# End-to-end verdict
# ---------------------------------------------------------------------------


def test_fixture_verification_is_inconclusive_but_all_gates_pass(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    benchmark = json.loads((FIXTURES / "runs" / "WT-001" / "benchmark.json").read_text())

    result = run_verification(ctx, repo, {"reproduction_result": {"metrics": benchmark["metrics"]}})

    assert result.status == "INCONCLUSIVE"
    assert result.blocked_by_fixture is True
    assert all(gate.passed for gate in result.gates)
    assert [gate.gate for gate in result.gates] == ["build", "correctness", "quality", "performance"]


def test_a_bad_recorded_measurement_is_rejected_not_inconclusive(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    fixture_root = tmp_path / "fixtures"
    run_dir = fixture_root / "runs" / "WT-001"
    run_dir.mkdir(parents=True)
    baseline = json.loads((FIXTURES / "runs" / "WT-001" / "baseline_metrics.json").read_text())
    (run_dir / "verify.json").write_text(
        json.dumps(
            {
                **baseline,
                "samples_per_second": 100.0,
            }
        ),
        encoding="utf-8",
    )
    ctx = _context(settings_factory, repo, fixture_root=fixture_root)

    result = run_verification(
        ctx,
        repo,
        {"reproduction_result": {"metrics": {"samples_per_second": 1000.0}}},
    )

    assert result.status == "REJECT"
    assert result.blocked_by_fixture is False
    assert result.failed_gates == ["performance"]


def test_cuda_self_verified_gates_pass_without_prepatch_baseline(
    settings_factory, tmp_path: Path
) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    patched = {
        "cuda_correct": True,
        "median_step_time_ms": 1.25,
        "samples_per_second": 800.0,
        "val_accuracy": 1.0,
        "val_loss": 0.0,
    }
    pre = (patched, LayerMode.LIVE, "1 CUDA binary trial(s) after 1 warm-up run(s)", None)
    corr_gate, _ = correctness_gate(ctx, repo, baseline=None, precomputed=pre)
    assert corr_gate.passed is True

    qual_gate = quality_gate(ctx, patched, baseline=None, mode=LayerMode.LIVE)
    assert qual_gate.passed is True

    perf_gate = performance_gate(
        ctx, patched, baseline=None, current={}, mode=LayerMode.LIVE, patched_trials=[patched]
    )
    assert perf_gate.passed is True


def test_cuda_patch_contract_and_repair_instruction(settings_factory, tmp_path: Path) -> None:
    from types import SimpleNamespace

    from app.nodes.verify import retry_prepare
    from app.prompts import patch_user

    cuda_prompt = patch_user(
        state={
            "incident_id": "WT-CU-1",
            "incident_text": "Optimize main.cu",
            "code_context": {"files": {"main.cu": "__global__ void k() {}"}},
            "log_summary": {},
        },
        consensus={"status": "CONSENSUS", "next_action": "PROPOSE_PATCH", "agreed_diagnosis": "add main"},
        observations=[],
    )
    assert "CUDA VERIFICATION HARNESS CONTRACT" in cuda_prompt
    assert "Results are CORRECT" in cuda_prompt
    assert "GPU average time:" in cuda_prompt

    py_prompt = patch_user(
        state={
            "incident_id": "WT-PY-1",
            "incident_text": "Fix train.py",
            "code_context": {"files": {"train.py": "print('hi')"}},
            "log_summary": {},
        },
        consensus={"status": "CONSENSUS", "next_action": "PROPOSE_PATCH", "agreed_diagnosis": "tune"},
        observations=[],
    )
    assert "CUDA VERIFICATION HARNESS CONTRACT" not in py_prompt

    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, repo)
    retry = retry_prepare(
        {
            "repair_attempt": 0,
            "verification_result": {
                "failure_category": "CORRECTNESS_FAILURE",
                "gates": [
                    {
                        "gate": "correctness",
                        "mandatory": True,
                        "passed": False,
                        "detail": "CUDA warm-up failed: the CUDA transcript had no correctness marker or timing values",
                    }
                ],
                "failure_evidence_ids": ["VERIFY-003"],
            },
            "candidate_patch": {"diff": "--- a/main.cu\n+++ b/main.cu\n"},
        },
        SimpleNamespace(context=ctx),
    )
    instruction = retry["retry_context"]["instruction"]
    assert "Results are CORRECT" in instruction
    assert "GPU average time:" in instruction
