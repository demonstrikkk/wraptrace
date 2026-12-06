"""Streaming transport semantics.

These tests drive ``stream_agent`` with a scripted event source so the
transport rules are pinned down without a provider account:

* deltas are forwarded as they arrive,
* a model stream nested under an active tool (the live pipeline's own agent)
  never leaks into the assistant's reply,
* the child run's emitted stages become ``tool.progress`` frames with human
  labels, and
* the persisted parts keep text and tool order.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.chat.stream import StreamAccumulator, stream_agent


class _Chunk:
    def __init__(self, content: str, usage: dict[str, Any] | None = None) -> None:
        self.content = content
        self.usage_metadata = usage


class _ToolMessage:
    def __init__(self, content: str) -> None:
        self.content = content


class _Session:
    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.context = type("Context", (), {"emitted_events": events})()


def _model_stream(text: str, parents: list[str] | None = None) -> dict[str, Any]:
    return {
        "event": "on_chat_model_stream",
        "run_id": f"model-{text[:4]}",
        "parent_ids": parents or ["agent-1"],
        "data": {"chunk": _Chunk(text)},
    }


class _FakeAgent:
    def __init__(self, events: list[dict[str, Any]]) -> None:
        self._events = events

    async def astream_events(self, _input: Any, version: str) -> Any:
        assert version == "v2"
        for event in self._events:
            yield event


def _collect(
    agent: _FakeAgent,
    sessions: dict[str, Any],
    child_runs: list[str] | None = None,
) -> tuple[list[tuple[str, dict]], StreamAccumulator]:
    accumulator = StreamAccumulator(message_id="msg_test")

    async def run() -> list[tuple[str, dict]]:
        frames: list[tuple[str, dict]] = []
        async for frame in stream_agent(
            agent,
            [],
            accumulator=accumulator,
            child_runs=list(child_runs or []),
            resolve_session=lambda run_id: sessions.get(run_id),
            poll_interval=0.01,
        ):
            frames.append(frame)
        return frames

    return asyncio.run(run()), accumulator


def test_text_tool_and_progress_frames() -> None:
    sessions = {
        "WT-9": _Session(
            [
                {
                    "node": "run_experiment",
                    "seq": 1,
                    "ts": "2026-12-02T20:06:00Z",
                    "message": "benchmark_config_override -> ok",
                },
                {"node": "evidence", "seq": 2, "ts": "2026-12-02T20:06:01Z", "message": "x"},
            ]
        )
    }
    agent = _FakeAgent(
        [
            _model_stream("Hel"),
            _model_stream("lo"),
            {
                "event": "on_tool_start",
                "run_id": "tool-1",
                "name": "run_live_diagnosis_and_optimization",
                "parent_ids": ["agent-1"],
                "data": {"input": {}},
            },
            # Nested agent graph output while the tool runs: suppressed.
            _model_stream("INTERNAL SPECIALIST OUTPUT", parents=["tool-1", "agent-1"]),
            {
                "event": "on_tool_end",
                "run_id": "tool-1",
                "name": "run_live_diagnosis_and_optimization",
                "parent_ids": ["agent-1"],
                "data": {
                    "output": _ToolMessage('{"run_id": "WT-9", "status": "awaiting_approval"}')
                },
            },
            _model_stream(" Done"),
            {
                "event": "on_chat_model_end",
                "run_id": "model-final",
                "parent_ids": ["agent-1"],
                "data": {"output": _Chunk("", usage={"input_tokens": 10, "output_tokens": 5})},
            },
        ]
    )

    frames, accumulator = _collect(agent, sessions, child_runs=["WT-9"])
    names = [name for name, _ in frames]
    deltas = [payload["text"] for name, payload in frames if name == "text.delta"]

    assert deltas == ["Hel", "lo", " Done"]
    assert "INTERNAL SPECIALIST OUTPUT" not in "".join(deltas)

    # stream_agent does not own the message.start frame; chat_stream emits it once.
    assert "message.start" not in names

    progress = [payload for name, payload in frames if name == "tool.progress"]
    assert [item["node"] for item in progress] == ["run_experiment"]
    assert progress[0]["label"] == "Experiment executed"

    results = [payload for name, payload in frames if name == "tool.result"]
    assert results and results[0]["spawned_run_id"] == "WT-9"
    assert "awaiting approval" in results[0]["summary"]

    # Parts keep narrative order and carry the spawned run for audit.
    kinds = [part["type"] for part in accumulator.parts]
    assert kinds == ["text", "tool", "text"]
    tool = accumulator.parts[1]
    assert tool["state"] == "output-available"
    assert tool["spawnedRunId"] == "WT-9"
    assert accumulator.spawned_run_id == "WT-9"
    assert accumulator.text() == "Hello Done"
    assert accumulator.usage == {"input_tokens": 10, "output_tokens": 5}


def test_unknown_child_nodes_are_not_surfaced_as_stages() -> None:
    sessions = {
        "WT-9": _Session(
            [
                {"node": "internal_bookkeeping", "seq": 1, "ts": "t", "message": "noise"},
                {"node": "verify", "seq": 2, "ts": "t2", "message": "verdict INCONCLUSIVE"},
            ]
        )
    }
    agent = _FakeAgent([_model_stream("ok")])

    frames, _ = _collect(agent, sessions, child_runs=["WT-9"])
    nodes = [payload["node"] for name, payload in frames if name == "tool.progress"]

    assert nodes == ["verify"]


def test_resolve_session_may_be_absent() -> None:
    agent = _FakeAgent([_model_stream("ok")])
    frames, _ = _collect(agent, {})
    assert [name for name, _ in frames] == ["text.delta"]


@pytest.mark.parametrize("content", ["", "   "])
def test_blank_stream_chunks_do_not_create_parts(content: str) -> None:
    agent = _FakeAgent([_model_stream(content)])
    _, accumulator = _collect(agent, {})
    assert accumulator.parts == []
