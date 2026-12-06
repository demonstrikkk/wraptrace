"""Repo_Index: a bounded, incremental summary of the run workspace.

``build_or_refresh(repo_root, previous)`` walks the workspace once and records,
per file, its language, symbols (classes and functions), imports and API
routes, plus repository-level views: structure, languages, dependency
manifests, entry points, tests and test commands, configuration files,
architecture documents and, for git workspaces only, status and recent commits.

Safety and cost rules:

* ``.env``/``.env.*`` are skipped by name and never opened; ``.gitignore``
  matches, virtual environments, build output and generated caches are pruned.
* symlinks are not followed, so the walk cannot escape the workspace or loop.
* the file count and the per-file read size are capped; files above the size
  cap are listed with ``parsed=False`` and are never read.
* a file whose content hash is unchanged since ``previous`` is reused, not
  re-parsed (``reindexed`` lists what was parsed this time).
* a parse failure is recorded as ``parsed=False`` and the walk continues.
"""

from __future__ import annotations

import ast
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.repo.cache import content_hash, stat_signature
from app.repo.gitignore import IgnoreMatcher, is_excluded_dir, is_excluded_file

DEFAULT_MAX_FILES = 5_000
DEFAULT_MAX_FILE_BYTES = 512 * 1024
MAX_RECENT_COMMITS = 10
MAX_SYMBOLS_PER_FILE = 200

LANGUAGES: dict[str, str] = {
    ".py": "python", ".pyi": "python",
    ".ts": "typescript", ".tsx": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".cu": "cuda", ".cuh": "cuda",
    ".c": "c", ".h": "c",
    ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp",
    ".rs": "rust", ".go": "go", ".java": "java", ".kt": "kotlin", ".swift": "swift",
    ".rb": "ruby", ".php": "php", ".cs": "csharp", ".scala": "scala",
    ".sh": "shell", ".bash": "shell", ".ps1": "powershell", ".bat": "batch", ".cmd": "batch",
    ".sql": "sql", ".css": "css", ".scss": "css", ".html": "html",
    ".md": "markdown", ".rst": "restructuredtext",
    ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".json": "json", ".ini": "ini", ".cfg": "ini",
}
MANIFEST_NAMES: frozenset[str] = frozenset(
    {
        "requirements.txt", "requirements-dev.txt", "pyproject.toml", "setup.py", "setup.cfg",
        "Pipfile", "environment.yml", "environment.yaml", "package.json", "Cargo.toml", "go.mod",
        "pom.xml", "build.gradle", "build.gradle.kts", "Gemfile", "composer.json", "CMakeLists.txt",
    }
)
CONFIG_SUFFIXES: frozenset[str] = frozenset({".yaml", ".yml", ".toml", ".json", ".ini", ".cfg", ".conf"})
CONFIG_NAMES: frozenset[str] = frozenset({"Dockerfile", "Makefile", "docker-compose.yml", "docker-compose.yaml"})
ENTRY_POINT_NAMES: frozenset[str] = frozenset(
    {"main.py", "__main__.py", "app.py", "manage.py", "cli.py", "server.py", "wsgi.py", "asgi.py",
     "main.ts", "main.tsx", "index.ts", "index.tsx", "index.js", "main.js", "server.js", "main.go",
     "main.rs", "main.cu", "main.cpp"}
)
DOC_HINTS = re.compile(r"(?i)^(readme|architecture|design|overview|contributing|adr[-_]?\d*|changelog)")
_ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "websocket", "route", "api_route"}
_JS_SYMBOL = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\s*\*?\s*([A-Za-z_$][\w$]*)|class\s+([A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
    r"|(?:interface|type|enum)\s+([A-Za-z_$][\w$]*))",
    re.M,
)
_JS_IMPORT = re.compile(r"""(?:import\s[^'"]*?from\s*|import\s*\(\s*|require\s*\(\s*|^\s*import\s+)['"]([^'"]+)['"]""", re.M)
_JS_ROUTE = re.compile(r"""\b(?:app|router)\.(get|post|put|patch|delete)\(\s*['"]([^'"]+)['"]""")
_C_SYMBOL = re.compile(r"\s*(?:[A-Za-z_][\w:<>\*&]*\s+)+[\*&]*([A-Za-z_]\w*)\s*\(")
_C_KEYWORDS = frozenset({"if", "for", "while", "switch", "return", "sizeof", "catch", "else", "do", "new", "delete"})


def _c_symbols(text: str) -> list[str]:
    symbols: list[str] = []
    for line in text.splitlines():
        if len(line) > 300 or line.startswith((" ", "\t", "#", "/")) or line.rstrip().endswith(";"):
            continue
        match = _C_SYMBOL.match(line)
        if match and match.group(1) not in _C_KEYWORDS:
            symbols.append(match.group(1))
    return symbols


@dataclass
class RepoIndexEntry:
    path: str
    language: str | None
    symbols: list[str]
    parsed: bool
    hash: str = ""
    size: int = 0
    mtime_ns: int = 0
    imports: list[str] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def is_test(self) -> bool:
        return "test" in self.tags


@dataclass
class RepoIndex:
    entries: list[RepoIndexEntry]
    test_commands: list[str]
    dependency_manifests: list[str]
    file_hashes: dict[str, str]
    root: str = ""
    structure: dict[str, int] = field(default_factory=dict)
    languages: dict[str, int] = field(default_factory=dict)
    entry_points: list[str] = field(default_factory=list)
    api_routes: list[str] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    config_files: list[str] = field(default_factory=list)
    architecture_docs: list[str] = field(default_factory=list)
    is_git: bool = False
    git_status: list[str] | None = None
    recent_commits: list[dict[str, str]] | None = None
    reindexed: list[str] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)
    truncated: bool = False

    def entry(self, path: str) -> RepoIndexEntry | None:
        for item in self.entries:
            if item.path == path:
                return item
        return None

    @property
    def paths(self) -> list[str]:
        return [item.path for item in self.entries]

    def summary(self, *, max_entries: int = 200, max_symbols: int = 12) -> dict[str, Any]:
        """A compact, JSON-safe view for ``repo_metadata`` (graph state stays small)."""
        return {
            "root": self.root,
            "file_count": len(self.entries),
            "truncated": self.truncated,
            "structure": dict(self.structure),
            "languages": dict(self.languages),
            "dependency_manifests": list(self.dependency_manifests),
            "entry_points": list(self.entry_points),
            "api_routes": self.api_routes[:max_entries],
            "tests": self.tests[:max_entries],
            "test_commands": list(self.test_commands),
            "config_files": self.config_files[:max_entries],
            "architecture_docs": self.architecture_docs[:max_entries],
            "is_git": self.is_git,
            "git_status": self.git_status,
            "recent_commits": self.recent_commits,
            "unparsed": self.unparsed[:max_entries],
            "reindexed_count": len(self.reindexed),
            "files": [
                {
                    "path": item.path,
                    "language": item.language,
                    "symbols": item.symbols[:max_symbols],
                    "parsed": item.parsed,
                }
                for item in self.entries[:max_entries]
            ],
        }

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# per-file parsing
# ---------------------------------------------------------------------------
def _module_name(path: str) -> str:
    stem = path[:-3] if path.endswith(".py") else path
    parts = stem.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _route_from_decorator(node: ast.expr) -> str | None:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    method = node.func.attr.lower()
    if method not in _ROUTE_METHODS or not node.args:
        return None
    first = node.args[0]
    if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
        return None
    if not first.value.startswith("/") and first.value != "":
        return None
    verb = "ANY" if method in {"route", "api_route"} else method.upper()
    return f"{verb} {first.value or '/'}"


