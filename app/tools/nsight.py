"""Nsight Systems and Nsight Compute adapters.

Discovery, command construction and output parsing are deterministic and
testable. A missing binary is reported as ``unavailable``; a run is only
recorded when the profiler produced parseable evidence.
"""

from __future__ import annotations

import csv
import io
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from app.evidence.profile_db import ProfileDatabase, compare_profiles, normalise_phase
from app.models.errors import PolicyViolation
from app.tools.policy import PathPolicy

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_NSYS_TIME_ROW = re.compile(
    r"^\s*[0-9.]+\s+([0-9]+(?:\.[0-9]+)?)\s+([0-9]+)\s+",
    re.MULTILINE,
)
_NCU_LABELS = {
    "sm_throughput_percent": r"(?:Compute\s*\(SM\)\s*Throughput|SM\s*Throughput)",
    "dram_throughput_percent": r"(?:Memory\s*Throughput|DRAM\s*Throughput)",
    "occupancy_percent": r"(?:Achieved\s*Occupancy|Occupancy)",
    "duration_ms": r"(?:Duration|Kernel\s*Time)",
}
_SHELL_METACHARACTERS = re.compile(r"[;&|<>`$]|\$\(|&&|\|\|")


def _tail(text: str, limit: int = 4000) -> str:
    return text[-limit:] if text else ""


def find_nsight_binary(
    configured: str | None = None,
    configured_path: str | None = None,
) -> str | None:
    if configured in {"nsys", "ncu"}:
        return _find_tool(configured_path or "", configured)
    return _find_tool(configured, "nsys")


def find_ncu_binary(
    configured: str | None = None,
    configured_path: str | None = None,
) -> str | None:
    if configured in {"nsys", "ncu"}:
        return _find_tool(configured_path or "", configured)
    return _find_tool(configured, "ncu")


def _find_tool(configured: str | None, name: str) -> str | None:
    if configured and configured.strip():
        candidate = Path(configured.strip()).expanduser()
        if candidate.is_file():
            return str(candidate)
        return shutil.which(configured.strip())
    return shutil.which(name) or shutil.which(f"{name}.exe")


def _validate_target_argv(repo_root: Path, argv: list[str]) -> list[str]:
    if not argv:
        raise PolicyViolation("empty profiling target")
    for token in argv:
        if not isinstance(token, str) or not token:
            raise PolicyViolation("profiling target arguments must be non-empty strings")
        if _SHELL_METACHARACTERS.search(token):
            raise PolicyViolation(f"profiling target contains shell metacharacters: {token!r}")

    root = repo_root.resolve()
    target = Path(argv[0])
    candidate = target if target.is_absolute() else (root / target).resolve()
    if not candidate.is_relative_to(root):
        raise PolicyViolation(f"profiling target is outside the repository: {argv[0]}")
    if not candidate.is_file():
        raise PolicyViolation(f"profiling target does not exist: {argv[0]}")
    return [str(candidate), *argv[1:]]


def resolve_target_argv(
    repo_root: Path,
    *,
    training_command: str | None,
    target_argv: list[str] | None,
) -> list[str]:
    if target_argv:
        return _validate_target_argv(repo_root, list(target_argv))
    if not training_command:
        raise PolicyViolation("no profiling target was supplied for this run")

    PathPolicy.validate_command(training_command)
    tokens = PathPolicy.command_argv(training_command)
    script = (repo_root / tokens[1]).resolve()
    if not script.is_file():
        raise PolicyViolation(f"training script does not exist: {tokens[1]}")
    return [sys.executable, str(script), *tokens[2:]]


def parse_nsys_summary(text: str) -> dict[str, Any]:
    clean = _ANSI.sub("", text or "")
    kernel_time_ns: float | None = None
    kernel_count: int | None = None
    for match in _NSYS_TIME_ROW.finditer(clean):
        kernel_time_ns = float(match.group(1))
        kernel_count = int(match.group(2))
        break
    if kernel_time_ns is None:
        return {}
    return {
        "kernel_time_ns": kernel_time_ns,
        "kernel_time_ms": round(kernel_time_ns / 1_000_000, 6),
        "kernel_count": kernel_count,
    }


