"""Exclusion rules for the repo index.

Two layers:

* hard exclusions that apply to every workspace: ``.env`` and ``.env.*`` files
  (never read, never listed), VCS metadata, virtual environments, dependency
  and build directories, generated caches and compiled artefacts;
* ``.gitignore`` files (root and nested), with the usual semantics: comments,
  ``!`` negation, trailing ``/`` for directories, anchored patterns, ``*``,
  ``?``, character classes and ``**``. The last matching rule wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "venv",
        ".venv",
        "virtualenv",
        "virtualenvs",
        ".virtualenvs",
        ".tox",
        ".nox",
        "node_modules",
        "bower_components",
        "build",
        "dist",
        "out",
        "target",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        ".hypothesis",
        ".cache",
        ".eggs",
        "artifacts",
        "htmlcov",
        ".next",
        ".nuxt",
        ".turbo",
        ".parcel-cache",
        ".gradle",
        ".idea",
        ".vscode",
    }
)

GENERATED_SUFFIXES: frozenset[str] = frozenset(
    {
        ".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib", ".o", ".obj", ".a", ".lib",
        ".exe", ".class", ".jar", ".whl", ".egg", ".map", ".log", ".sqlite3", ".db",
        ".pdb", ".ilk", ".exp", ".nsys-rep", ".ncu-rep", ".qdrep", ".pt", ".pth",
        ".ckpt", ".safetensors", ".bin", ".npy", ".npz", ".zip", ".tar", ".gz",
    }
)
GENERATED_NAMES: frozenset[str] = frozenset({".coverage", ".DS_Store", "Thumbs.db"})


def is_env_file(name: str) -> bool:
    """``.env`` and ``.env.*`` (including ``.env.example``) are never indexed or read."""
    return name == ".env" or name.startswith(".env.")


def is_excluded_dir(name: str, path: Path | None = None) -> bool:
    if name in EXCLUDED_DIR_NAMES or name.endswith(".egg-info"):
        return True
    # Any virtual environment, whatever its name, has a pyvenv.cfg at its root.
    return path is not None and (path / "pyvenv.cfg").is_file()


def is_excluded_file(name: str) -> bool:
    if is_env_file(name) or name in GENERATED_NAMES:
        return True
    lower = name.lower()
    if lower.endswith((".min.js", ".min.css")):
        return True
    return Path(lower).suffix in GENERATED_SUFFIXES


def _translate(pattern: str) -> str:
    """Translate a gitignore glob (without leading/trailing slash) to a regex body."""
    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        char = pattern[i]
        if char == "*":
            if pattern.startswith("**", i):
                if pattern.startswith("**/", i):
                    out.append("(?:.*/)?")
                    i += 3
                    continue
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        elif char == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                out.append(re.escape(char))
            else:
                body = pattern[i + 1 : end]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append("[" + body.replace("\\", "\\\\") + "]")
                i = end + 1
                continue
        elif char == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        else:
            out.append(re.escape(char))
        i += 1
    return "".join(out)


@dataclass(frozen=True)
class IgnoreRule:
    base: str  # repo-relative directory of the .gitignore ("" for the root)
    regex: re.Pattern[str]
    negated: bool
    dir_only: bool

    def matches(self, rel_path: str, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        if self.base:
            prefix = self.base + "/"
            if not rel_path.startswith(prefix):
                return False
            rel_path = rel_path[len(prefix) :]
        return self.regex.match(rel_path) is not None


def parse_gitignore(text: str, base: str = "") -> list[IgnoreRule]:
    rules: list[IgnoreRule] = []
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line.strip() or line.startswith("#"):
            continue
        if not line.endswith("\\ "):
            line = line.rstrip()
        negated = line.startswith("!")
        if negated:
            line = line[1:]
        elif line.startswith("\\!") or line.startswith("\\#"):
            line = line[1:]
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        if not line:
            continue
        anchored = "/" in line
        line = line.lstrip("/")
        body = _translate(line)
        regex = re.compile(("^" if anchored else "^(?:.*/)?") + body + "$")
        rules.append(IgnoreRule(base=base, regex=regex, negated=negated, dir_only=dir_only))
    return rules


@dataclass
class IgnoreMatcher:
    """Ordered gitignore rules collected while walking the tree."""

    rules: list[IgnoreRule] = field(default_factory=list)

    def add_file(self, gitignore: Path, base: str) -> None:
        try:
            text = gitignore.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        self.rules.extend(parse_gitignore(text, base))

    def ignored(self, rel_path: str, is_dir: bool) -> bool:
        result = False
        for rule in self.rules:
            if rule.matches(rel_path, is_dir):
                result = not rule.negated
        return result


__all__ = [
    "EXCLUDED_DIR_NAMES",
    "GENERATED_NAMES",
    "GENERATED_SUFFIXES",
    "IgnoreMatcher",
    "IgnoreRule",
    "is_env_file",
    "is_excluded_dir",
    "is_excluded_file",
    "parse_gitignore",
]
