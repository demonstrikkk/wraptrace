"""Catalog application service.

Catalogs are assembled from the real registrations and checked-in fixtures. The
service never invents tools or incidents that the runtime does not have.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.api.manager import RunManager
from app.config.providers import resolve_modes
from app.config.settings import Settings
from app.evidence.artifacts import FileArtifactStore
from app.observability import utcnow
from app.orchestration import OrchestratorRegistry
from app.tools.policy import PathPolicy
from app.tools.registry import ToolDeps, build_tool_registry


class CatalogService:
    def __init__(
        self,
        settings: Settings,
        manager: RunManager,
        orchestrators: OrchestratorRegistry,
    ):
        self.settings = settings
        self.manager = manager
        self.orchestrators = orchestrators

    def tools(self) -> dict[str, Any]:
        settings = self.settings
        settings.ensure_dirs()
        modes = resolve_modes(settings)
        deps = ToolDeps(
            run_id="catalog",
            repo_root=settings.repository_root,
            fixture_root=settings.fixture_root,
            artifacts=FileArtifactStore(settings.artifact_root),
            policy=PathPolicy(settings.repository_root),
            modes=modes,
            settings=settings,
        )
        registry = build_tool_registry(deps)
        tools = []
        for item in registry.describe():
            origin = str(item.get("origin") or "builtin")
            available = "runtime" if origin == "toolforge" else "builtin"
            tools.append(
                {
                    "name": item["name"],
                    "description": item["description"],
                    "permissionLevel": item["permission_level"],
                    "agents": item["agents"],
                    "origin": origin,
                    "group": item.get("group") or "other",
                    "source": item.get("source") or "app/tools/registry.py",
                    "available": available,
                    "artifact_path": item.get("artifact_path"),
                    "source_sha256": item.get("source_sha256"),
                }
            )
        return {
            "generatedAt": utcnow(),
            "note": (
                "Built-in tools registered for the configured repository. Toolforge tools are "
                "registered per run and are not part of this catalog."
            ),
            "tools": tools,
            "mcp_configured": bool(settings.warptrace_mcp_server),
        }

    def orchestrators_catalog(self) -> dict[str, Any]:
        return {
            "orchestrators": self.orchestrators.describe(),
            "entrypoints": self.orchestrators.entrypoints(),
        }

    def incidents(self) -> dict[str, Any]:
        incidents: list[dict[str, Any]] = []
        seen: set[str] = set()
        for path in sorted((self.settings.fixture_root / "incidents").glob("*.json")):
            payload = self._read_json(path)
            if payload is None:
                continue
            incident_id = str(payload.get("incident_id") or path.stem)
            seen.add(incident_id)
            incidents.append(
                {
                    **payload,
                    "incident_id": incident_id,
                    "source": "fixture",
                }
            )

        for row in self.manager.list_runs(limit=None):
            run_id = str(row.get("run_id") or "")
            if not run_id or run_id in seen:
                continue
            seen.add(run_id)
            incidents.append(
                {
                    "incident_id": run_id,
                    "title": row.get("incident_type") or "Investigated incident",
                    "text": row.get("incident_text") or "",
                    "type": row.get("incident_type"),
                    "severity": row.get("severity"),
                    "status": row.get("report_status") or row.get("status"),
                    "verdict": row.get("verdict"),
                    "run_mode": row.get("run_mode"),
                    "generated_at": row.get("generated_at"),
                    "source": "run",
                }
            )
        return {"incidents": incidents, "total": len(incidents)}

    def incident(self, incident_id: str) -> dict[str, Any] | None:
        for path in sorted((self.settings.fixture_root / "incidents").glob("*.json")):
            payload = self._read_json(path)
            if payload is None:
                continue
            if str(payload.get("incident_id") or path.stem) == incident_id:
                return {**payload, "incident_id": incident_id, "source": "fixture"}

        described = self.manager.describe(incident_id)
        if described is None:
            return None
        report = described.get("final_report") or {}
        incident = report.get("incident") or {}
        return {
            **incident,
            "incident_id": incident_id,
            "status": described.get("report_status") or described.get("status"),
            "run_mode": described.get("run_mode"),
            "generated_at": report.get("generated_at"),
            "source": "run",
        }

    def history_incidents(self) -> dict[str, Any]:
        path = self.settings.fixture_root / "history" / "incidents.json"
        payload = self._read_json(path)
        if isinstance(payload, list):
            incidents = [
                {**item, "source": "fixture"} for item in payload if isinstance(item, dict)
            ]
        else:
            incidents = []
        return {"incidents": incidents, "total": len(incidents)}

    @staticmethod
    def _read_json(path: Path) -> Any | None:
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None


__all__ = ["CatalogService"]
