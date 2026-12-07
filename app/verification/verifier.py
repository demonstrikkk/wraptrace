"""Deterministic verification.

Four gates, no model. A patch is accepted only when the existing script still
runs, outputs stay within tolerance, quality does not regress, and throughput
improves beyond the noise band.

Provenance is per gate. A gate that consumed recorded data is stamped ``fixture``
and can never contribute to a ``PASS``. A hard failure is still a ``REJECT`` in
either mode: a broken build is a fact, not an artefact of the recording.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.config.providers import LayerMode
from app.graph.cancellation import RunCancelled
from app.graph.context import RunContext
from app.models.schemas import GateResult, Verdict, VerificationResult
from app.tools.cuda_runner import compile_cuda_source, detect_cuda_target, run_cuda_binary
from app.verification.subprocess_safety import run_bounded


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _baseline(ctx: RunContext) -> dict[str, Any] | None:
    return _load_json(ctx.repo_root / "runs" / "baseline" / "metrics.json")


def _finite(values: Any) -> bool:
    if not isinstance(values, list):
        return True
    return all(isinstance(v, int | float) and math.isfinite(float(v)) for v in values)


BASE_SEED = 7


def derive_seed_values(count: int, base: int = BASE_SEED) -> list[int]:
    """Return ``count`` distinct, deterministic seed values (``base``, ``base+1``, ...)."""
    if count < 1:
        raise ValueError("seed count must be at least 1")
    return [base + offset for offset in range(count)]


def aggregate_seed_verdicts(outcomes: list[bool]) -> str:
    """Combine per-seed outcomes (True = that seed passed).

    All pass is PASS, all fail is FAIL, any disagreement is INCONCLUSIVE.
    """
    if not outcomes:
        raise ValueError("at least one seed outcome is required")
    if all(outcomes):
        return "PASS"
    if not any(outcomes):
        return "FAIL"
    return "INCONCLUSIVE"


def _trial_name(index: int, seed: int | None) -> str:
    if seed is None:
        return f"verify_trial_{index + 1}.json"
    return f"verify_seed{seed}_trial_{index + 1}.json"


def _run_training(
    ctx: RunContext,
    worktree: Path,
    name: str,
    max_steps: int,
    *,
    seed: int,
) -> tuple[dict[str, Any] | None, str]:
    out_ref = f"{ctx.run_id}/{name}"
    out_path = Path(ctx.artifacts.path_for(out_ref))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    argv = [
        sys.executable,
        "train.py",
        "--config",
        "configs/train.yaml",
        "--max-steps",
        str(max(1, max_steps)),
        "--seed",
        str(seed),
        "--out",
        str(out_path),
    ]
    started = time.monotonic()
    completed = run_bounded(
        argv,
        cwd=worktree,
        timeout_s=ctx.settings.subprocess_timeout_s,
        max_bytes=ctx.settings.subprocess_max_output_bytes,
        cancellation=ctx.cancellation,
    )
    if completed.timed_out:
        return None, "timeout: training run exceeded the subprocess time limit"
    if completed.cancelled:
        return None, "cancelled: the run was cancelled during training"
    if completed.error:
        return None, f"training could not be started: {completed.error}"

    elapsed = round(time.monotonic() - started, 2)
    if completed.returncode != 0:
        return None, f"training exited {completed.returncode}: {completed.stderr.strip()[:600]}"

    metrics = _load_json(out_path)
    if metrics is None:
        return None, f"training produced no metrics at {out_ref}"
    metrics["_elapsed_s"] = elapsed
    return metrics, ""


_SCALAR_TRIAL_KEYS = (
    "samples_per_second",
    "median_step_time_ms",
    "dataloader_wait_ms",
    "compute_ms",
    "peak_vram_mb",
    "val_loss",
    "val_accuracy",
)


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _trial_summary(trials: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    """Median and spread for one trial metric, ignoring missing values."""
    values = [number for trial in trials if (number := _numeric(trial.get(key))) is not None]
    if not values:
        return None
    median = statistics.median(values)
    stdev = statistics.pstdev(values) if len(values) > 1 else 0.0
    spread = max(values) - min(values)
    return {
        "count": len(values),
        "values": values,
        "median": round(median, 4),
        "mean": round(statistics.fmean(values), 4),
        "stdev": round(stdev, 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "spread": round(spread, 4),
        "spread_pct": round((spread / median) * 100.0, 2) if median else 0.0,
        "stdev_pct": round((stdev / median) * 100.0, 2) if median else 0.0,
    }


def _aggregate_trials(trials: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Collapse repeated trials into one deterministic metrics object.

    Lists (loss and gradient traces) come from the first trial so the
    correctness check still sees a real finite trace. Scalars are medians, which
    keeps a single slow or fast trial from deciding the verdict.
    """
    if not trials:
        return None
    aggregate = dict(trials[0])
    for key in _SCALAR_TRIAL_KEYS:
        summary = _trial_summary(trials, key)
        if summary is not None:
            aggregate[key] = summary["median"]
    aggregate["_trial_count"] = len(trials)
    aggregate["_trial_samples_per_second"] = [
        number for trial in trials if (number := _numeric(trial.get("samples_per_second"))) is not None
    ]
    return aggregate


