"""N16 — run the deterministic verifier and record per-gate provenance."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

from langgraph.runtime import Runtime

from app.evidence.patch_lifecycle import (
    PatchLifecycleError,
    PatchLifecycleState,
    PatchLifecycleStore,
)
from app.evidence.profile_db import ProfileDatabase, compute_profile_comparison
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.nodes.common import add_evidence, evidence_snapshot
from app.tools.cuda_runner import detect_cuda_target
from app.tools.nsight import profile_nsight_pair
from app.tools.policy import PathPolicy
from app.verification.verifier import run_verification

log = logging.getLogger(__name__)

_WEIGHT = {
    "build": "repository",
    "correctness": "measurement",
    "quality": "measurement",
    "performance": "measurement",
}

# A category is repairable only when another patch can plausibly change the gate
# that failed. An INCONCLUSIVE verdict is not repairable: the patch is not known
# to be wrong, and retrying would only burn the budget.
_REPAIRABLE = {
    "BUILD_FAILURE",
    "CORRECTNESS_FAILURE",
    "QUALITY_REGRESSION",
    "PERFORMANCE_REGRESSION",
}

_REPAIR_INSTRUCTIONS = {
    "BUILD_FAILURE": (
        "The patched tree did not run. Read the build gate's stderr and correct only "
        "the lines that broke execution."
    ),
    "CORRECTNESS_FAILURE": (
        "The patched script produced different outputs. Preserve the published "
        "semantics while keeping the throughput change."
    ),
    "QUALITY_REGRESSION": (
        "Validation accuracy regressed beyond tolerance. Narrow the patch so it does "
        "not change training or model behaviour."
    ),
    "PERFORMANCE_REGRESSION": (
        "Throughput is still below baseline. Target the input pipeline or the "
        "configuration that the evidence identifies, not unrelated code."
    ),
}


def _lifecycle_store(ctx: RunContext) -> PatchLifecycleStore:
    return PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")


def _transition(
    ctx: RunContext,
    target: PatchLifecycleState,
    *,
    expected: PatchLifecycleState | None = None,
    details: dict[str, Any] | None = None,
) -> str | None:
    try:
        record = _lifecycle_store(ctx).transition(
            ctx.run_id,
            target,
            expected=expected,
            details=details,
        )
    except PatchLifecycleError as exc:
        ctx.emit(
            "verify",
            f"patch lifecycle transition failed: {exc}",
            lifecycle_error=True,
        )
        return None
    return str(record["state"])


def _baseline_metrics(ctx: RunContext, state: WarpTraceState) -> dict[str, Any]:
    current = (state.get("reproduction_result") or {}).get("metrics")
    if isinstance(current, dict) and current:
        return current
    path = ctx.repo_root / "runs" / "baseline" / "metrics.json"
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            pass
    return {}


def verify(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    worktree = state.get("worktree_id")
    attempt = int(state.get("repair_attempt") or 0)

    if not worktree or not Path(worktree).is_dir():
        ctx.emit("verify", "cannot verify: no patched worktree")
        try:
            ctx.artifact_emitter.fail(
                "verification_summary",
                f"attempt:{attempt}",
                "no patched worktree was available",
                payload={"error": "no patched worktree was available"},
            )
        except Exception:  # noqa: BLE001 - artifact emission must never fail the node
            log.exception("failed to emit verification_summary artifact (no worktree)")
        return {
            "verification_result": {
                "status": "REJECT",
                "gates": [],
                "reason": "no patched worktree was available",
                "blocked_by_fixture": False,
            },
            "patch_lifecycle_state": state.get("patch_lifecycle_state"),
            "run_status": "failed",
            "current_node": "verify",
        }

    start_event = ctx.emit("verify", f"starting verification attempt {attempt}", attempt=attempt)
    try:
        ctx.artifact_emitter.upsert(
            "verification_summary",
            f"attempt:{attempt}",
            status="streaming",
            payload={"attempt": attempt},
            related_event_ids=[start_event["seq"]] if start_event else None,
        )
    except Exception:  # noqa: BLE001 - artifact emission must never fail the node
        log.exception("failed to emit streaming verification_summary artifact")

    _transition(
        ctx,
        PatchLifecycleState.VERIFYING,
        expected=PatchLifecycleState.APPLIED_TO_COPY,
        details={"worktree": worktree},
    )
    result = run_verification(ctx, Path(worktree), state)

    for gate in result.gates:
        add_evidence(
            ctx,
            key=f"verify.{gate.gate}",
            kind="verification",
            source="deterministic-verifier",
            summary=f"{gate.gate} gate: {'pass' if gate.passed else 'fail'} - {gate.detail}",
            weight_class=_WEIGHT.get(gate.gate, "measurement") if gate.passed else "assertion",
            detail=gate.metrics,
            artifact_path=gate.artifact_path,
            trusted=gate.passed,
            source_mode=gate.source_mode,
        )

    patched_nsight: dict[str, Any] = {
        "nsys": {"status": "unavailable", "tool": "nsys", "phase": "patched", "reason": "disabled"},
        "ncu": {"status": "unavailable", "tool": "ncu", "phase": "patched", "reason": "disabled"},
    }
    if ctx.settings.enable_nsight_profiling and result.status != "REJECT":
        target_argv: list[str] | None = None
        cuda_source = detect_cuda_target(
            Path(worktree),
            training_command=state.get("training_command"),
            existing_script_paths=state.get("existing_script_paths"),
        )
        if cuda_source is not None:
            ext = ".exe" if sys.platform == "win32" else ""
            patched_bin = Path(ctx.artifacts.path_for(f"{ctx.run_id}/bin/patched{ext}"))
            if patched_bin.is_file():
                target_argv = [str(patched_bin)]

        patched_nsight = profile_nsight_pair(
            run_id=ctx.run_id,
            phase="patched",
            cwd=Path(worktree),
            command=state.get("training_command"),
            policy=PathPolicy(Path(worktree)),
            artifacts=ctx.artifacts,
            settings=ctx.settings,
            mode=ctx.modes.tools,
            target_argv=target_argv,
        )

    before_metrics = _baseline_metrics(ctx, state)
    after_metrics = dict(result.patched_metrics or {})
    comparison = compute_profile_comparison(
        before_metrics,
        after_metrics,
        before_nsight=state.get("current_nsight"),
        after_nsight=patched_nsight,
    )

    profile_db = ProfileDatabase(ctx.settings.profile_db)
    patched_profile_id = profile_db.record_profile(
        run_id=ctx.run_id,
        phase="patched",
        repo_root=ctx.repo_root,
        target_sha=state.get("target_sha"),
        command=state.get("training_command"),
        source_mode=ctx.modes.tools.value,
        metrics=after_metrics,
        nsys=patched_nsight["nsys"],
        ncu=patched_nsight["ncu"],
    )
    profile_db.record_comparison(
        run_id=ctx.run_id,
        baseline_profile_id=state.get("current_profile_id"),
        patched_profile_id=patched_profile_id,
        verdict=result.status,
        comparison=comparison,
    )

    artifact = ctx.artifacts.write_json(ctx.run_id, "verification.json", result.model_dump())
    target_state = {
        "PASS": PatchLifecycleState.VERIFICATION_PASSED,
        "REJECT": PatchLifecycleState.VERIFICATION_FAILED,
        "INCONCLUSIVE": PatchLifecycleState.VERIFICATION_INCONCLUSIVE,
    }[result.status]
    lifecycle_state = _transition(
        ctx,
        target_state,
        expected=PatchLifecycleState.VERIFYING,
        details={
            "status": result.status,
            "verification": result.model_dump(),
            "artifact_path": artifact,
            "worktree": worktree,
        },
    )

    final_event = ctx.emit(
        "verify",
        f"verdict {result.status} ({len(result.failed_gates)} failed gate(s))",
        status=result.status,
        blocked_by_fixture=result.blocked_by_fixture,
        lifecycle_state=lifecycle_state,
        patched_profile_id=patched_profile_id,
        highlights=comparison.get("highlights", []),
    )

    try:
        checks = [
            {"name": gate.gate, "result": "passed" if gate.passed else "failed", "detail": gate.detail}
            for gate in result.gates
        ]
        n_passed = sum(1 for gate in result.gates if gate.passed)
        n_failed = sum(1 for gate in result.gates if not gate.passed)
        n_skipped = 0

        live_gates = any(gate.source_mode == "live" for gate in result.gates)
        fixture_gates = any(gate.source_mode == "fixture" for gate in result.gates)
        if result.blocked_by_fixture and not live_gates:
            provenance = "fixture"
        elif live_gates and fixture_gates:
            provenance = "mixed"
        elif fixture_gates and not live_gates:
            provenance = "fixture"
        else:
            provenance = "live"

        related_ids = []
        if start_event:
            related_ids.append(start_event["seq"])
        if final_event:
            related_ids.append(final_event["seq"])

        ctx.artifact_emitter.upsert(
            "verification_summary",
            f"attempt:{attempt}",
            status="complete",
            payload={
                "attempt": attempt,
                "status": result.status,
                "checks": checks,
                "counts": {"passed": n_passed, "failed": n_failed, "skipped": n_skipped},
                "highlights": comparison.get("highlights", []),
            },
            provenance=provenance,
            related_event_ids=related_ids or None,
        )
    except Exception:  # noqa: BLE001 - artifact emission must never fail the node
        log.exception("failed to emit complete verification_summary artifact")

    hypotheses = _resolve_hypotheses(ctx, state, result, attempt)

    lifecycle_errors: list[dict[str, Any]] = []
    if lifecycle_state is None:
        lifecycle_errors.append(
            {
                "node": "verify",
                "error": f"patch lifecycle could not record verification {result.status}",
            }
        )

    return {
        "verification_result": {**result.model_dump(), "artifact_path": artifact},
        **({"errors": lifecycle_errors} if lifecycle_errors else {}),
        "patch_lifecycle_state": lifecycle_state,
        "patched_nsight": patched_nsight,
        "patched_profile_id": patched_profile_id,
        "profile_comparison": comparison,
        "run_status": result.status.lower(),
        "current_node": "verify",
        **({"hypotheses": hypotheses} if hypotheses is not None else {}),
        **evidence_snapshot(ctx),
    }


def _hypothesis_conditions(state: WarpTraceState, result: Any) -> dict[str, Any]:
    """GPU, configuration and seed facts available when the verdict was reached."""
    conditions: dict[str, Any] = {"verdict": result.status}
    gpu = state.get("gpu_observations") or []
    if gpu:
        first = gpu[0] if isinstance(gpu[0], dict) else {}
        detail = first.get("detail") if isinstance(first.get("detail"), dict) else first
        for key in ("gpu", "gpu_name", "driver_version", "cuda_version"):
            if isinstance(detail, dict) and detail.get(key) is not None:
                conditions[key] = detail[key]
    if state.get("training_command"):
        conditions["training_command"] = state.get("training_command")
    if state.get("existing_script_paths"):
        conditions["scripts"] = list(state.get("existing_script_paths") or [])
    if getattr(result, "seeds", None):
        conditions["seeds"] = list(result.seeds)
        conditions["seed_verdicts"] = list(result.seed_verdicts or [])
    if getattr(result, "failure_category", None):
        conditions["failure_category"] = result.failure_category
    return conditions


def _resolve_hypotheses(
    ctx: RunContext, state: WarpTraceState, result: Any, attempt: int
) -> list[dict[str, Any]] | None:
    """Resolve proposed hypotheses from the verdict once it is final for this run.

    A REJECT that will be retried does not falsify the diagnosis yet, so it is
    left proposed until the last attempt.
    """
    ledger = getattr(ctx, "hypothesis_ledger", None)
    if ledger is None:
        return None
    status = str(result.status)
    if status == "REJECT":
        category = str(getattr(result, "failure_category", None) or "UNKNOWN")
        if category in _REPAIRABLE and attempt < ctx.settings.max_repair_attempts:
            return None
        # A gate that could not measure anything is not evidence that the
        # hypothesis is wrong: keep the outcome unresolved so the learning loop
        # never stores a "failed approach" that was never actually measured.
        unmeasured = any(
            not getattr(gate, "passed", True)
            and any(
                marker in str(getattr(gate, "detail", "") or "").lower()
                for marker in ("unavailable", "missing", "cannot be established")
            )
            for gate in getattr(result, "gates", None) or []
        )
        verdict = "INCONCLUSIVE" if unmeasured else "FAIL"
    elif status in {"PASS", "INCONCLUSIVE"}:
        verdict = status
    else:
        return None
    try:
        count = ledger.resolve_all(verdict, conditions=_hypothesis_conditions(state, result))
    except Exception:  # noqa: BLE001 - bookkeeping must not break verification
        log.exception("failed to resolve hypotheses for run %s", ctx.run_id)
        return None
    if count:
        ctx.emit("verify", f"{count} hypothesis(es) resolved by verdict {verdict}", kind="hypothesis",
                 hypotheses=ledger.as_list())
    return ledger.as_list()


def retry_router(state: WarpTraceState, runtime: Runtime[RunContext]) -> str:
    result = state.get("verification_result") or {}
    status = result.get("status")
    if status in {"PASS", "INCONCLUSIVE"}:
        if (state.get("candidate_patch") or {}).get("diff"):
            return "approval_gate"
        return "final_report"
    if status != "REJECT":
        return "final_report"

    category = str(result.get("failure_category") or "UNKNOWN")
    if category not in _REPAIRABLE:
        runtime.context.emit(
            "retry_router",
            f"no retry for failure category {category}",
            category=category,
        )
        return "final_report"

    attempt = int(state.get("repair_attempt") or 0)
    if attempt < runtime.context.settings.max_repair_attempts:
        previous = state.get("retry_context") or {}
        previous_patch = previous.get("previous_patch") or {}
        current_patch = state.get("candidate_patch") or {}
        previous_diff = previous_patch.get("diff")
        current_diff = current_patch.get("diff")
        if previous_diff and current_diff and previous_diff == current_diff:
            runtime.context.emit(
                "retry_router",
                "no retry: the repair produced the same patch that just failed",
                category=category,
                attempt=attempt,
            )
            return "final_report"
        return "retry_prepare"
    return "final_report"


def retry_prepare(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    attempt = int(state.get("repair_attempt") or 0) + 1
    result = state.get("verification_result") or {}
    category = str(result.get("failure_category") or "UNKNOWN")
    failed_gates = [
        gate for gate in result.get("gates", []) if gate.get("mandatory", True) and not gate.get("passed")
    ]
    instruction = _REPAIR_INSTRUCTIONS.get(
        category, "Repair the failure without changing unrelated behaviour."
    )
    gate_details = " ".join(str(gate.get("detail") or "") for gate in failed_gates).lower()
    if any(
        marker in gate_details
        for marker in (
            "cuda warm-up failed",
            "cuda binary produced no output",
            "no correctness marker",
            "cuda transcript",
        )
    ):
        instruction = (
            f"{instruction} Because this is a CUDA target, ensure host main() validates GPU "
            "outputs against a deterministic reference (checking finiteness and tolerance) and "
            "prints 'Results are CORRECT' (or 'Results are incorrect' + exit non-zero on failure) "
            "along with 'GPU average time: <value> milliseconds'."
        )
    retry_context = {
        "attempt": attempt,
        "failure_category": category,
        "failed_gates": failed_gates,
        "failure_evidence_ids": list(result.get("failure_evidence_ids") or []),
        "previous_patch": state.get("candidate_patch"),
        "instruction": instruction,
    }
    runtime.context.emit(
        "retry_prepare",
        f"repair attempt {attempt} targeting {category}",
        category=category,
        failed_gates=[gate.get("gate") for gate in failed_gates],
        attempt=attempt,
    )
    return {
        "repair_attempt": attempt,
        "retry_decision": "RETRY",
        "retry_context": retry_context,
        "current_node": "retry_prepare",
    }


__all__ = ["verify", "retry_router", "retry_prepare"]
