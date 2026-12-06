"""Per-run cancellation and the registry of live work.

Every subprocess and sub-agent future a run starts registers itself here, so a
cancel request or an exhausted budget can end all of it within a bounded time and
leave nothing running.

Note: this lives in ``app.graph`` rather than ``app.runtime.cancellation``
because ``app/runtime.py`` is an existing module; a package of the same name
would shadow it.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

TERMINATE_TIMEOUT_S = 10.0


def _terminate_handle(handle: Any, deadline: float) -> None:
    """Best-effort termination of one registered handle."""
    # A subprocess handle: kill the whole process tree.
    if hasattr(handle, "pid") and hasattr(handle, "poll"):
        from app.verification.subprocess_safety import kill_process_tree

        kill_process_tree(handle)
        remaining = max(0.0, deadline - time.monotonic())
        try:
            handle.wait(timeout=remaining)
        except Exception:  # noqa: BLE001 - nothing more can be done within the deadline
            logger.warning("process %s did not exit before the termination deadline", handle.pid)
        return
    # A future: cancel if it has not started. A running future ends when its own
    # subprocess handles are killed.
    cancel = getattr(handle, "cancel", None)
    if callable(cancel):
        cancel()


@dataclass
class RunCancellation:
    cancel_event: threading.Event = field(default_factory=threading.Event)
    active_handles: list[Any] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def register(self, handle: Any) -> None:
        with self._lock:
            self.active_handles.append(handle)

    def unregister(self, handle: Any) -> None:
        with self._lock:
            self.active_handles = [item for item in self.active_handles if item is not handle]

    def live_handles(self) -> list[Any]:
        with self._lock:
            return list(self.active_handles)

    def terminate_all(self, timeout_s: float = TERMINATE_TIMEOUT_S) -> None:
        """Terminate every registered handle, waiting at most ``timeout_s`` in total."""
        deadline = time.monotonic() + timeout_s
        for handle in self.live_handles():
            try:
                _terminate_handle(handle, deadline)
            except Exception:  # noqa: BLE001 - keep terminating the remaining handles
                logger.warning("failed to terminate a registered handle", exc_info=True)
            finally:
                self.unregister(handle)


class RunCancelled(RuntimeError):
    """Raised at a node boundary when the run was cancelled."""


__all__ = ["RunCancellation", "RunCancelled", "TERMINATE_TIMEOUT_S"]