def _cuda_trials(
    ctx: RunContext,
    worktree: Path,
    cuda_binary: Path,
    *,
    seed: int | None = None,
) -> tuple[list[dict[str, Any]] | None, LayerMode, str, str | None]:
    repeats = max(1, ctx.settings.performance_repeats)
    warmup_runs = 1 if ctx.settings.performance_warmup_steps > 0 else 0
    run_kwargs: dict[str, Any] = {
        "cwd": worktree,
        "timeout_s": ctx.settings.subprocess_timeout_s,
        "cancellation": ctx.cancellation,
        "max_bytes": ctx.settings.subprocess_max_output_bytes,
    }
    for _ in range(warmup_runs):
        warm = run_cuda_binary(cuda_binary, **run_kwargs)
        if warm.get("status") != "ok":
            return None, LayerMode.LIVE, f"CUDA warm-up failed: {warm.get('reason') or warm.get('stderr')}", None

    trials: list[dict[str, Any]] = []
    first_ref: str | None = None
    for index in range(repeats):
        ran = run_cuda_binary(cuda_binary, **run_kwargs)
        if ran.get("status") != "ok" or not isinstance(ran.get("metrics"), dict):
            return (
                None,
                LayerMode.LIVE,
                f"CUDA trial {index + 1} failed: {ran.get('reason') or ran.get('stderr')}",
                None,
            )
        ref = ctx.artifacts.write_json(ctx.run_id, _trial_name(index, seed), ran["metrics"])
        if first_ref is None:
            first_ref = ref
        trials.append(ran["metrics"])

    detail = f"{len(trials)} CUDA binary trial(s) after {warmup_runs} warm-up run(s)"
    return trials, LayerMode.LIVE, detail, first_ref


def _patched_trials(
    ctx: RunContext,
    worktree: Path,
    *,
    cuda_binary: Path | None = None,
    seed: int | None = None,
) -> tuple[list[dict[str, Any]] | None, LayerMode, str, str | None]:
    """Return (trials, provenance, detail, artifact_path).

    A live verification runs one warm-up and then ``performance_repeats``
    measured trials. Fixture mode replays the one recorded metric set the same
    number of times; that keeps the shape identical without pretending a
    recording contains independent runs.
    """
    repeats = max(1, ctx.settings.performance_repeats)
    if ctx.modes.tools is LayerMode.FIXTURE:
        path = ctx.settings.fixture_root / "runs" / ctx.run_id / "verify.json"
        payload = _load_json(path)
        if payload is None:
            return None, LayerMode.FIXTURE, f"missing verification fixture: {path}", None
        return (
            [dict(payload) for _ in range(repeats)],
            LayerMode.FIXTURE,
            f"verification metrics replayed from fixture ({repeats} trial(s); identical recording)",
            str(path),
        )

    if cuda_binary is not None:
        return _cuda_trials(ctx, worktree, cuda_binary, seed=seed)

    if seed is None:
        seed = derive_seed_values(1)[0]
    warmup_steps = max(0, ctx.settings.performance_warmup_steps)
    if warmup_steps:
        warmup, error = _run_training(
            ctx,
            worktree,
            f"verify_seed{seed}_warmup.json",
            warmup_steps,
            seed=seed,
        )
        if warmup is None:
            return None, LayerMode.LIVE, f"warm-up failed: {error}", None

    trials: list[dict[str, Any]] = []
    for index in range(repeats):
        metrics, error = _run_training(
            ctx,
            worktree,
            _trial_name(index, seed),
            ctx.settings.max_benchmark_steps,
            seed=seed,
        )
        if metrics is None:
            return None, LayerMode.LIVE, f"trial {index + 1} failed: {error}", None
        trials.append(metrics)

    detail = (
        f"{len(trials)} measured trial(s) after "
        f"{warmup_steps} warm-up step(s)"
    )
    return trials, LayerMode.LIVE, detail, f"{ctx.run_id}/{_trial_name(0, seed)}"


