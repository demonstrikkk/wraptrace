"""Streaming chat transport.

The blocking ``RunManager.chat`` path returns a finished transcript. This module
streams the same turn incrementally: model text as it is produced, tool
lifecycle, and — while a long child run executes — the child run's *own*
emitted events, so the interface can show the real investigation stages instead
of an indeterminate spinner.

Everything here is transport. Prompts, tools and the approval boundary stay in
``RunManager``.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable

from app.nodes.debate.parsing import content_text
from app.chat import store as chat_store
from app.graph.artifacts import redact

log = logging.getLogger(__name__)

#: Child-run nodes that are meaningful to a human watching the investigation.
#: Anything not listed here (evidence fragments, raw tool calls) is deliberately
#: suppressed: the chat stream is a narrative, not a log tail.
PROGRESS_NODES: dict[str, str] = {
    "intake": "Intake validated",
    "extract_incident": "Incident extracted",
    "classify_incident": "Incident classified",
    "plan_gate": "Execution plan evaluated",
    "route_incident": "Route selected",
    "retrieve_history": "Historical evidence retrieved",
    "reproduce_incident": "Incident reproduced",
    "gpu_diagnostics": "GPU diagnostics complete",
    "training_diagnostics": "Training diagnostics complete",
    "source_inspection": "Source inspected",
    "analyze_logs": "Logs analysed",
    "debate_entry": "Specialist debate opened",
    "aggregate_opinions": "Opinions aggregated",
    "consensus_round": "Consensus round updated",
    "delegate_specialists": "Sub-agent delegation complete",
    "replan_check": "Replan check complete",
    "replan": "Execution plan revised",
    "run_experiment": "Experiment executed",
    "recommend": "Repair recommended",
    "patch_proposal": "Patch authored",
    "approval_gate": "Awaiting human approval",
    "apply_patch": "Patch applied to isolated copy",
    "verify": "Verification finished",
    "final_report": "Report written",
}

#: Terminal node names that end a child run's usefulness as a progress source.
_TERMINAL_NODES = {"final_report", "approval_gate"}

_MAX_PROGRESS_MESSAGE = 240


@dataclass
class StreamAccumulator:
    """Builds the persisted message while events stream past."""

    message_id: str
    parts: list[dict[str, Any]] = field(default_factory=list)
    tool_parts: dict[str, dict[str, Any]] = field(default_factory=dict)
    spawned_run_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    last_message: Any = None
    _progress_seqs: dict[str, set[int]] = field(default_factory=dict)
    _artifact_ids: set[str] = field(default_factory=set)

    def _open_text_part(self) -> dict[str, Any] | None:
        if self.parts:
            last = self.parts[-1]
            if last.get("type") == chat_store.TEXT_PART:
                return last
        return None

    def add_text(self, chunk: str) -> None:
        if not chunk:
            return
        part = self._open_text_part()
        if part is None:
            # A chunk of pure whitespace before any text is a boundary artefact,
            # not content; once text exists, whitespace is preserved verbatim.
            if not chunk.strip():
                return
            part = chat_store.text_part("")
            self.parts.append(part)
        part["text"] = str(part.get("text", "")) + chunk

    def text(self) -> str:
        return chat_store.message_text({"parts": self.parts})

    def start_tool(self, call_id: str, name: str, label: str | None = None) -> None:
        part = chat_store.tool_part(
            call_id=call_id,
            name=name,
            state="input-streaming",
            label=label,
        )
        self.parts.append(part)
        self.tool_parts[call_id] = part

    def finish_tool(
        self,
        call_id: str,
        *,
        ok: bool = True,
        summary: str | None = None,
        error: str | None = None,
        output: Any = None,
        spawned_run_id: str | None = None,
    ) -> None:
        part = self.tool_parts.get(call_id)
        if part is None:
            part = chat_store.tool_part(call_id=call_id, name="unknown", state="error")
            self.parts.append(part)
            self.tool_parts[call_id] = part
        part["state"] = "output-available" if ok else "error"
        part["ok"] = ok
        if summary is not None:
            part["summary"] = summary
        if error:
            part["error"] = error
        if spawned_run_id:
            part["spawnedRunId"] = spawned_run_id
        if output is not None:
            part["output"] = output
        seqs = self._progress_seqs.get(call_id)
        if seqs:
            part["progressSeqs"] = sorted(seqs)

    def add_progress_seq(self, call_id: str, seq: int) -> None:
        part = self.tool_parts.get(call_id)
        if part is None:
            return
        seqs = self._progress_seqs.setdefault(call_id, set())
        seqs.add(seq)
        part["progressSeqs"] = sorted(seqs)

    def add_artifact_ref(
        self,
        artifact_id: str,
        artifact_type: str,
        run_id: str,
        owner_call_id: str | None = None,
    ) -> None:
        if artifact_id in self._artifact_ids:
            return
        self._artifact_ids.add(artifact_id)
        part = chat_store.artifact_part(
            artifact_id=artifact_id, artifact_type=artifact_type, run_id=run_id
        )
        if owner_call_id:
            part["ownerCallId"] = owner_call_id
        self.parts.append(part)

    def final_parts(self) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for part in self.parts:
            if part.get("type") == chat_store.TEXT_PART and not part.get("text"):
                continue
            cleaned.append(part)
        return cleaned or [chat_store.text_part("")]


class _PumpError:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc


_PUMP_DONE = object()


def _progress_message(event: dict[str, Any]) -> str:
    raw = activity_text(event)
    if len(raw) > _MAX_PROGRESS_MESSAGE:
        return raw[: _MAX_PROGRESS_MESSAGE - 1] + "…"
    return raw


def activity_text(event: dict[str, Any]) -> str:
    message = event.get("message")
    return message if isinstance(message, str) and message.strip() else ""


def _event_payload(event: dict[str, Any]) -> dict[str, Any]:
    """Event fields beyond the envelope the frontend already has (Req 2.3)."""
    return {
        k: v
        for k, v in event.items()
        if k not in {"ts", "run_id", "node", "message", "seq"}
    }


async def stream_agent(
    agent: Any,
    lc_messages: list[Any],
    *,
    accumulator: StreamAccumulator,
    child_runs: list[str],
    resolve_session: Callable[[str], Any | None],
    poll_interval: float = 0.35,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Yield ``(event, payload)`` pairs for one agent turn.

    Child-run progress is polled from the *same* generator that consumes agent
    events, so a child run never gets two competing pollers, and disconnecting
    the client tears both down together.
    """
    queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=1024)
    cancel = asyncio.Event()

    async def pump() -> None:
        try:
            async for event in agent.astream_events(
                {"messages": lc_messages}, version="v2"
            ):
                if cancel.is_set():
                    break
                await queue.put(event)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - surfaced as an SSE error frame
            await queue.put(_PumpError(exc))
        finally:
            await queue.put(_PUMP_DONE)

    task = asyncio.create_task(pump())
    progress_cursor: dict[str, int] = {}
    seen_progress: set[str] = set()
    active_tools: set[str] = set()

    def drain_progress(owner_call_id: str | None = None) -> list[tuple[str, dict[str, Any]]]:
        # ``owner_call_id`` identifies which chat tool call spawned the child
        # run whose events are being drained, so artifact frames and progress
        # seq bookkeeping can be attributed to the right tool part. There is a
        # single live tool per turn today, so callers pass the one active
        # ``call_id`` (or ``None`` before any tool has started).
        frames: list[tuple[str, dict[str, Any]]] = []
        for child_id in list(child_runs):
            session = resolve_session(child_id)
            if session is None:
                continue
            context = getattr(session, "context", None)
            if owner_call_id is not None:
                # Tag the child's emitter with the chat tool call that spawned
                # it so its Artifact envelopes carry ``owner_call_id`` (Req 4.4
                # correlation) and so a later failure on this call can resolve
                # which emitter(s) to fail_open.
                emitter = getattr(context, "artifact_emitter", None)
                if emitter is not None and emitter.owner_call_id is None:
                    emitter.owner_call_id = owner_call_id
            emitted = list(getattr(context, "emitted_events", []) or [])
            index = progress_cursor.get(child_id, 0)
            for event in emitted[index:]:
                node = str(event.get("node") or "")
                key = f"{child_id}:{event.get('seq')}:{node}"
                if key in seen_progress:
                    continue
                seen_progress.add(key)

                if node == "artifact":
                    # Artifact events bypass the PROGRESS_NODES label filter
                    # entirely (Req 2.4).
                    env = event.get("artifact")
                    if isinstance(env, dict) and isinstance(env.get("id"), str):
                        accumulator.add_artifact_ref(
                            env["id"],
                            str(env.get("type", "")),
                            str(env.get("run_id", "")),
                            owner_call_id,
                        )
                        frames.append(
                            (
                                "artifact",
                                {"artifact": env, "call_id": owner_call_id},
                            )
                        )
                    continue

                label = PROGRESS_NODES.get(node)
                if not label:
                    continue
                if owner_call_id is not None:
                    # Best-effort: no-ops safely when there is no matching
                    # tool part for this call id.
                    accumulator.add_progress_seq(owner_call_id, event["seq"])
                frames.append(
                    (
                        "tool.progress",
                        {
                            "child_run_id": child_id,
                            "node": node,
                            "label": label,
                            "message": _progress_message(event),
                            "ts": event.get("ts"),
                            "seq": event.get("seq"),
                            "payload": _event_payload(event),
                        },
                    )
                )
            progress_cursor[child_id] = len(emitted)
        return frames

    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=poll_interval)
            except asyncio.TimeoutError:
                for frame in drain_progress():
                    yield frame
                continue

            if item is _PUMP_DONE:
                for frame in drain_progress():
                    yield frame
                break

            if isinstance(item, _PumpError):
                raise item.exc

            for frame in drain_progress():
                yield frame

            kind = item.get("event")
            data = item.get("data") or {}
            parents = item.get("parent_ids") or []

            if kind == "on_chat_model_stream":
                # The live pipeline runs its own agent graph inside the tool.
                # Any model stream nested under an active tool is that graph
                # talking to itself, not the assistant answering the user.
                if active_tools.intersection(parents):
                    continue
                chunk = data.get("chunk")
                text = content_text(getattr(chunk, "content", ""))
                if text:
                    accumulator.add_text(text)
                    yield ("text.delta", {"text": text})
                usage = getattr(chunk, "usage_metadata", None)
                if isinstance(usage, dict):
                    accumulator.usage = usage

            elif kind == "on_tool_start":
                run_id = item.get("run_id")
                call_id = str(run_id or item.get("name") or "")
                if run_id:
                    active_tools.add(str(run_id))
                name = str(item.get("name") or "tool")
                accumulator.start_tool(call_id, name, label=_tool_label(name))
                yield (
                    "tool.start",
                    {"call_id": call_id, "name": name, "label": _tool_label(name)},
                )

            elif kind == "on_tool_end":
                run_id = item.get("run_id")
                if run_id:
                    active_tools.discard(str(run_id))
                call_id = str(run_id or item.get("name") or "")
                output = data.get("output")
                summary, spawned = _tool_summary(output)
                if spawned and accumulator.spawned_run_id is None:
                    accumulator.spawned_run_id = spawned
                ok, err = _tool_outcome(output)
                accumulator.finish_tool(
                    call_id,
                    ok=ok,
                    summary=summary,
                    error=err,
                    output={"summary": summary},
                    spawned_run_id=spawned,
                )
                result_payload: dict[str, Any] = {
                    "call_id": call_id,
                    "ok": ok,
                    "summary": summary,
                    "spawned_run_id": spawned,
                }
                if err is not None:
                    result_payload["error"] = err
                yield ("tool.result", result_payload)
                if not ok:
                    _fail_open_children(child_runs, resolve_session, err)
                    for frame in drain_progress(call_id):
                        yield frame

            elif kind == "on_tool_error":
                run_id = item.get("run_id")
                if run_id:
                    active_tools.discard(str(run_id))
                call_id = str(run_id or item.get("name") or "")
                err = redact(str(data.get("error")))
                accumulator.finish_tool(call_id, ok=False, error=err)
                yield ("tool.result", {"call_id": call_id, "ok": False, "error": err})
                _fail_open_children(child_runs, resolve_session, err)
                for frame in drain_progress(call_id):
                    yield frame

            elif kind == "on_chat_model_end":
                output = data.get("output")
                accumulator.last_message = output
                usage = getattr(output, "usage_metadata", None)
                if isinstance(usage, dict):
                    accumulator.usage = usage
    finally:
        cancel.set()
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001 - teardown only
            pass


