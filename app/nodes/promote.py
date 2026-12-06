"""N17b - promote an approved, verified patch to the original repository."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph.runtime import Runtime

from app.evidence.patch_lifecycle import (
    PatchLifecycleError,
    PatchLifecycleState,
    PatchLifecycleStore,
)
from app.evidence.profile_db import ProfileDatabase
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.nodes.common import add_evidence, evidence_snapshot
from app.tools.patch_ops import (
    diff_sha256,
    promote_diff,
    repository_is_stale,
    repository_snapshot,
    validate_patch,
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _store(ctx: RunContext) -> PatchLifecycleStore:
    return PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")


def _transition(
    ctx: RunContext,
    target: PatchLifecycleState,
    *,
    expected: PatchLifecycleState,
    details: dict[str, Any],
) -> str | None:
    try:
        record = _store(ctx).transition(
            ctx.run_id,
            target,
            expected=expected,
            details=details,
        )
    except PatchLifecycleError as exc:
        ctx.emit(
            "promote_patch",
            f"patch lifecycle transition failed: {exc}",
            lifecycle_error=True,
        )
        return None
    return str(record["state"])


def _write_result(ctx: RunContext, result: dict[str, Any]) -> str:
    return ctx.artifacts.write_json(ctx.run_id, "promotion.json", result)


def _skipped(
    ctx: RunContext,
    reason: str,
    *,
    lifecycle_state: str | None,
) -> dict[str, Any]:
    result = {"status": "skipped", "reason": reason, "at": _now()}
    _write_result(ctx, result)
    ctx.emit("promote_patch", f"promotion skipped: {reason}", status="skipped")
    return {
        "promoted_to_repo": False,
        "promotion_result": result,
        "promotion_validation": {},
        "patch_lifecycle_state": lifecycle_state,
        "current_node": "promote_patch",
    }


def _blocked(
    ctx: RunContext,
    reason: str,
    *,
    expected: PatchLifecycleState,
    files: list[str] | None = None,
    validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = {
        "status": "failed",
        "reason": reason,
        "files": files or [],
        "validation": validation or {},
        "at": _now(),
    }
    artifact = _write_result(ctx, result)
    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.PROMOTION_FAILED,
        expected=expected,
        details={"promotion_result": result, "artifact_path": artifact},
    )
    add_evidence(
        ctx,
        key="patch.promotion_failed",
        kind="source",
        source="repo-promotion",
        summary=f"promotion blocked: {reason}",
        weight_class="assertion",
        artifact_path=artifact,
        trusted=False,
        detail=result,
    )
    ctx.emit(
        "promote_patch",
        f"promotion blocked: {reason}",
        status="failed",
        lifecycle_state=lifecycle_state,
    )
    return {
        "promoted_to_repo": False,
        "promotion_result": result,
        "promotion_validation": validation or {},
        "patch_lifecycle_state": lifecycle_state,
        "errors": [{"node": "promote_patch", "error": reason}],
        "current_node": "promote_patch",
        **evidence_snapshot(ctx),
    }


def _verification_is_valid(ctx: RunContext, state: WarpTraceState) -> str | None:
    verification = state.get("verification_result") or {}
    decision = ((state.get("approval_request") or {}).get("decision") or {})
    auto_approved = decision.get("approver") == "system:auto"
    status = verification.get("status")
    if auto_approved:
        if status not in {"PASS", "INCONCLUSIVE"}:
            return f"verification is {status or 'missing'}, not PASS or INCONCLUSIVE"
        if verification.get("failed_gates"):
            return "verification reports failed gates"
        for gate in verification.get("gates") or []:
            if gate.get("mandatory", True) and not gate.get("passed"):
                return f"{gate.get('gate')} gate is not passed"
    else:
        if status != "PASS":
            return f"verification is {status or 'missing'}, not PASS"
        if verification.get("blocked_by_fixture"):
            return "verification was blocked by fixture provenance"
        if verification.get("failed_gates"):
            return "verification reports failed gates"
        for gate in verification.get("gates") or []:
            if gate.get("mandatory", True) and not gate.get("passed"):
                return f"{gate.get('gate')} gate is not passed"
            if gate.get("source_mode") == "fixture":
                return f"{gate.get('gate')} gate used fixture evidence"
    artifact = verification.get("artifact_path")
    if not artifact:
        if auto_approved:
            return None
        return "verification artifact is missing"
    try:
        stored = ctx.artifacts.read_json(str(artifact))
    except (OSError, ValueError) as exc:
        return f"verification artifact cannot be read: {exc}"
    if not isinstance(stored, dict) or stored.get("status") != status:
        return f"persisted verification artifact does not record {status}"
    return None


def promote_patch(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    patch = state.get("candidate_patch") or {}
    touched = list(patch.get("changed_existing_files") or [])
    record = _store(ctx).get(ctx.run_id)
    lifecycle_state = str(record["state"]) if record else None

    if state.get("approval_status") != "APPROVED" or not str(patch.get("diff") or "").strip():
        return _skipped(
            ctx,
            "patch was not approved",
            lifecycle_state=lifecycle_state,
        )

    verification_error = _verification_is_valid(ctx, state)
    if verification_error:
        return _blocked(
            ctx,
            verification_error,
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    if record is None or lifecycle_state != PatchLifecycleState.APPROVED.value:
        return _skipped(
            ctx,
            f"lifecycle is {lifecycle_state or 'missing'}, not APPROVED",
            lifecycle_state=lifecycle_state,
        )

    approval_request = state.get("approval_request") or {}
    decision = approval_request.get("decision") or {}
    if not bool(decision.get("approved")) or not str(decision.get("approver") or "").strip():
        return _blocked(
            ctx,
            "approval decision is missing or has no approver",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    try:
        touched, diff = validate_patch(ctx.policy, patch)
    except Exception as exc:  # noqa: BLE001 - policy rejection is evidence
        return _blocked(
            ctx,
            f"promotion rejected by policy: {exc}",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    digest = diff_sha256(diff)
    expected_digest = state.get("candidate_sha256") or record.get("candidate_sha256")
    if not expected_digest or digest != expected_digest:
        return _blocked(
            ctx,
            "candidate diff does not match the verified lifecycle identity",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    diff_ref = state.get("applied_patch_ref")
    if not diff_ref:
        return _blocked(
            ctx,
            "verified diff artifact reference is missing",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )
    try:
        stored_diff = ctx.artifacts.read_text(str(diff_ref))
    except (OSError, ValueError) as exc:
        return _blocked(
            ctx,
            f"verified diff artifact cannot be read: {exc}",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )
    if diff_sha256(stored_diff) != digest:
        return _blocked(
            ctx,
            "verified diff artifact no longer matches the candidate",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    worktree = state.get("worktree_id")
    if not worktree or not Path(worktree).is_dir():
        return _blocked(
            ctx,
            "verified isolated copy is missing",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )
    copy_kind = (record.get("details") or {}).get("copy_kind")
    if copy_kind != "git-worktree":
        return _blocked(
            ctx,
            "automatic promotion is unsupported for a non-git or copied repository",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    snapshot = repository_snapshot(ctx.repo_root, touched)
    candidate_snapshot = state.get("candidate_repo_snapshot") or (
        record.get("details") or {}
    ).get("repo_snapshot")
    stale = repository_is_stale(candidate_snapshot, snapshot) if candidate_snapshot else None
    if stale:
        return _blocked(
            ctx,
            f"stale candidate: {stale}",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )
    if not snapshot.get("is_git"):
        return _blocked(
            ctx,
            "automatic promotion is unsupported for a non-git repository",
            expected=PatchLifecycleState.APPROVED,
            files=touched,
        )

    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.PROMOTING,
        expected=PatchLifecycleState.APPROVED,
        details={
            "repo_snapshot": snapshot,
            "files": touched,
            "candidate_sha256": digest,
            "approver": decision.get("approver"),
        },
    )
    if lifecycle_state != PatchLifecycleState.PROMOTING.value:
        return _skipped(
            ctx,
            "lifecycle could not enter PROMOTING",
            lifecycle_state=lifecycle_state,
        )

    diff_path = Path(ctx.artifacts.path_for(str(diff_ref)))
    backup_dir = ctx.settings.artifact_root / ctx.run_id / "promotion_backup"
    manifest_path = ctx.settings.artifact_root / ctx.run_id / "promotion_backup.json"
    try:
        promoted, result = promote_diff(
            diff_path=diff_path,
            repo_root=ctx.repo_root,
            verified_root=Path(worktree),
            files=touched,
            backup_dir=backup_dir,
            manifest_path=manifest_path,
        )
    except Exception as exc:  # noqa: BLE001 - promotion failure must be reported
        promoted = False
        result = {
            "status": "failed",
            "reason": f"unexpected promotion error: {type(exc).__name__}: {exc}",
            "files": touched,
            "validation": {},
        }

    artifact = _write_result(ctx, result)
    if not promoted:
        lifecycle_state = _transition(
            ctx,
            PatchLifecycleState.PROMOTION_FAILED,
            expected=PatchLifecycleState.PROMOTING,
            details={"promotion_result": result, "artifact_path": artifact},
        )
        add_evidence(
            ctx,
            key="patch.promotion_failed",
            kind="source",
            source="repo-promotion",
            summary=f"promotion failed: {result.get('reason')}",
            weight_class="assertion",
            artifact_path=artifact,
            trusted=False,
            detail=result,
        )
        ctx.emit(
            "promote_patch",
            f"promotion failed: {result.get('reason')}",
            status="failed",
            lifecycle_state=lifecycle_state,
        )
        return {
            "promoted_to_repo": False,
            "promotion_result": result,
            "promotion_validation": result.get("validation") or {},
            "patch_lifecycle_state": lifecycle_state,
            "errors": [{"node": "promote_patch", "error": str(result.get("reason"))}],
            "current_node": "promote_patch",
            **evidence_snapshot(ctx),
        }

    try:
        ProfileDatabase(ctx.settings.profile_db_file).mark_promoted(
            run_id=ctx.run_id,
            approved=True,
            promoted=True,
            files=touched,
            approver=str(decision.get("approver") or ""),
        )
    except Exception as exc:  # noqa: BLE001 - the repository is already promoted
        ctx.emit("promote_patch", f"profile promotion marker failed: {type(exc).__name__}")

    add_evidence(
        ctx,
        key="patch.promoted",
        kind="source",
        source="repo-promotion",
        summary=f"approved patch applied to original repository: {', '.join(touched)}",
        weight_class="repository",
        artifact_path=artifact,
        detail=result,
    )
    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.PROMOTED,
        expected=PatchLifecycleState.PROMOTING,
        details={"promotion_result": result, "artifact_path": artifact},
    )
    ctx.emit(
        "promote_patch",
        f"applied verified patch to original repository ({', '.join(touched)})",
        files=touched,
        mode=result.get("mode"),
        lifecycle_state=lifecycle_state,
    )
    lifecycle_errors: list[dict[str, Any]] = []
    if lifecycle_state != PatchLifecycleState.PROMOTED.value:
        # The repository is already changed; say plainly that the lifecycle record is not.
        lifecycle_errors.append(
            {
                "node": "promote_patch",
                "error": "patch was promoted but the lifecycle could not record PROMOTED",
            }
        )
    return {
        "promoted_to_repo": True,
        "promotion_result": result,
        "promotion_validation": result.get("validation") or {},
        **({"errors": lifecycle_errors} if lifecycle_errors else {}),
        "patch_lifecycle_state": lifecycle_state,
        "current_node": "promote_patch",
        **evidence_snapshot(ctx),
    }


__all__ = ["promote_patch"]
