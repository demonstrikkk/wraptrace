from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.config.providers import LayerMode, ProviderModes
from app.config.settings import Settings
from app.evidence.artifacts import FileArtifactStore
from app.tools.cuda_runner import (
    compile_cuda,
    detect_cuda_target,
    parse_cuda_stdout,
)
from app.tools.gpu_tools import register_gpu_tools
from app.tools.nsight import parse_ncu_summary, parse_nsys_summary
from app.tools.policy import PathPolicy
from app.tools.registry import ToolDeps, ToolRegistry

ROOT = Path(__file__).resolve().parents[1]


def _deps(
    settings_factory,
    tmp_path: Path,
    *,
    command: str | None = None,
    enabled: bool = False,
    profile_db_path: Path | None = None,
) -> ToolDeps:
    settings: Settings = settings_factory(
        enable_nsight_profiling=enabled,
        profile_db_path=profile_db_path,
    )
    repo = settings.repository_root
    repo.mkdir(parents=True, exist_ok=True)
    return ToolDeps(
        run_id="run-1",
        repo_root=repo,
        fixture_root=settings.fixture_root,
        artifacts=FileArtifactStore(settings.artifact_root),
        policy=PathPolicy(repo),
        modes=ProviderModes(
            sie=LayerMode.LIVE,
            llm=LayerMode.LIVE,
            tools=LayerMode.LIVE,
        ),
        settings=settings,
        training_command=command,
    )


def _registry(deps: ToolDeps) -> ToolRegistry:
    registry = ToolRegistry()
    register_gpu_tools(registry, deps)
    return registry


def test_parse_cuda_explicit_pass() -> None:
    parsed = parse_cuda_stdout(
        "1D Results are correct\n"
        "3D Results are correct\n"
        "CPU average time: 10.0 milliseconds\n"
        "GPU 1D average time: 2.0 milliseconds\n"
        "GPU 3D average time: 4.0 milliseconds\n"
        "Speedup (CPU vs GPU 1D): 5.0x\n"
    )
    assert parsed["status"] == "ok"
    assert parsed["correctness"] == "pass"
    assert parsed["cuda_correct"] is True
    assert parsed["timings"]["cpu_time_ms"] == 10.0
    assert parsed["timings"]["gpu_1d_time_ms"] == 2.0
    assert parsed["timings"]["speedup"] == 5.0


def test_parse_cuda_explicit_failure() -> None:
    parsed = parse_cuda_stdout("1D Results are incorrect\nGPU 1D average time: 2 ms\n")
    assert parsed["status"] == "failed"
    assert parsed["correctness"] == "fail"
    assert parsed["cuda_correct"] is False


def test_parse_cuda_missing_marker_is_not_a_pass() -> None:
    parsed = parse_cuda_stdout("CPU average time: 10 ms\nGPU 1D average time: 2 ms\n")
    assert parsed["correctness"] == "inconclusive"
    assert parsed["cuda_correct"] is None
    assert parsed["status"] == "ok"


def test_parse_cuda_negated_correctness_is_failure() -> None:
    parsed = parse_cuda_stdout("Results are not correct\nGPU 1D average time: 2 ms\n")
    assert parsed["correctness"] == "fail"
    assert parsed["cuda_correct"] is False


def test_parse_cuda_malformed_output_is_unavailable() -> None:
    parsed = parse_cuda_stdout("this is not a benchmark transcript")
    assert parsed["status"] == "unavailable"
    assert parsed["correctness"] == "inconclusive"
    assert parsed["cuda_correct"] is None


