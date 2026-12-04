"""Git and source-inspection tools.

These operate on the configured repository in both modes. The repository itself
is a local fixture by default, so there is nothing to simulate: reading a small
real git repo is cheap, safe and genuine.
"""

from __future__ import annotations

import ast
import hashlib
from typing import Any

from app.tools.registry import ToolDeps, ToolRegistry

CODE_AGENT = "code_specialist"
MAX_SOURCE_CHARS = 12_000


def _summarise_source(text: str) -> dict[str, Any]:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return {"parse_error": str(exc)}

    functions: list[dict[str, Any]] = []
    classes: list[str] = []
    imports: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            functions.append(
                {
                    "name": node.name,
                    "line": node.lineno,
                    "args": [a.arg for a in node.args.args],
                }
            )
        elif isinstance(node, ast.ClassDef):
            classes.append(node.name)
        elif isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)

    return {
        "functions": sorted(functions, key=lambda f: f["line"]),
        "classes": sorted(classes),
        "imports": sorted(set(imports)),
    }


def register_git_tools(registry: ToolRegistry, deps: ToolDeps) -> None:
    policy = deps.policy

    def inspect_existing_script(path: str) -> dict[str, Any]:
        """Read an existing script inside the approved repository."""
        resolved = policy.require_existing(path)
        text = resolved.read_text(encoding="utf-8", errors="replace")
        relative = policy.relative(resolved)
        return {
            "status": "ok",
            "path": relative,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
            "lines": text.count("\n") + 1,
            "analysis": _summarise_source(text),
            "content": text[:MAX_SOURCE_CHARS],
            "truncated": len(text) > MAX_SOURCE_CHARS,
        }

    def inspect_git_history(limit: int = 20) -> dict[str, Any]:
        """List recent commits in the repository."""
        try:
            from git import InvalidGitRepositoryError, Repo
        except ImportError:
            return {"status": "unavailable", "reason": "GitPython is not installed"}

        try:
            repo = Repo(deps.repo_root)
        except InvalidGitRepositoryError:
            return {"status": "not_a_git_repo", "repo": str(deps.repo_root)}

        commits = []
        for commit in repo.iter_commits(max_count=max(1, min(limit, 100))):
            commits.append(
                {
                    "sha": commit.hexsha[:12],
                    "summary": commit.summary,
                    "author": commit.author.name,
                    "date": commit.committed_datetime.isoformat(),
                }
            )
        head = repo.head.commit.hexsha if repo.head.is_valid() else None
        return {"status": "ok", "head": head, "commits": commits}

    def get_git_diff(base_sha: str, target_sha: str) -> dict[str, Any]:
        """Show the diff between two revisions."""
        try:
            from git import InvalidGitRepositoryError, Repo
        except ImportError:
            return {"status": "unavailable", "reason": "GitPython is not installed"}

        try:
            repo = Repo(deps.repo_root)
            base = repo.commit(base_sha)
            target = repo.commit(target_sha)
        except (InvalidGitRepositoryError, ValueError) as exc:
            return {"status": "invalid_revision", "reason": str(exc)}

        diff = repo.git.diff(base.hexsha, target.hexsha)
        return {
            "status": "ok",
            "base_sha": base.hexsha[:12],
            "target_sha": target.hexsha[:12],
            "files_changed": sorted(
                {line.split()[-1] for line in diff.splitlines() if line.startswith("diff --git")}
            ),
            "diff": diff[:MAX_SOURCE_CHARS],
            "truncated": len(diff) > MAX_SOURCE_CHARS,
        }

    registry.add(
        name="inspect_existing_script",
        description="Read an existing file inside the approved repository and summarise its structure.",
        fn=inspect_existing_script,
        permission_level=1,
        agents=(CODE_AGENT,),
        group="repository",
        source="app/tools/git_tools.py",
    )
    registry.add(
        name="inspect_git_history",
        description="List recent git commits for the repository under investigation.",
        fn=inspect_git_history,
        permission_level=1,
        agents=(CODE_AGENT,),
        group="repository",
        source="app/tools/git_tools.py",
    )
    registry.add(
        name="get_git_diff",
        description="Return the unified diff between two commit SHAs.",
        fn=get_git_diff,
        permission_level=1,
        agents=(CODE_AGENT,),
        group="repository",
        source="app/tools/git_tools.py",
    )