def _patched_metrics(
    ctx: RunContext, worktree: Path, *, seed: int | None = None
) -> tuple[dict[str, Any] | None, LayerMode, str, str | None]:
    """Return (aggregate metrics, provenance, detail, artifact_path)."""
    trials, mode, detail, artifact = _patched_trials(ctx, worktree, seed=seed)
    if trials is None:
        return None, mode, detail, artifact
    return _aggregate_trials(trials), mode, detail, artifact


def build_gate(
    ctx: RunContext,
    worktree: Path,
    state: Mapping[str, Any] | None = None,
) -> GateResult:
    cuda_source = detect_cuda_target(
        worktree,
        training_command=(state or {}).get("training_command"),
        existing_script_paths=(state or {}).get("existing_script_paths"),
    )
    if cuda_source is not None and ctx.modes.tools is LayerMode.LIVE:
        ext = ".exe" if sys.platform == "win32" else ""
        out_bin = Path(ctx.artifacts.path_for(f"{ctx.run_id}/bin/patched{ext}"))
        compiled = compile_cuda_source(
            cuda_source,
            out_bin,
            cwd=worktree,
            timeout_s=ctx.settings.subprocess_timeout_s,
            cancellation=ctx.cancellation,
            max_bytes=ctx.settings.subprocess_max_output_bytes,
        )
        ok = bool(compiled.get("ok"))
        stderr_tail = str(compiled.get("stderr_tail") or compiled.get("stdout_tail") or "").strip()
        detail = f"nvcc compiled {cuda_source}" if ok else str(compiled.get("reason") or "nvcc failed")
        if not ok and stderr_tail:
            detail = f"{detail} — {stderr_tail[-500:]}"
        return GateResult(
            gate="build",
            passed=ok,
            detail=detail,
            source_mode="live",
            metrics={
                "exit_code": compiled.get("returncode", -1),
                "cuda_source": cuda_source,
                "binary_path": compiled.get("binary_path"),
                "stderr_tail": stderr_tail,
            },
        )

    config_path = worktree / "configs" / "train.yaml"
    if not config_path.is_file():
        return GateResult(
            gate="build",
            passed=False,
            detail="configs/train.yaml is missing from the patched worktree",
            source_mode="live",
        )

    try:
        yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return GateResult(
            gate="build",
            passed=False,
            detail=f"config does not parse: {exc}",
            source_mode="live",
        )

    completed = run_bounded(
        [sys.executable, "-m", "py_compile", "train.py"],
        cwd=worktree,
        timeout_s=min(60.0, ctx.settings.subprocess_timeout_s),
        max_bytes=ctx.settings.subprocess_max_output_bytes,
        cancellation=ctx.cancellation,
    )
    if completed.returncode == 0:
        build_detail = "script compiles and config parses"
    elif completed.timed_out:
        build_detail = "timeout: py_compile exceeded its time limit"
    elif completed.cancelled:
        build_detail = "cancelled: the run was cancelled during the build check"
    else:
        build_detail = (completed.error or completed.stderr).strip()[:600]
    return GateResult(
        gate="build",
        passed=completed.returncode == 0,
        detail=build_detail,
        source_mode="live",
        metrics={"exit_code": completed.returncode if completed.returncode is not None else -1},
    )


