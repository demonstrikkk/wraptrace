"""Shared node helpers.

Nodes are thin. They validate, call a port, record evidence, and return a state
slice. Anything that would make a node non-deterministic is pushed into a port or
a tool where it can be recorded and tested.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from app.config.providers import LayerMode
from app.evidence.ledger import EvidenceLedger
from app.graph.context import RunContext
from app.models.errors import (
    BudgetExhausted,
    FixtureExhausted,
    FixtureMiss,
    PolicyViolation,
    ProviderUnavailable,
)

# Errors that represent a deterministic rejection or a bad call. Retrying them
# only burns budget and hides the real cause.
_PERMANENT_TOOL_ERRORS = (
    BudgetExhausted,
    FixtureExhausted,
    FixtureMiss,
    PolicyViolation,
    KeyError,
    TypeError,
    ValueError,
    FileNotFoundError,
)


def add_evidence(
    ctx: RunContext,
    *,
    key: str,
    kind: str,
    source: str,
    summary: str,
    weight_class: str,
    detail: dict[str, Any] | None = None,
    artifact_path: str | None = None,
    git_sha: str | None = None,
    trusted: bool = True,
    source_mode: Any | None = None,
) -> dict[str, Any]:
    item = ctx.ledger.add(
        key=key,
        kind=kind,
        source=source,
        summary=summary,
        weight_class=weight_class,
        detail=detail,
        artifact_path=artifact_path,
        git_sha=git_sha,
        trusted=trusted,
        source_mode=source_mode,
    )
    ctx.emit("evidence", f"{item['evidence_id']} {summary}", key=key, weight=item["weight"])
    return item


def evidence_snapshot(ctx: RunContext) -> dict[str, Any]:
    return {"evidence_refs": ctx.ledger.all()}


def first_sie_response(
    responses: Any,
    *,
    boundary: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Return the first SIE response without turning an empty batch into a crash."""
    if responses is None:
        return None, f"SIE returned no {boundary} response"
    if not isinstance(responses, list):
        return None, (
            f"SIE returned a malformed {boundary} response container: "
            f"{type(responses).__name__}"
        )
    if not responses:
        return None, f"SIE returned no {boundary} response"
    first = responses[0]
    if not isinstance(first, dict):
        return None, f"SIE returned a malformed {boundary} response"
    return first, None


_SIE_TEXT_LIMIT = 1000
_SIE_RETRY_LIMIT = 400
_CODE_DUMP_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
_CPP_START_RE = re.compile(
    r"(?m)^(?:#include\b|__global__\b|__device__\b|template\s*<|int\s+main\s*\(|void\s+\w+\s*\()"
)


