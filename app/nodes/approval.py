"""N16b - human approval after isolated application and verification.

The operator sees the verified candidate, not an untested diff. Approval records
the decision durably; promotion performs its own revalidation before touching
the original repository.
"""

from __future__ import annotations

import logging
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from app.evidence.patch_lifecycle import (
    PatchLifecycleError,
    PatchLifecycleState,
    PatchLifecycleStore,
)
from app.graph.artifacts import candidate_key
from app.graph.context import RunContext
from app.graph.state import WarpTraceState

log = logging.getLogger(__name__)


def _lifecycle_store(ctx: RunContext) -> PatchLifecycleStore:
    return PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")


def _approval_actions(ctx: RunContext) -> list[dict[str, str]]:
    endpoint = f"/api/runs/{ctx.run_id}/approval"
    return [
        {"id": "approve", "label": "Approve", "method": "POST", "endpoint": endpoint},
        {"id": "reject", "label": "Reject", "method": "POST", "endpoint": endpoint},
    ]


def _transition(
    ctx: RunContext,
    target: PatchLifecycleState,
    *,
    expected: PatchLifecycleState,
    details: dict[str, Any],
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
            "approval_gate",
            f"patch lifecycle transition failed: {exc}",
            lifecycle_error=True,
        )
        return None
    return str(record["state"])


