"""Durable patch lifecycle and promotion safety contracts."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.evidence.patch_lifecycle import (
    IllegalPatchTransition,
    PatchLifecycleState,
    PatchLifecycleStore,
)
from app.models.schemas import GateResult, VerificationResult
from app.nodes.apply import apply_patch
from app.nodes.approval import after_approval
from app.nodes.promote import promote_patch
from app.runtime import RunRequest, build_context
from app.tools import patch_ops
from app.tools.patch_ops import diff_sha256, repository_snapshot
from tests.helpers import make_fixture_repo

DIFF = (
    "--- a/configs/train.yaml\n"
    "+++ b/configs/train.yaml\n"
    "@@ -1,6 +1,6 @@\n"
    " # Training configuration\n"
    " batch_size: 512\n"
    " learning_rate: 0.0003\n"
    "-num_workers: 0\n"
    "+num_workers: 4\n"
    " hidden_dim: 256\n"
    " pin_memory: false\n"
)


def _store(ctx) -> PatchLifecycleStore:
    return PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")


def _approved_pass_state(settings_factory, tmp_path: Path):
    repo, _base, target = make_fixture_repo(tmp_path / "repo")
    ctx = build_context(
        settings_factory(
            repository_root=repo,
            artifact_root=tmp_path / "artifacts",
            approval_required=True,
        ),
        RunRequest(run_id="WT-PATCH", incident_text="throughput regression", repo_root=repo),
    )
    digest = diff_sha256(DIFF)
    snapshot = repository_snapshot(repo, ["configs/train.yaml"])
    store = _store(ctx)
    store.start_candidate(
        ctx.run_id,
        candidate_id=f"{ctx.run_id}:{digest[:16]}",
        candidate_sha256=digest,
        details={
            "changed_existing_files": ["configs/train.yaml"],
            "repo_root": str(repo),
            "repo_snapshot": snapshot,
        },
    )
    state = {
        "target_sha": target,
        "candidate_sha256": digest,
        "candidate_repo_snapshot": snapshot,
        "candidate_patch": {
            "diff": DIFF,
            "changed_existing_files": ["configs/train.yaml"],
        },
    }
    state.update(apply_patch(state, SimpleNamespace(context=ctx)))

    verification = VerificationResult(
        status="PASS",
        gates=[
            GateResult(
                gate="build",
                passed=True,
                detail="build passed",
                source_mode="live",
            )
        ],
        reason="all gates passed",
    )
    artifact = ctx.artifacts.write_json(ctx.run_id, "verification.json", verification.model_dump())
    store.transition(
        ctx.run_id,
        PatchLifecycleState.VERIFYING,
        expected=PatchLifecycleState.APPLIED_TO_COPY,
    )
    store.transition(
        ctx.run_id,
        PatchLifecycleState.VERIFICATION_PASSED,
        expected=PatchLifecycleState.VERIFYING,
        details={"status": "PASS"},
    )
    store.transition(
        ctx.run_id,
        PatchLifecycleState.AWAITING_APPROVAL,
        expected=PatchLifecycleState.VERIFICATION_PASSED,
    )
    store.transition(
        ctx.run_id,
        PatchLifecycleState.APPROVED,
        expected=PatchLifecycleState.AWAITING_APPROVAL,
        details={"decision": {"approved": True, "approver": "test-operator"}},
    )
    state["applied_patch_ref"] = ctx.artifacts.write_text(ctx.run_id, "patch.diff", DIFF)
    state["verification_result"] = {**verification.model_dump(), "artifact_path": artifact}
    state["approval_status"] = "APPROVED"
    state["approval_request"] = {
        "decision": {"approved": True, "approver": "test-operator", "comment": "reviewed"},
    }
    return repo, ctx, store, state


def test_lifecycle_rejects_illegal_transitions_and_persists(tmp_path: Path) -> None:
    store = PatchLifecycleStore(tmp_path / "lifecycle.sqlite3")
    record = store.start_candidate(
        "WT-1",
        candidate_id="WT-1:abc",
        candidate_sha256="abc",
        details={"diff_ref": "patch.diff"},
    )
    assert record["state"] == PatchLifecycleState.CANDIDATE_CREATED.value

    with pytest.raises(IllegalPatchTransition):
        store.transition("WT-1", PatchLifecycleState.APPROVED)

    store.transition("WT-1", PatchLifecycleState.APPLIED_TO_COPY)
    store.transition("WT-1", PatchLifecycleState.VERIFYING)
    store.transition(
        "WT-1",
        PatchLifecycleState.VERIFICATION_PASSED,
        details={"status": "PASS"},
    )
    reloaded = PatchLifecycleStore(tmp_path / "lifecycle.sqlite3").require("WT-1")
    assert reloaded["state"] == PatchLifecycleState.VERIFICATION_PASSED.value
    assert reloaded["verification_status"] == "PASS"
    assert len(reloaded["history"]) == 4


def test_reset_run_clears_only_the_named_lifecycle_record(tmp_path: Path) -> None:
    store = PatchLifecycleStore(tmp_path / "lifecycle.sqlite3")
    for run_id in ("DEMO", "OTHER"):
        store.start_candidate(run_id, candidate_id=run_id, candidate_sha256=run_id)

    assert store.reset_run("DEMO") is True
    assert store.get("DEMO") is None
    assert store.get("OTHER") is not None
    assert store.reset_run("DEMO") is False

    restarted = store.start_candidate("DEMO", candidate_id="DEMO:2", candidate_sha256="2")
    assert restarted["state"] == PatchLifecycleState.CANDIDATE_CREATED.value


def test_reconcile_marks_interrupted_operations_as_terminal_failures(tmp_path: Path) -> None:
    store = PatchLifecycleStore(tmp_path / "lifecycle.sqlite3")
    for run_id in ("VERIFY", "PROMOTE"):
        store.start_candidate(
            run_id,
            candidate_id=run_id,
            candidate_sha256=run_id,
        )
        store.transition(run_id, PatchLifecycleState.APPLIED_TO_COPY)
    store.transition("VERIFY", PatchLifecycleState.VERIFYING)
    store.transition("PROMOTE", PatchLifecycleState.VERIFYING)
    store.transition("PROMOTE", PatchLifecycleState.VERIFICATION_PASSED, details={"status": "PASS"})
    store.transition("PROMOTE", PatchLifecycleState.AWAITING_APPROVAL)
    store.transition("PROMOTE", PatchLifecycleState.APPROVED)
    store.transition("PROMOTE", PatchLifecycleState.PROMOTING)

    reconciled = {record["run_id"]: record for record in store.reconcile_incomplete()}

    assert reconciled["VERIFY"]["state"] == PatchLifecycleState.VERIFICATION_INCONCLUSIVE.value
    assert reconciled["PROMOTE"]["state"] == PatchLifecycleState.PROMOTION_FAILED.value
    assert reconciled["PROMOTE"]["promotion_status"] == "FAILED"


def test_approved_pass_patch_is_promoted_to_original_repository(
    settings_factory, tmp_path: Path
) -> None:
    repo, ctx, store, state = _approved_pass_state(settings_factory, tmp_path)
    original = (repo / "configs" / "train.yaml").read_text(encoding="utf-8")
    assert "num_workers: 0" in original

    result = promote_patch(state, SimpleNamespace(context=ctx))

    assert result["promoted_to_repo"] is True
    promoted = (repo / "configs" / "train.yaml").read_text(encoding="utf-8")
    assert "num_workers: 4" in promoted
    verified = Path(str(state["worktree_id"])) / "configs" / "train.yaml"
    assert promoted == verified.read_text(encoding="utf-8")
    record = store.require(ctx.run_id)
    assert record["state"] == PatchLifecycleState.PROMOTED.value
    assert record["promotion_status"] == "PROMOTED"
    assert (ctx.settings.artifact_root / ctx.run_id / "promotion.json").is_file()


def test_stale_candidate_is_blocked_before_the_repository_is_touched(
    settings_factory, tmp_path: Path
) -> None:
    repo, ctx, store, state = _approved_pass_state(settings_factory, tmp_path)
    config = repo / "configs" / "train.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "# local edit\n", encoding="utf-8")
    current = config.read_text(encoding="utf-8")

    result = promote_patch(state, SimpleNamespace(context=ctx))

    assert result["promoted_to_repo"] is False
    assert "stale candidate" in result["promotion_result"]["reason"]
    assert config.read_text(encoding="utf-8") == current
    assert store.require(ctx.run_id)["state"] == PatchLifecycleState.PROMOTION_FAILED.value


def test_inconclusive_or_rejected_approval_never_promotes() -> None:
    assert (
        after_approval(
            {
                "approval_status": "APPROVED",
                "verification_result": {"status": "INCONCLUSIVE"},
            }
        )
        == "final_report"
    )
    assert (
        after_approval(
            {
                "approval_status": "REJECTED",
                "verification_result": {"status": "PASS"},
            }
        )
        == "final_report"
    )


def test_rollback_restores_original_files_on_promotion_mismatch(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, ctx, _store, state = _approved_pass_state(settings_factory, tmp_path)
    original = (repo / "configs" / "train.yaml").read_text(encoding="utf-8")
    monkeypatch.setattr(
        patch_ops,
        "verify_files_match",
        lambda *_args, **_kwargs: ["configs/train.yaml: simulated mismatch"],
    )

    result = promote_patch(state, SimpleNamespace(context=ctx))

    assert result["promoted_to_repo"] is False
    assert (repo / "configs" / "train.yaml").read_text(encoding="utf-8") == original
    assert result["promotion_result"]["rollback"]["status"] == "restored"


def test_create_isolated_copy_prunes_stale_worktree_metadata(tmp_path: Path) -> None:
    repo, _base, _target = make_fixture_repo(tmp_path / "repo")
    worktree = tmp_path / "artifacts" / "worktrees" / "WT-STALE"
    worktree.parent.mkdir(parents=True)
    added = patch_ops._run(
        ["git", "worktree", "add", "--detach", str(worktree), "HEAD"],
        repo,
    )
    assert added.returncode == 0, added.stderr
    shutil.rmtree(worktree)

    kind = patch_ops.create_isolated_copy(repo, worktree, "HEAD")

    assert kind == "git-worktree"
    assert (worktree / "configs" / "train.yaml").is_file()


def test_create_isolated_copy_survives_a_prune_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _base, _target = make_fixture_repo(tmp_path / "repo")
    worktree = tmp_path / "artifacts" / "worktrees" / "WT-PRUNE-FAIL"
    real_run = patch_ops._run

    def fake_run(argv, cwd, *, timeout: int = 120):
        if argv[:3] == ["git", "worktree", "prune"]:
            return subprocess.CompletedProcess(argv, 1, "", "prune failed")
        return real_run(argv, cwd, timeout=timeout)

    monkeypatch.setattr(patch_ops, "_run", fake_run)

    kind = patch_ops.create_isolated_copy(repo, worktree, "HEAD")

    assert kind == "git-worktree"
    assert (worktree / "configs" / "train.yaml").is_file()


def test_create_isolated_copy_does_not_remove_an_active_worktree(tmp_path: Path) -> None:
    repo, _base, _target = make_fixture_repo(tmp_path / "repo")
    active = tmp_path / "active-worktree"
    added = patch_ops._run(
        ["git", "worktree", "add", "--detach", str(active), "HEAD"],
        repo,
    )
    assert added.returncode == 0, added.stderr

    target = tmp_path / "artifacts" / "worktrees" / "WT-NEW"
    patch_ops.create_isolated_copy(repo, target, "HEAD")

    assert (active / "configs" / "train.yaml").is_file()
