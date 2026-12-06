"""Unit tests for transcript schema v3 writes (`app/chat/store.py`).

Covers: the saved file always carries `schema_version: 3`; a tool part
stores name, ok, error, summary and progressSeqs; an artifact part holds
only the reference (artifactId, artifactType, runId) and no other keys.

Validates: Requirements 3.1, 3.4, 3.5
"""

from __future__ import annotations

import json
from pathlib import Path

from app.chat import store as chat_store


def test_save_writes_schema_version_3(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    messages = [
        {
            "id": "msg_1",
            "role": "assistant",
            "parts": [{"type": "text", "text": "hello"}],
        }
    ]

    chat_store.save(path, messages)
    raw = json.loads(path.read_text(encoding="utf-8"))

    assert raw["schema_version"] == 3


def test_save_tool_part_stores_name_ok_error_summary_progress_seqs(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    messages = [
        {
            "id": "msg_1",
            "role": "assistant",
            "parts": [
                {
                    "type": "tool",
                    "callId": "call_1",
                    "name": "run_diagnosis",
                    "state": "error",
                    "ok": False,
                    "error": "timeout",
                    "summary": "diagnosis timed out",
                    "progressSeqs": [4, 2, 2, 3],
                }
            ],
        }
    ]

    chat_store.save(path, messages)
    raw = json.loads(path.read_text(encoding="utf-8"))

    tool_part = raw["messages"][0]["parts"][0]
    assert tool_part["type"] == "tool"
    assert tool_part["name"] == "run_diagnosis"
    assert tool_part["ok"] is False
    assert tool_part["error"] == "timeout"
    assert tool_part["summary"] == "diagnosis timed out"
    # Sorted, de-duplicated ascending ints.
    assert tool_part["progressSeqs"] == [2, 3, 4]


def test_save_tool_part_defaults_ok_true_and_empty_progress_seqs(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    messages = [
        {
            "id": "msg_1",
            "role": "assistant",
            "parts": [
                {
                    "type": "tool",
                    "callId": "call_1",
                    "name": "run_diagnosis",
                }
            ],
        }
    ]

    chat_store.save(path, messages)
    raw = json.loads(path.read_text(encoding="utf-8"))

    tool_part = raw["messages"][0]["parts"][0]
    assert tool_part["ok"] is True
    assert "error" not in tool_part
    assert tool_part["progressSeqs"] == []


def test_save_artifact_part_holds_only_the_reference(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    messages = [
        {
            "id": "msg_1",
            "role": "assistant",
            "parts": [
                {
                    "type": "artifact",
                    "artifactId": "art_run_cd_finding_recommendation",
                    "artifactType": "finding",
                    "runId": "run_cd",
                    # Anything beyond the reference must never be persisted.
                    "payload": {"title": "should not be stored"},
                    "status": "complete",
                }
            ],
        }
    ]

    chat_store.save(path, messages)
    raw = json.loads(path.read_text(encoding="utf-8"))

    artifact_part = raw["messages"][0]["parts"][0]
    assert artifact_part == {
        "type": "artifact",
        "artifactId": "art_run_cd_finding_recommendation",
        "artifactType": "finding",
        "runId": "run_cd",
    }
    assert set(artifact_part.keys()) == {"type", "artifactId", "artifactType", "runId"}


def test_save_malformed_artifact_part_becomes_opaque(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    messages = [
        {
            "id": "msg_1",
            "role": "assistant",
            "parts": [
                {"type": "artifact", "artifactId": "art_1"},  # missing artifactType/runId
            ],
        }
    ]

    chat_store.save(path, messages)
    raw = json.loads(path.read_text(encoding="utf-8"))

    part = raw["messages"][0]["parts"][0]
    assert part["type"] == "opaque"
    assert part["originalType"] == "artifact"
