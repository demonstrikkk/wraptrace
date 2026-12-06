"""Change_Map: which files, dependents, tests and risky areas a request touches.

Everything is derived from the Repo_Index, never from a fresh walk:

* relevant files: entries whose path, file name, stem or symbols are named in
  the request;
* dependent modules: non-test entries that import a relevant file (import
  graph from the index);
* covering tests: test entries that follow a naming convention for a relevant
  file (``test_<stem>``, ``<stem>_test``, ``<stem>.test``/``.spec``) or import it;
* risky areas: relevant or dependent files that are widely imported, have no
  covering test, could not be parsed, or touch sensitive code paths.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from app.repo.index import RepoIndex, RepoIndexEntry, module_name

MAX_RELEVANT = 10
MAX_LISTED = 25
WIDELY_IMPORTED = 3

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PATHLIKE = re.compile(r"[\w./\\-]+\.[A-Za-z0-9]{1,5}\b")
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "when", "then", "after", "before",
        "run", "runs", "our", "are", "was", "were", "has", "have", "not", "but", "why", "how", "what",
        "error", "errors", "issue", "fails", "failed", "failing", "slow", "slower", "faster", "gpu",
        "training", "step", "steps", "time", "using", "use", "all", "any", "out", "get", "set", "new",
        "init", "main", "test", "tests", "file", "files", "code", "data", "value", "values",
    }
)
_CODE_HINTS = re.compile(
    r"(?i)\b(code|patch|fix|bug|regression|refactor|function|method|class|module|import|file|script|"
    r"traceback|stack\s*trace|exception|commit|kernel|cuda|compile|build|test|crash|segfault|implement|"
    r"modify|change|repo|repository|source|line\s+\d+)\b|\.(py|cu|cpp|ts|tsx|js)\b"
)
_SENSITIVE = re.compile(r"(?i)(auth|secret|credential|password|token|policy|security|migration|subprocess|sandbox|payment)")


@dataclass
class ChangeMap:
    relevant_files: list[str]
    dependent_modules: list[str]
    covering_tests: list[str]
    risky_areas: list[str]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def request_terms(request_text: str) -> tuple[set[str], set[str]]:
    """``(words, paths)`` named in the request, lower-cased."""
    text = request_text or ""
    paths = {p.replace("\\", "/").strip("./").lower() for p in _PATHLIKE.findall(text)}
    words = {w.lower() for w in _WORD.findall(text) if len(w) >= 3 and w.lower() not in _STOPWORDS}
    return words, paths


def _score(entry: RepoIndexEntry, words: set[str], paths: set[str]) -> int:
    path = entry.path.lower()
    name = path.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0]
    score = 0
    if any(path == p or path.endswith("/" + p) for p in paths):
        score += 10
    elif name in paths:
        score += 8
    if stem in words and stem not in _STOPWORDS:
        score += 5
    for symbol in entry.symbols:
        leaf = symbol.rsplit(".", 1)[-1].lower()
        if len(leaf) >= 3 and leaf in words:
            score += 3
    dirs = set(path.split("/")[:-1])
    score += sum(1 for d in dirs if d in words)
    return score


def involves_code(request_text: str, repo_index: RepoIndex | None = None) -> bool:
    """Does the request involve code investigation or modification?"""
    if _CODE_HINTS.search(request_text or ""):
        return True
    if repo_index is None:
        return False
    words, paths = request_terms(request_text)
    return any(_score(entry, words, paths) >= 3 for entry in repo_index.entries)


def _covers(test: RepoIndexEntry, target: RepoIndexEntry) -> bool:
    stem = target.path.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
    name = test.path.rsplit("/", 1)[-1].lower()
    test_stem = name.split(".", 1)[0]
    if test_stem in {f"test_{stem}", f"{stem}_test", f"test{stem}"}:
        return True
    return bool(re.fullmatch(rf"{re.escape(stem)}\.(test|spec)\.[cm]?[jt]sx?", name))


def _imports_target(importer: RepoIndexEntry, target: RepoIndexEntry) -> bool:
    if not importer.imports or importer.path == target.path:
        return False
    if target.language == "python" and target.path.endswith(".py"):
        module = module_name(target.path)
        return bool(module) and any(imp == module or imp.startswith(module + ".") for imp in importer.imports)
    if target.language in {"javascript", "typescript"}:
        stem = target.path.rsplit(".", 1)[0]
        candidates = {stem}
        if stem.endswith("/index"):
            candidates.add(stem[: -len("/index")])
        return any(imp in candidates or imp.rsplit(".", 1)[0] in candidates for imp in importer.imports)
    return False


def build_change_map(request_text: str, repo_index: RepoIndex) -> ChangeMap:
    words, paths = request_terms(request_text)
    scored = [(entry, _score(entry, words, paths)) for entry in repo_index.entries]
    ranked = sorted(((e, s) for e, s in scored if s > 0), key=lambda item: (-item[1], item[0].path))
    relevant = [entry for entry, _ in ranked[:MAX_RELEVANT]]
    relevant_paths = {entry.path for entry in relevant}

    importers: dict[str, list[RepoIndexEntry]] = {}
    for target in relevant:
        importers[target.path] = [e for e in repo_index.entries if _imports_target(e, target)]

    dependents = sorted(
        {e.path for group in importers.values() for e in group if not e.is_test and e.path not in relevant_paths}
    )
    tests = [e for e in repo_index.entries if e.is_test]
    covering: set[str] = set()
    covered: set[str] = set()
    for target in relevant:
        if target.is_test:
            covering.add(target.path)
            continue
        for test in tests:
            if _covers(test, target) or _imports_target(test, target):
                covering.add(test.path)
                covered.add(target.path)

    risky: list[str] = []
    by_path = {e.path: e for e in repo_index.entries}
    for path in [*sorted(relevant_paths), *dependents]:
        entry = by_path.get(path)
        if entry is None or entry.is_test:
            continue
        reasons: list[str] = []
        count = len(importers.get(path, []))
        if count >= WIDELY_IMPORTED:
            reasons.append(f"imported by {count} files")
        if path in relevant_paths and path not in covered and entry.language in {"python", "javascript", "typescript"}:
            reasons.append("no covering tests")
        if not entry.parsed:
            reasons.append("could not be parsed")
        if _SENSITIVE.search(path):
            reasons.append("sensitive code path")
        if reasons:
            risky.append(f"{path}: {', '.join(reasons)}")

    return ChangeMap(
        relevant_files=[e.path for e in relevant],
        dependent_modules=dependents[:MAX_LISTED],
        covering_tests=sorted(covering)[:MAX_LISTED],
        risky_areas=risky[:MAX_LISTED],
    )


__all__ = ["ChangeMap", "build_change_map", "involves_code", "request_terms"]