def approval_gate(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    patch = state.get("candidate_patch") or {}
    verification = state.get("verification_result") or {}
    comparison = state.get("profile_comparison") or {}

    if not patch.get("diff"):
        return {
            "approval_status": "NO_PATCH",
            "current_node": "approval_gate",
        }

    verification_status = str(verification.get("status") or "")
    if verification_status not in {"PASS", "INCONCLUSIVE"}:
        ctx.emit("approval_gate", "approval blocked: verification did not pass")
        rejection_error = f"approval requires PASS or INCONCLUSIVE, got {verification_status or 'missing'}"
        candidate_id = state.get("candidate_sha256")
        if candidate_id:
            try:
                ctx.artifact_emitter.fail(
                    "approval",
                    candidate_key(candidate_id),
                    rejection_error,
                    payload={
                        "candidate_id": candidate_id,
                        "patch_ref": state.get("worktree_id"),
                    },
                )
            except Exception:  # noqa: BLE001
                log.exception("failed to emit approval artifact (verification rejection)")
        return {
            "approval_status": "REJECTED",
            "patch_lifecycle_state": state.get("patch_lifecycle_state"),
            "errors": [
                {
                    "node": "approval_gate",
                    "error": rejection_error,
                }
            ],
            "current_node": "approval_gate",
        }

    before = (
        PatchLifecycleState.VERIFICATION_PASSED
        if verification_status == "PASS"
        else PatchLifecycleState.VERIFICATION_INCONCLUSIVE
    )
    request = {
        "run_id": ctx.run_id,
        "diff": patch.get("diff", ""),
        "changed_existing_files": patch.get("changed_existing_files", []),
        "rationale": state.get("patch_rationale", ""),
        "consensus": state.get("consensus_status"),
        "candidate_sha256": state.get("candidate_sha256"),
        "worktree": state.get("worktree_id"),
        "verification": {
            "status": verification.get("status"),
            "reason": verification.get("reason"),
            "gates": verification.get("gates", []),
            "blocked_by_fixture": verification.get("blocked_by_fixture"),
        },
        "comparison": comparison,
        "promotable": verification_status == "PASS",
    }
    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.AWAITING_APPROVAL,
        expected=before,
        details={"request": request, "verification_status": verification_status},
    )
    if lifecycle_state is None:
        record = _lifecycle_store(ctx).get(ctx.run_id) or {}
        if record.get("state") == PatchLifecycleState.APPLIED_TO_COPY.value:
            _transition(
                ctx,
                PatchLifecycleState.VERIFYING,
                expected=PatchLifecycleState.APPLIED_TO_COPY,
                details={"verification_status": verification_status},
            )
            _transition(
                ctx,
                before,
                expected=PatchLifecycleState.VERIFYING,
                details={"verification_status": verification_status},
            )
            lifecycle_state = _transition(
                ctx,
                PatchLifecycleState.AWAITING_APPROVAL,
                expected=before,
                details={"request": request, "verification_status": verification_status},
            )

    if not ctx.settings.approval_required:
        decision = {
            "approved": True,
            "approver": "system:auto",
            "comment": "approval_required=false",
        }
        lifecycle_state = _transition(
            ctx,
            PatchLifecycleState.APPROVED,
            expected=PatchLifecycleState.AWAITING_APPROVAL,
            details={"decision": decision, "approval_mode": "automatic"},
        )
        ctx.emit("approval_gate", "auto-approved (approval_required=false)")
        candidate_id = state.get("candidate_sha256")
        if candidate_id:
            try:
                ctx.artifact_emitter.complete(
                    "approval",
                    candidate_key(candidate_id),
                    payload={
                        "candidate_id": candidate_id,
                        "patch_ref": state.get("worktree_id"),
                        "decision": "auto_approved",
                        "approver": "system:auto",
                        "comment": decision.get("comment"),
                    },
                    actions=[],
                )
            except Exception:  # noqa: BLE001
                log.exception("failed to emit approval artifact (auto-approve)")
        else:
            log.warning("approval_gate: no candidate_sha256 available, skipping approval artifact emission")
        return {
            "approval_status": "APPROVED",
            "approval_request": {**request, "decision": decision},
            "patch_lifecycle_state": lifecycle_state,
            "current_node": "approval_gate",
        }

    candidate_id = state.get("candidate_sha256")
    if candidate_id:
        try:
            ctx.artifact_emitter.upsert(
                "approval",
                candidate_key(candidate_id),
                status="pending",
                payload={
                    "candidate_id": candidate_id,
                    "patch_ref": state.get("worktree_id"),
                    "decision": "pending",
                    "request": request,
                },
                actions=_approval_actions(ctx),
            )
        except Exception:  # noqa: BLE001
            log.exception("failed to emit approval artifact (pending)")
    else:
        log.warning("approval_gate: no candidate_sha256 available, skipping approval artifact emission")

    decision = interrupt(request)

    if not isinstance(decision, dict):
        ctx.emit("approval_gate", "approval rejected: malformed decision")
        decision = {"approved": False, "approver": "unknown", "comment": "malformed decision"}
    approved = bool(decision.get("approved"))
    lifecycle_state = _transition(
        ctx,
        PatchLifecycleState.APPROVED if approved else PatchLifecycleState.REJECTED,
        expected=PatchLifecycleState.AWAITING_APPROVAL,
        details={"decision": decision, "approval_mode": "human"},
    )
    ctx.emit(
        "approval_gate",
        f"patch {'approved' if approved else 'rejected'} by {decision.get('approver', 'unknown')}",
        approver=decision.get("approver"),
        comment=decision.get("comment"),
        lifecycle_state=lifecycle_state,
    )
    candidate_id = state.get("candidate_sha256")
    if candidate_id:
        try:
            ctx.artifact_emitter.complete(
                "approval",
                candidate_key(candidate_id),
                payload={
                    "candidate_id": candidate_id,
                    "patch_ref": state.get("worktree_id"),
                    "decision": "approved" if approved else "rejected",
                    "approver": decision.get("approver"),
                    "comment": decision.get("comment"),
                },
                actions=[],
            )
        except Exception:  # noqa: BLE001
            log.exception("failed to emit approval artifact (decision)")
    else:
        log.warning("approval_gate: no candidate_sha256 available, skipping approval artifact emission")
    return {
        "approval_status": "APPROVED" if approved else "REJECTED",
        "approval_request": {**request, "decision": decision},
        "patch_lifecycle_state": lifecycle_state,
        "current_node": "approval_gate",
    }


def after_approval(state: WarpTraceState) -> str:
    if state.get("approval_status") != "APPROVED":
        return "final_report"
    verification = state.get("verification_result") or {}
    if verification.get("status") == "PASS" and not verification.get("blocked_by_fixture"):
        return "promote_patch"
    request = state.get("approval_request") or {}
    decision = request.get("decision") or {}
    if decision.get("approver") == "system:auto":
        return "promote_patch"
    return "final_report"


__all__ = ["approval_gate", "after_approval"]
