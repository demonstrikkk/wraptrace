"""Profiling and per-run tools-mode API coverage."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.manager import RunManager
from app.config.providers import LayerMode
from app.evidence.profile_db import ProfileDatabase
from app.runtime import RunRequest
from tests.helpers import FIXTURES, incident_payload, make_fixture_repo


def _settings(settings_factory, tmp_path: Path, repo: Path, **overrides):
    values = {
        "repository_root": repo,
        "artifact_root": tmp_path / "artifacts",
        "fixture_root": FIXTURES,
        "db_path": tmp_path / "artifacts" / "api.sqlite3",
        "approval_required": True,
    }
    values.update(overrides)
    return settings_factory(**values)


def _seed_run(artifact_root: Path, run_id: str) -> None:
    run_root = artifact_root / run_id
    run_root.mkdir(parents=True, exist_ok=True)
    (run_root / "report.json").write_text(
        json.dumps({"run_id": run_id, "status": "completed", "generated_at": "2026-01-01T00:00:00+00:00"}),
        encoding="utf-8",
    )
    (run_root / "session.json").write_text(
        json.dumps({"created_at": "2026-01-01T00:00:00+00:00"}),
        encoding="utf-8",
    )


def test_profiles_are_disabled_by_default(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    _seed_run(settings.artifact_root, "RUN-1")
    client = TestClient(create_app(settings))

    response = client.get("/api/runs/RUN-1/profiles")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "disabled"
    assert body["enabled"] is False
    assert body["profiles"] == []
    assert body["comparison"] is None
    assert not settings.profile_db_file.exists()


def test_profiles_return_recorded_comparison(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo, enable_nsight_profiling=True)
    _seed_run(settings.artifact_root, "RUN-1")
    database = ProfileDatabase(settings.profile_db_file)
    current_id = database.record_profile(
        run_id="RUN-1",
        phase="current",
        repo_root=repo,
        source_mode="fixture",
        metrics={"samples_per_second": 100.0, "median_step_time_ms": 10.0},
    )
    patched_id = database.record_profile(
        run_id="RUN-1",
        phase="patched",
        repo_root=repo,
        source_mode="fixture",
        metrics={"samples_per_second": 150.0, "median_step_time_ms": 8.0},
    )
    database.record_comparison(
        "RUN-1",
        comparison={"speedup_x": 1.5},
        baseline_profile_id=current_id,
        patched_profile_id=patched_id,
        verdict="PASS",
    )
    database.mark_promoted(
        run_id="RUN-1",
        approved=True,
        promoted=True,
        files=["configs/train.yaml"],
        approver="operator",
    )
    client = TestClient(create_app(settings))

    response = client.get("/api/runs/RUN-1/profiles")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["enabled"] is True
    assert len(body["profiles"]) == 2
    assert {item["phase"] for item in body["profiles"]} == {"current", "patched"}
    assert body["comparison"]["speedup_x"] == 1.5
    assert body["comparison_record"]["approved"] is True
    assert body["comparison_record"]["promoted_files"] == ["configs/train.yaml"]


def test_profiles_fall_back_to_recorded_metrics(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo, enable_nsight_profiling=True)
    _seed_run(settings.artifact_root, "RUN-1")
    database = ProfileDatabase(settings.profile_db_file)
    database.record_profile(
        run_id="RUN-1",
        phase="current",
        repo_root=repo,
        metrics={"samples_per_second": 100.0},
    )
    database.record_profile(
        run_id="RUN-1",
        phase="patched",
        repo_root=repo,
        metrics={"samples_per_second": 125.0},
    )
    client = TestClient(create_app(settings))

    body = client.get("/api/runs/RUN-1/profiles").json()

    assert body["comparison"]["metrics"]["samples_per_second"]["improvement_pct"] == 0.25
    assert body["comparison_record"] is None


def test_corrupt_profile_database_is_unavailable_not_a_failure(
    settings_factory, tmp_path: Path
) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo, enable_nsight_profiling=True)
    _seed_run(settings.artifact_root, "RUN-1")
    settings.profile_db_file.parent.mkdir(parents=True, exist_ok=True)
    settings.profile_db_file.write_text("not a sqlite database", encoding="utf-8")
    client = TestClient(create_app(settings))

    response = client.get("/api/runs/RUN-1/profiles")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "unavailable"
    assert "profile database" in body["reason"]


def test_profiles_are_404_for_unknown_run(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    client = TestClient(create_app(settings))

    assert client.get("/api/runs/NOPE/profiles").status_code == 404


def test_tools_mode_validation_and_per_run_override(settings_factory, tmp_path: Path) -> None:
    repo, base, target = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo, warptrace_tools="fixture")
    client = TestClient(create_app(settings))

    invalid = client.post(
        "/api/runs",
        json={**incident_payload(), "repo_root": str(repo), "tools_mode": "auto"},
    )
    assert invalid.status_code == 422

    payload = {
        **incident_payload(),
        "repo_root": str(repo),
        "base_sha": base,
        "target_sha": target,
        "tools_mode": "live",
    }
    request = RunRequest.from_incident(payload, settings)
    assert request.tools_mode is LayerMode.LIVE

    manager = RunManager(settings)
    try:
        session = manager.create(payload)
        assert session.context.modes.tools is LayerMode.LIVE
        assert session.context.settings.warptrace_tools == "live"
        assert session.snapshot()["tools_mode"] == "live"
    finally:
        manager.close()
