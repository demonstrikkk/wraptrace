"""Artifact replay contract (Requirement 2.6).

Events and Artifacts share one append-only Run_Event_Log. A client that
disconnects and reconnects to ``/api/runs/{id}/events`` must see exactly the
same ordered stream it would have seen live: plain progress Events and
``node == "artifact"`` Events interleaved in ``seq`` order, with artifact
Events never filtered out or reordered (design.md section 2, Run_Event_Log).

This test builds a real ``RunContext`` (the same object `app/graph/context.py`
nodes receive), mixes plain ``ctx.emit(...)`` calls with
``ctx.artifact_emitter.upsert(...)``/``complete(...)`` calls so the on-disk
``events.jsonl`` for the run contains both kinds of Events, then uses a
``TestClient`` against the real FastAPI app to reconnect to the events
endpoint -- exercising the same archived-replay code path exercised by
``tests/test_api.py::test_run_pauses_for_approval_then_completes`` once a run
has no active in-process session.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config.providers import LayerMode, ProviderModes
from app.evidence.artifacts import FileArtifactStore
from app.evidence.ledger import EvidenceLedger
from app.graph.context import BudgetTracker, RunContext
from app.observability import EventLog

RUN_ID = "WT-ARTIFACT-REPLAY-001"


def _build_context(settings_factory, tmp_path: Path) -> RunContext:
    settings = settings_factory(repository_root=tmp_path / "repo")
    run_dir = settings.artifact_root / RUN_ID
    event_log_path = run_dir / "events.jsonl"
    ctx = RunContext(
        run_id=RUN_ID,
        settings=settings,
        modes=ProviderModes(sie=LayerMode.FIXTURE, llm=LayerMode.FIXTURE, tools=LayerMode.FIXTURE),
        sie=None,  # type: ignore[arg-type]
        llm=None,  # type: ignore[arg-type]
        tools=None,  # type: ignore[arg-type]
        policy=None,  # type: ignore[arg-type]
        artifacts=FileArtifactStore(tmp_path / "artifacts"),
        ledger=EvidenceLedger(RUN_ID, LayerMode.FIXTURE),
        budgets=BudgetTracker(),
        repo_root=tmp_path / "repo",
        event_log=EventLog(event_log_path),
    )

    # The run must be discoverable with no active in-process session: the
    # events endpoint's archived-replay branch is only reached once
    # `RunService.describe` can find the run from a persisted report.json
    # (see app/api/manager.py RunManager.describe).
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "report.json").write_text(
        json.dumps({"status": "ok", "generated_at": "2026-01-01T00:00:00+00:00", "verification": {}}),
        encoding="utf-8",
    )

    return ctx, settings


def _emit_mixed_events(ctx: RunContext) -> None:
    """Interleave plain progress Events with ArtifactEmitter upsert/complete calls."""
    ctx.emit("intake", "starting investigation")
    ctx.emit("profiler", "collecting telemetry")

    ctx.artifact_emitter.upsert(
        "finding",
        "slow-kernel",
        status="streaming",
        payload={"title": "kernel launch overhead"},
    )

    ctx.emit("profiler", "telemetry collected", duration_ms=120)

    ctx.artifact_emitter.upsert(
        "execution",
        "nsys-profile",
        status="pending",
        payload={"command": "nsys profile"},
    )

    ctx.emit("analysis", "running analysis")

    ctx.artifact_emitter.complete(
        "finding",
        "slow-kernel",
        payload={"title": "kernel launch overhead", "severity": "high"},
    )

    ctx.emit("analysis", "analysis complete")

    ctx.artifact_emitter.complete(
        "execution",
        "nsys-profile",
        payload={"command": "nsys profile", "exit_code": 0},
    )

    ctx.emit("report", "final report written")


def _frames(body: str) -> list[tuple[str, dict[str, Any]]]:
    frames: list[tuple[str, dict[str, Any]]] = []
    event: str | None = None
    for line in body.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event is not None:
            frames.append((event, json.loads(line.split(":", 1)[1].strip())))
            event = None
    return frames


def test_artifact_events_replay_in_seq_order_with_other_events(
    settings_factory, tmp_path: Path
) -> None:
    ctx, settings = _build_context(settings_factory, tmp_path)

    _emit_mixed_events(ctx)

    # Sanity: the run log really does mix artifact and non-artifact Events.
    nodes = [event["node"] for event in ctx.emitted_events]
    assert "artifact" in nodes
    assert set(nodes) - {"artifact"}, "expected plain progress events alongside artifact events"
    assert nodes.index("artifact") < len(nodes) - 1, "artifact events must be interleaved, not trailing"

    # No in-process session exists for this run id, so the endpoint must serve
    # the archived replay built from the on-disk events.jsonl written above.
    client = TestClient(create_app(settings))
    response = client.get(f"/api/runs/{RUN_ID}/events")
    assert response.status_code == 200

    progress_frames = [payload for name, payload in _frames(response.text) if name == "progress"]

    # The full ordered stream from the endpoint must match the full ordered
    # emitted_events list -- artifact events included, not filtered or reordered.
    assert len(progress_frames) == len(ctx.emitted_events)
    for expected, replayed in zip(ctx.emitted_events, progress_frames, strict=True):
        assert replayed["seq"] == expected["seq"]
        assert replayed["node"] == expected["node"]
        assert replayed["message"] == expected["message"]
        if expected["node"] == "artifact":
            assert replayed["artifact"]["id"] == expected["artifact"]["id"]
            assert replayed["artifact"]["status"] == expected["artifact"]["status"]
            assert replayed["artifact"]["revision"] == expected["artifact"]["revision"]

    replayed_seqs = [frame["seq"] for frame in progress_frames]
    assert replayed_seqs == sorted(replayed_seqs), "events must replay in seq order"
    assert replayed_seqs == list(range(len(ctx.emitted_events)))

    artifact_frames = [frame for frame in progress_frames if frame["node"] == "artifact"]
    assert len(artifact_frames) == 4  # 2 upserts + 2 completes
    assert [frame["artifact"]["status"] for frame in artifact_frames] == [
        "streaming",
        "pending",
        "complete",
        "complete",
    ]
