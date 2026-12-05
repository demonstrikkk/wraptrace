"""Read-only profiling application service.

Profiles are optional evidence. A disabled, missing, corrupt or unwritable
profile database is represented as missing/unavailable data, never as a failed
investigation. The service only reads existing records; recording remains in the
GPU tools.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from app.api.manager import RunManager, RunNotFound
from app.config.settings import Settings
from app.evidence.profile_db import ProfileDatabase, compare_profiles
from app.observability import utcnow


class ProfileService:
    def __init__(self, settings: Settings, manager: RunManager):
        self.settings = settings
        self.manager = manager

    def for_run(self, run_id: str) -> dict[str, Any]:
        if self.manager.describe(run_id) is None:
            raise RunNotFound(run_id)

        enabled = self.settings.enable_nsight_profiling
        path = self.settings.profile_db_file
        if not enabled and not path.is_file():
            return self._response(
                run_id,
                enabled=False,
                status="disabled",
                reason="Nsight profiling is disabled (ENABLE_NSIGHT_PROFILING=false)",
            )

        if not path.exists():
            return self._response(run_id, enabled=True, status="ok")
        if not path.is_file():
            return self._response(
                run_id,
                enabled=True,
                status="unavailable",
                reason=f"profile database path is not a file: {path}",
            )

        try:
            database = ProfileDatabase(path)
            profiles = database.profiles_for_run(run_id)
            record = database.get_comparison(run_id)
        except (OSError, ValueError, sqlite3.Error) as exc:
            return self._response(
                run_id,
                enabled=True,
                status="unavailable",
                reason=f"profile database is unavailable: {type(exc).__name__}: {exc}",
            )

        if not enabled and not profiles and record is None:
            return self._response(
                run_id,
                enabled=False,
                status="disabled",
                reason="Nsight profiling is disabled (ENABLE_NSIGHT_PROFILING=false)",
            )

        comparison = (record or {}).get("comparison")
        if not isinstance(comparison, dict) or not comparison:
            comparison = self._fallback_comparison(profiles)

        return self._response(
            run_id,
            enabled=True,
            status="ok",
            profiles=profiles,
            comparison=comparison,
            comparison_record=self._comparison_record(record),
        )

    def _fallback_comparison(
        self, profiles: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        latest: dict[str, dict[str, Any]] = {}
        for profile in profiles:
            phase = str(profile.get("phase") or "")
            if phase in {"current", "patched"}:
                latest[phase] = profile
        current = latest.get("current")
        patched = latest.get("patched")
        if current is None or patched is None:
            return None
        return compare_profiles(
            current,
            patched,
            current_source=str(current.get("profile_id") or "current"),
            patched_source=str(patched.get("profile_id") or "patched"),
        )

    @staticmethod
    def _comparison_record(record: dict[str, Any] | None) -> dict[str, Any] | None:
        if record is None:
            return None
        return {
            "baseline_profile_id": record.get("baseline_profile_id"),
            "patched_profile_id": record.get("patched_profile_id"),
            "verdict": record.get("verdict"),
            "approved": bool(record.get("approved")),
            "promoted_to_repo": bool(record.get("promoted_to_repo")),
            "promoted_files": list(record.get("promoted_files") or []),
            "approver": record.get("approver"),
            "created_at": record.get("created_at"),
            "updated_at": record.get("updated_at"),
        }

    @staticmethod
    def _response(
        run_id: str,
        *,
        enabled: bool,
        status: str,
        reason: str | None = None,
        profiles: list[dict[str, Any]] | None = None,
        comparison: dict[str, Any] | None = None,
        comparison_record: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "enabled": enabled,
            "status": status,
            "reason": reason,
            "profiles": profiles or [],
            "comparison": comparison,
            "comparison_record": comparison_record,
            "source": "profile-db",
            "generated_at": utcnow(),
        }


__all__ = ["ProfileService"]
