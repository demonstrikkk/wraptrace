"""Tests for Nsight (nsys/ncu) parsing, SQL profile storage, and copy->verify->approve->promote."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

from langgraph.runtime import Runtime

from app.config.providers import LayerMode, ProviderModes
from app.evidence.artifacts import FileArtifactStore
from app.evidence.ledger import EvidenceLedger
from app.evidence.profile_db import ProfileDatabase, compute_profile_comparison
from app.graph.context import BudgetTracker, RunContext
from app.nodes.apply import apply_patch, promote_patch
from app.nodes.approval import after_approval, approval_gate
from app.nodes.verify import retry_router
from app.tools.cuda_runner import (
    compile_cuda_source,
    detect_cuda_target,
    find_nvcc,
    parse_cuda_stdout,
    run_cuda_binary,
)
from app.tools.nsight import parse_ncu_csv, parse_nsys_stats_csv, parse_nsys_text_summary, run_ncu, run_nsys
from app.tools.policy import PathPolicy
from app.tools.registry import ToolRegistry
from app.verification.verifier import run_verification


def _make_non_git_repo(root: Path) -> Path:
    (root / "csrc").mkdir(parents=True, exist_ok=True)
    (root / "csrc" / "kernel.cu").write_text("int solve(int x) {\n  return x + 1;\n}\n", encoding="utf-8")
    return root


def _make_git_repo(root: Path) -> Path:
    _make_non_git_repo(root)
    subprocess.run(["git", "init"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
    subprocess.run(["git", "add", "."], cwd=str(root), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), check=True, capture_output=True)
    return root


def _ctx(settings_factory, repo: Path, tmp_path: Path) -> RunContext:
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        profile_db_path=tmp_path / "artifacts" / "profiles.sqlite3",
        approval_required=False,
    )
    settings.ensure_dirs()
    return RunContext(
        run_id="WT-NSIGHT-001",
        settings=settings,
        modes=ProviderModes(sie=LayerMode.FIXTURE, llm=LayerMode.FIXTURE, tools=LayerMode.LIVE),
        sie=None,  # type: ignore[arg-type]
        llm=None,  # type: ignore[arg-type]
        tools=ToolRegistry(),
        policy=PathPolicy(repo),
        artifacts=FileArtifactStore(tmp_path / "artifacts"),
        ledger=EvidenceLedger("WT-NSIGHT-001", LayerMode.FIXTURE),
        budgets=BudgetTracker(limits={"experiments": 1}),
        repo_root=repo,
    )


def test_parse_nsys_outputs() -> None:
    csv_text = (
        "Time (%),Total Time (ns),Instances,Avg (ns),Med (ns),Min (ns),Max (ns),StdDev (ns),Name\n"
        "80.0,4000000,10,400000.0,400000.0,390000.0,410000.0,5000.0,ms_deform_attn_kernel\n"
        "20.0,1000000,5,200000.0,200000.0,190000.0,210000.0,2000.0,softmax_kernel\n"
    )
    parsed_csv = parse_nsys_stats_csv(csv_text)
    assert parsed_csv["kernel_count"] == 2
    assert parsed_csv["total_kernel_time_ms"] == 5.0
    assert parsed_csv["top_kernels"][0]["name"] == "ms_deform_attn_kernel"

    stdout_text = (
        " Time (%)  Total Time (ns)  Instances  Avg (ns)  Med (ns)  Min (ns)  Max (ns)  StdDev (ns)  Name\n"
        "   75.0      3,000,000        4       750,000   750,000   700,000   800,000   10,000      my_cuda_kernel\n"
    )
    parsed_txt = parse_nsys_text_summary(stdout_text)
    assert parsed_txt["kernel_count"] == 1
    assert parsed_txt["total_kernel_time_ms"] == 3.0
    assert parsed_txt["top_kernels"][0]["name"] == "my_cuda_kernel"


def test_parse_ncu_csv() -> None:
    ncu_csv = (
        "==PROF== Connected to process\n"
        '"ID","Kernel Name","Metric Name","Metric Value"\n'
        '"0","ms_deform_attn_kernel","Compute (SM) Throughput","42.5%"\n'
        '"0","ms_deform_attn_kernel","Memory Throughput","61.0%"\n'
        '"0","ms_deform_attn_kernel","Achieved Occupancy","50.0%"\n'
    )
    parsed = parse_ncu_csv(ncu_csv)
    assert parsed["kernel_count"] == 1
    assert parsed["avg_sm_throughput_pct"] == 42.5
    assert parsed["avg_dram_throughput_pct"] == 61.0
    assert parsed["avg_occupancy_pct"] == 50.0


def test_nsight_runners_report_unavailable_when_missing(settings_factory, tmp_path: Path) -> None:
    repo = _make_non_git_repo(tmp_path / "repo")
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        nsys_path="",
        ncu_path="",
    )
    artifacts = FileArtifactStore(tmp_path / "artifacts")
    policy = PathPolicy(repo)

    nsys_res = run_nsys(
        run_id="WT-001",
        phase="current",
        cwd=repo,
        command=None,
        policy=policy,
        artifacts=artifacts,
        settings=settings,
        mode=LayerMode.LIVE,
    )
    ncu_res = run_ncu(
        run_id="WT-001",
        phase="current",
        cwd=repo,
        command=None,
        policy=policy,
        artifacts=artifacts,
        settings=settings,
        mode=LayerMode.LIVE,
    )
    assert nsys_res["status"] == "unavailable"
    assert ncu_res["status"] == "unavailable"


def test_profile_db_stores_runs_and_computes_improvements(tmp_path: Path) -> None:
    db = ProfileDatabase(tmp_path / "profiles.sqlite3")
    before_metrics = {
        "samples_per_second": 200.0,
        "median_step_time_ms": 50.0,
        "peak_vram_mb": 1000.0,
        "val_loss": 0.5,
        "val_accuracy": 0.7,
    }
    after_metrics = {
        "samples_per_second": 600.0,
        "median_step_time_ms": 16.0,
        "peak_vram_mb": 900.0,
        "val_loss": 0.01,
        "val_accuracy": 0.99,
    }
    before_nsight = {
        "nsys": {"status": "ok", "summary": {"total_kernel_time_ms": 20.0}},
        "ncu": {"status": "ok", "summary": {"avg_sm_throughput_pct": 20.0}},
    }
    after_nsight = {
        "nsys": {"status": "ok", "summary": {"total_kernel_time_ms": 5.0}},
        "ncu": {"status": "ok", "summary": {"avg_sm_throughput_pct": 65.0}},
    }

    p1 = db.record_profile(
        run_id="RUN-1",
        phase="current",
        repo_root="/repo",
        metrics=before_metrics,
        nsys=before_nsight["nsys"],
        ncu=before_nsight["ncu"],
    )
    p2 = db.record_profile(
        run_id="RUN-1",
        phase="patched",
        repo_root="/repo",
        metrics=after_metrics,
        nsys=after_nsight["nsys"],
        ncu=after_nsight["ncu"],
    )
    comparison = compute_profile_comparison(
        before_metrics,
        after_metrics,
        before_nsight=before_nsight,
        after_nsight=after_nsight,
    )
    assert comparison["speedup_x"] == 3.0
    assert comparison["metrics"]["samples_per_second"]["delta_pct"] == 200.0
    assert comparison["metrics"]["samples_per_second"]["improved"] is True
    assert comparison["nsys"]["total_kernel_time_ms"]["delta"] == -15.0
    assert comparison["ncu"]["avg_sm_throughput_pct"]["delta"] == 45.0

    db.record_comparison(
        run_id="RUN-1",
        baseline_profile_id=p1,
        patched_profile_id=p2,
        verdict="PASS",
        comparison=comparison,
    )
    db.mark_promoted(run_id="RUN-1", approved=True, promoted=True, files=["csrc/kernel.cu"], approver="aarav")

    stored = db.get_comparison("RUN-1")
    assert stored is not None
    assert stored["approved"] is True
    assert stored["promoted_to_repo"] is True
    assert stored["promoted_files"] == ["csrc/kernel.cu"]
    assert len(db.latest_profiles(repo_root="/repo")) == 2


def test_copy_verify_approve_then_promote_to_real_repo(settings_factory, tmp_path: Path) -> None:
    repo = _make_git_repo(tmp_path / "repo")
    ctx = _ctx(settings_factory, repo, tmp_path)
    diff = (
        "--- a/csrc/kernel.cu\n"
        "+++ b/csrc/kernel.cu\n"
        "@@ -1,3 +1,3 @@\n"
        " int solve(int x) {\n"
        "-  return x + 1;\n"
        "+  return x + 2;\n"
        " }\n"
    )
    state = {
        "candidate_patch": {
            "diff": diff,
            "changed_existing_files": ["csrc/kernel.cu"],
        },
        "profile_comparison": {"speedup_x": 2.5, "highlights": ["Throughput: 100 -> 250 (+150%)"]},
        "verification_result": {"status": "PASS", "gates": []},
    }

    # 1. Apply to isolated copy first: original repo must remain unchanged.
    applied = apply_patch(state, Runtime(context=ctx))  # type: ignore[arg-type]
    assert applied["applied_patch_ref"]
    assert "return x + 1;" in (repo / "csrc" / "kernel.cu").read_text(encoding="utf-8")
    assert "return x + 2;" in (Path(applied["worktree_id"]) / "csrc" / "kernel.cu").read_text(
        encoding="utf-8"
    )

    # 2. If rejected, real repo stays unchanged.
    rejected_state = {**state, **applied, "approval_status": "REJECTED"}
    assert after_approval(rejected_state) == "final_report"
    not_promoted = promote_patch(rejected_state, Runtime(context=ctx))  # type: ignore[arg-type]
    assert not_promoted["promoted_to_repo"] is False
    assert "return x + 1;" in (repo / "csrc" / "kernel.cu").read_text(encoding="utf-8")

    # 3. After approval, promote_patch writes into the real repository.
    approved = approval_gate(rejected_state, Runtime(context=ctx))  # type: ignore[arg-type]
    assert approved["approval_status"] == "APPROVED"
    assert approved["approval_request"]["comparison"]["speedup_x"] == 2.5
    assert after_approval({**rejected_state, **approved}) == "promote_patch"

    promoted = promote_patch({**rejected_state, **approved}, Runtime(context=ctx))  # type: ignore[arg-type]
    assert promoted["promoted_to_repo"] is True
    assert "return x + 2;" in (repo / "csrc" / "kernel.cu").read_text(encoding="utf-8")


def test_retry_router_routes_verified_patch_to_approval_gate() -> None:
    runtime = SimpleNamespace(context=SimpleNamespace(settings=SimpleNamespace(max_repair_attempts=2), emit=lambda *a, **k: None))
    assert (
        retry_router(
            {
                "verification_result": {"status": "PASS"},
                "candidate_patch": {"diff": "--- a/x\n+++ b/x\n"},
            },
            runtime,  # type: ignore[arg-type]
        )
        == "approval_gate"
    )
    assert (
        retry_router(
            {
                "verification_result": {"status": "INCONCLUSIVE"},
                "candidate_patch": {"diff": "--- a/x\n+++ b/x\n"},
            },
            runtime,  # type: ignore[arg-type]
        )
        == "approval_gate"
    )


def test_cuda_target_detection_and_stdout_parsing(tmp_path: Path) -> None:
    repo = _make_non_git_repo(tmp_path / "repo")
    assert detect_cuda_target(repo) == "csrc/kernel.cu"
    assert detect_cuda_target(repo, training_command="nvcc csrc/kernel.cu -O3") == "csrc/kernel.cu"

    py_repo = tmp_path / "py_repo"
    (py_repo / "configs").mkdir(parents=True)
    (py_repo / "train.py").write_text("print(1)\n", encoding="utf-8")
    (py_repo / "configs" / "train.yaml").write_text("batch_size: 64\n", encoding="utf-8")
    assert detect_cuda_target(py_repo) is None

    parsed = parse_cuda_stdout(
        "CPU average time: 12.50 ms\n"
        "GPU 1D average time: 0.400 ms\n"
        "GPU 3D average time: 0.250 ms\n"
        "3D Results are correct\n"
    )
    assert parsed["cuda_correct"] is True
    assert parsed["median_step_time_ms"] == 0.325
    assert parsed["samples_per_second"] > 3000.0
    assert parsed["val_accuracy"] == 1.0

    failed = parse_cuda_stdout("GPU time: 1.0 ms\n3D Results are incorrect\n")
    assert failed["cuda_correct"] is False
    assert failed["val_accuracy"] == 0.0


def test_real_nvcc_compile_run_and_verify_if_available(settings_factory, tmp_path: Path) -> None:
    import pytest

    if not find_nvcc():
        pytest.skip("nvcc is not installed on this host")

    repo = tmp_path / "cuda_repo"
    repo.mkdir()
    cu = repo / "bench.cu"
    cu.write_text(
        "#include <stdio.h>\n"
        "#include <cuda_runtime.h>\n"
        "__global__ void add1(int *x) { int i = threadIdx.x; x[i] += 1; }\n"
        "int main() {\n"
        "  int h[4] = {1, 2, 3, 4}, *d = nullptr;\n"
        "  if (cudaMalloc(&d, 16) != cudaSuccess) return 2;\n"
        "  cudaMemcpy(d, h, 16, cudaMemcpyHostToDevice);\n"
        "  add1<<<1, 4>>>(d);\n"
        "  cudaError_t err = cudaGetLastError();\n"
        "  cudaDeviceSynchronize();\n"
        "  cudaMemcpy(h, d, 16, cudaMemcpyDeviceToHost);\n"
        "  cudaFree(d);\n"
        "  bool ok = (err == cudaSuccess && h[0]==2 && h[3]==5);\n"
        "  printf(\"err=%s h0=%d h3=%d\\nGPU average time: 0.500 ms\\nResults are %s\\n\", cudaGetErrorString(err), h[0], h[3], ok ? \"correct\" : \"incorrect\");\n"
        "  return ok ? 0 : 1;\n"
        "}\n",
        encoding="utf-8",
    )

    out_bin = tmp_path / "bin" / ("bench.exe" if __import__("sys").platform == "win32" else "bench")
    compiled = compile_cuda_source("bench.cu", out_bin, cwd=repo)
    assert compiled["ok"] is True, compiled

    ran = run_cuda_binary(out_bin, cwd=repo)
    assert ran["status"] == "ok", ran
    assert ran["metrics"]["cuda_correct"] is True
    assert ran["metrics"]["samples_per_second"] == 2000.0

    # Simulate an optimized version twice as fast and verify the 4 deterministic gates pass.
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / "bench.cu").write_text(
        cu.read_text(encoding="utf-8").replace("0.500 ms", "0.200 ms"),
        encoding="utf-8",
    )
    ctx = _ctx(settings_factory, repo, tmp_path)
    result = run_verification(
        ctx,
        worktree,
        {
            "training_command": "bench.cu",
            "reproduction_result": {"metrics": ran["metrics"]},
        },
    )
    assert result.status == "PASS", result
    assert all(g.passed for g in result.gates), result.gates


def test_profile_database_migrates_legacy_schema(tmp_path: Path) -> None:
    import json
    import sqlite3

    db_path = tmp_path / "legacy_profiles.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE run_profiles (
            profile_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            phase TEXT NOT NULL,
            repo_root TEXT NOT NULL,
            target_sha TEXT,
            command TEXT,
            source_mode TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            nsys_status TEXT NOT NULL,
            nsys_summary_json TEXT NOT NULL,
            nsys_artifact_path TEXT,
            ncu_status TEXT NOT NULL,
            ncu_summary_json TEXT NOT NULL,
            ncu_artifact_path TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_run_profiles_run ON run_profiles (run_id, phase);
        CREATE INDEX idx_run_profiles_repo ON run_profiles (repo_root);
        CREATE TABLE run_comparisons (
            run_id TEXT PRIMARY KEY,
            baseline_profile_id TEXT,
            patched_profile_id TEXT,
            verdict TEXT NOT NULL,
            comparison_json TEXT NOT NULL,
            approved INTEGER NOT NULL DEFAULT 0,
            promoted_to_repo INTEGER NOT NULL DEFAULT 0,
            promoted_files_json TEXT NOT NULL DEFAULT '[]',
            approver TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        INSERT INTO run_profiles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "PROF-OLD-1",
            "WT-OLD",
            "current",
            "/repo",
            None,
            "vector_add_3D.cu",
            "live",
            json.dumps({"samples_per_second": 1500.0}),
            "timeout",
            "{}",
            None,
            "failed",
            "{}",
            None,
            "2026-12-01T00:00:00+00:00",
        ),
    )
    conn.execute(
        """
        INSERT INTO run_comparisons VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "WT-OLD",
            "PROF-OLD-1",
            None,
            "PASS",
            json.dumps({"speedup_x": 1.25}),
            1,
            1,
            json.dumps(["vector_add_3D.cu"]),
            "operator",
            "2026-12-01T00:00:00+00:00",
            "2026-12-01T00:01:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    db = ProfileDatabase(db_path)
    migrated = db.profiles_for_run("WT-OLD")
    assert len(migrated) == 1
    assert migrated[0]["metrics"]["samples_per_second"] == 1500.0
    comp = db.get_comparison("WT-OLD")
    assert comp is not None
    assert comp["comparison"]["speedup_x"] == 1.25
    assert comp["promoted_to_repo"] is True
    pid = db.record_profile(run_id="WT-NEW", phase="current", repo_root="/repo", metrics={"samples_per_second": 2000.0})
    assert pid.startswith("PROF-")
    assert len(db.latest_profiles(limit=5)) == 2