def _fail_open_children(
    child_runs: list[str],
    resolve_session: Callable[[str], Any | None],
    reason: str | None,
) -> None:
    """Fail every open Artifact on known child runs after a tool failure (Req 4.4).

    The current chat agent runs a single live tool per turn, so there is no
    per-call child-run correlation yet: every child run started during the
    turn is treated as belonging to the failed call. Emission must never
    crash the stream, so each child is isolated in its own try/except.
    """
    for child_id in list(child_runs):
        try:
            session = resolve_session(child_id)
            context = getattr(session, "context", None)
            emitter = getattr(context, "artifact_emitter", None)
            if emitter is None:
                continue
            emitter.fail_open(reason=reason or "tool reported an error")
        except Exception:  # noqa: BLE001 - artifact emission must never crash the stream
            log.exception("fail_open failed for child run %s", child_id)


def _tool_outcome(output: Any) -> tuple[bool, str | None]:
    """Detect whether a tool's output represents a failure (Req 4.1-4.3).

    Returns ``(ok, redacted_error)``. ``ok`` is False when the output is a
    LangChain ``ToolMessage`` whose ``status`` is ``"error"``, or when its
    (possibly JSON-encoded) content is a dict shaped like an error.
    """
    status = getattr(output, "status", None)
    content = getattr(output, "content", output)
    if isinstance(content, str):
        try:
            data = json.loads(content)
        except (ValueError, TypeError):
            data = None
    else:
        data = content
    if isinstance(data, dict):
        if data.get("status") == "error" or "error" in data:
            return False, redact(str(data.get("error") or "tool reported an error"))
    if status == "error":
        return False, redact(str(content)[:2000])
    return True, None


