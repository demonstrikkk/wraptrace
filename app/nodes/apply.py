"""N15 - apply a candidate patch to an isolated copy.

The original repository is read-only during this node. A git worktree is used
when possible; a non-git repository gets a directory copy and is explicitly
ineligible for promotion.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.runtime import Runtime

from app.evidence.patch_lifecycle import (
    PatchLifecycleError,
    PatchLifecycleState,
    PatchLifecycleStore,
)
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.nodes.common import add_evidence, evidence_snapshot
from app.nodes.promote import promote_patch
from app.tools.patch_ops import (
    PatchOperationError,
    apply_diff_strict,
    create_isolated_copy,
    diff_sha256,
    repository_is_stale,
    repository_snapshot,
    validate_patch,
)


def _store(ctx: RunContext) -> PatchLifecycleStore:
    return PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")


def _transition(
    ctx: RunContext,
    state: str | PatchLifecycleState,
    *,
    expected: str | PatchLifecycleState | None = None,
    details: dict[str, Any] | None = None,
) -> str | None:
    try:
        record = _store(ctx).transition(ctx.run_id, state, expected=expected, details=details)
    except PatchLifecycleError as exc:
        ctx.emit(
            "apply_patch",
            f"patch lifecycle transition failed: {exc}",
            lifecycle_error=True,
        )
        return None
    return str(record["state"])


def _reject(
    ctx: RunContext,
    *,
    worktree: Path | None,
    validation: dict[str, Any],
    message: str,
) -> dict[str, Any]:
    validation["status"] = "rejected"
    validation["reason"] = message
    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.APPLICATION_FAILED,
        details={"reason": message, "worktree": str(worktree) if worktree else None},
    )
    return {
        "worktree_id": str(worktree) if worktree else None,
        "applied_patch_ref": None,
        "patch_validation": validation,
        "patch_lifecycle_state": lifecycle_state,
        "errors": [{"node": "apply_patch", "error": message}],
        "current_node": "apply_patch",
    }


def _ensure_candidate(
    ctx: RunContext,
    patch: dict[str, Any],
    state: WarpTraceState,
    snapshot: dict[str, Any],
) -> None:
    store = _store(ctx)
    if store.get(ctx.run_id) is not None:
        return
    digest = str(state.get("candidate_sha256") or diff_sha256(str(patch.get("diff") or "")))
    store.start_candidate(
        ctx.run_id,
        candidate_id=f"{ctx.run_id}:{digest[:16]}",
        candidate_sha256=digest,
        details={
            "changed_existing_files": patch.get("changed_existing_files") or [],
            "repo_root": str(ctx.repo_root),
            "repo_snapshot": snapshot,
        },
    )


def apply_patch(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    patch = state.get("candidate_patch") or {}
    diff = str(patch.get("diff") or "")

    if not diff.strip():
        return {
            "worktree_id": None,
            "applied_patch_ref": None,
            "patch_validation": {"status": "rejected", "reason": "no diff to apply", "attempts": []},
            "patch_lifecycle_state": state.get("patch_lifecycle_state"),
            "errors": [{"node": "apply_patch", "error": "no diff to apply"}],
            "current_node": "apply_patch",
        }

    attempt = int(state.get("repair_attempt") or 0)
    validation: dict[str, Any] = {"status": "checking", "attempts": [], "repair_attempt": attempt}
    try:
        touched, diff = validate_patch(ctx.policy, patch)
    except Exception as exc:  # noqa: BLE001 - policy rejection is data
        message = f"patch rejected by policy: {exc}"
        ctx.emit("apply_patch", message)
        return _reject(ctx, worktree=None, validation=validation, message=message)
    validation["files"] = touched

    expected_digest = state.get("candidate_sha256")
    digest = diff_sha256(diff)
    if expected_digest and digest != expected_digest:
        return _reject(
            ctx,
            worktree=None,
            validation=validation,
            message="candidate diff changed after lifecycle creation",
        )

    snapshot = repository_snapshot(ctx.repo_root, touched)
    _ensure_candidate(ctx, patch, state, snapshot)
    candidate = _store(ctx).get(ctx.run_id) or {}
    candidate_snapshot = state.get("candidate_repo_snapshot") or (
        candidate.get("details") or {}
    ).get("repo_snapshot")
    if candidate_snapshot:
        stale = repository_is_stale(candidate_snapshot, snapshot)
        if stale:
            return _reject(ctx, worktree=None, validation=validation, message=stale)

    diff_ref = ctx.artifacts.write_text(ctx.run_id, "patch.diff", diff)
    diff_path = Path(ctx.artifacts.path_for(diff_ref))
    worktree_name = ctx.run_id if attempt == 0 else f"{ctx.run_id}-r{attempt}"
    worktree = ctx.settings.artifact_root / "worktrees" / worktree_name
    target = state.get("target_sha") or "HEAD"
    try:
        copy_kind = create_isolated_copy(ctx.repo_root, worktree, str(target))
    except (PatchOperationError, OSError) as exc:
        return _reject(
            ctx,
            worktree=None,
            validation=validation,
            message=f"isolated copy failed: {exc}",
        )

    apply_error = apply_diff_strict(diff_path, worktree, validation)
    if apply_error:
        return _reject(ctx, worktree=worktree, validation=validation, message=apply_error)

    add_evidence(
        ctx,
        key="patch.applied",
        kind="source",
        source=copy_kind,
        summary=(
            f"patch applied to isolated copy {', '.join(touched)} "
            f"({validation['mode']})"
        ),
        weight_class="repository",
        artifact_path=diff_ref,
        detail={
            "worktree": str(worktree),
            "copy_kind": copy_kind,
            "files": touched,
            "validation": validation,
        },
    )

    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.APPLIED_TO_COPY,
        expected=PatchLifecycleState.CANDIDATE_CREATED,
        details={
            "worktree": str(worktree),
            "copy_kind": copy_kind,
            "diff_ref": diff_ref,
            "changed_existing_files": touched,
            "repo_snapshot": snapshot,
            "patch_validation": validation,
        },
    )
    if lifecycle_state is None:
        # The copy exists but the lifecycle could not record it. Reporting this as
        # an applied patch would let an untracked patch reach verification.
        return _reject(
            ctx,
            worktree=worktree,
            validation=validation,
            message="patch lifecycle could not record the applied copy",
        )
    ctx.emit(
        "apply_patch",
        f"patch applied in isolated copy {worktree.name} ({validation['mode']})",
        worktree=str(worktree),
        mode=validation["mode"],
        repair_attempt=validation["repair_attempt"],
        lifecycle_state=lifecycle_state,
    )
    return {
        "worktree_id": str(worktree),
        "applied_patch_ref": diff_ref,
        "patch_validation": validation,
        "patch_lifecycle_state": lifecycle_state,
        "run_status": "verifying",
        "current_node": "apply_patch",
        **evidence_snapshot(ctx),
    }


__all__ = ["apply_patch", "promote_patch"]