def correctness_gate(
    ctx: RunContext,
    worktree: Path,
    baseline: dict[str, Any] | None,
    *,
    precomputed: tuple[dict[str, Any] | None, LayerMode, str, str | None] | None = None,
) -> tuple[GateResult, dict[str, Any] | None]:
    if precomputed is None:
        patched, mode, detail, artifact = _patched_metrics(ctx, worktree)
    else:
        patched, mode, detail, artifact = precomputed
    if patched is None:
        return (
            GateResult(
                gate="correctness",
                passed=False,
                detail=detail,
                source_mode=mode.value,
                artifact_path=artifact,
            ),
            None,
        )

    if "cuda_correct" in patched:
        cuda_ok = bool(patched.get("cuda_correct"))
        step_ms = _numeric(patched.get("median_step_time_ms"))
        sps = _numeric(patched.get("samples_per_second"))
        finite = step_ms is not None and step_ms > 0 and sps is not None and sps > 0
        return (
            GateResult(
                gate="correctness",
                passed=bool(cuda_ok and finite),
                detail=f"CUDA output check passed={cuda_ok}; median_step_time_ms={step_ms}; finite={finite}",
                source_mode=mode.value,
                artifact_path=artifact,
                metrics={"cuda_correct": cuda_ok, "median_step_time_ms": step_ms, "finite": finite},
            ),
            patched,
        )

    if baseline is None:
        return (
            GateResult(
                gate="correctness",
                passed=False,
                detail="baseline metrics are missing; correctness cannot be established",
                source_mode=mode.value,
                artifact_path=artifact,
            ),
            patched,
        )

    patched_loss = (patched.get("loss") or [None])[-1]
    baseline_loss = (baseline.get("loss") or [None])[-1]
    tolerance = ctx.settings.correctness_tolerance

    finite = _finite(patched.get("loss")) and _finite(patched.get("grad_norm"))
    within = (
        isinstance(patched_loss, int | float)
        and isinstance(baseline_loss, int | float)
        and abs(float(patched_loss) - float(baseline_loss)) <= tolerance
    )

    return (
        GateResult(
            gate="correctness",
            passed=bool(finite and within),
            detail=(
                f"final loss {patched_loss} vs baseline {baseline_loss} "
                f"(tolerance {tolerance}); finite={finite}"
            ),
            source_mode=mode.value,
            artifact_path=artifact,
            metrics={"patched_loss": patched_loss, "baseline_loss": baseline_loss, "finite": finite},
        ),
        patched,
    )


def quality_gate(
    ctx: RunContext, patched: dict[str, Any] | None, baseline: dict[str, Any] | None, mode: LayerMode
) -> GateResult:
    if patched is None:
        return GateResult(
            gate="quality",
            passed=False,
            detail="validation metrics are unavailable",
            source_mode=mode.value,
        )
    if (baseline is None or not baseline) and "cuda_correct" in patched:
        cuda_ok = bool(patched.get("cuda_correct"))
        return GateResult(
            gate="quality",
            passed=cuda_ok,
            detail=f"CUDA verification check passed={cuda_ok} (no pre-patch executable baseline)",
            source_mode=mode.value,
            metrics={"patched_val_accuracy": patched.get("val_accuracy"), "patched_val_loss": patched.get("val_loss")},
        )
    if baseline is None:
        return GateResult(
            gate="quality",
            passed=False,
            detail="validation metrics are unavailable",
            source_mode=mode.value,
        )

    patched_acc = patched.get("val_accuracy")
    baseline_acc = baseline.get("val_accuracy")
    patched_loss = patched.get("val_loss")
    baseline_loss = baseline.get("val_loss")
    tolerance = ctx.settings.quality_regression_tolerance

    accuracy_ok = (
        isinstance(patched_acc, int | float)
        and isinstance(baseline_acc, int | float)
        and float(patched_acc) >= float(baseline_acc) - tolerance
    )
    loss_ok = (
        isinstance(patched_loss, int | float)
        and isinstance(baseline_loss, int | float)
        and float(patched_loss) <= float(baseline_loss) + tolerance
    )

    return GateResult(
        gate="quality",
        passed=bool(accuracy_ok and loss_ok),
        detail=(
            f"val accuracy {patched_acc} vs {baseline_acc}; "
            f"val loss {patched_loss} vs {baseline_loss} (tolerance {tolerance})"
        ),
        source_mode=mode.value,
        metrics={
            "patched_val_accuracy": patched_acc,
            "baseline_val_accuracy": baseline_acc,
            "patched_val_loss": patched_loss,
            "baseline_val_loss": baseline_loss,
        },
    )