def _tool_label(name: str) -> str:
    if name == "run_live_diagnosis_and_optimization":
        return "Live diagnosis and optimisation"
    return name.replace("_", " ").strip().capitalize() or "Tool"


def _tool_summary(output: Any) -> tuple[str, str | None]:
    """Extract a short, non-sensitive summary plus the spawned run id."""
    spawned: str | None = None
    payload: Any = output
    # ``on_tool_end`` delivers a ToolMessage; its content carries the JSON the
    # tool returned. Plain strings appear in older LangChain versions.
    content = getattr(output, "content", None)
    if content is not None:
        payload = content
    if isinstance(payload, str):
        import json as _json

        try:
            payload = _json.loads(payload)
        except ValueError:
            payload = None
    if isinstance(payload, dict):
        candidate = payload.get("run_id")
        if isinstance(candidate, str):
            spawned = candidate
        status = payload.get("status")
        parts = [str(status).replace("_", " ")] if status else []
        if payload.get("timed_out"):
            parts.append("timed out")
        if payload.get("approval_pending"):
            parts.append("awaiting approval")
        if spawned:
            parts.insert(0, spawned)
        return (" · ".join(parts) or "completed", spawned)
    return ("completed", spawned)


__all__ = ["StreamAccumulator", "PROGRESS_NODES", "stream_agent"]
