"""Per-file content hashes and the process-wide index cache.

``content_hash`` identifies a file's content. ``RepoIndexCache`` keeps the last
index per repository root, so the next run's ``build_or_refresh`` re-parses
only the files whose content changed.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.repo.index import RepoIndex


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stat_signature(size: int, mtime_ns: int) -> str:
    """Hash stand-in for files too large to read: changes when size or mtime does."""
    return f"stat:{size}:{mtime_ns}"


class RepoIndexCache:
    """Thread-safe ``repo_root -> RepoIndex`` map, bounded to a few roots."""

    def __init__(self, max_roots: int = 8) -> None:
        self._max_roots = max_roots
        self._items: dict[str, RepoIndex] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(root: Path | str) -> str:
        return str(Path(root).resolve())

    def get(self, root: Path | str) -> RepoIndex | None:
        with self._lock:
            return self._items.get(self._key(root))

    def put(self, root: Path | str, index: RepoIndex) -> None:
        key = self._key(root)
        with self._lock:
            self._items.pop(key, None)
            self._items[key] = index
            while len(self._items) > self._max_roots:
                self._items.pop(next(iter(self._items)))

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


INDEX_CACHE = RepoIndexCache()

__all__ = ["INDEX_CACHE", "RepoIndexCache", "content_hash", "stat_signature"]
