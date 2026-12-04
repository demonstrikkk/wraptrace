"""GPU, profiler and benchmark tools.

Live mode measures the machine it runs on. When no GPU is present the tool
reports ``unavailable`` — it does not invent numbers. Fixture mode replays a
recording and raises if the recording is missing.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config.providers import LayerMode
from app.evidence.profile_db import ProfileDatabase, compare_profiles, normalise_phase
from app.models.errors import FixtureMiss, PolicyViolation
from app.tools.cuda_runner import compile_cuda, detect_cuda_target, run_cuda_binary
from app.tools.nsight import profile_target, resolve_target_argv
from app.tools.registry import ToolDeps, ToolRegistry

GPU_AGENT = "gpu_specialist"
_SMI_FIELDS = "name,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _nvidia_smi() -> dict[str, Any] | None:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None
    try:
        completed = subprocess.run(
            [executable, f"--query-gpu={_SMI_FIELDS}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if completed.returncode != 0 or not completed.stdout.strip():
        return None

    first = completed.stdout.strip().splitlines()[0]
    parts = [part.strip() for part in first.split(",")]
    if len(parts) < 6:
        return None

    def _number(raw: str) -> float | None:
        try:
            return float(raw)
        except ValueError:
            return None

    return {
        "gpu": parts[0],
        "gpu_memory_used_mb": _number(parts[1]),
        "gpu_memory_total_mb": _number(parts[2]),
        "gpu_utilization_percent": _number(parts[3]),
        "temperature_c": _number(parts[4]),
        "power_draw_w": _number(parts[5]),
    }


def _load_fixture(deps: ToolDeps, run_id: str, name: str) -> dict[str, Any]:
    path = deps.fixture_run_file(run_id, name)
    if not path.is_file():
        raise FixtureMiss(f"gpu_tools.{name}", f"run={run_id}", [str(path)])
    return json.loads(path.read_text(encoding="utf-8"))


def _cuda_source(deps: ToolDeps) -> str | None:
    command = (deps.training_command or "").strip()
    if not command:
        return None
    tokens = command.split()
    if tokens and tokens[0].lower().startswith("python"):
        return None
    for token in tokens:
        cleaned = token.strip("\"'")
        if cleaned.lower().endswith(".cu"):
            return cleaned
    return None


def _record_profile_safely(
    deps: ToolDeps,
    *,
    run_id: str,
    phase: str,
    source: str,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    if not deps.settings.enable_nsight_profiling:
        return None
    try:
        database = ProfileDatabase(deps.settings.profile_db_file)
        database.record(run_id, phase, source, payload)
        if phase != "patched":
            return None
        current = database.latest(run_id, "current")
        if current is None:
            return None
        comparison = compare_profiles(
            current.payload,
            payload,
            current_source=current.source,
            patched_source=source,
        )
        database.record_comparison(run_id, comparison)
        return comparison
    except (OSError, ValueError, sqlite3.Error) as exc:
        return {"warning": f"{type(exc).__name__}: {exc}"}


def _apply_profile_record(
    payload: dict[str, Any],
    record: dict[str, Any] | None,
) -> None:
    if record is None:
        return
    if "warning" in record:
        payload["profile_db_warning"] = record["warning"]
    else:
        payload["comparison"] = record


def _run_cuda_benchmark(
    deps: ToolDeps,
    *,
    run_id: str,
    source_ref: str,
    phase: str,
) -> dict[str, Any]:
    source_path = detect_cuda_target(deps.repo_root, source_ref)
    if source_path is None:
        return {
            "status": "unavailable",
            "reason": f"CUDA source was not found in the repository: {source_ref}",
            "source_path": source_ref,
        }
    target = deps.policy.require_existing(source_path)

    artifact_dir = Path(deps.artifacts.path_for(f"{run_id}/cuda"))
    compiled = compile_cuda(
        target,
        repo_root=deps.repo_root,
        output_dir=artifact_dir,
        timeout_s=deps.settings.cuda_timeout_s,
    )
    if compiled.get("status") != "ok":
        return {
            **compiled,
            "run_id": run_id,
            "source_path": source_path,
            "source": "nvcc",
        }

    execution = run_cuda_binary(
        Path(str(compiled["binary"])),
        cwd=deps.repo_root,
        timeout_s=deps.settings.cuda_timeout_s,
    )
    correctness = execution.get("correctness")
    if execution.get("status") in {"unavailable", "timeout"}:
        status = str(execution["status"])
    elif correctness == "fail" or execution.get("status") == "failed":
        status = "failed"
    elif correctness == "pass" and execution.get("status") == "ok":
        status = "ok"
    elif correctness == "pass":
        status = "partial"
    else:
        status = "inconclusive"

    payload = {
        **execution,
        "status": status,
        "run_id": run_id,
        "phase": phase,
        "source": "nvcc+cuda-binary",
        "source_path": source_path,
        "compiled": compiled,
    }
    if status == "ok":
        record = _record_profile_safely(
            deps,
            run_id=run_id,
            phase=phase,
            source="cuda",
            payload=payload,
        )
        _apply_profile_record(payload, record)

    try:
        payload["artifact_path"] = deps.artifacts.write_json(
            run_id, "cuda_benchmark.json", payload
        )
    except OSError as exc:
        payload["artifact_warning"] = f"{type(exc).__name__}: {exc}"
    return payload


def register_gpu_tools(registry: ToolRegistry, deps: ToolDeps) -> None:
    def collect_gpu_telemetry(run_id: str) -> dict[str, Any]:
        """Collect GPU utilisation, memory and temperature for a run."""
        if deps.tools_mode is LayerMode.FIXTURE:
            payload = _load_fixture(deps, run_id, "gpu.json")
            payload["status"] = "ok"
            payload["source"] = "fixture"
            return payload

        reading = _nvidia_smi()
        if reading is None:
            return {
                "status": "unavailable",
                "reason": "nvidia-smi is not available on this host",
                "run_id": run_id,
            }
        reading.update({"status": "ok", "run_id": run_id, "observed_at": _now(), "source": "nvidia-smi"})
        return reading

    def capture_profiler_trace(
        run_id: str, duration_s: float = 2.0, interval_s: float = 0.2
    ) -> dict[str, Any]:
        """Sample GPU utilisation over a short window to expose idle periods."""
        if deps.tools_mode is LayerMode.FIXTURE:
            payload = _load_fixture(deps, run_id, "profile.json")
            payload["status"] = "ok"
            payload["source"] = "fixture"
            return payload

        duration_s = max(0.5, min(duration_s, 10.0))
        interval_s = max(0.05, min(interval_s, 1.0))

        samples: list[dict[str, Any]] = []
        started = time.monotonic()
        while True:
            elapsed = time.monotonic() - started
            if elapsed >= duration_s:
                break
            reading = _nvidia_smi()
            if reading is None:
                return {"status": "unavailable", "reason": "nvidia-smi is not available on this host"}
            samples.append(
                {
                    "t_ms": round(elapsed * 1000),
                    "utilization_percent": reading["gpu_utilization_percent"],
                    "memory_used_mb": reading["gpu_memory_used_mb"],
                }
            )
            time.sleep(interval_s)

        util = [s["utilization_percent"] for s in samples if s["utilization_percent"] is not None]
        idle = [u for u in util if u < 20]
        summary = {
            "samples": len(samples),
            "mean_utilization_percent": round(sum(util) / len(util), 2) if util else None,
            "idle_fraction": round(len(idle) / len(util), 3) if util else None,
            "max_utilization_percent": max(util) if util else None,
        }
        artifact = deps.artifacts.write_json(run_id, "profile.json", {"samples": samples, "summary": summary})
        return {
            "status": "ok",
            "run_id": run_id,
            "summary": summary,
            "artifact_path": artifact,
            "source": "nvidia-smi-sampler",
        }

    def run_training_benchmark(
        run_id: str,
        max_steps: int = 5,
        phase: str = "current",
    ) -> dict[str, Any]:
        """Run a bounded training or CUDA benchmark for the current run."""
        if deps.tools_mode is LayerMode.FIXTURE:
            payload = _load_fixture(deps, run_id, "benchmark.json")
            payload["status"] = "ok"
            payload["source"] = "fixture"
            return payload

        try:
            normalised_phase = normalise_phase(phase)
        except ValueError as exc:
            return {"status": "invalid", "reason": str(exc)}

        cuda_source = _cuda_source(deps)
        if cuda_source is not None:
            return _run_cuda_benchmark(
                deps,
                run_id=run_id,
                source_ref=cuda_source,
                phase=normalised_phase,
            )

        if not deps.training_command:
            return {"status": "unavailable", "reason": "no training command was supplied for this run"}

        from app.tools.policy import PathPolicy

        PathPolicy.validate_command(deps.training_command)
        tokens = PathPolicy.command_argv(deps.training_command)
        # The allowlist constrains the shape; the path policy constrains the
        # target. Without this, ``python ../../elsewhere/script.py`` would pass
        # the regex and run code outside the repository under investigation.
        deps.policy.require_existing(tokens[1])
        # Use the interpreter running WarpTrace, not whatever ``python`` resolves
        # to on PATH. The allowlist has already constrained the script and args.
        argv = [sys.executable, *tokens[1:]]
        env = os.environ.copy()
        env["WARTRACE_MAX_STEPS"] = str(max(1, min(max_steps, 50)))

        started = time.monotonic()
        try:
            completed = subprocess.run(
                argv,
                cwd=str(deps.repo_root),
                capture_output=True,
                text=True,
                timeout=deps.settings.verifier_timeout_s,
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "run_id": run_id, "reason": "benchmark exceeded the time budget"}

        elapsed = round(time.monotonic() - started, 2)
        metrics_path = deps.repo_root / "runs" / "latest" / "metrics.json"
        metrics: dict[str, Any] | None = None
        artifact_path: str | None = None
        if metrics_path.is_file():
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
            artifact_path = deps.artifacts.write_json(run_id, "metrics.json", metrics)

        return {
            "status": "ok" if completed.returncode == 0 else "failed",
            "run_id": run_id,
            "exit_code": completed.returncode,
            "elapsed_s": elapsed,
            "metrics": metrics,
            "artifact_path": artifact_path,
            "stdout_tail": completed.stdout[-2000:],
            "stderr_tail": completed.stderr[-2000:],
            "source": "subprocess",
        }

    def run_nsight_profiling(
        run_id: str,
        phase: str = "current",
        tool: str = "nsys",
        target_argv: list[str] | None = None,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        """Profile a bounded Python or CUDA target with Nsight Systems or Compute."""
        if not deps.settings.enable_nsight_profiling:
            return {
                "status": "unavailable",
                "reason": "Nsight profiling is disabled (ENABLE_NSIGHT_PROFILING=false)",
                "run_id": run_id,
            }

        try:
            normalised_phase = normalise_phase(phase)
        except ValueError as exc:
            return {"status": "invalid", "reason": str(exc)}

        normalised_tool = tool.strip().lower()
        if normalised_tool not in {"nsys", "ncu"}:
            return {"status": "invalid", "reason": f"unsupported profiler: {tool}"}

        if deps.tools_mode is LayerMode.FIXTURE:
            for name in (f"nsight_{normalised_tool}.json", "nsight.json"):
                path = deps.fixture_run_file(run_id, name)
                if path.is_file():
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    payload["status"] = "ok"
                    payload["source"] = "fixture"
                    payload["phase"] = normalised_phase
                    return payload
            return {
                "status": "unavailable",
                "reason": f"no recorded {normalised_tool} fixture for run {run_id}",
                "run_id": run_id,
            }

        try:
            resolved_target = resolve_target_argv(
                deps.repo_root,
                training_command=deps.training_command,
                target_argv=target_argv,
            )
        except PolicyViolation as exc:
            return {"status": "invalid", "reason": str(exc)}

        output_dir = Path(deps.artifacts.path_for(f"{run_id}/profiling"))
        configured = (
            deps.settings.nsys_path
            if normalised_tool == "nsys"
            else deps.settings.ncu_path
        )
        budget = deps.settings.nsight_timeout_s if timeout_s is None else timeout_s
        result = profile_target(
            tool=normalised_tool,
            run_id=run_id,
            phase=normalised_phase,
            target_argv=resolved_target,
            repo_root=deps.repo_root,
            output_dir=output_dir,
            db_path=deps.settings.profile_db_file,
            configured_path=configured or None,
            timeout_s=max(1.0, min(float(budget), 900.0)),
        )
        return result

    def query_profile_history(run_id: str, limit: int = 20) -> dict[str, Any]:
        """Read recorded current/patched profiles and their comparison."""
        if not deps.settings.enable_nsight_profiling:
            return {
                "status": "unavailable",
                "reason": "Nsight profiling is disabled (ENABLE_NSIGHT_PROFILING=false)",
                "run_id": run_id,
            }

        path = deps.settings.profile_db_file
        if not path.exists():
            return {
                "status": "ok",
                "run_id": run_id,
                "profiles": [],
                "comparison": None,
                "source": "profile-db",
            }
        if not path.is_file():
            return {
                "status": "unavailable",
                "reason": f"profile database path is not a file: {path}",
                "run_id": run_id,
            }
        try:
            database = ProfileDatabase(path)
            records = database.history(run_id, limit)
            comparison = database.comparison(run_id)
        except (OSError, ValueError, sqlite3.Error) as exc:
            return {
                "status": "unavailable",
                "reason": f"profile database is unavailable: {type(exc).__name__}: {exc}",
                "run_id": run_id,
            }

        return {
            "status": "ok",
            "run_id": run_id,
            "profiles": [record.as_dict() for record in records],
            "comparison": comparison,
            "source": "profile-db",
        }

    _ALLOWED_OVERRIDES = {
        "batch_size": (int,),
        "num_workers": (int,),
        "learning_rate": (int, float),
        "hidden_dim": (int,),
        "pin_memory": (bool,),
        "precision": (str,),
    }

    def benchmark_config_override(
        run_id: str,
        overrides: dict[str, Any],
        max_steps: int = 20,
    ) -> dict[str, Any]:
        """Run a counterfactual configuration without modifying the repository.

        This is the discriminating experiment the debate can request: change one
        or two knobs in a temporary config under ``artifacts/``, run the same
        script, and compare. The repository is never written to.
        """
        if not isinstance(overrides, dict) or not overrides:
            return {"status": "invalid", "reason": "overrides must be a non-empty object"}

        for key, value in overrides.items():
            allowed = _ALLOWED_OVERRIDES.get(key)
            if allowed is None:
                return {"status": "invalid", "reason": f"override key not permitted: {key}"}
            if isinstance(value, bool) and bool not in allowed:
                return {"status": "invalid", "reason": f"override {key} must be numeric"}
            if not isinstance(value, allowed):
                return {"status": "invalid", "reason": f"override {key} has invalid type"}
            if isinstance(value, str) and ("\n" in value or len(value) > 32):
                return {"status": "invalid", "reason": f"override {key} is not a safe scalar"}

        slug = "_".join(f"{key}_{value}" for key, value in sorted(overrides.items()))

        if deps.tools_mode is LayerMode.FIXTURE:
            payload = _load_fixture(deps, run_id, f"experiment_{slug}.json")
            payload["status"] = "ok"
            payload["source"] = "fixture"
            payload["overrides"] = overrides
            return payload

        import yaml

        config_path = deps.repo_root / "configs" / "train.yaml"
        if not config_path.is_file():
            return {"status": "unavailable", "reason": "configs/train.yaml is missing"}
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        config.update(overrides)

        override_ref = deps.artifacts.write_text(
            run_id, f"override_{slug}.yaml", yaml.safe_dump(config, sort_keys=True)
        )
        out_ref = f"{run_id}/experiment_{slug}.json"
        out_path = deps.artifacts.path_for(out_ref)

        argv = [
            sys.executable,
            "train.py",
            "--config",
            deps.artifacts.path_for(override_ref),
            "--max-steps",
            str(max(1, min(max_steps, 50))),
            "--out",
            out_path,
        ]

        started = time.monotonic()
        try:
            completed = subprocess.run(
                argv,
                cwd=str(deps.repo_root),
                capture_output=True,
                text=True,
                timeout=deps.settings.verifier_timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "run_id": run_id, "overrides": overrides}

        elapsed = round(time.monotonic() - started, 2)
        metrics: dict[str, Any] | None = None
        if Path(out_path).is_file():
            metrics = json.loads(Path(out_path).read_text(encoding="utf-8"))

        return {
            "status": "ok" if completed.returncode == 0 else "failed",
            "run_id": run_id,
            "overrides": overrides,
            "exit_code": completed.returncode,
            "elapsed_s": elapsed,
            "metrics": metrics,
            "artifact_path": out_ref,
            "config_path": override_ref,
            "command": argv,
            "stdout_tail": completed.stdout[-1000:],
            "stderr_tail": completed.stderr[-1000:],
            "source": "subprocess",
        }

    registry.add(
        name="collect_gpu_telemetry",
        description="Collect current GPU utilisation, memory and temperature.",
        fn=collect_gpu_telemetry,
        permission_level=1,
        agents=(GPU_AGENT,),
        group="gpu",
        source="app/tools/gpu_tools.py",
    )
    registry.add(
        name="capture_profiler_trace",
        description="Sample GPU utilisation over a short window and report idle periods.",
        fn=capture_profiler_trace,
        permission_level=1,
        agents=(GPU_AGENT,),
        group="gpu",
        source="app/tools/gpu_tools.py",
    )
    registry.add(
        name="run_training_benchmark",
        description="Run the configured training command for a bounded number of steps and collect metrics.",
        fn=run_training_benchmark,
        permission_level=1,
        agents=(GPU_AGENT,),
        group="gpu",
        source="app/tools/gpu_tools.py",
    )
    registry.add(
        name="benchmark_config_override",
        description=(
            "Run a counterfactual training configuration (one or two config overrides) "
            "without modifying the repository, and collect metrics."
        ),
        fn=benchmark_config_override,
        permission_level=1,
        agents=(GPU_AGENT,),
        group="gpu",
        source="app/tools/gpu_tools.py",
    )
    registry.add(
        name="run_nsight_profiling",
        description=(
            "Profile a bounded Python or CUDA target with Nsight Systems or Nsight "
            "Compute and record the parsed counters. Returns unavailable when the "
            "profiler or GPU is absent; profiling is gated by ENABLE_NSIGHT_PROFILING."
        ),
        fn=run_nsight_profiling,
        permission_level=1,
        agents=(GPU_AGENT,),
        group="gpu",
        source="app/tools/nsight.py",
    )
    registry.add(
        name="query_profile_history",
        description=(
            "Read the recorded current and patched profiles for a run and the "
            "deterministic speedup/correctness comparison."
        ),
        fn=query_profile_history,
        permission_level=1,
        agents=(GPU_AGENT,),
        group="gpu",
        source="app/tools/gpu_tools.py",
    )


__all__ = ["register_gpu_tools", "GPU_AGENT", "_nvidia_smi"]