def _parse_python(path: str, text: str) -> tuple[list[str], list[str], list[str]]:
    tree = ast.parse(text, filename=path)
    symbols: list[str] = []
    imports: list[str] = []
    routes: list[str] = []
    package = _module_name(path).split(".")
    if not path.endswith("__init__.py"):
        package = package[:-1]

    def visit_body(body: list[ast.stmt], prefix: str = "") -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                symbols.append(f"{prefix}{node.name}")
                if not prefix:
                    visit_body(node.body, prefix=f"{node.name}.")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append(f"{prefix}{node.name}")
                for decorator in node.decorator_list:
                    route = _route_from_decorator(decorator)
                    if route:
                        routes.append(route)

    visit_body(tree.body)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)] if node.level > 1 else package
                module = ".".join([*base, *([node.module] if node.module else [])])
            else:
                module = node.module or ""
            if module:
                imports.append(module)
                imports.extend(f"{module}.{alias.name}" for alias in node.names if alias.name != "*")
    return symbols, sorted(set(imports)), routes


def _resolve_js_import(path: str, spec: str) -> str:
    if not spec.startswith("."):
        return spec
    base = path.rsplit("/", 1)[0] if "/" in path else ""
    parts = [p for p in base.split("/") if p]
    for piece in spec.split("/"):
        if piece in ("", "."):
            continue
        if piece == "..":
            if parts:
                parts.pop()
        else:
            parts.append(piece)
    return "/".join(parts)


