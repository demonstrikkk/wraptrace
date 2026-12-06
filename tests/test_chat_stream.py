"""Chat transport contract.

Two things must stay true as the transport changes:

* the persisted transcript is structured (parts), and
* every historical v1 transcript still loads without losing a message.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.chat import store as chat_store
from tests.helpers import FIXTURES, incident_payload, make_fixture_repo


def _client(settings_factory, tmp_path: Path, repo: Path) -> TestClient:
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        fixture_root=FIXTURES,
        db_path=tmp_path / "artifacts" / "chat.sqlite3",
        approval_required=True,
    )
    return TestClient(create_app(settings))


def _frames(body: str) -> list[tuple[str, dict]]:
    frames: list[tuple[str, dict]] = []
    event: str | None = None
    for line in body.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event is not None:
            frames.append((event, json.loads(line.split(":", 1)[1].strip())))
            event = None
    return frames


# -- persistence contract ---------------------------------------------------


def test_v1_transcript_upgrades_without_loss(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    path.write_text(
        json.dumps(
            [
                {"role": "user", "content": "why did throughput drop?", "ts": "2026-01-01T00:00:00Z"},
                {
                    "role": "assistant",
                    "content": "batch_size changed.",
                    "mode": "live",
                    "ts": "2026-01-01T00:00:01Z",
                },
            ]
        ),
        encoding="utf-8",
    )

    messages = chat_store.load(path)

    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["parts"] == [{"type": "text", "text": "why did throughput drop?"}]
    assert messages[1]["mode"] == "live"
    assert all(m["id"] for m in messages)


def test_v2_round_trip_keeps_structure(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    messages = [
        {
            "id": "msg_1",
            "role": "assistant",
            "parts": [
                {"type": "text", "text": "starting"},
                {
                    "type": "tool",
                    "callId": "call_1",
                    "name": "run_live_diagnosis_and_optimization",
                    "state": "output-available",
                    "output": {"summary": "ok"},
                },
            ],
            "ts": "2026-01-01T00:00:00Z",
        }
    ]

    chat_store.save(path, messages)
    raw = json.loads(path.read_text(encoding="utf-8"))

    assert raw["schema_version"] == 3
    # Derived keys are never persisted.
    assert "content" not in raw["messages"][0]
    assert raw["messages"][0]["parts"][1]["callId"] == "call_1"
    assert chat_store.load(path)[0]["content"] == "starting"


def test_malformed_transcript_degrades_to_empty(tmp_path: Path) -> None:
    path = tmp_path / "chat.json"
    path.write_text("{not json", encoding="utf-8")
    assert chat_store.load(path) == []


def test_unknown_parts_become_opaque_not_dropped() -> None:
    messages = chat_store.normalise(
        {
            "messages": [
                {"role": "assistant", "parts": [{"type": "quantum"}, {"type": "text", "text": "ok"}]},
                "nonsense",
            ]
        }
    )
    assert len(messages) == 1
    assert messages[0]["parts"] == [
        {"type": "opaque", "originalType": "quantum", "data": {"type": "quantum"}},
        {"type": "text", "text": "ok"},
    ]


# -- HTTP contract ----------------------------------------------------------


def test_stream_unknown_run_is_404(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    response = client.post("/api/runs/NOPE/chat/stream", json={"message": "hello"})

    assert response.status_code == 404


@pytest.mark.slow
def test_stream_emits_contract_and_persists_parts(settings_factory, tmp_path: Path) -> None:
    repo, base, target = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    payload = incident_payload()
    payload.update(repo_root=str(repo), base_sha=base, target_sha=target)
    assert client.post("/api/runs", json=payload).status_code == 202
    _wait_until(client, "WT-001", {"awaiting_approval"})
    client.post(
        "/api/runs/WT-001/approval",
        json={"approved": True, "approver": "test-operator", "comment": "ok"},
    )
    _wait_until(client, "WT-001", {"completed"})

    with client.stream(
        "POST", "/api/runs/WT-001/chat/stream", json={"message": "What improved?"}
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    frames = _frames(body)
    names = [name for name, _ in frames]

    assert names[0] == "message.start"
    assert names[-1] == "message.done"
    assert "text.delta" in names

    done = frames[-1][1]
    assert done["mode"] == "fixture"
    assert done["parts"], "a completed turn must persist at least one part"
    assert done["parts"][0]["type"] == "text"
    assert done["failed"] is False

    # The blocking endpoint and the stream share one on-disk contract.
    stored = client.get("/api/runs/WT-001/chat").json()["messages"]
    assert stored[-1]["id"] == done["message_id"]
    assert stored[-1]["parts"] == done["parts"]

    on_disk = json.loads(
        (tmp_path / "artifacts" / "WT-001" / "chat.json").read_text(encoding="utf-8")
    )
    assert on_disk["schema_version"] == 3


def _wait_until(client: TestClient, run_id: str, statuses: set[str], timeout: float = 60.0) -> dict:
    import time

    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        last = client.get(f"/api/runs/{run_id}").json()
        if last.get("status") in statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} never reached {statuses}; last {last.get('status')!r}")
