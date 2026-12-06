"""Single node-dispatch guard.

Every graph node is registered through ``add_guarded_node``. On entry the guard
refuses to start new work for a cancelled run; when a node raises
``BudgetExhausted`` it terminates the run's live subprocesses and sub-agents
before the error propagates.
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable
from typing import Any

from app.graph.cancellation import RunCancelled
from app.models.errors import BudgetExhausted


def guarded(name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(state: Any, runtime: Any) -> Any:
        ctx = runtime.context
        cancellation = getattr(ctx, "cancellation", None)
        if cancellation is not None and cancellation.is_cancelled():
            raise RunCancelled(f"run {ctx.run_id} was cancelled before node {name}")
        started = time.monotonic()
        try:
            try:
                return fn(state, runtime)
            finally:
                charge = getattr(ctx, "charge_elapsed", None)
                if callable(charge):
                    charge(time.monotonic() - started)
        except BudgetExhausted:
            if cancellation is not None:
                cancellation.terminate_all()
            ctx.budget_exhausted = True
            ctx.emit(name, "budget exhausted; active work terminated")
            raise

    return wrapper


def add_guarded_node(graph: Any, name: str, fn: Callable[..., Any]) -> None:
    graph.add_node(name, guarded(name, fn))


__all__ = ["add_guarded_node", "guarded"]