def _parse_text(path: str, language: str | None, text: str) -> tuple[list[str], list[str], list[str]]:
    if language == "python":
        return _parse_python(path, text)
    if language in {"javascript", "typescript"}:
        symbols = [next(g for g in m.groups() if g) for m in _JS_SYMBOL.finditer(text)]
        imports = sorted({_resolve_js_import(path, m.group(1)) for m in _JS_IMPORT.finditer(text)})
        routes = [f"{m.group(1).upper()} {m.group(2)}" for m in _JS_ROUTE.finditer(text)]
        return symbols, imports, routes
    if language in {"c", "cpp", "cuda"}:
        return _c_symbols(text), [], []
    if language == "toml":
        tomllib.loads(text)
    elif language == "json":
        import json

        json.loads(text)
    return [], [], []


def _is_test_path(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    parts = path.split("/")[:-1]
    if name.startswith("test_") and name.endswith(".py"):
        return True
    if name.endswith(("_test.py", "_test.go", "_test.rs")):
        return True
    if re.search(r"\.(test|spec)\.[cm]?[jt]sx?$", name):
        return True
    return any(part in {"tests", "test", "__tests__"} for part in parts) and LANGUAGES.get(
        Path(name).suffix.lower()
    ) in {"python", "javascript", "typescript"} and name not in {"__init__.py", "conftest.py"}


def _tags(path: str) -> list[str]:
    name = path.rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    tags: list[str] = []
    if _is_test_path(path):
        tags.append("test")
    if name in MANIFEST_NAMES or re.fullmatch(r"requirements[-\w]*\.txt", name):
        tags.append("manifest")
    if (suffix in CONFIG_SUFFIXES or name in CONFIG_NAMES) and name not in {"package-lock.json"}:
        tags.append("config")
    if name in ENTRY_POINT_NAMES:
        tags.append("entry_point")
    if suffix in {".md", ".rst", ".adoc", ".txt"} and (
        DOC_HINTS.match(name) or path.split("/")[0] in {"docs", "doc", "adr"}
    ):
        tags.append("doc")
    return tags


def _index_file(rel: str, full: Path, size: int, mtime_ns: int, max_file_bytes: int) -> RepoIndexEntry:
    language = LANGUAGES.get(Path(rel).suffix.lower())
    entry = RepoIndexEntry(path=rel, language=language, symbols=[], parsed=True, size=size,
                           mtime_ns=mtime_ns, tags=_tags(rel))
    if size > max_file_bytes:
        entry.hash = stat_signature(size, mtime_ns)
        entry.parsed = False
        entry.error = f"file larger than {max_file_bytes} bytes; not read"
        return entry
    try:
        data = full.read_bytes()
    except OSError as exc:
        entry.hash = stat_signature(size, mtime_ns)
        entry.parsed = False
        entry.error = f"unreadable: {type(exc).__name__}"
        return entry
    entry.hash = content_hash(data)
    return _parse_into(entry, data)


def _parse_into(entry: RepoIndexEntry, data: bytes) -> RepoIndexEntry:
    if b"\x00" in data[:8192]:
        entry.parsed = False
        entry.error = "binary file"
        return entry
    try:
        text = data.decode("utf-8-sig")
        symbols, imports, routes = _parse_text(entry.path, entry.language, text)
    except Exception as exc:  # noqa: BLE001 - one bad file never stops the index
        entry.parsed = False
        entry.error = f"{type(exc).__name__}: {str(exc)[:200]}"
        return entry
    entry.symbols = symbols[:MAX_SYMBOLS_PER_FILE]
    entry.imports = imports
    entry.routes = routes
    return entry


# ---------------------------------------------------------------------------
# repository-level views
# ---------------------------------------------------------------------------
def _entry_points_from_pyproject(root: Path, entry: RepoIndexEntry) -> list[str]:
    if not entry.parsed or entry.size > DEFAULT_MAX_FILE_BYTES:
        return []
    try:
        data = tomllib.loads((root / entry.path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    scripts = (data.get("project") or {}).get("scripts") or {}
    return [f"{name} = {target}" for name, target in sorted(scripts.items()) if isinstance(target, str)]


def _test_commands(root: Path, entries: list[RepoIndexEntry]) -> list[str]:
    commands: list[str] = []
    if any(e.is_test and e.language == "python" for e in entries):
        commands.append("python -m pytest")
    for entry in entries:
        if entry.path.rsplit("/", 1)[-1] != "package.json" or not entry.parsed:
            continue
        if entry.size > DEFAULT_MAX_FILE_BYTES:
            continue
        try:
            import json

            scripts = json.loads((root / entry.path).read_text(encoding="utf-8")).get("scripts") or {}
        except Exception:  # noqa: BLE001
            continue
        if "test" in scripts:
            folder = entry.path.rsplit("/", 1)[0] if "/" in entry.path else ""
            commands.append(f"npm --prefix {folder} test" if folder else "npm test")
    return commands


def _git_info(root: Path) -> tuple[bool, list[str] | None, list[dict[str, str]] | None]:
    """Git status and recent commits, or ``(False, None, None)`` for a non-git workspace."""
    if not (root / ".git").exists():
        return False, None, None
    try:
        from git import Repo

        repo = Repo(root)
        status = [line for line in repo.git.status("--porcelain").splitlines() if line.strip()][:200]
        commits: list[dict[str, str]] = []
        if repo.head.is_valid():
            for commit in repo.iter_commits(max_count=MAX_RECENT_COMMITS):
                commits.append(
                    {
                        "sha": commit.hexsha,
                        "summary": str(commit.summary)[:200],
                        "date": commit.committed_datetime.isoformat(),
                    }
                )
        return True, status, commits
    except Exception:  # noqa: BLE001 - a broken git dir is treated as "no git data"
        return True, None, None


def build_or_refresh(
    repo_root: Path,
    previous: RepoIndex | None = None,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> RepoIndex:
    """Build the index, reusing ``previous`` entries whose content is unchanged."""
    root = Path(repo_root).resolve()
    reusable = {e.path: e for e in previous.entries} if previous is not None else {}
    matcher = IgnoreMatcher()
    entries: list[RepoIndexEntry] = []
    reindexed: list[str] = []
    truncated = False

    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = Path(dirpath)
        rel_dir = "" if current == root else current.relative_to(root).as_posix()
        if ".gitignore" in filenames:
            matcher.add_file(current / ".gitignore", rel_dir)

        kept_dirs = []
        for name in sorted(dirnames):
            full = current / name
            rel = f"{rel_dir}/{name}" if rel_dir else name
            if full.is_symlink() or is_excluded_dir(name, full) or matcher.ignored(rel, True):
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs

        for name in sorted(filenames):
            if is_excluded_file(name):
                continue
            rel = f"{rel_dir}/{name}" if rel_dir else name
            full = current / name
            if matcher.ignored(rel, False):
                continue
            try:
                if full.is_symlink():
                    continue
                st = full.stat()
            except OSError:
                continue
            if len(entries) >= max_files:
                truncated = True
                break

            prior = reusable.get(rel)
            if prior is not None and prior.size == st.st_size and prior.mtime_ns == st.st_mtime_ns:
                entries.append(prior)
                continue
            if prior is not None and st.st_size <= max_file_bytes:
                try:
                    data = full.read_bytes()
                except OSError:
                    data = None
                if data is not None and content_hash(data) == prior.hash:
                    prior.mtime_ns = st.st_mtime_ns
                    entries.append(prior)
                    continue
                if data is not None:
                    entry = RepoIndexEntry(
                        path=rel, language=LANGUAGES.get(Path(rel).suffix.lower()), symbols=[], parsed=True,
                        hash=content_hash(data), size=st.st_size, mtime_ns=st.st_mtime_ns, tags=_tags(rel),
                    )
                    entries.append(_parse_into(entry, data))
                    reindexed.append(rel)
                    continue
            entries.append(_index_file(rel, full, st.st_size, st.st_mtime_ns, max_file_bytes))
            reindexed.append(rel)
        if truncated:
            break

    entries.sort(key=lambda e: e.path)
    structure: dict[str, int] = {}
    languages: dict[str, int] = {}
    for entry in entries:
        top = entry.path.split("/", 1)[0] if "/" in entry.path else "."
        structure[top] = structure.get(top, 0) + 1
        if entry.language:
            languages[entry.language] = languages.get(entry.language, 0) + 1

    entry_points = [e.path for e in entries if "entry_point" in e.tags]
    for entry in entries:
        if entry.path.rsplit("/", 1)[-1] == "pyproject.toml":
            entry_points.extend(_entry_points_from_pyproject(root, entry))

    is_git, git_status, commits = _git_info(root)
    return RepoIndex(
        entries=entries,
        test_commands=_test_commands(root, entries),
        dependency_manifests=[e.path for e in entries if "manifest" in e.tags],
        file_hashes={e.path: e.hash for e in entries},
        root=str(root),
        structure=dict(sorted(structure.items())),
        languages=dict(sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))),
        entry_points=entry_points,
        api_routes=sorted({f"{route} ({e.path})" for e in entries for route in e.routes}),
        tests=[e.path for e in entries if e.is_test],
        config_files=[e.path for e in entries if "config" in e.tags],
        architecture_docs=[e.path for e in entries if "doc" in e.tags],
        is_git=is_git,
        git_status=git_status,
        recent_commits=commits,
        reindexed=reindexed,
        unparsed=[e.path for e in entries if not e.parsed],
        truncated=truncated,
    )


__all__ = ["RepoIndex", "RepoIndexEntry", "build_or_refresh", "module_name"]

module_name = _module_name
