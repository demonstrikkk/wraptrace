"""Run application service.

HTTP routes call this service; they never reach into ``RunManager`` graph
internals. Read models are assembled here so list, patch, verification and
evidence endpoints share the same lifecycle semantics.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.api.manager import RunConflict, RunManager, RunNotFound, RunSession
from app.config.settings import Settings
from app.services.errors import ServiceConflict


class RunService:
    def __init__(self, settings: Settings, manager: RunManager):
        self.settings = settings
        self.manager = manager

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not payload.get("incident_id"):
            payload = {**payload, "incident_id": self.manager.new_run_id()}
        session = self.manager.create(payload)
        self.manager.start(session)
        return session.snapshot()

    def approve(self, run_id: str, decision: dict[str, Any]) -> dict[str, Any]:
        return self.manager.approve(run_id, decision).snapshot()

    def approve_plan(self, run_id: str, decision: dict[str, Any]) -> dict[str, Any]:
        return self.manager.approve_plan(run_id, decision).snapshot()

    def cancel(self, run_id: str) -> dict[str, Any]:
        return self.manager.cancel(run_id).snapshot()

    def get_chat(self, run_id: str) -> list[dict[str, Any]]:
        return self.manager.get_chat(run_id)

    def chat(self, run_id: str, message: str) -> dict[str, Any]:
        return self.manager.chat(run_id, message)

    def chat_stream(self, run_id: str, message: str):
        return self.manager.chat_stream(run_id, message)

    def list_runs(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
        verdict: str | None = None,
        run_mode: str | None = None,
        query: str | None = None,
    ) -> dict[str, Any]:
        rows = self.manager.list_runs(
            limit=None,
            status=status,
            verdict=verdict,
            run_mode=run_mode,
            query=query,
        )
        total = len(rows)
        start = max(0, offset)
        return {
            "runs": rows[start : start + max(0, limit)],
            "total": total,
            "limit": limit,
            "offset": start,
        }

    def describe(self, run_id: str) -> dict[str, Any]:
        described = self.manager.describe(run_id)
        if described is None:
            raise RunNotFound(run_id)
        if "lifecycle" not in described:
            lifecycle = self.manager.lifecycle.get(run_id)
            described["lifecycle"] = lifecycle
            described["patch_lifecycle_state"] = (lifecycle or {}).get("state")
            described["promotion_status"] = (lifecycle or {}).get("promotion_status")
        return described

    def lifecycle(self, run_id: str) -> dict[str, Any]:
        record = self.manager.lifecycle.get(run_id)
        if record is None:
            raise RunNotFound(f"patch lifecycle for {run_id}")
        return record

    def get_report(self, run_id: str) -> dict[str, Any]:
        described = self.describe(run_id)
        report = described.get("final_report")
        if not isinstance(report, dict):
            raise ServiceConflict(f"run {run_id} has no report yet")
        return report

    def get_markdown(self, run_id: str) -> str:
        report = self.get_report(run_id)
        reference = report.get("markdown_artifact")
        if not reference:
            raise ServiceConflict(f"run {run_id} has no Markdown report yet")
        path = self._artifact_path(run_id, str(reference))
        if not path.is_file():
            raise RunNotFound(f"markdown report for {run_id}")
        return path.read_text(encoding="utf-8")

    def get_artifact(self, run_id: str, artifact_path: str) -> Path:
        return self._artifact_path(run_id, artifact_path)

    def _artifact_path(self, run_id: str, artifact_path: str) -> Path:
        root = self.settings.artifact_root.resolve()
        run_root = (root / run_id).resolve()
        if not run_root.is_relative_to(root) or not run_root.is_dir():
            raise RunNotFound(run_id)
        clean = artifact_path.lstrip("/\\")
        prefix = f"{run_id}/"
        if clean.startswith(prefix):
            clean = clean[len(prefix) :]
        path = (run_root / clean).resolve()
        if not path.is_relative_to(run_root) or not path.is_file():
            raise RunNotFound(f"artifact {artifact_path!r} for run {run_id}")
        return path

    def evidence(self, run_id: str) -> list[dict[str, Any]]:
        described = self.describe(run_id)
        report = described.get("final_report") or {}
        evidence = report.get("evidence")
        if isinstance(evidence, list):
            return evidence
        if self.manager.is_active(run_id):
            return self.manager.get_session(run_id).context.ledger.all()
        return []

    def patches(self) -> dict[str, Any]:
        rows = [
            row
            for row in self.manager.list_runs(limit=None)
            if row.get("patch_proposed") or row.get("patch_applied")
        ]
        return {"patches": rows, "total": len(rows)}

    def patch(self, run_id: str) -> dict[str, Any] | None:
        described = self.describe(run_id)
        report = described.get("final_report") or {}
        patch = report.get("patch") or {}
        approval_request = described.get("approval_request")
        lifecycle = described.get("lifecycle")
        if not patch and not approval_request and not lifecycle:
            return None
        return {
            "run_id": run_id,
            "status": described.get("status"),
            "report_status": described.get("report_status"),
            "patch": patch,
            "approval_request": approval_request,
            "approval_decision": described.get("approval_decision"),
            "lifecycle": lifecycle,
            "promotion": patch.get("promotion") if isinstance(patch, dict) else None,
            "files": patch.get("changed_existing_files")
            or (approval_request or {}).get("changed_existing_files")
            or [],
        }

    def verifications(self) -> dict[str, Any]:
        rows = [
            row
            for row in self.manager.list_runs(limit=None)
            if row.get("verification_status")
        ]
        return {"verifications": rows, "total": len(rows)}

    def verification(self, run_id: str) -> dict[str, Any] | None:
        described = self.describe(run_id)
        report = described.get("final_report") or {}
        verification = report.get("verification")
        if not isinstance(verification, dict):
            return None
        return {
            "run_id": run_id,
            "status": described.get("status"),
            "report_status": described.get("report_status"),
            "verification": verification,
        }

    def history(self) -> dict[str, Any]:
        rows = self.manager.list_runs(limit=None)
        return {"runs": rows, "total": len(rows)}

    def memory_record(self, run_id: str, store: Any = None) -> dict[str, Any]:
        """Retrieved memory ids, the influence record and newly written ids for a run.

        Live sessions answer from their context; finished runs from the
        persisted session record, falling back to the stored influence rows.
        """
        keys = (
            "active_project",
            "memory_influence",
            "memory_retrieved_ids",
            "memory_written_ids",
            "memory_included_ids",
        )
        session = self.active_session(run_id)
        if session is not None:
            snapshot = session.context.memory_snapshot()
            return {"run_id": run_id, **{key: snapshot.get(key) for key in keys}}

        persisted = self.manager._persisted_session(run_id)
        if persisted and any(key in persisted for key in keys):
            return {
                "run_id": run_id,
                "active_project": persisted.get("active_project"),
                "memory_influence": persisted.get("memory_influence"),
                "memory_retrieved_ids": persisted.get("memory_retrieved_ids") or [],
                "memory_written_ids": persisted.get("memory_written_ids") or [],
                "memory_included_ids": persisted.get("memory_included_ids") or [],
            }

        rows: list[dict[str, Any]] = []
        if store is not None:
            from app.memory.influence import load_influence

            rows = load_influence(store, run_id)
        if not rows and not persisted and self.manager.describe(run_id) is None:
            raise RunNotFound(run_id)
        return {
            "run_id": run_id,
            "active_project": None,
            "memory_influence": {"run_id": run_id, "entries": rows} if rows else None,
            "memory_retrieved_ids": [row["memory_id"] for row in rows],
            "memory_written_ids": [],
            "memory_included_ids": [],
        }

    def active_session(self, run_id: str) -> RunSession | None:
        if not self.manager.is_active(run_id):
            return None
        return self.manager.get_session(run_id)

    def archived_events(self, run_id: str) -> list[dict[str, Any]]:
        return self.manager.archived_events(run_id)

    def close(self) -> None:
        self.manager.close()


__all__ = ["RunService", "RunConflict", "RunNotFound"]
