"""Incident, tool, orchestrator and historical catalogs."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.deps import CatalogServiceDep, RunServiceDep, SettingsDep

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
