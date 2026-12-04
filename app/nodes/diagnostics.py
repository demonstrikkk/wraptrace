"""N08–N10 — parallel diagnostics.

Each branch gathers the cheapest evidence that can confirm or falsify a class of
cause. The specialists deepen these observations later; the branches themselves
are deterministic and run in every mode.
"""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.nodes.common import call_tool, evidence_snapshot, record_tool_result
from app.tools.cuda_runner import detect_cuda_target


def gpu_diagnostics(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    branches = (state.get("routing_decision") or {}).get("branches", [])
    if "GPU_DIAGNOSTICS" not in branches:
        return {"gpu_observations": []}

    telemetry = call_tool(ctx, "collect_gpu_telemetry", run_id=ctx.run_id)
    telemetry.pop("_event", None)
    record_tool_result(ctx, "collect_gpu_telemetry", telemetry)

    observations = [telemetry]
    ctx.emit(
        "gpu_diagnostics",
        (
            f"GPU {telemetry.get('gpu_utilization_percent')}% utilised"
            if telemetry.get("status") == "ok"
            else "GPU telemetry unavailable"
        ),
    )
    return {
        "gpu_observations": observations,
        **evidence_snapshot(ctx),
    }


def training_diagnostics(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    branches = (state.get("routing_decision") or {}).get("branches", [])
    if "TRAINING_DIAGNOSTICS" not in branches:
        return {"training_observations": []}

    metrics = call_tool(ctx, "inspect_training_metrics", run_id=ctx.run_id)
    metrics.pop("_event", None)
    record_tool_result(ctx, "inspect_training_metrics", metrics)

    observations = [metrics]
    summary = metrics.get("summary") or {}
    ctx.emit(
        "training_diagnostics",
        (
            f"loss {summary.get('loss_start')} -> {summary.get('loss_end')}, "
            f"val acc {summary.get('val_accuracy')}"
            if metrics.get("status") == "ok"
            else "training metrics unavailable"
        ),
    )
    return {
        "training_observations": observations,
        **evidence_snapshot(ctx),
    }


def source_inspection(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    branches = (state.get("routing_decision") or {}).get("branches", [])
    if "SOURCE_INSPECTION" not in branches:
        return {"code_context": {}}

    history = call_tool(ctx, "inspect_git_history", limit=20)
    history.pop("_event", None)
    record_tool_result(ctx, "inspect_git_history", history)

    config_candidates = ["configs/train.yaml", "configs/train.yml", "config.yaml"]
    files: dict[str, Any] = {}
    inspected: list[dict[str, Any]] = []
    for candidate in config_candidates:
        if not (ctx.repo_root / candidate).is_file():
            continue
        try:
            payload = call_tool(ctx, "inspect_existing_script", path=candidate)
        except Exception:  # noqa: BLE001
            continue
        payload.pop("_event", None)
        if payload.get("status") == "ok":
            files[candidate] = payload.get("content", "")
            inspected.append(payload)
            record_tool_result(ctx, "inspect_existing_script", payload)
            break

    extra_candidates: list[str] = list(state.get("existing_script_paths") or [])
    try:
        cuda_target = detect_cuda_target(
            ctx.repo_root,
            training_command=state.get("training_command"),
            existing_script_paths=extra_candidates,
        )
    except Exception:  # noqa: BLE001 - discovery is best-effort
        cuda_target = None
    if cuda_target and cuda_target not in extra_candidates:
        extra_candidates.insert(0, cuda_target)

    for candidate in extra_candidates[:3]:
        if candidate in files:
            continue
        if not (ctx.repo_root / candidate).is_file():
            continue
        try:
            payload = call_tool(ctx, "inspect_existing_script", path=candidate)
        except Exception:  # noqa: BLE001
            continue
        payload.pop("_event", None)
        if payload.get("status") == "ok":
            files[candidate] = payload.get("content", "")
            inspected.append(payload)
            record_tool_result(ctx, "inspect_existing_script", payload)

    code_context = {
        "history": history,
        "files": files,
        "inspected": inspected,
        "base_sha": state.get("base_sha"),
        "target_sha": state.get("target_sha"),
    }

    ctx.emit(
        "source_inspection",
        f"inspected {len(files)} config file(s) and {len(history.get('commits', []))} commit(s)",
    )
    return {
        "code_context": code_context,
        "suspect_commits": history.get("commits", [])[:5],
        **evidence_snapshot(ctx),
    }


__all__ = ["gpu_diagnostics", "training_diagnostics", "source_inspection"]
