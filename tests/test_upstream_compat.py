"""Compatibility checks for the upstream Phase 1 profiling public API."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.evidence.profile_db import ProfileDatabase, compute_profile_comparison
from app.tools.cuda_runner import detect_cuda_target, parse_cuda_stdout
from app.tools.nsight import (
    parse_ncu_csv,
    parse_nsys_stats_csv,
    parse_nsys_text_summary,
    run_ncu,
    run_nsys,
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


def test_nsight_runners_report_unavailable_when_missing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "csrc").mkdir(parents=True)
    (repo / "csrc" / "kernel.cu").write_text("int solve(int x) { return x; }\n", encoding="utf-8")
    settings = SimpleNamespace(nsys_path="", ncu_path="", nsight_timeout_s=5.0)
    kwargs = {
        "run_id": "WT-001",
        "phase": "current",
        "cwd": repo,
        "command": None,
        "settings": settings,
    }
    assert run_nsys(**kwargs)["status"] == "unavailable"
    assert run_ncu(**kwargs)["status"] == "unavailable"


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
    db.mark_promoted(
        run_id="RUN-1",
        approved=True,
        promoted=True,
        files=["csrc/kernel.cu"],
        approver="aarav",
    )

    stored = db.get_comparison("RUN-1")
    assert stored is not None
    assert stored["approved"] is True
    assert stored["promoted_to_repo"] is True
    assert stored["promoted_files"] == ["csrc/kernel.cu"]
    assert len(db.latest_profiles(repo_root="/repo")) == 2


def test_cuda_target_detection_and_stdout_parsing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "csrc").mkdir(parents=True)
    (repo / "csrc" / "kernel.cu").write_text("int solve(int x) { return x; }\n", encoding="utf-8")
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
