"""Versioned chat transcript storage.

Design rule
-----------
The transcript is the *contract* between the agent and the interface, so it is
stored in the shape the interface renders: a list of messages, each carrying
structured ``parts``.

Schema history
--------------
* **v1** — a bare JSON list of ``{"role", "content", ts, mode, ...}`` dicts.
  Persisted by every build before the streaming transport.
* **v2** — ``{"schema_version": 2, "messages": [...]}`` where each message is
  ``{"id", "role", "parts", "ts", "mode", "spawned_run_id"}``.

v1 transcripts are normalised into v2 on read (the old ``content`` string
becomes a single text part) and re-written as v2 on the next append. No message
is ever discarded, and a malformed record degrades to an empty transcript
rather than raising into the request path.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 2

TEXT_PART = "text"
TOOL_PART = "tool"

_TOOL_STATES = {"input-streaming", "output-available", "error"}


def new_message_id() -> str:
    return f"msg_{uuid.uuid4().hex[:12]}"


def new_part_id() -> str:
    return f"part_{uuid.uuid4().hex[:12]}"


def text_part(text: str) -> dict[str, Any]:
    return {"type": TEXT_PART, "text": text}


def tool_part(
    *,
    call_id: str,
    name: str,
    state: str = "output-available",
    output: Any = None,
    label: str | None = None,
    summary: str | None = None,
    spawned_run_id: str | None = None,
) -> dict[str, Any]:
    part: dict[str, Any] = {
        "type": TOOL_PART,
        "callId": call_id,
        "name": name,
        "state": state if state in _TOOL_STATES else "output-available",
    }
    if label:
        part["label"] = label
    if summary:
        part["summary"] = summary
    if spawned_run_id:
        part["spawnedRunId"] = spawned_run_id
    if output is not None:
        part["output"] = output
    return part


def normalise_part(raw: Any) -> dict[str, Any] | None:
    """Coerce one stored part into the canonical shape, or drop it."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")
    if kind == TEXT_PART:
        text = raw.get("text")
        if not isinstance(text, str):
            return None
        return text_part(text)
    if kind == TOOL_PART:
        call_id = raw.get("callId")
        name = raw.get("name")
        if not isinstance(call_id, str) or not isinstance(name, str):
            return None
        state = raw.get("state")
        return tool_part(
            call_id=call_id,
            name=name,
            state=state if isinstance(state, str) else "output-available",
            output=raw.get("output"),
            label=raw.get("label") if isinstance(raw.get("label"), str) else None,
            summary=raw.get("summary") if isinstance(raw.get("summary"), str) else None,
            spawned_run_id=(
                raw.get("spawnedRunId") if isinstance(raw.get("spawnedRunId"), str) else None
            ),
        )
    return None


def message_text(message: dict[str, Any]) -> str:
    """Flatten a message's text parts. Used for LLM history and v1 readers."""
    chunks: list[str] = []
    for part in message.get("parts") or []:
        if isinstance(part, dict) and part.get("type") == TEXT_PART:
            value = part.get("text")
            if isinstance(value, str) and value:
                chunks.append(value)
    if chunks:
        return "".join(chunks)
    content = message.get("content")
    return content if isinstance(content, str) else ""


def normalise_message(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    role = raw.get("role")
    if role not in {"user", "assistant", "tool"}:
        return None

    parts: list[dict[str, Any]] = []
    stored_parts = raw.get("parts")
    if isinstance(stored_parts, list):
        for item in stored_parts:
            part = normalise_part(item)
            if part is not None:
                parts.append(part)

    if not parts:
        # v1 transcript, or a v2 record whose parts did not survive validation.
        content = raw.get("content")
        if isinstance(content, str) and content:
            parts = [text_part(content)]

    message: dict[str, Any] = {
        "id": raw.get("id") if isinstance(raw.get("id"), str) else new_message_id(),
        "role": role,
        "parts": parts,
        "content": message_text({"parts": parts}),
    }
    for key in ("ts", "mode", "spawned_run_id"):
        value = raw.get(key)
        if value is not None:
            message[key] = value
    return message


def normalise(raw: Any) -> list[dict[str, Any]]:
    """Accept an envelope, a legacy list, or junk. Always return messages."""
    if isinstance(raw, dict):
        messages = raw.get("messages")
    elif isinstance(raw, list):
        messages = raw
    else:
        return []
    if not isinstance(messages, list):
        return []
    out: list[dict[str, Any]] = []
    for item in messages:
        message = normalise_message(item)
        if message is not None:
            out.append(message)
    return out


def load(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return []
    return normalise(raw)


def save(path: Path, messages: Iterable[dict[str, Any]]) -> None:
    canonical: list[dict[str, Any]] = []
    for item in messages:
        message = normalise_message(item)
        if message is None:
            continue
        message.pop("content", None)
        canonical.append(message)
    payload = {"schema_version": SCHEMA_VERSION, "messages": canonical}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


__all__ = [
    "SCHEMA_VERSION",
    "TEXT_PART",
    "TOOL_PART",
    "load",
    "message_text",
    "new_message_id",
    "new_part_id",
    "normalise",
    "normalise_message",
    "save",
    "text_part",
    "tool_part",
]
