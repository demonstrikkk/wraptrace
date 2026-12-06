"""Bounded, Orchestrator-mediated delegation.

Depth 0 is the Orchestrator, depth 1 a Sub_Agent it starts, depth 2 a Sub_Agent
started for a depth-1 agent. A request made at depth 2 is rejected.

Sub_Agents never get their own ``BudgetTracker``: every delegation is charged to
the parent tracker passed in (``consume("sub_agents")``).
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from typing import TYPE_CHECKING, Any

from app.models.errors import WarpTraceError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.config.settings import Settings
    from app.graph.cancellation import RunCancellation
    from app.graph.context import BudgetTracker

MAX_DELEGATION_DEPTH = 2
SUB_AGENT_BUDGET = "sub_agents"
DEFAULT_PARALLEL_CAP = 3


class DelegationError(WarpTraceError):
    """A delegation or Orchestrator-only operation was refused."""


def request_delegation(current_depth: int, budgets: BudgetTracker | None = None) -> int:
    """Validate a delegation request made at ``current_depth``.

    Returns the depth of the Sub_Agent to start. Raises ``DelegationError`` at the
    maximum depth. When ``budgets`` is given, one ``sub_agents`` unit is consumed
    on that (shared, parent) tracker; ``BudgetExhausted`` propagates unchanged.
    """
    if current_depth < 0:
        raise DelegationError(f"invalid delegation depth {current_depth}")
    if current_depth >= MAX_DELEGATION_DEPTH:
        raise DelegationError(f"delegation depth {current_depth} is at the maximum")
    if budgets is not None:
        budgets.consume(SUB_AGENT_BUDGET)
    return current_depth + 1


def require_orchestrator(depth: int, operation: str) -> None:
    """Final aggregation, patch approval and memory writes are depth-0 only."""
    if depth != 0:
        raise DelegationError(f"{operation} is Orchestrator-only; refused at depth {depth}")


class ParallelCapScheduler:
    """Run at most ``cap`` Sub_Agents at once; the excess waits in a FIFO queue.

    Each submitted request is started exactly once. Futures are registered with
    the optional ``RunCancellation`` and unregistered when they finish.
    """

    def __init__(
        self,
        cap: int | None = None,
        *,
        settings: Settings | None = None,
        cancellation: RunCancellation | None = None,
    ) -> None:
        if cap is None:
            cap = getattr(settings, "parallel_cap", None) or DEFAULT_PARALLEL_CAP
        if cap < 1:
            raise ValueError("parallel cap must be at least 1")
        self.cap = int(cap)
        self.cancellation = cancellation
        self._lock = threading.Lock()
        self._queue: deque[tuple[Future[Any], Callable[..., Any], tuple[Any, ...], dict[str, Any]]] = deque()
        self._running = 0
        self._max_observed = 0
        self._started_order: list[int] = []
        self._seq = 0

    # -- introspection -------------------------------------------------
    @property
    def running(self) -> int:
        with self._lock:
            return self._running

    @property
    def queued(self) -> int:
        with self._lock:
            return len(self._queue)

    @property
    def max_observed(self) -> int:
        with self._lock:
            return self._max_observed

    @property
    def started_order(self) -> list[int]:
        """Submission sequence numbers in the order they started."""
        with self._lock:
            return list(self._started_order)

    def has_capacity(self) -> bool:
        with self._lock:
            return self._running < self.cap

    # -- scheduling ----------------------------------------------------
    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future[Any]:
        future: Future[Any] = Future()
        future.seq = self._next_seq()  # type: ignore[attr-defined]
        if self.cancellation is not None:
            if self.cancellation.is_cancelled():
                future.cancel()
                return future
            self.cancellation.register(future)
        with self._lock:
            self._queue.append((future, fn, args, kwargs))
        self._drain()
        return future

    def cancel_pending(self) -> int:
        """Cancel every queued (not yet started) request. Returns how many."""
        with self._lock:
            pending = list(self._queue)
            self._queue.clear()
        for future, *_ in pending:
            future.cancel()
            self._unregister(future)
        return len(pending)

    # -- internals -----------------------------------------------------
    def _next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def _unregister(self, future: Future[Any]) -> None:
        if self.cancellation is not None:
            self.cancellation.unregister(future)

    def _drain(self) -> None:
        while True:
            with self._lock:
                if self._running >= self.cap or not self._queue:
                    return
                future, fn, args, kwargs = self._queue.popleft()
                if not future.set_running_or_notify_cancel():
                    # Cancelled while queued: skip, never started.
                    self._unregister(future)
                    continue
                self._running += 1
                self._max_observed = max(self._max_observed, self._running)
                self._started_order.append(future.seq)  # type: ignore[attr-defined]
            thread = threading.Thread(
                target=self._run, args=(future, fn, args, kwargs), daemon=True
            )
            thread.start()

    def _run(
        self,
        future: Future[Any],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        try:
            if self.cancellation is not None and self.cancellation.is_cancelled():
                raise DelegationError("run cancelled before the sub-agent started")
            result = fn(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001 - delivered through the future
            future.set_exception(exc)
        else:
            future.set_result(result)
        finally:
            with self._lock:
                self._running -= 1
            self._unregister(future)
            self._drain()


__all__ = [
    "DEFAULT_PARALLEL_CAP",
    "MAX_DELEGATION_DEPTH",
    "SUB_AGENT_BUDGET",
    "DelegationError",
    "ParallelCapScheduler",
    "request_delegation",
    "require_orchestrator",
]
