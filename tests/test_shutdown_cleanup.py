"""Application shutdown closes owned resources safely."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

from app.api.manager import RunManager
from app.graph.context import RunContext


class _Resource:
    def __init__(self, *, fail: bool = False):
        self.closed = 0
        self.fail = fail

    def close(self) -> None:
        self.closed += 1
        if self.fail:
            raise RuntimeError("close failed")


class _Connection:
    def __init__(self, *, fail: bool = False):
        self.closed = 0
        self.fail = fail

    def close(self) -> None:
        self.closed += 1
        if self.fail:
            raise RuntimeError("connection close failed")


def _context(sie: _Resource, mcp: _Resource) -> RunContext:
    return RunContext(
        run_id="WT-SHUTDOWN",
        settings=SimpleNamespace(),
        modes=SimpleNamespace(),
        sie=sie,  # type: ignore[arg-type]
        llm=SimpleNamespace(),  # type: ignore[arg-type]
        tools=SimpleNamespace(),  # type: ignore[arg-type]
        policy=SimpleNamespace(),  # type: ignore[arg-type]
        artifacts=SimpleNamespace(),  # type: ignore[arg-type]
        ledger=SimpleNamespace(),  # type: ignore[arg-type]
        budgets=SimpleNamespace(),  # type: ignore[arg-type]
        repo_root=Path("."),
        mcp=mcp,
    )


def test_run_context_close_is_idempotent_and_closes_both_resources() -> None:
    sie = _Resource()
    mcp = _Resource()
    ctx = _context(sie, mcp)

    ctx.close()
    ctx.close()

    assert sie.closed == 1
    assert mcp.closed == 1


def test_run_context_close_continues_after_a_resource_failure() -> None:
    sie = _Resource(fail=True)
    mcp = _Resource()
    ctx = _context(sie, mcp)

    ctx.close()

    assert sie.closed == 1
    assert mcp.closed == 1


def test_manager_close_isolates_failures_and_closes_every_session() -> None:
    class _BadContext:
        def close(self) -> None:
            raise RuntimeError("context close failed")

    class _GoodContext:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    bad_connection = _Connection(fail=True)
    good_connection = _Connection()
    good_context = _GoodContext()
    manager = object.__new__(RunManager)
    manager._lock = threading.Lock()
    manager._sessions = {
        "WT-BAD": SimpleNamespace(
            run_id="WT-BAD",
            connection=bad_connection,
            context=_BadContext(),
        ),
        "WT-GOOD": SimpleNamespace(
            run_id="WT-GOOD",
            connection=good_connection,
            context=good_context,
        ),
    }

    manager.close()
    manager.close()

    assert bad_connection.closed == 1
    assert good_connection.closed == 1
    assert good_context.closed is True
