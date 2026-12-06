"""Run lineage.

Every run can record the run that spawned it. `RunManager.create` accepts a
`parent_run_id` key in the incoming payload, strips it before building the
`RunRequest`, and keeps it available through `snapshot()` and the persisted
`session.json` so that both live sessions and runs read back after a restart
report the same lineage.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.api.manager import RunManager
from tests.helpers import FIXTURES, incident_payload, make_fixture_repo


def _settings(settings_factory, tmp_path: Path, repo: Path, **overrides):
    values = {
        "repository_root": repo,
        "artifact_root": tmp_path / "artifacts",
        "fixture_root": FIXTURES,
        "db_path": tmp_path / "artifacts" / "lineage.sqlite3",
        "approval_required": True,
    }
    values.update(overrides)
    return settings_factory(**values)


def test_create_without_parent_defaults_to_none(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        session = manager.create(incident_payload() | {"repo_root": str(repo)})

        assert session.parent_run_id is None
        assert session.snapshot()["parent_run_id"] is None
    finally:
        manager.close()


def test_create_with_parent_run_id_records_lineage(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        parent = manager.create(incident_payload() | {"repo_root": str(repo)})

        child_payload = incident_payload() | {
            "incident_id": "WT-CHILD",
            "repo_root": str(repo),
            "parent_run_id": parent.run_id,
        }
        child = manager.create(child_payload)

        assert child.parent_run_id == parent.run_id
        assert child.snapshot()["parent_run_id"] == parent.run_id
        # The parent_run_id key must never leak into the RunRequest payload.
        assert "parent_run_id" not in child_payload
    finally:
        manager.close()


def test_create_ignores_non_string_or_empty_parent_run_id(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        for index, bad_parent in enumerate(("", 123, [], None)):
            payload = incident_payload() | {
                "incident_id": f"WT-BAD-{index}",
                "repo_root": str(repo),
                "parent_run_id": bad_parent,
            }
            session = manager.create(payload)
            assert session.parent_run_id is None
    finally:
        manager.close()


def test_summary_from_session_includes_parent_run_id(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        parent = manager.create(incident_payload() | {"repo_root": str(repo)})
        child = manager.create(
            incident_payload()
            | {"incident_id": "WT-CHILD2", "repo_root": str(repo), "parent_run_id": parent.run_id}
        )

        parent_summary = manager._summary_from_session(parent)
        child_summary = manager._summary_from_session(child)

        assert parent_summary["parent_run_id"] is None
        assert child_summary["parent_run_id"] == parent.run_id
    finally:
        manager.close()


def test_list_runs_includes_parent_run_id_for_active_sessions(
    settings_factory, tmp_path: Path
) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        parent = manager.create(incident_payload() | {"repo_root": str(repo)})
        manager.create(
            incident_payload()
            | {"incident_id": "WT-CHILD3", "repo_root": str(repo), "parent_run_id": parent.run_id}
        )

        rows = {row["run_id"]: row for row in manager.list_runs(limit=None)}

        assert rows[parent.run_id]["parent_run_id"] is None
        assert rows["WT-CHILD3"]["parent_run_id"] == parent.run_id
    finally:
        manager.close()


def test_summary_from_report_defaults_parent_run_id_to_none(
    settings_factory, tmp_path: Path
) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        run_root = settings.artifact_root / "WT-PERSISTED"
        run_root.mkdir(parents=True, exist_ok=True)
        report = {
            "status": "completed",
            "generated_at": "2026-01-01T00:00:00+00:00",
            "incident": {},
            "verification": {},
            "patch": {},
        }
        (run_root / "report.json").write_text(json.dumps(report), encoding="utf-8")
        # No session.json at all: the summary must still default cleanly.

        summary = manager._summary_from_report("WT-PERSISTED", report)

        assert summary["parent_run_id"] is None
    finally:
        manager.close()


def test_describe_persisted_run_includes_parent_run_id(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        run_root = settings.artifact_root / "WT-PARENTED"
        run_root.mkdir(parents=True, exist_ok=True)
        report = {
            "status": "completed",
            "generated_at": "2026-01-01T00:00:00+00:00",
        }
        (run_root / "report.json").write_text(json.dumps(report), encoding="utf-8")
        (run_root / "session.json").write_text(
            json.dumps({"created_at": "2026-01-01T00:00:00+00:00", "parent_run_id": "WT-ORIGIN"}),
            encoding="utf-8",
        )

        described = manager.describe("WT-PARENTED")

        assert described is not None
        assert described["parent_run_id"] == "WT-ORIGIN"
    finally:
        manager.close()


def test_legacy_session_json_without_parent_run_id_key_returns_none(
    settings_factory, tmp_path: Path
) -> None:
    """A session.json written before this feature has no `parent_run_id` key at all.

    Loading/describing that run must report `parent_run_id: None`, not raise and
    not default to some other sentinel (e.g. the run's own id).
    """
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = _settings(settings_factory, tmp_path, repo)
    manager = RunManager(settings)
    try:
        run_root = settings.artifact_root / "WT-LEGACY"
        run_root.mkdir(parents=True, exist_ok=True)
        report = {
            "status": "completed",
            "generated_at": "2026-01-01T00:00:00+00:00",
        }
        (run_root / "report.json").write_text(json.dumps(report), encoding="utf-8")
        # Legacy session.json: no `parent_run_id` key whatsoever.
        legacy_session = {
            "run_id": "WT-LEGACY",
            "status": "completed",
            "created_at": "2026-01-01T00:00:00+00:00",
            "request": {"orchestrator": "investigation"},
        }
        assert "parent_run_id" not in legacy_session
        (run_root / "session.json").write_text(json.dumps(legacy_session), encoding="utf-8")

        described = manager.describe("WT-LEGACY")
        summary = manager._summary_from_report("WT-LEGACY", report)

        assert described is not None
        assert described["parent_run_id"] is None
        assert summary["parent_run_id"] is None
    finally:
        manager.close()
