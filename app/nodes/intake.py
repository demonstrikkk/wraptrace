"""N01 — intake and input validation.

The repository is a real local artefact in every mode, so this node reads it for
real. That is deliberate: source evidence should never be simulated just because
the GPU layer is.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.models.errors import PolicyViolation
from app.nodes.common import add_evidence, evidence_snapshot
from app.repo.cache import INDEX_CACHE
from app.repo.change_map import build_change_map, involves_code
from app.repo.index import RepoIndex, build_or_refresh
from app.tools.policy import ensure_within_allowed_roots


def _repo_metadata(repo_root: Path) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "root": str(repo_root),
        "exists": repo_root.is_dir(),
        "python_files": [],
        "config_files": [],
        "head": None,
        "branch": None,
        "commit_count": None,
    }
    if not repo_root.is_dir():
        return metadata

    metadata["python_files"] = sorted(
        str(p.relative_to(repo_root)).replace("\\", "/")
        for p in repo_root.rglob("*.py")
        if ".git" not in p.parts and "runs" not in p.parts
    )[:50]
    metadata["config_files"] = sorted(
        str(p.relative_to(repo_root)).replace("\\", "/")
        for p in repo_root.rglob("*")
        if p.suffix.lower() in {".yaml", ".yml", ".toml", ".json"} and ".git" not in p.parts
    )[:50]

    try:
        from git import Repo

        repo = Repo(repo_root)
        if repo.head.is_valid():
            metadata["head"] = repo.head.commit.hexsha
            metadata["branch"] = repo.active_branch.name if not repo.head.is_detached else "detached"
            metadata["commit_count"] = sum(1 for _ in repo.iter_commits())
    except Exception as exc:  # noqa: BLE001 - absence of git is a fact, not a crash
        metadata["git_error"] = str(exc)

    return metadata


def refresh_repo_index(
    repo_root: Path, request_text: str
) -> tuple[RepoIndex | None, dict[str, Any] | None, str | None]:
    """Build or refresh the Repo_Index (once per run) and the Change_Map.

    Returns ``(index, change_map, warning)``. The change map is produced only
    for code-related requests. Indexing problems become a warning; they never
    reject the run.
    """
    try:
        index = build_or_refresh(repo_root, INDEX_CACHE.get(repo_root))
    except Exception as exc:  # noqa: BLE001 - the index is an aid, not a gate
        return None, None, f"repository index unavailable: {type(exc).__name__}: {exc}"
    INDEX_CACHE.put(repo_root, index)
    change_map = (
        build_change_map(request_text, index).as_dict() if involves_code(request_text, index) else None
    )
    return index, change_map, None


def intake(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    errors: list[str] = []
    warnings: list[str] = []

    repo_root = Path(state.get("repo_root") or ctx.repo_root).resolve()
    try:
        ensure_within_allowed_roots(repo_root, ctx.settings.allowed_repo_roots)
    except PolicyViolation as exc:
        errors.append(f"repository rejected: {exc}")
    if repo_root != ctx.repo_root.resolve():
        errors.append(
            f"repository {repo_root} is outside the configured root {ctx.repo_root}; "
            "refusing to investigate an unapproved tree"
        )

    metadata: dict[str, Any] = _repo_metadata(repo_root) if not errors else {"exists": False}

    change_map: dict[str, Any] | None = None
    if not errors and metadata.get("exists"):
        index, change_map, index_warning = refresh_repo_index(
            repo_root, state.get("incident_text", "")
        )
        if index is not None:
            metadata["repo_index"] = index.summary()
        if index_warning:
            warnings.append(index_warning)

    if not metadata.get("exists"):
        errors.append(f"repository does not exist: {repo_root}")
    if not metadata.get("python_files"):
        warnings.append("no Python files found in the repository")

    scripts = state.get("existing_script_paths") or []
    for script in scripts:
        try:
            ctx.policy.require_existing(script)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))

    if not state.get("incident_text", "").strip():
        errors.append("incident text is empty")

    validation = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked_scripts": scripts,
    }

    if not errors:
        add_evidence(
            ctx,
            key="repo.metadata",
            kind="source",
            source="filesystem+git",
            summary=(
                f"repository {repo_root.name}: {len(metadata['python_files'])} python files, "
                f"{len(metadata['config_files'])} config files, head {str(metadata.get('head'))[:12]}"
            ),
            weight_class="repository",
            detail={
                "python_files": metadata["python_files"],
                "config_files": metadata["config_files"],
                "head": metadata.get("head"),
            },
            git_sha=metadata.get("head"),
        )

    ctx.emit(
        "intake",
        "input accepted" if not errors else f"input rejected: {errors[0]}",
        ok=not errors,
    )
    return {
        "repo_root": str(repo_root),
        "input_validation": validation,
        "repo_metadata": metadata,
        "change_map": change_map,
        "run_status": "investigating" if not errors else "failed",
        "current_node": "intake",
        **evidence_snapshot(ctx),
    }


__all__ = ["intake"]
