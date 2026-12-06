"""Domain errors.

Fixture-mode errors are deliberately loud: a missing recording is a defect in the
test setup, never a reason to synthesise a response.
"""

from __future__ import annotations


class WarpTraceError(RuntimeError):
    """Base class for application errors."""


class FixtureMiss(WarpTraceError):
    """No recorded response matched the request.

    Raised instead of inventing output, so fixture mode cannot mask a real bug.
    """

    def __init__(self, boundary: str, request_key: str, candidates: list[str] | None = None):
        self.boundary = boundary
        self.request_key = request_key
        self.candidates = candidates or []
        detail = f"{boundary}: no fixture matched request {request_key}"
        if self.candidates:
            detail += f" (nearest: {', '.join(self.candidates[:5])})"
        super().__init__(detail)


class FixtureExhausted(WarpTraceError):
    """A scripted fixture ran out of turns before the graph finished."""


class PolicyViolation(WarpTraceError):
    """A tool call or patch crossed a boundary the policy forbids."""


class BudgetExhausted(WarpTraceError):
    """A run exceeded one of its configured budgets."""

    def __init__(self, budget: str, limit: int):
        self.budget = budget
        self.limit = limit
        super().__init__(f"budget '{budget}' exhausted after {limit}")


class ProviderUnavailable(WarpTraceError):
    """A live provider is reachable in principle but not usable right now."""


class PatchRejected(WarpTraceError):
    """A candidate patch failed structural validation."""


class MemoryWriteRejected(WarpTraceError):
    """A memory write was refused; the rejected content is never persisted.

    ``reason`` is a short machine-readable code (``origin``, ``secret``,
    ``invalid``); the message is safe to show to a user and never echoes the
    rejected content.
    """

    def __init__(self, reason: str, message: str):
        self.reason = reason
        super().__init__(message)


class MemoryEntryNotFound(WarpTraceError):
    """No memory entry exists with the requested id."""

    def __init__(self, entry_id: str):
        self.entry_id = entry_id
        super().__init__(f"memory entry {entry_id!r} not found")
