"""Task_Context: the only input a Sub_Agent receives.

It carries the objective, the assigned step and excerpts already selected for
that step. It holds no reference to the conversation, ``RepoIndex``, memory
store, ``RunContext`` or graph state, so a Sub_Agent has no handle to reach them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

MAX_EXCERPTS = 20
MAX_EXCERPT_CHARS = 4_000


@dataclass(frozen=True)
class TaskContext:
    objective: str
    step: str
    excerpts: tuple[str, ...] = ()
    memory_excerpts: tuple[str, ...] = ()
    depth: int = 1
    parent: str | None = None
    metadata: tuple[tuple[str, str], ...] = field(default=())

    def as_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "step": self.step,
            "excerpts": list(self.excerpts),
            "memory_excerpts": list(self.memory_excerpts),
            "depth": self.depth,
            "parent": self.parent,
            "metadata": dict(self.metadata),
        }


def _excerpt_text(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("text", "content", "excerpt", "snippet"):
            value = item.get(key)
            if isinstance(value, str):
                return value
        return ""
    for attr in ("text", "content", "excerpt", "snippet"):
        value = getattr(item, attr, None)
        if isinstance(value, str):
            return value
    return str(item)


def _clip(items: Iterable[Any] | None) -> tuple[str, ...]:
    out: list[str] = []
    for item in items or ():
        text = _excerpt_text(item).strip()
        if text:
            out.append(text[:MAX_EXCERPT_CHARS])
        if len(out) >= MAX_EXCERPTS:
            break
    return tuple(out)


def build_task_context(
    *,
    objective: str,
    step: str,
    excerpts: Iterable[Any] | None = None,
    memory_excerpts: Iterable[Any] | None = None,
    depth: int = 1,
    parent: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> TaskContext:
    """Build a Task_Context from already-selected, step-relevant excerpts only.

    Excerpts are reduced to plain strings, so no live object (index, store,
    state) can travel through.
    """
    return TaskContext(
        objective=str(objective),
        step=str(step),
        excerpts=_clip(excerpts),
        memory_excerpts=_clip(memory_excerpts),
        depth=int(depth),
        parent=parent,
        metadata=tuple(sorted((str(k), str(v)) for k, v in (metadata or {}).items())),
    )


__all__ = ["MAX_EXCERPTS", "MAX_EXCERPT_CHARS", "TaskContext", "build_task_context"]
