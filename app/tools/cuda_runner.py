"""CUDA source discovery, compilation and output parsing.

No GPU is required to import or unit-test this module. Every live operation
returns a structured ``unavailable`` or ``failed`` result when the toolchain is
missing or the kernel does not run.
"""

from __future__ import annotations

import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from app.models.errors import PolicyViolation
from app.tools.policy import PathPolicy
from app.verification.subprocess_safety import run_bounded, safe_subprocess_env

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PASS = re.compile(r"\b(?:results?\s+are\s+)?(?:correct|passed|pass|success|verified)\b", re.I)
_FAIL = re.compile(r"\b(?:incorrect|failed|failure|mismatch|wrong)\b", re.I)
_NEGATED_CORRECT = re.compile(r"\b(?:not|never)\s+correct\b", re.I)
_SPEEDUP = re.compile(r"speedup[^:]*:\s*([0-9]+(?:\.[0-9]+)?)x", re.I)
_TIME_UNIT = r"(milliseconds?|seconds?|ms|s)"
_CPU_TIME = re.compile(rf"\bcpu\b[^:\n]*?(?:average|avg|time)[^:\n]*:\s*([0-9]+(?:\.[0-9]+)?)\s*{_TIME_UNIT}\b", re.I)
_GPU_TIME = re.compile(rf"\bgpu\b(?!\s+[13]d\b)[^:\n]*?(?:average|avg|time)[^:\n]*:\s*([0-9]+(?:\.[0-9]+)?)\s*{_TIME_UNIT}\b", re.I)
_GPU_1D_TIME = re.compile(rf"\bgpu\s+1d\b[^:\n]*?(?:average|avg|time)[^:\n]*:\s*([0-9]+(?:\.[0-9]+)?)\s*{_TIME_UNIT}\b", re.I)
_GPU_3D_TIME = re.compile(rf"\bgpu\s+3d\b[^:\n]*?(?:average|avg|time)[^:\n]*:\s*([0-9]+(?:\.[0-9]+)?)\s*{_TIME_UNIT}\b", re.I)
_CORRECT_LINE = re.compile(r"\bresults?\b[^\n]*\b(correct|incorrect)\b", re.I)


def _to_ms(value: str, unit: str) -> float:
    number = float(value)
    normalised = unit.lower()
    if normalised.startswith("s"):
        return round(number * 1000, 6)
    return round(number, 6)


def _first_time(pattern: re.Pattern[str], text: str) -> float | None:
    match = pattern.search(text)
    return _to_ms(match.group(1), match.group(2)) if match else None


def parse_cuda_stdout(
    stdout: str,
    *,
    wall_ms: float | None = None,
) -> dict[str, Any]:
    """Parse a CUDA benchmark transcript without inventing a correctness result.

    The correctness marker is deliberately tri-state:
    ``True`` only for an explicit pass, ``False`` only for an explicit failure,
    and ``None`` when the transcript is silent or contradictory.
    """
    text = _ANSI.sub("", stdout or "")
    negated = bool(_NEGATED_CORRECT.search(text))
    passed = bool(_PASS.search(text)) and not negated
    failed = bool(_FAIL.search(text)) or negated

    correctness_lines: list[str] = []
    for line in text.splitlines():
        match = _CORRECT_LINE.search(line)
        if match:
            correctness_lines.append(line.strip())

    correctness: str
    cuda_correct: bool | None
    if passed and not failed:
        correctness = "pass"
        cuda_correct = True
    elif failed and not passed:
        correctness = "fail"
        cuda_correct = False
    else:
        correctness = "inconclusive"
        cuda_correct = None

    cpu_time = _first_time(_CPU_TIME, text)
    gpu_time = _first_time(_GPU_TIME, text)
    gpu_1d = _first_time(_GPU_1D_TIME, text)
    gpu_3d = _first_time(_GPU_3D_TIME, text)
    speedup_match = _SPEEDUP.search(text)
    speedup = float(speedup_match.group(1)) if speedup_match else None
    if speedup is None and cpu_time is not None and gpu_time not in (None, 0):
        speedup = round(cpu_time / gpu_time, 6)

    timings = {
        "cpu_time_ms": cpu_time,
        "gpu_time_ms": gpu_time if gpu_time is not None else gpu_1d,
        "gpu_1d_time_ms": gpu_1d,
        "gpu_3d_time_ms": gpu_3d,
        "speedup": speedup,
    }
    has_timing = any(value is not None for value in timings.values())

    gpu_samples = [value for value in (gpu_1d, gpu_3d) if value is not None]
    median_step_ms: float | None
    if gpu_samples:
        median_step_ms = round(statistics.median(gpu_samples), 6)
    else:
        median_step_ms = timings["gpu_time_ms"]
    samples_per_second = (
        round(1000.0 / median_step_ms, 2)
        if median_step_ms not in (None, 0)
        else None
    )
    val_accuracy = (
        1.0 if cuda_correct is True else 0.0 if cuda_correct is False else None
    )
    val_loss = 0.0 if cuda_correct is True else 1.0 if cuda_correct is False else None
    metrics = {
        "samples_per_second": samples_per_second,
        "median_step_time_ms": median_step_ms,
        "val_accuracy": val_accuracy,
        "val_loss": val_loss,
        "cuda_correct": cuda_correct,
        "wall_ms": wall_ms,
    }

    if not text.strip():
        status = "unavailable"
        reason = "the CUDA binary produced no output"
    elif cuda_correct is False:
        status = "failed"
        reason = "the CUDA binary reported incorrect results"
    elif has_timing:
        status = "ok"
        reason = None
    elif cuda_correct is True:
        status = "partial"
        reason = "the CUDA binary reported correctness but no timing values"
    else:
        status = "unavailable"
        reason = "the CUDA transcript had no correctness marker or timing values"

    return {
        "status": status,
        "reason": reason,
        "correctness": correctness,
        "cuda_correct": cuda_correct,
        "timings": timings,
        "samples_per_second": samples_per_second,
        "median_step_time_ms": median_step_ms,
        "val_accuracy": val_accuracy,
        "val_loss": val_loss,
        "metrics": metrics,
        "correctness_lines": correctness_lines,
        "transcript_tail": text[-4000:],
    }


