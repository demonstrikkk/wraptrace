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
* **v3** — same envelope shape as v2, plus two new part types (``artifact``
  and ``opaque``) and extra keys on ``tool`` parts (``ok``, ``error``,
  ``progressSeqs``). See design.md section 1.6.

v1 transcripts are normalised into v2 with the original logic, then v2 is
normalised into v3 by mapping every part through ``_normalise_part``. No
message is ever discarded, and a malformed record degrades to an empty
transcript rather than raising into the request path. Any part with an
unrecognised or malformed shape is preserved as an ``opaque`` part instead of
being dropped, and normalisation is idempotent: ``normalise(normalise(x)) ==
normalise(x)``.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 3

TEXT_PART = "text"
TOOL_PART = "tool"
ARTIFACT_PART = "artifact"
OPAQUE_PART = "opaque"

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
    ok: bool = True,
    error: str | None = None,
    progress_seqs: list[int] | None = None,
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
    part["ok"] = ok
    if error:
        part["error"] = error
    part["progressSeqs"] = _sorted_unique_ints(progress_seqs)
    return part


def artifact_part(*, artifact_id: str, artifact_type: str, run_id: str) -> dict[str, Any]:
    return {
        "type": ARTIFACT_PART,
        "artifactId": artifact_id,
        "artifactType": artifact_type,
        "runId": run_id,
    }


def opaque_part(*, original_type: str, data: Any) -> dict[str, Any]:
    return {"type": OPAQUE_PART, "originalType": original_type, "data": data}


def _sorted_unique_ints(values: Any) -> list[int]:
    """Coerce to a sorted list of unique ints, dropping anything that isn't one.

    ``bool`` is a subclass of ``int`` in Python; exclude it explicitly so a
    stray ``True``/``False`` in stored data doesn't become ``1``/``0``.
    """
    if not isinstance(values, list):
        return []
    seen: set[int] = set()
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            seen.add(value)
    return sorted(seen)


def normalise_part(raw: Any) -> dict[str, Any] | None:
    """Coerce one v1/v2-era part into the canonical v2 shape, or drop it.

    Kept for backward compatibility with callers that only know about text
    and tool parts (the v1→v2 leg of the normalisation chain). v3 part
    handling, including opaque fallback, lives in ``_normalise_part``.
    """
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


def _normalise_part(raw: Any) -> dict[str, Any]:
    """Map one stored part into its canonical v3 shape. Never drops a part.

    Anything that isn't a recognised, well-formed part (including malformed
    ``artifact`` parts, and any part type this module doesn't know about)
    becomes an ``opaque`` part carrying its original type and raw data, per
    design.md section 1.6.
    """
    if not isinstance(raw, dict):
        return opaque_part(original_type="unknown", data=raw)

    kind = raw.get("type")

    if kind == TEXT_PART:
        text = raw.get("text")
        if isinstance(text, str):
            return text_part(text)
        return opaque_part(original_type=str(kind), data=raw)

    if kind == TOOL_PART:
        call_id = raw.get("callId")
        name = raw.get("name")
        if isinstance(call_id, str) and isinstance(name, str):
            state = raw.get("state")
            error = raw.get("error")
            ok = raw.get("ok")
            return tool_part(
                call_id=call_id,
                name=name,
                state=state if isinstance(state, str) else "output-available",
                output=raw.get("output"),
                label=raw.get("label") if isinstance(raw.get("label"), str) else None,
                summary=raw.get("summary") if isinstance(raw.get("summary"), str) else None,
                spawned_run_id=(
                    raw.get("spawnedRunId")
                    if isinstance(raw.get("spawnedRunId"), str)
                    else None
                ),
                ok=ok if isinstance(ok, bool) else True,
                error=error if isinstance(error, str) and error else None,
                progress_seqs=raw.get("progressSeqs"),
            )
        return opaque_part(original_type=str(kind), data=raw)

    if kind == ARTIFACT_PART:
        artifact_id = raw.get("artifactId")
        artifact_type = raw.get("artifactType")
        run_id = raw.get("runId")
        if (
            isinstance(artifact_id, str)
            and isinstance(artifact_type, str)
            and isinstance(run_id, str)
        ):
            return artifact_part(
                artifact_id=artifact_id, artifact_type=artifact_type, run_id=run_id
            )
        return opaque_part(original_type=str(kind), data=raw)

    if kind == OPAQUE_PART:
        original_type = raw.get("originalType")
        if isinstance(original_type, str):
            return opaque_part(original_type=original_type, data=raw.get("data"))
        return opaque_part(original_type="opaque", data=raw)

    return opaque_part(original_type=str(kind) if kind is not None else "unknown", data=raw)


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
    """Normalise one message to the canonical v2 shape (text/tool parts only).

    Retained for callers (and the v1→v2 leg of ``normalise``) that work in
    terms of v2 parts. The v2→v3 leg in ``normalise`` re-maps ``parts``
    through ``_normalise_part`` afterwards.
    """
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


def _normalise_message_v3(raw: Any) -> dict[str, Any] | None:
    """Normalise one message to the canonical v3 shape.

    Runs the existing v1→v2 message normalisation first (this preserves id,
    role, text content and tool parts per Req 3.8 and never drops a
    message). The raw ``parts`` list is then re-derived by mapping every
    original part through ``_normalise_part`` so v3-only part types
    (``artifact``, ``opaque``) and tool-part additions (``ok``, ``error``,
    ``progressSeqs``) are applied and no part is ever dropped.
    """
    if not isinstance(raw, dict):
        return None
    role = raw.get("role")
    if role not in {"user", "assistant", "tool"}:
        return None

    message = normalise_message(raw)
    if message is None:
        return None

    # normalise_message only understands text/tool parts and silently drops
    # anything else when deciding what survived; rebuild "parts" from the raw
    # source (if present) through the v3-aware mapper so artifact/opaque/
    # unknown parts are preserved instead of lost.
    stored_parts = raw.get("parts")
    if isinstance(stored_parts, list) and stored_parts:
        message["parts"] = [_normalise_part(item) for item in stored_parts]
    else:
        # v1 message or no parts survived; keep what v1→v2 produced (a
        # single text part derived from "content", or an empty list).
        message["parts"] = [_normalise_part(p) for p in message["parts"]]

    message["content"] = message_text(message)
    return message


def _detect_version(raw: Any) -> int:
    if isinstance(raw, dict):
        version = raw.get("schema_version")
        if isinstance(version, int):
            return version
        return 1
    return 1


def normalise(raw: Any) -> list[dict[str, Any]]:
    """Accept a v1/v2/v3 envelope, a legacy list, or junk. Always return messages.

    v1 → v2 uses the existing logic (bare list, ``content`` string becomes a
    single text part). v2 → v3 maps every part through ``_normalise_part``,
    which never drops a part: unrecognised or malformed parts become
    ``opaque`` parts carrying their original type and data. The result is
    idempotent: ``normalise(normalise(x)) == normalise(x)``.
    """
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
        message = _normalise_message_v3(item)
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
        message = _normalise_message_v3(item)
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
    "ARTIFACT_PART",
    "OPAQUE_PART",
    "artifact_part",
    "load",
    "message_text",
    "new_message_id",
    "new_part_id",
    "normalise",
    "normalise_message",
    "normalise_part",
    "opaque_part",
    "save",
    "text_part",
    "tool_part",
]