def parse_ncu_summary(text: str) -> dict[str, Any]:
    clean = _ANSI.sub("", text or "")
    summary: dict[str, Any] = {}
    for key, label in _NCU_LABELS.items():
        match = re.search(
            rf"{label}[^\n]*?([0-9]+(?:\.[0-9]+)?)\s*(%|ms|us|ns)?",
            clean,
            re.I,
        )
        if not match:
            continue
        value = float(match.group(1))
        unit = (match.group(2) or "").lower()
        if key == "duration_ms":
            if unit == "us":
                value = value / 1000
            elif unit == "ns":
                value = value / 1_000_000
            elif unit == "s":
                value = value * 1000
            summary[key] = round(value, 6)
        else:
            summary[key] = value
    return summary


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "").rstrip("%")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_nsys_stats_csv(text: str) -> dict[str, Any]:
    """Parse ``nsys stats --format csv`` or ``cuda_gpu_kern_sum`` output."""
    rows: list[dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO((text or "").strip()))
    total_ns = 0.0
    for row in reader:
        name = (
            row.get("Name")
            or row.get("Kernel Name")
            or row.get("name")
            or ""
        ).strip()
        if not name:
            continue
        total_time_ns = _to_float(row.get("Total Time (ns)") or row.get("Total Time"))
        avg_ns = _to_float(row.get("Avg (ns)") or row.get("Avg"))
        instances = _to_float(row.get("Instances") or row.get("Calls"))
        time_pct = _to_float(row.get("Time (%)") or row.get("Time %"))
        if total_time_ns is not None:
            total_ns += total_time_ns
        rows.append(
            {
                "name": name,
                "time_pct": time_pct,
                "total_time_ms": (
                    round(total_time_ns / 1e6, 4)
                    if total_time_ns is not None
                    else None
                ),
                "avg_time_us": round(avg_ns / 1e3, 4) if avg_ns is not None else None,
                "instances": int(instances) if instances is not None else None,
            }
        )

    rows.sort(key=lambda item: float(item.get("total_time_ms") or 0.0), reverse=True)
    return {
        "kernel_count": len(rows),
        "total_kernel_time_ms": round(total_ns / 1e6, 4) if rows else None,
        "top_kernels": rows[:10],
    }


def parse_nsys_text_summary(text: str) -> dict[str, Any]:
    """Fallback parser for ``nsys profile --stats=true`` stdout tables."""
    pattern = re.compile(
        r"^\s*(\d+(?:\.\d+)?)\s+([\d,]+)\s+(\d+)\s+([\d,.]+)\s+"
        r"(?:[\d,.]+\s+){4}(.+?)\s*$"
    )
    rows: list[dict[str, Any]] = []
    total_ns = 0.0
    for line in (text or "").splitlines():
        match = pattern.match(line)
        if not match:
            continue
        pct = _to_float(match.group(1))
        t_ns = _to_float(match.group(2))
        calls = _to_float(match.group(3))
        avg_ns = _to_float(match.group(4))
        name = match.group(5).strip()
        if t_ns is not None:
            total_ns += t_ns
        rows.append(
            {
                "name": name,
                "time_pct": pct,
                "total_time_ms": round(t_ns / 1e6, 4) if t_ns is not None else None,
                "avg_time_us": round(avg_ns / 1e3, 4) if avg_ns is not None else None,
                "instances": int(calls) if calls is not None else None,
            }
        )
    return {
        "kernel_count": len(rows),
        "total_kernel_time_ms": round(total_ns / 1e6, 4) if rows else None,
        "top_kernels": rows[:10],
    }


def parse_ncu_csv(text: str) -> dict[str, Any]:
    """Parse ``ncu --csv`` output into per-kernel and aggregate hardware metrics."""
    lines = [
        line
        for line in (text or "").splitlines()
        if line.strip() and not line.startswith("==")
    ]
    if not lines:
        return {"kernel_count": 0, "kernels": []}

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    by_kernel: dict[str, dict[str, Any]] = {}
    sm_values: list[float] = []
    dram_values: list[float] = []
    occ_values: list[float] = []

    for row in reader:
        kernel = (row.get("Kernel Name") or row.get("Name") or "").strip()
        metric_name = (row.get("Metric Name") or "").strip()
        metric_value = _to_float(row.get("Metric Value"))
        if not kernel:
            continue
        entry = by_kernel.setdefault(kernel, {"kernel_name": kernel, "metrics": {}})
        if metric_name and metric_value is not None:
            entry["metrics"][metric_name] = metric_value
            lowered = metric_name.lower()
            if "sm__throughput" in lowered or "compute (sm) throughput" in lowered:
                sm_values.append(metric_value)
            elif "dram__throughput" in lowered or "memory throughput" in lowered:
                dram_values.append(metric_value)
            elif "achieved occupancy" in lowered or "occupancy" in lowered:
                occ_values.append(metric_value)

    kernels = list(by_kernel.values())[:10]
    return {
        "kernel_count": len(by_kernel),
        "avg_sm_throughput_pct": (
            round(sum(sm_values) / len(sm_values), 2) if sm_values else None
        ),
        "avg_dram_throughput_pct": (
            round(sum(dram_values) / len(dram_values), 2) if dram_values else None
        ),
        "avg_occupancy_pct": (
            round(sum(occ_values) / len(occ_values), 2) if occ_values else None
        ),
        "kernels": kernels,
    }


