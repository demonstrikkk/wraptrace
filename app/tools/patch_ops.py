"""Deterministic patch application and promotion primitives."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.models.errors import PolicyViolation
from app.tools.policy import PatchPolicy, PathPolicy


class PatchOperationError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _run(
    argv: list[str],
    cwd: Path,
    *,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _attempt(mode: str, result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    return {
        "mode": mode,
        "returncode": result.returncode,
        "stderr": (result.stderr or "").strip()[:1000],
    }


def diff_sha256(diff: str) -> str:
    return hashlib.sha256(diff.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _prune_stale_worktrees(repo_root: Path) -> None:
    """Drop Git metadata for worktrees whose directories are gone.

    Git never prunes an active worktree here; only stale administrative entries
    with missing directories are eligible. The command is best-effort because a
    prune failure must not prevent a clean ``worktree add`` or corrupt the patch
    lifecycle.
    """
    _run(["git", "worktree", "prune", "--expire", "now"], repo_root)


def validate_patch(policy: PathPolicy, patch: dict[str, Any]) -> tuple[list[str], str]:
    diff = str(patch.get("diff") or "")
    touched = PatchPolicy(policy).validate(diff)
    declared = sorted(set(patch.get("changed_existing_files") or []))
    if declared and declared != touched:
        raise PolicyViolation(f"declared files {declared} do not match diff files {touched}")
    return touched, diff


def _repo_path(repo_root: Path, relative: str) -> Path:
    root = repo_root.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise PatchOperationError(f"path escapes repository: {relative}")
    return path


def _is_git_repo_root(repo_root: Path) -> bool:
    """Return True only when ``repo_root`` itself is a git repository top-level."""
    probe = _run(["git", "rev-parse", "--show-toplevel"], repo_root)
    if probe.returncode != 0 or not probe.stdout.strip():
        return False
    try:
        return Path(probe.stdout.strip()).resolve() == repo_root.resolve()
    except OSError:
        return False


def repository_snapshot(repo_root: Path, files: list[str]) -> dict[str, Any]:
    root = repo_root.resolve()
    is_git = _is_git_repo_root(root)
    snapshot: dict[str, Any] = {
        "repo_root": str(root),
        "is_git": is_git,
        "captured_at": _now(),
        "head": None,
        "branch": None,
        "status": [],
        "file_sha256": {},
    }
    if is_git:
        head = _run(["git", "rev-parse", "HEAD"], root)
        branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], root)
        status = _run(["git", "status", "--porcelain=v1", "--untracked-files=all"], root)
        snapshot["head"] = head.stdout.strip() if head.returncode == 0 else None
        snapshot["branch"] = branch.stdout.strip() if branch.returncode == 0 else None
        snapshot["status"] = sorted(
            line for line in (status.stdout or "").splitlines() if line.strip()
        )
    for relative in files:
        path = _repo_path(root, relative)
        snapshot["file_sha256"][relative] = file_sha256(path) if path.is_file() else None
    return snapshot


def repository_is_stale(
    recorded: dict[str, Any] | None,
    current: dict[str, Any],
) -> str | None:
    if not isinstance(recorded, dict) or not recorded:
        return "candidate has no repository snapshot to revalidate"
    if recorded.get("is_git") != current.get("is_git"):
        return "repository type changed since the candidate was created"
    if recorded.get("is_git"):
        if recorded.get("head") != current.get("head"):
            return "repository HEAD changed since the candidate was created"
        if list(recorded.get("status") or []) != list(current.get("status") or []):
            return "repository working tree changed since the candidate was created"
    recorded_files = recorded.get("file_sha256") or {}
    current_files = current.get("file_sha256") or {}
    for relative, digest in recorded_files.items():
        if current_files.get(relative) != digest:
            return f"{relative} changed since the candidate was created"
    return None


_SKIP_COPY_DIRS = frozenset({".git", "venv", ".venv", "__pycache__", "artifacts", "node_modules"})
_SKIP_COPY_EXTS = frozenset(
    {".exe", ".msi", ".zip", ".7z", ".rar", ".tar", ".gz", ".iso", ".mp4", ".mov", ".mkv", ".avi", ".dmg"}
)
_MAX_COPY_FILE_BYTES = 10 * 1024 * 1024


def _isolated_copy_ignore(directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    dir_path = Path(directory)
    for name in names:
        if name in _SKIP_COPY_DIRS:
            ignored.add(name)
            continue
        candidate = dir_path / name
        if candidate.is_dir():
            continue
        if candidate.suffix.lower() in _SKIP_COPY_EXTS:
            ignored.add(name)
            continue
        try:
            if candidate.is_file() and candidate.stat().st_size > _MAX_COPY_FILE_BYTES:
                ignored.add(name)
        except OSError:
            ignored.add(name)
    return ignored


def _force_rmtree(path: Path) -> None:
    def _onexc(func: Any, target: str, _exc: BaseException) -> None:
        try:
            os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass

    shutil.rmtree(path, onexc=_onexc)


def create_isolated_copy(
    repo_root: Path,
    worktree: Path,
    target_ref: str,
) -> str:
    if worktree.exists():
        removed = _run(
            ["git", "worktree", "remove", "--force", str(worktree)],
            repo_root,
        )
        if worktree.exists():
            _force_rmtree(worktree)
        elif removed.returncode != 0:
            raise PatchOperationError(
                f"could not remove stale worktree: {removed.stderr.strip()[:600]}"
            )
        if worktree.exists():
            raise PatchOperationError(f"could not clear existing isolated copy: {worktree}")

    worktree.parent.mkdir(parents=True, exist_ok=True)
    is_git = _is_git_repo_root(repo_root)
    if is_git:
        _prune_stale_worktrees(repo_root)
        added = _run(
            ["git", "worktree", "add", "--detach", str(worktree), target_ref or "HEAD"],
            repo_root,
        )
        if added.returncode != 0:
            raise PatchOperationError(f"git worktree add failed: {added.stderr.strip()[:1000]}")
        return "git-worktree"

    shutil.copytree(
        repo_root,
        worktree,
        ignore=_isolated_copy_ignore,
    )
    return "directory-copy"


_APPLY_STRATEGIES: tuple[tuple[str, str, list[str]], ...] = (
    ("exact", "check", []),
    ("recount", "check-recount", ["--recount"]),
    ("recount-ignore-whitespace", "check-recount-ws", ["--recount", "--ignore-whitespace"]),
    ("recount-c1", "check-recount-c1", ["--recount", "--ignore-whitespace", "-C1"]),
    (
        "recount-unidiff-zero",
        "check-recount-zero",
        ["--recount", "--ignore-whitespace", "--unidiff-zero"],
    ),
)


def apply_diff_strict(
    diff_path: Path,
    target_dir: Path,
    validation: dict[str, Any],
) -> str | None:
    validation.setdefault("attempts", [])
    validation.setdefault("repair_attempt", 0)
    validation["status"] = "checking"

    chosen_flags: list[str] | None = None
    first_err = ""
    for idx, (mode_name, attempt_name, flags) in enumerate(_APPLY_STRATEGIES):
        probe = _run(["git", "apply", "--check", *flags, str(diff_path)], target_dir)
        validation["attempts"].append(_attempt(attempt_name, probe))
        if idx > 0:
            validation["repair_attempt"] = 1
        if probe.returncode == 0:
            chosen_flags = flags
            validation["mode"] = mode_name
            break
        err_text = probe.stderr.strip()[:600]
        if err_text and not first_err:
            first_err = err_text

    if chosen_flags is None:
        validation["status"] = "rejected"
        last_err = str(validation["attempts"][-1]["stderr"]) if validation["attempts"] else ""
        message = (
            "patch does not apply cleanly after one recount repair attempt: "
            f"{first_err or last_err}"
        )
        validation["reason"] = message
        return message

    applied = _run(["git", "apply", *chosen_flags, str(diff_path)], target_dir)
    validation["attempts"].append(_attempt("apply", applied))
    if applied.returncode != 0:
        validation["status"] = "rejected"
        message = f"git apply failed: {applied.stderr.strip()[:1000]}"
        validation["reason"] = message
        return message

    validation["status"] = "applied"
    validation.setdefault("mode", "exact")
    return None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    temporary.replace(path)


def backup_files(
    repo_root: Path,
    files: list[str],
    backup_dir: Path,
    *,
    manifest_path: Path,
) -> dict[str, Any]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    entries: dict[str, Any] = {}
    for relative in files:
        source = _repo_path(repo_root, relative)
        if not source.is_file():
            raise PatchOperationError(f"cannot back up missing file: {relative}")
        destination = backup_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        entries[relative] = {
            "sha256": file_sha256(source),
            "backup": str(destination),
        }
    manifest = {
        "status": "prepared",
        "at": _now(),
        "repo_root": str(repo_root.resolve()),
        "backup_dir": str(backup_dir.resolve()),
        "files": entries,
    }
    _write_json(manifest_path, manifest)
    return manifest


def restore_backup(manifest: dict[str, Any], *, reason: str) -> dict[str, Any]:
    restored: list[str] = []
    errors: list[str] = []
    for relative, entry in (manifest.get("files") or {}).items():
        source = Path(str(entry.get("backup", "")))
        destination = _repo_path(Path(str(manifest.get("repo_root", ""))), relative)
        try:
            shutil.copy2(source, destination)
            if file_sha256(destination) != entry.get("sha256"):
                errors.append(f"{relative}: restored content hash does not match")
            else:
                restored.append(relative)
        except OSError as exc:
            errors.append(f"{relative}: {exc}")
    return {
        "status": "restored" if not errors else "restore_failed",
        "reason": reason,
        "restored": restored,
        "errors": errors,
        "at": _now(),
    }


def verify_files_match(
    repo_root: Path,
    verified_root: Path,
    files: list[str],
) -> list[str]:
    mismatches: list[str] = []
    for relative in files:
        repo_file = _repo_path(repo_root, relative)
        verified_file = _repo_path(verified_root, relative)
        if not repo_file.is_file() or not verified_file.is_file():
            mismatches.append(f"{relative}: missing after promotion")
            continue
        if file_sha256(repo_file) != file_sha256(verified_file):
            mismatches.append(f"{relative}: promoted content differs from the verified copy")
    return mismatches


def promote_diff(
    *,
    diff_path: Path,
    repo_root: Path,
    verified_root: Path,
    files: list[str],
    backup_dir: Path,
    manifest_path: Path,
) -> tuple[bool, dict[str, Any]]:
    if not verified_root.is_dir():
        return False, {
            "status": "failed",
            "reason": "the verified isolated copy is no longer available",
            "files": files,
            "validation": {},
        }

    try:
        manifest = backup_files(
            repo_root,
            files,
            backup_dir,
            manifest_path=manifest_path,
        )
    except (OSError, PatchOperationError, PolicyViolation) as exc:
        return False, {
            "status": "failed",
            "reason": f"promotion backup failed: {exc}",
            "files": files,
            "validation": {},
        }

    validation: dict[str, Any] = {"attempts": [], "repair_attempt": 0, "files": files}
    try:
        apply_error = apply_diff_strict(diff_path, repo_root, validation)
        if apply_error:
            rollback = restore_backup(manifest, reason=apply_error)
            manifest["status"] = "rolled_back"
            manifest["rollback"] = rollback
            _write_json(manifest_path, manifest)
            return False, {
                "status": "failed",
                "reason": apply_error,
                "files": files,
                "validation": validation,
                "rollback": rollback,
            }

        mismatches = verify_files_match(repo_root, verified_root, files)
        if mismatches:
            reason = "; ".join(mismatches)
            rollback = restore_backup(manifest, reason=reason)
            manifest["status"] = "rolled_back"
            manifest["rollback"] = rollback
            _write_json(manifest_path, manifest)
            return False, {
                "status": "failed",
                "reason": reason,
                "files": files,
                "validation": validation,
                "rollback": rollback,
            }

        manifest["status"] = "committed"
        manifest["at"] = _now()
        _write_json(manifest_path, manifest)
        return True, {
            "status": "promoted",
            "repo_root": str(repo_root.resolve()),
            "files": files,
            "mode": validation.get("mode", "exact"),
            "validation": validation,
            "backup_manifest": str(manifest_path),
            "file_sha256": {
                relative: file_sha256(_repo_path(repo_root, relative)) for relative in files
            },
        }
    except Exception:
        rollback = restore_backup(manifest, reason="unexpected promotion failure")
        manifest["status"] = "rolled_back"
        manifest["rollback"] = rollback
        _write_json(manifest_path, manifest)
        raise


__all__ = [
    "PatchOperationError",
    "apply_diff_strict",
    "backup_files",
    "create_isolated_copy",
    "diff_sha256",
    "file_sha256",
    "promote_diff",
    "repository_is_stale",
    "repository_snapshot",
    "restore_backup",
    "validate_patch",
    "verify_files_match",
]
