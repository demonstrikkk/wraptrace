from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.evidence.profile_db import (
    ProfileDatabase,
    compare_profiles,
    normalise_phase,
)


def test_profile_database_roundtrip(tmp_path: Path) -> None:
    database = ProfileDatabase(tmp_path / "profiles.sqlite3")
    database.record(
        "run-1",
        "current",
        "cuda",
        {"status": "ok", "cuda_correct": True, "timings": {"gpu_time_ms": 5.0}},
    )
    database.record(
        "run-1",
        "patched",
        "cuda",
        {"status": "ok", "cuda_correct": True, "timings": {"gpu_time_ms": 2.0}},
    )

    latest = database.latest("run-1", "patched")
    assert latest is not None
    assert latest.phase == "patched"
    assert latest.payload["timings"]["gpu_time_ms"] == 2.0

    history = database.history("run-1")
    assert len(history) == 2
    assert {item.phase for item in history} == {"current", "patched"}


def test_profile_database_rejects_unknown_phase(tmp_path: Path) -> None:
    database = ProfileDatabase(tmp_path / "profiles.sqlite3")
    with pytest.raises(ValueError):
        database.record("run-1", "later", "cuda", {})
    with pytest.raises(ValueError):
        normalise_phase("later")


def test_profile_database_comparison_roundtrip(tmp_path: Path) -> None:
    database = ProfileDatabase(tmp_path / "profiles.sqlite3")
    payload = {"metrics": {"samples_per_second": {"improvement_pct": 0.5}}}
    database.record_comparison("run-1", payload)
    assert database.comparison("run-1") == payload


def test_profile_database_unwritable_parent(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(OSError):
        ProfileDatabase(blocker / "profiles.sqlite3")


def test_corrupt_profile_database_is_read_as_missing_comparison(tmp_path: Path) -> None:
    path = tmp_path / "profiles.sqlite3"
    path.write_text("not a sqlite database", encoding="utf-8")
    with pytest.raises(sqlite3.DatabaseError):
        ProfileDatabase(path)


def test_compare_profiles_reports_direction_and_correctness() -> None:
    current = {
        "metrics": {
            "samples_per_second": 100.0,
            "median_step_time_ms": 50.0,
            "peak_vram_mb": 8000.0,
        },
        "cuda_correct": True,
    }
    patched = {
        "metrics": {
            "samples_per_second": 150.0,
            "median_step_time_ms": 40.0,
            "peak_vram_mb": 7000.0,
        },
        "cuda_correct": False,
    }
    comparison = compare_profiles(current, patched)
    metrics = comparison["metrics"]
    assert metrics["samples_per_second"]["improvement_pct"] == 0.5
    assert metrics["median_step_time_ms"]["improvement_pct"] == 0.2
    assert metrics["peak_vram_mb"]["improvement_pct"] == 0.125
    assert comparison["correctness"] == {"current": True, "patched": False}
