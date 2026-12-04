"""Training diagnostics tools.

These read a metrics record and answer three questions a GPU profile cannot:
is the loss numerically healthy, is the model still learning, and did validation
quality change.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from app.config.providers import LayerMode
from app.models.errors import FixtureMiss
from app.tools.registry import ToolDeps, ToolRegistry

ML_AGENT = "ml_specialist"


def _finite(values: list[Any]) -> list[float]:
    out: list[float] = []
    for value in values:
        if isinstance(value, int | float) and math.isfinite(float(value)):
            out.append(float(value))
    return out


def _load_metrics(deps: ToolDeps, run_id: str) -> dict[str, Any]:
    if deps.tools_mode is LayerMode.FIXTURE:
        path = deps.fixture_run_file(run_id, "metrics.json")
        if not path.is_file():
            raise FixtureMiss("training_tools.metrics", f"run={run_id}", [str(path)])
        return json.loads(path.read_text(encoding="utf-8"))

    artifact = deps.artifacts.path_for(f"{run_id}/metrics.json")
    if Path(artifact).is_file():
        return json.loads(Path(artifact).read_text(encoding="utf-8"))

    live_path = deps.repo_root / "runs" / "latest" / "metrics.json"
    if live_path.is_file():
        return json.loads(live_path.read_text(encoding="utf-8"))

    raise FileNotFoundError(
        f"no metrics recorded for run {run_id}; run a benchmark first or provide runs/latest/metrics.json"
    )


def _summarise(metrics: dict[str, Any]) -> dict[str, Any]:
    losses = _finite(list(metrics.get("loss", [])))
    grad_norms = _finite(list(metrics.get("grad_norm", [])))

    loss_start = losses[0] if losses else None
    loss_end = losses[-1] if losses else None
    loss_delta = (
        round(loss_end - loss_start, 4)
        if losses and loss_start is not None and loss_end is not None
        else None
    )

    return {
        "steps": metrics.get("steps"),
        "samples_per_second": metrics.get("samples_per_second"),
        "median_step_time_ms": metrics.get("median_step_time_ms"),
        "gpu_memory_peak_mb": metrics.get("gpu_memory_peak_mb"),
        "dataloader_wait_ms": metrics.get("dataloader_wait_ms"),
        "loss_start": loss_start,
        "loss_end": loss_end,
        "loss_delta": loss_delta,
        "loss_decreasing": (loss_delta is not None and loss_delta < 0),
        "grad_norm_max": max(grad_norms) if grad_norms else None,
        "val_loss": metrics.get("val_loss"),
        "val_accuracy": metrics.get("val_accuracy"),
        "config": metrics.get("config", {}),
    }


def register_training_tools(registry: ToolRegistry, deps: ToolDeps) -> None:
    def inspect_training_metrics(run_id: str) -> dict[str, Any]:
        """Summarise the training metrics recorded for a run."""
        try:
            metrics = _load_metrics(deps, run_id)
        except FileNotFoundError as exc:
            return {"status": "unavailable", "reason": str(exc)}
        return {
            "status": "ok",
            "run_id": run_id,
            "summary": _summarise(metrics),
            "source": deps.tools_mode.value,
        }

    def detect_nan_inf(run_id: str) -> dict[str, Any]:
        """Scan loss and gradient records for non-finite values."""
        try:
            metrics = _load_metrics(deps, run_id)
        except FileNotFoundError as exc:
            return {"status": "unavailable", "reason": str(exc)}

        bad_loss = [
            i
            for i, v in enumerate(metrics.get("loss", []))
            if isinstance(v, int | float) and not math.isfinite(float(v))
        ]
        bad_grad = [
            i
            for i, v in enumerate(metrics.get("grad_norm", []))
            if isinstance(v, int | float) and not math.isfinite(float(v))
        ]
        return {
            "status": "ok",
            "run_id": run_id,
            "nan_or_inf": bool(bad_loss or bad_grad),
            "bad_loss_steps": bad_loss,
            "bad_grad_steps": bad_grad,
            "source": deps.tools_mode.value,
        }

    def inspect_validation_quality(run_id: str) -> dict[str, Any]:
        """Report validation loss and accuracy for a run."""
        try:
            metrics = _load_metrics(deps, run_id)
        except FileNotFoundError as exc:
            return {"status": "unavailable", "reason": str(exc)}
        return {
            "status": "ok",
            "run_id": run_id,
            "val_loss": metrics.get("val_loss"),
            "val_accuracy": metrics.get("val_accuracy"),
            "source": deps.tools_mode.value,
        }

    registry.add(
        name="inspect_training_metrics",
        description="Summarise loss, throughput, step time and validation metrics for a run.",
        fn=inspect_training_metrics,
        permission_level=1,
        agents=(ML_AGENT,),
        group="training",
        source="app/tools/training_tools.py",
    )
    registry.add(
        name="detect_nan_inf",
        description="Scan a run's loss and gradient records for NaN or infinite values.",
        fn=detect_nan_inf,
        permission_level=1,
        agents=(ML_AGENT,),
        group="training",
        source="app/tools/training_tools.py",
    )
    registry.add(
        name="inspect_validation_quality",
        description="Report validation loss and accuracy for a run.",
        fn=inspect_validation_quality,
        permission_level=1,
        agents=(ML_AGENT,),
        group="training",
        source="app/tools/training_tools.py",
    )


__all__ = ["register_training_tools", "ML_AGENT", "_summarise"]
