"""Incident, tool, orchestrator and historical catalogs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.deps import CatalogServiceDep, RunServiceDep, SettingsDep
from app.api.schemas import PickPathBody

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/incidents")
def list_incidents(service: CatalogServiceDep) -> dict[str, Any]:
    return service.incidents()


@router.get("/incidents/demo")
def demo_incident(settings: SettingsDep) -> dict[str, Any]:
    path = settings.fixture_root / "incidents" / "throughput-regression.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="demo incident fixture is missing")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: str, service: CatalogServiceDep) -> dict[str, Any]:
    incident = service.incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"incident {incident_id} not found")
    return incident


@router.get("/tools")
def list_tools(service: CatalogServiceDep) -> dict[str, Any]:
    return service.tools()


@router.get("/orchestrators")
def list_orchestrators(service: CatalogServiceDep) -> dict[str, Any]:
    return service.orchestrators_catalog()


@router.get("/history")
def history(service: RunServiceDep, catalog: CatalogServiceDep) -> dict[str, Any]:
    runs = service.history()
    incidents = catalog.history_incidents()
    return {
        "runs": runs["runs"],
        "runs_total": runs["total"],
        "incidents": incidents["incidents"],
        "incidents_total": incidents["total"],
    }


@router.get("/history/incidents")
def history_incidents(service: CatalogServiceDep) -> dict[str, Any]:
    return service.history_incidents()


@router.get("/history/runs")
def history_runs(service: RunServiceDep) -> dict[str, Any]:
    return service.history()


@router.post("/fs/pick")
def pick_local_path(body: PickPathBody, settings: SettingsDep) -> dict[str, Any]:
    """Open an OS file/folder picker for local single-user workflows."""
    if settings.allowed_repo_roots:
        raise HTTPException(
            status_code=403,
            detail="filesystem picker is disabled when allowed_repo_roots is configured",
        )
    start_dir = str(settings.repository_root)
    if body.initial_dir and Path(body.initial_dir).expanduser().is_dir():
        start_dir = str(Path(body.initial_dir).expanduser().resolve())

    if sys.platform == "win32":
        escaped = start_dir.replace("'", "''")
        if body.kind == "folder":
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$d.SelectedPath = '{escaped}'; "
                "$d.ShowNewFolderButton = $false; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
            )
        else:
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.OpenFileDialog; "
                f"$d.InitialDirectory = '{escaped}'; "
                "$d.Filter = 'Code & Log Files (*.cu;*.cuh;*.py;*.cpp;*.c;*.h;*.yaml;*.yml;*.log;*.txt)|"
                "*.cu;*.cuh;*.py;*.cpp;*.c;*.h;*.yaml;*.yml;*.log;*.txt|All Files (*.*)|*.*'; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName }"
            )
        try:
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"path": None, "cancelled": True, "reason": str(exc)}
        selected = completed.stdout.strip()
        return {"path": selected or None, "cancelled": not bool(selected)}

    return {
        "path": None,
        "cancelled": True,
        "reason": f"native desktop picker is not available on {sys.platform}; type the path directly",
    }
