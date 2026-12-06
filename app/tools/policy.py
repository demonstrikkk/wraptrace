"""Path and command policy.

These checks are the reason a model cannot talk the system into reading
``../../.ssh/id_rsa`` or running ``curl | sh``. They are deterministic, they run
before anything touches the filesystem or a subprocess, and they are not
delegated to a prompt.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from app.models.errors import PolicyViolation

ALLOWED_EXTENSIONS = frozenset(
    {
        ".py",
        ".yaml",
        ".yml",
        ".json",
        ".toml",
        ".cfg",
        ".ini",
        ".txt",
        ".md",
        ".sh",
        ".jsonl",
        ".csv",
        # GPU sources. Reading and patching a kernel is the same read-only /
        # existing-file-only operation as a Python file, so the extension should
        # not be the thing that blocks a GPU incident from being inspectable.
        ".cu",
        ".cuh",
        ".c",
        ".cc",
        ".cpp",
        ".h",
        ".hpp",
    }
)

# Anything that lets a shell interpret more than one command.
_SHELL_METACHARACTERS = re.compile(r"[;&|<>`$]|\$\(|&&|\|\|")

_ALLOWED_COMMAND = re.compile(
    r"^(?:"
    r"(?:python|python3|python\.exe)(?:\.exe)?\s+[A-Za-z0-9_./\\-]+\.py"
    r"|(?:nvcc(?:\.exe)?\s+)?[A-Za-z0-9_./\\-]+\.cu"
    r")(?:\s+[A-Za-z0-9_./\\=:,\"'-]+)*$"
)


def ensure_within_allowed_roots(path: Path | str, allowed_roots: Iterable[Path]) -> Path:
    """Resolve ``path`` to a real absolute path and require it under an allowed root.

    ``..`` segments and symlinks are resolved before the comparison, so neither
    can escape the allowlist. An empty allowlist means the single-user local
    default (unrestricted). Raises ``PolicyViolation`` naming the reason.
    """
    try:
        resolved = Path(path).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise PolicyViolation(f"path cannot be resolved: {path} ({exc})") from exc
    roots = [Path(root).expanduser().resolve() for root in allowed_roots]
    if roots and not any(resolved == root or resolved.is_relative_to(root) for root in roots):
        raise PolicyViolation(f"path is outside the configured repository allowlist: {resolved}")
    return resolved


class PathPolicy:
    def __init__(self, repo_root: Path, allowed_extensions: frozenset[str] = ALLOWED_EXTENSIONS):
        self.repo_root = repo_root.resolve()
        self.allowed_extensions = allowed_extensions

    def resolve(self, relative_path: str) -> Path:
        if not relative_path or not relative_path.strip():
            raise PolicyViolation("empty path")
        if Path(relative_path).is_absolute():
            raise PolicyViolation(f"absolute paths are not accepted: {relative_path}")

        candidate = (self.repo_root / relative_path).resolve()
        if not candidate.is_relative_to(self.repo_root):
            raise PolicyViolation(f"path escapes the approved repository: {relative_path}")
        return candidate

    def require_existing(self, relative_path: str) -> Path:
        resolved = self.resolve(relative_path)
        if not resolved.is_file():
            raise PolicyViolation(f"not an existing file in the repository: {relative_path}")
        if resolved.suffix.lower() not in self.allowed_extensions:
            raise PolicyViolation(f"extension not permitted: {resolved.suffix}")
        return resolved

    def relative(self, path: Path) -> str:
        return str(path.resolve().relative_to(self.repo_root)).replace("\\", "/")

    @staticmethod
    def validate_command(command: str) -> None:
        if _SHELL_METACHARACTERS.search(command):
            raise PolicyViolation(f"command contains shell metacharacters: {command!r}")
        if not _ALLOWED_COMMAND.match(command.strip()):
            raise PolicyViolation(f"command is not an allowlisted python invocation: {command!r}")

        # Arguments are not blindly trusted. A training command may point at a
        # config file, but it may not reach outside the approved repository with
        # an absolute path or a traversal segment.
        for token in command.strip().split()[1:]:
            value = token.split("=", 1)[1] if token.startswith("-") and "=" in token else token
            if value.startswith("-"):
                continue
            candidate = Path(value)
            if candidate.is_absolute() or candidate.root or ".." in candidate.parts:
                raise PolicyViolation(f"command argument escapes the repository: {token!r}")

    @staticmethod
    def command_argv(command: str) -> list[str]:
        PathPolicy.validate_command(command)
        return command.strip().split()


class PatchPolicy:
    """Structural validation of a unified diff.

    A patch may only modify files that already exist inside the repository. It
    may not create files, delete files, rename files, or touch anything outside
    the tree. This is checked before ``git apply`` is ever allowed to run.
    """

    _FILE_HEADER = re.compile(r"^(?:---|\+\+\+)\s+(?:a/|b/)?(.+?)(?:\t.*)?$")
    _HUNK_HEADER = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
    _NEW_FILE = re.compile(r"^new file mode", re.MULTILINE)
    _DELETED_FILE = re.compile(r"^deleted file mode", re.MULTILINE)
    _RENAME = re.compile(r"^rename (?:from|to) ", re.MULTILINE)

    def __init__(self, policy: PathPolicy):
        self._policy = policy

    def validate(self, diff: str) -> list[str]:
        if not diff.strip():
            raise PolicyViolation("empty patch")
        if self._NEW_FILE.search(diff):
            raise PolicyViolation("patch creates a new file; only existing files may be modified")
        if self._DELETED_FILE.search(diff):
            raise PolicyViolation("patch deletes a file")
        if self._RENAME.search(diff):
            raise PolicyViolation("patch renames a file")

        touched: set[str] = set()
        old_remaining = 0
        new_remaining = 0
        in_hunk = False
        for line in diff.splitlines():
            hunk = self._HUNK_HEADER.match(line)
            if hunk:
                old_remaining = int(hunk.group(1) or 1)
                new_remaining = int(hunk.group(2) or 1)
                in_hunk = True
                continue
            if in_hunk and (old_remaining > 0 or new_remaining > 0):
                marker = line[:1]
                if marker == " ":
                    old_remaining -= 1
                    new_remaining -= 1
                elif marker == "-":
                    old_remaining -= 1
                elif marker == "+":
                    new_remaining -= 1
                elif marker != "\\":
                    in_hunk = False
                continue
            in_hunk = False
            match = self._FILE_HEADER.match(line)
            if not match:
                continue
            name = match.group(1).strip()
            if name == "/dev/null":
                raise PolicyViolation("patch references /dev/null (file creation or deletion)")
            touched.add(name)

        if not touched:
            raise PolicyViolation("patch does not declare any file headers")

        for name in sorted(touched):
            self._policy.require_existing(name)

        return sorted(touched)