def run_nsys(
    *,
    target_argv: list[str] | None = None,
    repo_root: Path | None = None,
    output_dir: Path | None = None,
    configured_path: str | None = None,
    timeout_s: float = 30.0,
    run_id: str | None = None,
    phase: str | None = None,
    cwd: Path | None = None,
    command: str | None = None,
    policy: Any = None,
    artifacts: Any = None,
    settings: Any = None,
    mode: Any = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if run_id is not None:
        meta["run_id"] = run_id
    if phase is not None:
        meta["tool"] = "nsys"
        meta["phase"] = phase
    if settings is not None:
        if configured_path is None:
            configured_path = getattr(settings, "nsys_path", None)
        timeout_s = float(getattr(settings, "nsight_timeout_s", timeout_s))
    effective_cwd = repo_root or cwd or Path.cwd()

    binary = find_nsight_binary(configured_path)
    if binary is None:
        return {
            "status": "unavailable",
            "reason": "nsys is not available on this host",
            "measured": False,
            **meta,
        }

    if target_argv is None:
        if not command:
            return {
                "status": "unavailable",
                "reason": "no training command",
                "measured": False,
                **meta,
            }
        try:
            target_argv = resolve_target_argv(
                effective_cwd, training_command=command, target_argv=None
            )
        except PolicyViolation as exc:
            return {
                "status": "unavailable",
                "reason": str(exc),
                "measured": False,
                **meta,
            }

    if output_dir is None:
        if artifacts is not None and run_id is not None:
            base = Path(
                str(artifacts.path_for(f"{run_id}/nsight/{phase or 'current'}_nsys"))
            )
            out_dir = base.parent
        else:
            out_dir = effective_cwd / "artifacts" / "nsight"
    else:
        out_dir = output_dir

    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "nsys-profile"
    argv = [
        binary,
        "profile",
        "--force-overwrite=true",
        "--stats=true",
        "-o",
        str(prefix),
        *target_argv,
    ]
    started = time.monotonic()
    try:
        completed = subprocess.run(
            argv,
            cwd=str(effective_cwd),
            capture_output=True,
            text=True,
            timeout=max(1.0, min(float(timeout_s), 900.0)),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "reason": "nsys exceeded the profiling time budget",
            "measured": False,
            **meta,
        }
    except OSError as exc:
        return {
            "status": "unavailable",
            "reason": f"nsys could not be started: {exc}",
            "measured": False,
            **meta,
        }

    elapsed = round(time.monotonic() - started, 2)
    summary = parse_nsys_summary(completed.stdout + "\n" + completed.stderr)
    artifact = prefix.with_suffix(".nsys-rep")
    ok = completed.returncode == 0 and bool(summary)
    return {
        "status": "ok" if ok else "failed",
        "reason": None if ok else "nsys produced no parseable kernel summary",
        "summary": summary,
        "artifact_path": str(artifact) if artifact.is_file() else None,
        "command": argv,
        "exit_code": completed.returncode,
        "elapsed_s": elapsed,
        "stdout_tail": _tail(completed.stdout),
        "stderr_tail": _tail(completed.stderr),
        "measured": True,
        **meta,
    }


def run_ncu(
    *,
    target_argv: list[str] | None = None,
    repo_root: Path | None = None,
    output_dir: Path | None = None,
    configured_path: str | None = None,
    timeout_s: float = 30.0,
    run_id: str | None = None,
    phase: str | None = None,
    cwd: Path | None = None,
    command: str | None = None,
    policy: Any = None,
    artifacts: Any = None,
    settings: Any = None,
    mode: Any = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if run_id is not None:
        meta["run_id"] = run_id
    if phase is not None:
        meta["tool"] = "ncu"
        meta["phase"] = phase
    if settings is not None:
        if configured_path is None:
            configured_path = getattr(settings, "ncu_path", None)
        timeout_s = float(getattr(settings, "nsight_timeout_s", timeout_s))
    effective_cwd = repo_root or cwd or Path.cwd()

    binary = find_ncu_binary(configured_path)
    if binary is None:
        return {
            "status": "unavailable",
            "reason": "ncu is not available on this host",
            "measured": False,
            **meta,
        }

    if target_argv is None:
        if not command:
            return {
                "status": "unavailable",
                "reason": "no training command",
                "measured": False,
                **meta,
            }
        try:
            target_argv = resolve_target_argv(
                effective_cwd, training_command=command, target_argv=None
            )
        except PolicyViolation as exc:
            return {
                "status": "unavailable",
                "reason": str(exc),
                "measured": False,
                **meta,
            }

    if output_dir is None:
        if artifacts is not None and run_id is not None:
            base = Path(
                str(artifacts.path_for(f"{run_id}/nsight/{phase or 'current'}_ncu"))
            )
            out_dir = base.parent
        else:
            out_dir = effective_cwd / "artifacts" / "nsight"
    else:
        out_dir = output_dir

    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / "ncu-profile"
    argv = [
        binary,
        "--target-processes",
        "all",
        "--set",
        "basic",
        "--force-overwrite",
        "--export",
        str(report),
        *target_argv,
    ]
    started = time.monotonic()
    try:
        completed = subprocess.run(
            argv,
            cwd=str(effective_cwd),
            capture_output=True,
            text=True,
            timeout=max(1.0, min(float(timeout_s), 900.0)),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "reason": "ncu exceeded the profiling time budget",
            "measured": False,
            **meta,
        }
    except OSError as exc:
        return {
            "status": "unavailable",
            "reason": f"ncu could not be started: {exc}",
            "measured": False,
            **meta,
        }

    elapsed = round(time.monotonic() - started, 2)
    summary = parse_ncu_summary(completed.stdout + "\n" + completed.stderr)
    artifact = report.with_suffix(".ncu-rep")
    ok = completed.returncode == 0 and bool(summary)
    return {
        "status": "ok" if ok else "failed",
        "reason": None if ok else "ncu produced no parseable counter summary",
        "summary": summary,
        "artifact_path": str(artifact) if artifact.is_file() else None,
        "command": argv,
        "exit_code": completed.returncode,
        "elapsed_s": elapsed,
        "stdout_tail": _tail(completed.stdout),
        "stderr_tail": _tail(completed.stderr),
        "measured": True,
        **meta,
    }


def profile_target(
    *,
    tool: str,
    run_id: str,
    phase: str,
    target_argv: list[str],
    repo_root: Path,
    output_dir: Path,
    db_path: Path | None,
    configured_path: str | None = None,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    normalised_tool = tool.strip().lower()
    if normalised_tool not in {"nsys", "ncu"}:
        return {"status": "invalid", "reason": f"unsupported profiler: {tool}"}
    normalised_phase = normalise_phase(phase)
    output_dir = output_dir / normalised_tool
    if normalised_tool == "nsys":
        result = run_nsys(
            target_argv=target_argv,
            repo_root=repo_root,
            output_dir=output_dir,
            configured_path=configured_path,
            timeout_s=timeout_s,
        )
    else:
        result = run_ncu(
            target_argv=target_argv,
            repo_root=repo_root,
            output_dir=output_dir,
            configured_path=configured_path,
            timeout_s=timeout_s,
        )

    payload = {
        **result,
        "run_id": run_id,
        "phase": normalised_phase,
        "tool": normalised_tool,
        "source": f"{normalised_tool}-cli",
    }
    if db_path is None or result.get("status") != "ok":
        return payload

    try:
        db = ProfileDatabase(db_path)
        db.record(run_id, normalised_phase, f"{normalised_tool}-cli", payload)
        current = db.latest(run_id, "current")
        patched = db.latest(run_id, "patched")
        if current and patched:
            comparison = compare_profiles(
                current.payload,
                patched.payload,
                current_source=current.source,
                patched_source=patched.source,
            )
            db.record_comparison(run_id, comparison)
            payload["comparison"] = comparison
    except (OSError, ValueError, sqlite3.Error) as exc:
        payload["profile_db_warning"] = f"{type(exc).__name__}: {exc}"
    return payload


def profile_nsight_pair(**kwargs: Any) -> dict[str, Any]:
    return {
        "nsys": run_nsys(**kwargs),
        "ncu": run_ncu(**kwargs),
    }


__all__ = [
    "find_ncu_binary",
    "find_nsight_binary",
    "parse_ncu_csv",
    "parse_ncu_summary",
    "parse_nsys_stats_csv",
    "parse_nsys_summary",
    "parse_nsys_text_summary",
    "profile_nsight_pair",
    "profile_target",
    "resolve_target_argv",
    "run_ncu",
    "run_nsys",
]