def sie_safe_text(text: str, *, limit: int = _SIE_TEXT_LIMIT) -> str:
    """Keep short SIE inputs verbatim; condense oversized or code-heavy prompts."""
    if len(text) <= limit:
        return text

    condensed = _CODE_DUMP_RE.sub(" [code block omitted] ", text)
    cpp_match = _CPP_START_RE.search(condensed)
    if cpp_match and cpp_match.start() >= 40:
        condensed = condensed[: cpp_match.start()].rstrip() + " [source code omitted]"
    condensed = re.sub(r"\s+", " ", condensed).strip()
    if len(condensed) <= limit:
        return condensed

    cut = condensed[:limit]
    if " " in cut[limit // 2 :]:
        cut = cut.rsplit(" ", 1)[0]
    return cut.strip()


def sie_extract_resilient(
    ctx: RunContext,
    request_builder: Callable[[Any, str, str], dict[str, Any]],
    text: str,
) -> tuple[dict[str, Any], list[dict[str, Any]] | None, str | None]:
    """Call ctx.sie.extract with length protection and transient 5xx resilience."""
    bounded = sie_safe_text(text, limit=_SIE_TEXT_LIMIT)
    request = request_builder(ctx.settings, ctx.run_id, bounded)
    try:
        responses = ctx.sie.extract(
            request["model"],
            request["items"],
            labels=request["labels"],
            instruction=request["instruction"],
        )
        return request, responses, None
    except FixtureMiss as exc:
        # Fixture mode only replays recordings for the exact request it saw. An
        # input that was never recorded (a fresh incident, a different run id) is
        # a missing recording, not a pipeline failure: the caller already knows
        # how to continue with local evidence and mark the result untrusted.
        return request, None, str(exc)
    except ProviderUnavailable as exc:
        msg = str(exc).lower()
        transient = any(
            token in msg for token in ("unavailable after retries", "internal error", "timeout")
        )
        if not transient:
            raise
        if len(bounded) > _SIE_RETRY_LIMIT:
            compact = sie_safe_text(text, limit=_SIE_RETRY_LIMIT)
            if compact != bounded:
                request = request_builder(ctx.settings, ctx.run_id, compact)
                try:
                    responses = ctx.sie.extract(
                        request["model"],
                        request["items"],
                        labels=request["labels"],
                        instruction=request["instruction"],
                    )
                    return request, responses, None
                except ProviderUnavailable as retry_exc:
                    return request, None, str(retry_exc)
        return request, None, str(exc)


def _tool_attempt_limit(ctx: RunContext) -> int:
    try:
        configured = int(getattr(ctx.settings, "max_tool_attempts", 1))
    except (TypeError, ValueError):
        configured = 1
    return max(1, configured)


def _retryable(exc: Exception) -> bool:
    return not isinstance(exc, _PERMANENT_TOOL_ERRORS)


def _normalise_payload(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return payload
    if hasattr(payload, "model_dump"):
        dumped = payload.model_dump()
        if isinstance(dumped, dict):
            return dumped
    return {"status": "ok", "value": payload}


def call_tool(ctx: RunContext, name: str, **kwargs: Any) -> dict[str, Any]:
    """Invoke a registry tool with a bounded retry and record the event.

    Transient failures are retried up to ``max_tool_attempts`` total attempts.
    Deterministic failures such as a policy rejection, a missing fixture, or a
    bad argument are not retried. The final event always carries the attempt
    count so a retry is visible in the timeline rather than silent.
    """
    limit = _tool_attempt_limit(ctx)
    last_error: Exception | None = None

    for attempt in range(1, limit + 1):
        try:
            payload = _normalise_payload(ctx.tools.invoke(name, **kwargs))
        except Exception as exc:  # noqa: BLE001 - tool failure is data, not a crash
            last_error = exc
            if attempt < limit and _retryable(exc):
                metric = getattr(ctx, "metric", None)
                if metric is not None:
                    metric("tool_retries", tool=name, attempt=attempt)
                continue
            event = {
                "tool": name,
                "args": kwargs,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
                "attempts": attempt,
            }
            ctx.emit(
                "tool",
                f"{name} failed: {type(exc).__name__} after {attempt} attempt(s)",
                tool=name,
                attempts=attempt,
                retryable=_retryable(exc),
            )
            return {
                "status": "error",
                "tool": name,
                "reason": f"{type(exc).__name__}: {exc}",
                "attempts": attempt,
                "_event": event,
            }

        status = payload.get("status", "ok")
        event = {
            "tool": name,
            "args": kwargs,
            "status": status,
            "attempts": attempt,
        }
        ctx.emit("tool", f"{name} -> {status}", tool=name, attempts=attempt)
        return {**payload, "_event": event}

    # The loop either returns or raises; this keeps the type checker satisfied.
    assert last_error is not None
    raise last_error


def tool_evidence_key(tool_name: str, payload: dict[str, Any]) -> tuple[str, str, str]:
    """Map a tool result to (evidence key, kind, weight class).

    The mapping is explicit. A new tool without an entry here produces no
    evidence, which is visible in the catalogue rather than silently trusted.
    """
    if tool_name == "collect_gpu_telemetry":
        return "gpu.telemetry", "gpu", "measurement"
    if tool_name == "capture_profiler_trace":
        return "gpu.profile", "gpu", "measurement"
    if tool_name == "run_training_benchmark":
        return "repro.benchmark", "verification", "measurement"
    if tool_name == "benchmark_config_override":
        overrides = payload.get("overrides") or {}
        slug = "_".join(f"{k}_{v}" for k, v in sorted(overrides.items()))
        return f"experiment.{slug}", "verification", "measurement"
    if tool_name == "run_nsight_profiling":
        phase = str(payload.get("phase") or "current")
        return f"gpu.nsight.{phase}", "gpu", "measurement"
    if tool_name == "query_profile_history":
        return "gpu.profile_history", "gpu", "measurement"
    if tool_name == "inspect_training_metrics":
        return "training.metrics", "training", "measurement"
    if tool_name == "detect_nan_inf":
        return "training.nan_scan", "training", "measurement"
    if tool_name == "inspect_validation_quality":
        return "training.validation", "training", "measurement"
    if tool_name == "inspect_git_history":
        return "code.git_history", "source", "repository"
    if tool_name == "get_git_diff":
        return "code.diff", "source", "repository"
    if tool_name == "inspect_existing_script":
        path = str(payload.get("path", ""))
        if path.endswith("configs/train.yaml"):
            return "code.config", "source", "repository"
        stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0] or "file"
        return f"code.file.{stem}", "source", "repository"
    return f"tool.{tool_name}", "tool", "extraction"


def summarise_tool_payload(tool_name: str, payload: dict[str, Any]) -> str:
    status = payload.get("status", "unknown")
    if status != "ok":
        reason = str(payload.get("reason", status))
        stderr = str(payload.get("stderr_tail") or payload.get("stderr") or "").strip()
        stdout = str(payload.get("stdout_tail") or payload.get("stdout") or "").strip()
        diag = stderr or stdout
        if diag and tool_name == "run_training_benchmark":
            return f"{tool_name} unavailable ({reason}: {diag[-300:]})"
        return f"{tool_name} unavailable ({reason})"
    if tool_name == "collect_gpu_telemetry":
        return (
            f"GPU {payload.get('gpu', 'unknown')} at "
            f"{payload.get('gpu_utilization_percent')}% utilisation, "
            f"{payload.get('gpu_memory_used_mb')}/{payload.get('gpu_memory_total_mb')} MB"
        )
    if tool_name == "capture_profiler_trace":
        summary = payload.get("summary", {})
        return (
            f"profiler: mean {summary.get('mean_utilization_percent')}% utilisation, "
            f"idle fraction {summary.get('idle_fraction')}"
        )
    if tool_name == "run_training_benchmark":
        metrics = payload.get("metrics") or {}
        timings = metrics.get("cuda_timings_ms") or payload.get("timings")
        if isinstance(timings, dict):
            non_null = {k: v for k, v in timings.items() if v is not None}
            if non_null:
                timing_text = ", ".join(f"{key}={value}" for key, value in non_null.items())
                return (
                    f"CUDA benchmark: {metrics.get('samples_per_second')} samples/s, "
                    f"step {metrics.get('median_step_time_ms')} ms, "
                    f"correct={metrics.get('cuda_correct')}; {timing_text}"
                )
        return (
            f"benchmark: {metrics.get('samples_per_second')} samples/s, "
            f"step {metrics.get('median_step_time_ms')} ms, "
            f"loader {metrics.get('dataloader_wait_ms')} ms"
        )
    if tool_name == "benchmark_config_override":
        metrics = payload.get("metrics") or {}
        return (
            f"counterfactual {payload.get('overrides')}: "
            f"{metrics.get('samples_per_second')} samples/s, "
            f"loader {metrics.get('dataloader_wait_ms')} ms"
        )
    if tool_name == "run_nsight_profiling":
        summary = payload.get("summary") or {}
        if payload.get("tool") == "ncu":
            return (
                f"ncu: SM {summary.get('sm_throughput_percent')}%, "
                f"DRAM {summary.get('dram_throughput_percent')}%, "
                f"occupancy {summary.get('occupancy_percent')}%"
            )
        return (
            f"nsys: kernel {summary.get('kernel_time_ms')} ms across "
            f"{summary.get('kernel_count')} kernels"
        )
    if tool_name == "query_profile_history":
        comparison = payload.get("comparison") or {}
        metrics = comparison.get("metrics") or {}
        throughput = metrics.get("samples_per_second") or {}
        return (
            f"profile history: {len(payload.get('profiles', []))} records, "
            f"throughput improvement {throughput.get('improvement_pct')}"
        )
    if tool_name == "inspect_training_metrics":
        summary = payload.get("summary", {})
        return (
            f"metrics: {summary.get('samples_per_second')} samples/s, "
            f"loss {summary.get('loss_start')}->{summary.get('loss_end')}, "
            f"val acc {summary.get('val_accuracy')}"
        )
    if tool_name == "detect_nan_inf":
        return f"NaN/Inf scan: {'found' if payload.get('nan_or_inf') else 'none'}"
    if tool_name == "inspect_validation_quality":
        return f"validation: loss {payload.get('val_loss')}, accuracy {payload.get('val_accuracy')}"
    if tool_name == "inspect_git_history":
        return f"git history: {len(payload.get('commits', []))} commits, head {payload.get('head')}"
    if tool_name == "get_git_diff":
        return f"diff: {len(payload.get('files_changed', []))} files changed"
    if tool_name == "inspect_existing_script":
        return f"source: {payload.get('path')} ({payload.get('lines')} lines)"
    return f"{tool_name} ok"


def tool_source_mode(ctx: RunContext, tool_name: str) -> Any:
    """Provenance follows where the data actually came from.

    GPU/profiler/benchmark measurements follow the tool layer's mode. Git and
    source inspection read the real local repository in every mode, so their
    evidence is live even when the measurement layer is recorded.
    """
    source_tools = {
        "inspect_git_history",
        "get_git_diff",
        "inspect_existing_script",
        "resolve_repo_path",
    }
    return LayerMode.LIVE if tool_name in source_tools else ctx.modes.tools


def record_tool_result(
    ctx: RunContext,
    tool_name: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    key, kind, weight_class = tool_evidence_key(tool_name, payload)
    status = payload.get("status", "unknown")
    ok = status == "ok"
    return add_evidence(
        ctx,
        key=key,
        kind=kind,
        source=tool_name,
        summary=summarise_tool_payload(tool_name, payload),
        weight_class=weight_class if ok else "assertion",
        detail=payload,
        trusted=ok,
        source_mode=tool_source_mode(ctx, tool_name),
    )


def parse_tool_message(content: Any) -> dict[str, Any]:
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return {"status": "error", "reason": "tool output was not JSON"}
        return (
            parsed
            if isinstance(parsed, dict)
            else {"status": "error", "reason": "tool output was not an object"}
        )
    return {"status": "error", "reason": f"unsupported tool output type {type(content)!r}"}


def ledger_for_replay(run_id: str, ctx: RunContext, existing: list[dict[str, Any]]) -> EvidenceLedger:
    """Rebuild a ledger after a checkpoint resume."""
    return EvidenceLedger(run_id, ctx.modes.sie, existing)