def find_nvcc(configured: str | None = None) -> str | None:
    if configured and configured.strip():
        candidate = Path(configured.strip()).expanduser()
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(configured.strip())
        if found:
            return found
        return None

    for name in ("nvcc", "nvcc.exe"):
        found = shutil.which(name)
        if found:
            return found

    cuda_path = os.environ.get("CUDA_PATH", "").strip()
    if cuda_path:
        candidate = Path(cuda_path) / "bin" / (
            "nvcc.exe" if sys.platform == "win32" else "nvcc"
        )
        if candidate.is_file():
            return str(candidate)

    if sys.platform == "win32":
        toolkit_root = Path("C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA")
        if toolkit_root.is_dir():
            for candidate in sorted(toolkit_root.glob("*/bin/nvcc.exe"), reverse=True):
                if candidate.is_file():
                    return str(candidate)
    return None


def detect_compute_capability() -> str | None:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None
    try:
        completed = subprocess.run(
            [
                executable,
                "--query-gpu=compute_cap",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    for line in completed.stdout.splitlines():
        value = line.strip().replace(".", "")
        if value.isdigit():
            return value
    return None


def _is_python_repo(repo_root: Path) -> bool:
    return (repo_root / "train.py").is_file() and (
        repo_root / "configs" / "train.yaml"
    ).is_file()


def _extract_cu_from_command(command: str | None) -> str | None:
    if not command:
        return None
    tokens = command.strip().split()
    if tokens and tokens[0].lower().startswith("python"):
        return None
    for token in tokens:
        cleaned = token.strip("\"'")
        if cleaned.lower().endswith(".cu"):
            return cleaned
    return None


def detect_cuda_target(
    repo_root: Path,
    explicit: str | None = None,
    *,
    training_command: str | None = None,
    existing_script_paths: list[str] | None = None,
) -> str | None:
    if explicit is None and training_command is not None:
        explicit = _extract_cu_from_command(training_command)

    policy = PathPolicy(repo_root)
    if explicit and explicit.strip():
        target = policy.require_existing(explicit.strip())
        if target.suffix.lower() != ".cu":
            raise PolicyViolation(f"not a CUDA source file: {explicit}")
        return policy.relative(target)

    if _is_python_repo(repo_root):
        return None

    for relative in existing_script_paths or []:
        if not str(relative).lower().endswith(".cu"):
            continue
        try:
            target = policy.require_existing(str(relative))
        except PolicyViolation:
            continue
        return policy.relative(target)

    names = ("vector_add_3D.cu", "vector_add_3d.cu", "vector_add.cu")
    for name in names:
        candidate = repo_root / name
        if candidate.is_file():
            return policy.relative(candidate)
    for candidate in sorted(repo_root.rglob("*.cu")):
        if ".git" in candidate.parts or "artifacts" in candidate.parts:
            continue
        if candidate.is_file():
            return policy.relative(candidate)
    return None


def _find_vcvars() -> str | None:
    found = shutil.which("vcvars64.bat")
    if found:
        return found
    vc_install = os.environ.get("VCINSTALLDIR")
    if vc_install:
        candidate = Path(vc_install) / "Auxiliary" / "Build" / "vcvars64.bat"
        if candidate.is_file():
            return str(candidate)

    roots = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
    ]
    years = ("18", "2026", "2025", "2022", "2019", "2017")
    editions = ("Community", "Professional", "Enterprise", "BuildTools", "Preview")
    for root in roots:
        for year in years:
            for edition in editions:
                candidate = (
                    root
                    / "Microsoft Visual Studio"
                    / year
                    / edition
                    / "VC"
                    / "Auxiliary"
                    / "Build"
                    / "vcvars64.bat"
                )
                if candidate.is_file():
                    return str(candidate)
        vs_base = root / "Microsoft Visual Studio"
        if vs_base.is_dir():
            for candidate in sorted(vs_base.glob("*/*/VC/Auxiliary/Build/vcvars64.bat"), reverse=True):
                if candidate.is_file():
                    return str(candidate)
    return None


_VCVARS_ENV_CACHE: dict[str, dict[str, str]] = {}


def _merge_env(extra: dict[str, str]) -> dict[str, str]:
    """Allowlisted base environment overlaid with ``extra`` (case-insensitive keys)."""
    overridden = {key.upper() for key in extra}
    base = {k: v for k, v in safe_subprocess_env(os.environ).items() if k.upper() not in overridden}
    return {**base, **extra}


def _vcvars_env() -> dict[str, str] | None:
    if sys.platform != "win32":
        return None
    vcvars = _find_vcvars()
    if not vcvars:
        return None
    cached = _VCVARS_ENV_CACHE.get(vcvars)
    if cached is not None:
        return _merge_env(cached)
    cmd_str = f'cmd.exe /d /s /c "call "{vcvars}" >nul 2>&1 && set"'
    try:
        completed = subprocess.run(
            cmd_str,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    # ``set`` prints the whole environment, secrets included. Keep only what the
    # vcvars script added or changed; everything else comes from the allowlist.
    original = {name.upper(): value for name, value in os.environ.items()}
    captured: dict[str, str] = {}
    for line in completed.stdout.splitlines():
        if "=" in line:
            key, _, val = line.partition("=")
            if key and original.get(key.upper()) != val:
                captured[key] = val
    if captured:
        _VCVARS_ENV_CACHE[vcvars] = captured
        return _merge_env(captured)
    return None


def _tail(text: str, limit: int = 4000) -> str:
    return text[-limit:] if text else ""


def compile_cuda(
    source: Path,
    *,
    repo_root: Path,
    output_dir: Path,
    nvcc: str | None = None,
    timeout_s: float = 120.0,
    arch: str | None = None,
    out_binary: Path | None = None,
    cancellation: Any = None,
    max_bytes: int = 200_000,
) -> dict[str, Any]:
    resolved_source = source.resolve()
    root = repo_root.resolve()
    if not resolved_source.is_relative_to(root):
        raise PolicyViolation(f"CUDA source is outside the repository: {source}")
    if resolved_source.suffix.lower() != ".cu":
        raise PolicyViolation(f"not a CUDA source file: {source}")

    compiler = nvcc or find_nvcc()
    if compiler is None:
        return {
            "status": "unavailable",
            "reason": "nvcc is not available on this host",
            "source": str(resolved_source),
            "measured": False,
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    executable_name = resolved_source.stem + (".exe" if sys.platform == "win32" else "")
    executable = out_binary or (output_dir / executable_name)
    executable.parent.mkdir(parents=True, exist_ok=True)
    target_arch = arch or detect_compute_capability()
    argv = [
        compiler,
        "-O3",
        "-std=c++17",
        "-lineinfo",
        "-o",
        str(executable),
        str(resolved_source),
    ]
    if target_arch:
        argv.append(f"-arch=sm_{target_arch}")

    vcvars = _find_vcvars() if sys.platform == "win32" else None
    run_env = (_vcvars_env() if vcvars else None) or safe_subprocess_env(os.environ)

    started = time.monotonic()
    completed = run_bounded(
        argv,
        cwd=root,
        env=run_env,
        timeout_s=max(1.0, min(float(timeout_s), 900.0)),
        max_bytes=max_bytes,
        cancellation=cancellation,
    )
    if completed.timed_out:
        return {
            "status": "timeout",
            "reason": "nvcc exceeded the compilation time budget",
            "source": str(resolved_source),
            "measured": False,
        }
    if completed.cancelled:
        return {
            "status": "cancelled",
            "reason": "the run was cancelled during compilation",
            "source": str(resolved_source),
            "measured": False,
        }
    if completed.error:
        return {
            "status": "unavailable",
            "reason": f"nvcc could not be started: {completed.error}",
            "source": str(resolved_source),
            "measured": False,
        }

    elapsed = round(time.monotonic() - started, 2)
    ok = completed.returncode == 0 and executable.is_file()
    return {
        "status": "ok" if ok else "failed",
        "reason": None if ok else "nvcc did not produce an executable",
        "source": str(resolved_source),
        "binary": str(executable),
        "arch": target_arch,
        "compiler": compiler,
        "vcvars": vcvars,
        "command": argv,
        "exit_code": completed.returncode,
        "elapsed_s": elapsed,
        "stdout_tail": _tail(completed.stdout),
        "stderr_tail": _tail(completed.stderr),
        "stdout_truncated": completed.stdout_truncated,
        "stderr_truncated": completed.stderr_truncated,
        "measured": True,
    }


def run_cuda_binary(
    executable: Path,
    *,
    cwd: Path,
    timeout_s: float = 300.0,
    cancellation: Any = None,
    max_bytes: int = 200_000,
) -> dict[str, Any]:
    if not executable.is_file():
        return {
            "status": "unavailable",
            "reason": "the compiled CUDA binary is missing",
            "measured": False,
        }
    started = time.monotonic()
    completed = run_bounded(
        [str(executable)],
        cwd=cwd,
        timeout_s=max(1.0, min(float(timeout_s), 900.0)),
        max_bytes=max_bytes,
        cancellation=cancellation,
    )
    if completed.timed_out:
        return {
            "status": "timeout",
            "reason": "the CUDA binary exceeded the execution time budget",
            "measured": False,
        }
    if completed.cancelled:
        return {
            "status": "cancelled",
            "reason": "the run was cancelled during execution",
            "measured": False,
        }
    if completed.error:
        return {
            "status": "unavailable",
            "reason": f"the CUDA binary could not be started: {completed.error}",
            "measured": False,
        }

    elapsed = round(time.monotonic() - started, 2)
    parsed = parse_cuda_stdout(completed.stdout, wall_ms=round(elapsed * 1000, 2))
    if completed.returncode != 0:
        parsed["status"] = "failed"
        parsed["reason"] = f"the CUDA binary exited with code {completed.returncode}"
    return {
        **parsed,
        "exit_code": completed.returncode,
        "elapsed_s": elapsed,
        "stdout": _tail(completed.stdout),
        "stderr": _tail(completed.stderr),
        "stdout_tail": _tail(completed.stdout),
        "stderr_tail": _tail(completed.stderr),
        "measured": True,
    }


def compile_cuda_source(
    source_rel: str | Path,
    out_binary: Path,
    *,
    cwd: Path,
    extra_flags: tuple[str, ...] = ("-O2",),
    timeout_s: float = 120.0,
    cancellation: Any = None,
    max_bytes: int = 200_000,
) -> dict[str, Any]:
    del extra_flags
    repo_root = Path(cwd)
    source = Path(source_rel)
    if not source.is_absolute():
        source = repo_root / source
    result = compile_cuda(
        source,
        repo_root=repo_root,
        output_dir=Path(out_binary).parent,
        out_binary=Path(out_binary),
        timeout_s=timeout_s,
        cancellation=cancellation,
        max_bytes=max_bytes,
    )
    ok = result.get("status") == "ok"
    return {
        "ok": ok,
        "returncode": result.get("exit_code", 0 if ok else 1),
        "elapsed_s": result.get("elapsed_s"),
        "binary_path": result.get("binary") if ok else None,
        "command": result.get("command", []),
        "stdout": result.get("stdout_tail", ""),
        "stderr": result.get("stderr_tail", ""),
        "reason": result.get("reason"),
    }


__all__ = [
    "compile_cuda",
    "compile_cuda_source",
    "detect_compute_capability",
    "detect_cuda_target",
    "find_nvcc",
    "parse_cuda_stdout",
    "run_cuda_binary",
]