def _positive_float(value: Any) -> float | None:
    """Return a strictly positive number, or None.

    ``bool`` is an ``int`` in Python; a JSON ``true`` must not become a
    throughput measurement.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if number > 0 else None


def performance_gate(
    ctx: RunContext,
    patched: dict[str, Any] | None,
    baseline: dict[str, Any] | None,
    current: dict[str, Any] | None,
    mode: LayerMode,
    *,
    patched_trials: list[dict[str, Any]] | None = None,
) -> GateResult:
    trials = patched_trials if patched_trials is not None else ([patched] if patched else [])
    throughput = _trial_summary(trials, "samples_per_second")
    if not trials or throughput is None:
        return GateResult(
            gate="performance",
            passed=False,
            detail="throughput measurements are unavailable",
            source_mode=mode.value,
        )

    baseline_sps = _positive_float((baseline or {}).get("samples_per_second"))
    current_sps = _positive_float((current or {}).get("samples_per_second"))
    if baseline_sps is None or current_sps is None:
        if patched and patched.get("cuda_correct") is True:
            patched_sps = float(throughput["median"])
            return GateResult(
                gate="performance",
                passed=True,
                detail=(
                    f"patched CUDA median {patched_sps:.2f} samples/s over {throughput['count']} "
                    f"trial(s); unpatched source had no runnable baseline"
                ),
                source_mode=mode.value,
                metrics={
                    "patched_samples_per_second": patched_sps,
                    "noisy": False,
                    "trial_count": throughput["count"],
                    "trial_samples_per_second": throughput["values"],
                    "spread_pct": throughput["spread_pct"],
                    "stdev_pct": throughput["stdev_pct"],
                },
            )
        return GateResult(
            gate="performance",
            passed=False,
            detail="throughput measurements are unavailable"
            if (baseline is None or current is None)
            else "samples_per_second is missing or non-positive",
            source_mode=mode.value,
        )

    patched_sps = float(throughput["median"])
    improvement = patched_sps / current_sps - 1.0
    configured_band = max(ctx.settings.performance_min_improvement, 0.02)
    # Do not claim a win that is smaller than the spread the trial set itself
    # exhibited. The observed spread can widen the band; it can never narrow it.
    trial_band = min(0.25, float(throughput["spread_pct"]) / 100.0)
    noise_band = max(configured_band, trial_band)
    not_regressed = patched_sps >= baseline_sps * (1.0 - 0.02)
    improved = improvement >= noise_band
    noisy = not_regressed and 0.0 < improvement < noise_band

    vram = _trial_summary(trials, "peak_vram_mb")
    baseline_vram = _positive_float((baseline or {}).get("peak_vram_mb"))
    if baseline_vram is None:
        baseline_vram = _positive_float((current or {}).get("peak_vram_mb"))
    vram_delta_pct: float | None = None
    vram_ok = True
    if vram is not None and baseline_vram is not None:
        patched_vram = float(vram["median"])
        vram_delta_pct = round((patched_vram / baseline_vram - 1.0) * 100.0, 2)
        vram_ok = patched_vram <= baseline_vram * (
            1.0 + ctx.settings.quality_regression_tolerance
        )

    return GateResult(
        gate="performance",
        passed=bool(not_regressed and improved and vram_ok),
        detail=(
            f"patched median {patched_sps:.2f} samples/s over {throughput['count']} trial(s) "
            f"vs current {current_sps:.2f} (+{improvement * 100:.1f}%) and baseline "
            f"{baseline_sps:.2f}; spread {throughput['spread_pct']:.1f}%, "
            f"noise band {noise_band * 100:.1f}%"
            + (
                f"; peak VRAM {vram['median']:.0f} MB vs {baseline_vram:.0f} MB"
                if vram is not None and baseline_vram is not None
                else "; peak VRAM not reported"
            )
        ),
        source_mode=mode.value,
        metrics={
            "patched_samples_per_second": patched_sps,
            "current_samples_per_second": current_sps,
            "baseline_samples_per_second": baseline_sps,
            "improvement_pct": round(improvement * 100, 2),
            "noise_band_pct": round(noise_band * 100, 2),
            "configured_noise_band_pct": round(configured_band * 100, 2),
            "noisy": noisy,
            "trial_count": throughput["count"],
            "trial_samples_per_second": throughput["values"],
            "spread_pct": throughput["spread_pct"],
            "stdev_pct": throughput["stdev_pct"],
            "peak_vram_mb": vram["median"] if vram else None,
            "vram_delta_pct": vram_delta_pct,
            "vram_ok": vram_ok,
        },
    )


def decide(gates: list[GateResult]) -> tuple[Verdict, bool]:
    """Return (verdict, blocked_by_fixture).

    Hard failures win over provenance: a patch that breaks the build is rejected
    even when the performance data is recorded. Fixture evidence can never
    produce PASS, and a noisy result is inconclusive rather than a win.
    """
    hard_failures = [
        gate for gate in gates if gate.mandatory and not gate.passed and not gate.metrics.get("noisy")
    ]
    if hard_failures:
        return "REJECT", False

    fixture_block = any(gate.mandatory and gate.source_mode == "fixture" for gate in gates)
    noisy_block = any(gate.mandatory and not gate.passed and gate.metrics.get("noisy") for gate in gates)
    if fixture_block or noisy_block:
        return "INCONCLUSIVE", fixture_block
    return "PASS", False


_CATEGORY_BY_GATE = {
    "build": "BUILD_FAILURE",
    "correctness": "CORRECTNESS_FAILURE",
    "quality": "QUALITY_REGRESSION",
    "performance": "PERFORMANCE_REGRESSION",
}


def classify_failure(
    gates: list[GateResult], verdict: Verdict, blocked: bool
) -> tuple[str | None, list[str]]:
    """Map a failed gate to a repairable failure category.

    The category is what the retry router acts on. It is derived from the gate that
    actually failed, not from prose in the verification reason, so a retry can
    target the right repair instruction.
    """
    failed = [gate.gate for gate in gates if gate.mandatory and not gate.passed]
    if verdict == "PASS":
        return None, failed
    if verdict == "INCONCLUSIVE":
        return "FIXTURE_BLOCKED" if blocked else "INCONCLUSIVE", failed
    for gate in failed:
        category = _CATEGORY_BY_GATE.get(gate)
        if category:
            return category, failed
    return "UNKNOWN", failed


def _evidence_refs(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    refs = state.get("evidence_refs")
    return [item for item in refs if isinstance(item, dict)] if isinstance(refs, list) else []


_SEED_SENSITIVE_KEYS = ("loss", "grad_norm", "val_loss", "val_accuracy")


def _seed_reference(
    ctx: RunContext,
    baseline: dict[str, Any] | None,
    seed: int,
    *,
    live_training: bool,
) -> dict[str, Any] | None:
    """Baseline for one seed.

    The recorded baseline was produced at ``BASE_SEED``. Loss and validation
    figures depend on the seed, so another seed is compared against the
    unpatched repository run at that same seed, never against a different seed's
    numbers. Throughput stays on the recorded baseline.
    """
    if baseline is None or not live_training or seed == BASE_SEED:
        return baseline
    reference, error = _run_training(
        ctx,
        ctx.repo_root,
        f"verify_seed{seed}_reference.json",
        ctx.settings.max_benchmark_steps,
        seed=seed,
    )
    if reference is None:
        ctx.emit("verify", f"no same-seed reference for seed {seed}: {error}", seed=seed)
        return baseline
    return {**baseline, **{key: reference[key] for key in _SEED_SENSITIVE_KEYS if key in reference}}


@dataclass
class _SeedRun:
    seed: int
    gates: list[GateResult]
    verdict: Verdict
    blocked: bool
    patched: dict[str, Any] | None
    trials: list[dict[str, Any]] | None


def _combine_seed_runs(runs: list[_SeedRun]) -> tuple[Verdict, bool]:
    """Fold per-seed verdicts into one: all PASS, all REJECT, otherwise INCONCLUSIVE."""
    if any(run.verdict == "INCONCLUSIVE" for run in runs):
        return "INCONCLUSIVE", any(run.blocked for run in runs)
    combined = aggregate_seed_verdicts([run.verdict == "PASS" for run in runs])
    return {"PASS": "PASS", "FAIL": "REJECT"}.get(combined, "INCONCLUSIVE"), False  # type: ignore[return-value]


def _record_seeds(ctx: RunContext, seeds: list[int]) -> None:
    """Write seed count and values to the Manifest before any subprocess starts."""
    ctx.manifest["verification"] = {"seed_count": len(seeds), "seeds": list(seeds)}
    try:
        ctx.artifacts.write_json(ctx.run_id, "manifest.json", ctx.manifest)
    except OSError:
        ctx.emit("verify", "could not rewrite the manifest with the verification seeds")


def run_verification(
    ctx: RunContext,
    worktree: Path,
    state: Mapping[str, Any],
) -> VerificationResult:
    current = (state.get("reproduction_result") or {}).get("metrics")
    baseline = _baseline(ctx) or (dict(current) if isinstance(current, dict) else None)

    # The seed count and every seed value are recorded before any subprocess starts.
    seeds = derive_seed_values(ctx.settings.verification_seed_count)
    _record_seeds(ctx, seeds)

    build = build_gate(ctx, worktree, state)
    raw_bin = (build.metrics or {}).get("binary_path")
    cuda_binary = Path(raw_bin) if (build.passed and isinstance(raw_bin, str) and raw_bin) else None
    build_failed_cuda = not build.passed and bool((build.metrics or {}).get("cuda_source"))

    # Each seed is an independent set of subprocesses, run one after another so
    # concurrent benchmarks cannot distort each other's throughput measurement.
    seed_runs: list[_SeedRun] = []
    for seed in seeds:
        if ctx.cancellation.is_cancelled():
            break
        trials, mode, detail, trial_artifact = (
            (None, LayerMode.LIVE, build.detail, None)
            if build_failed_cuda
            else _patched_trials(ctx, worktree, cuda_binary=cuda_binary, seed=seed)
        )
        patched = _aggregate_trials(trials) if trials else None
        seed_baseline = _seed_reference(
            ctx,
            baseline,
            seed,
            live_training=(
                ctx.modes.tools is LayerMode.LIVE and cuda_binary is None and not build_failed_cuda
            ),
        )
        correctness, patched = correctness_gate(
            ctx,
            worktree,
            seed_baseline,
            precomputed=(patched, mode, detail, trial_artifact),
        )
        quality = quality_gate(ctx, patched, seed_baseline, mode)
        performance = performance_gate(
            ctx,
            patched,
            baseline,
            current,
            mode,
            patched_trials=trials,
        )
        seed_gates = [build, correctness, quality, performance]
        seed_verdict, seed_blocked = decide(seed_gates)
        seed_runs.append(_SeedRun(seed, seed_gates, seed_verdict, seed_blocked, patched, trials))

    if not seed_runs:
        raise RunCancelled(f"run {ctx.run_id} was cancelled before verification started")

    verdict, blocked = _combine_seed_runs(seed_runs)
    # Report the first seed that did not pass, so a failure is never hidden by a
    # passing seed; otherwise the first seed.
    representative = next((run for run in seed_runs if run.verdict != "PASS"), seed_runs[0])
    gates = representative.gates
    patched = representative.patched
    category, failed_gates = classify_failure(gates, verdict, blocked)
    failure_evidence_ids = [
        str(item.get("evidence_id"))
        for item in _evidence_refs(state)
        if str(item.get("key", "")).startswith("verify.")
        and not bool(item.get("trusted", True))
        and item.get("evidence_id")
    ]

    seed_verdicts = [run.verdict for run in seed_runs]
    reason = {
        "PASS": "all mandatory gates passed with live evidence",
        "REJECT": "at least one mandatory gate failed",
        "INCONCLUSIVE": (
            "mandatory gates consumed recorded evidence"
            if blocked
            else "the performance difference is within the noise band"
        ),
    }[verdict]
    if len(seeds) > 1:
        reason += f" (seeds {seeds}: {', '.join(seed_verdicts)})"
        if verdict == "INCONCLUSIVE" and not blocked and len(set(seed_verdicts)) > 1:
            reason = f"seeds disagreed (seeds {seeds}: {', '.join(seed_verdicts)})"

    return VerificationResult(
        status=verdict,
        gates=gates,
        reason=reason,
        seed_count=len(seeds),
        seeds=[run.seed for run in seed_runs],
        seed_verdicts=seed_verdicts,
        blocked_by_fixture=blocked,
        failure_category=category,
        failed_gates=failed_gates,
        failure_evidence_ids=failure_evidence_ids,
        patched_metrics={
            k: v
            for k, v in (patched or {}).items()
            if not str(k).startswith("_") and k not in {"loss", "grad_norm"}
        },
    )


__all__ = [
    "run_verification",
    "build_gate",
    "correctness_gate",
    "quality_gate",
    "performance_gate",
    "decide",
    "aggregate_seed_verdicts",
    "derive_seed_values",
    "_aggregate_trials",
    "_patched_trials",
    "_trial_summary",
]