def test_find_cuda_target_uses_policy(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    source = repo / "kernel.cu"
    source.write_text("__global__ void k() {}", encoding="utf-8")
    assert detect_cuda_target(repo) == "kernel.cu"
    assert detect_cuda_target(repo, "kernel.cu") == "kernel.cu"
    assert detect_cuda_target(repo, training_command="nvcc kernel.cu -O3") == "kernel.cu"


def test_tracked_cuda_demo_fixture_is_present() -> None:
    fixture_root = ROOT / "fixtures" / "cuda" / "vector_add_3d"
    target = detect_cuda_target(fixture_root)
    assert target == "vector_add_3D.cu"
    assert "Results are" in (fixture_root / str(target)).read_text(encoding="utf-8")


def test_compile_cuda_unavailable_without_nvcc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    source = repo / "kernel.cu"
    source.write_text("__global__ void k() {}", encoding="utf-8")
    monkeypatch.setattr("app.tools.cuda_runner.find_nvcc", lambda *_args: None)
    result = compile_cuda(source, repo_root=repo, output_dir=tmp_path / "out")
    assert result["status"] == "unavailable"
    assert result["measured"] is False


def test_nsys_summary_parser() -> None:
    text = """
Time (%)  Total Time (ns)  Instances  Avg (ns)  Med (ns)  Min (ns)  Max (ns)  StdDev (ns)  Name
---------  ---------------  ---------  --------  --------  --------  --------  ---------  ----
     99.0          2500000         10    250000    240000    200000    300000      10000  kernel
"""
    parsed = parse_nsys_summary(text)
    assert parsed["kernel_time_ns"] == 2_500_000
    assert parsed["kernel_time_ms"] == 2.5
    assert parsed["kernel_count"] == 10


def test_ncu_summary_parser() -> None:
    text = """
Compute (SM) Throughput [%] 42.50
Memory Throughput [%] 18.00
Achieved Occupancy [%] 33.30
Duration 1.25 ms
"""
    parsed = parse_ncu_summary(text)
    assert parsed["sm_throughput_percent"] == 42.5
    assert parsed["dram_throughput_percent"] == 18.0
    assert parsed["occupancy_percent"] == 33.3
    assert parsed["duration_ms"] == 1.25


def test_profiling_disabled_does_not_create_database(
    settings_factory, tmp_path: Path
) -> None:
    deps = _deps(settings_factory, tmp_path, command="python train.py")
    (deps.repo_root / "train.py").write_text("print('ok')", encoding="utf-8")
    registry = _registry(deps)

    result = registry.invoke("run_nsight_profiling", run_id="run-1")
    history = registry.invoke("query_profile_history", run_id="run-1")

    assert result["status"] == "unavailable"
    assert history["status"] == "unavailable"
    assert not deps.settings.profile_db_file.exists()


def test_nsight_unavailable_when_binary_missing(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _deps(
        settings_factory,
        tmp_path,
        command="python train.py",
        enabled=True,
        profile_db_path=tmp_path / "profiles.sqlite3",
    )
    (deps.repo_root / "train.py").write_text("print('ok')", encoding="utf-8")
    monkeypatch.setattr("app.tools.nsight.find_nsight_binary", lambda *_args: None)
    registry = _registry(deps)

    result = registry.invoke("run_nsight_profiling", run_id="run-1")

    assert result["status"] == "unavailable"
    assert result["reason"] == "nsys is not available on this host"
    assert not deps.settings.profile_db_file.exists()


def test_query_history_reports_directory_path(
    settings_factory, tmp_path: Path
) -> None:
    path = tmp_path / "profiles"
    path.mkdir()
    deps = _deps(
        settings_factory,
        tmp_path,
        enabled=True,
        profile_db_path=path,
    )
    result = _registry(deps).invoke("query_profile_history", run_id="run-1")

    assert result["status"] == "unavailable"
    assert "not a file" in result["reason"]


def test_query_history_reports_corrupt_database(
    settings_factory, tmp_path: Path
) -> None:
    path = tmp_path / "profiles.sqlite3"
    path.write_text("not a database", encoding="utf-8")
    deps = _deps(
        settings_factory,
        tmp_path,
        enabled=True,
        profile_db_path=path,
    )
    registry = _registry(deps)

    result = registry.invoke("query_profile_history", run_id="run-1")

    assert result["status"] == "unavailable"
    assert "profile database is unavailable" in result["reason"]


def _fake_cuda(
    monkeypatch: pytest.MonkeyPatch,
    output: str,
    *,
    run_status: str = "ok",
) -> None:
    def fake_compile(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"status": "ok", "binary": "fake-binary", "measured": True}

    def fake_run(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        parsed = parse_cuda_stdout(output)
        parsed["status"] = run_status
        parsed["measured"] = True
        return parsed

    monkeypatch.setattr("app.tools.gpu_tools.compile_cuda", fake_compile)
    monkeypatch.setattr("app.tools.gpu_tools.run_cuda_binary", fake_run)


def _cuda_deps(settings_factory, tmp_path: Path, *, enabled: bool = False) -> ToolDeps:
    deps = _deps(
        settings_factory,
        tmp_path,
        command="kernel.cu",
        enabled=enabled,
        profile_db_path=tmp_path / "profiles.sqlite3",
    )
    (deps.repo_root / "kernel.cu").write_text(
        "__global__ void k() {}", encoding="utf-8"
    )
    return deps


def test_cuda_benchmark_without_marker_is_inconclusive(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_cuda(
        monkeypatch,
        "CPU average time: 10 ms\nGPU 1D average time: 2 ms\n",
    )
    deps = _cuda_deps(settings_factory, tmp_path)
    result = _registry(deps).invoke("run_training_benchmark", run_id="run-1")

    assert result["status"] == "inconclusive"
    assert result["cuda_correct"] is None
    assert result["correctness"] == "inconclusive"


def test_cuda_benchmark_explicit_failure(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_cuda(monkeypatch, "1D Results are incorrect\nGPU 1D average time: 2 ms\n")
    deps = _cuda_deps(settings_factory, tmp_path)
    result = _registry(deps).invoke("run_training_benchmark", run_id="run-1")

    assert result["status"] == "failed"
    assert result["cuda_correct"] is False


def test_cuda_benchmark_records_profile_when_enabled(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_cuda(
        monkeypatch,
        "1D Results are correct\n"
        "3D Results are correct\n"
        "CPU average time: 10 ms\n"
        "GPU 1D average time: 2 ms\n"
        "GPU 3D average time: 3 ms\n"
        "Speedup (CPU vs GPU 1D): 5x\n",
    )
    deps = _cuda_deps(settings_factory, tmp_path, enabled=True)
    registry = _registry(deps)

    result = registry.invoke("run_training_benchmark", run_id="run-1")
    history = registry.invoke("query_profile_history", run_id="run-1")

    assert result["status"] == "ok"
    assert result["cuda_correct"] is True
    assert deps.settings.profile_db_file.is_file()
    assert history["status"] == "ok"
    assert history["profiles"][0]["source"] == "cuda"
