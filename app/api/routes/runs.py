"""Run lifecycle and observation routes."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, PlainTextResponse
from sse_starlette.sse import EventSourceResponse

from app.api.deps import ProfileServiceDep, RunServiceDep, SettingsDep
from app.api.manager import TERMINAL
from app.api.schemas import ApprovalBody, ChatBody, IncidentBody, PlanApprovalBody

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/investigations")
@router.get("/runs")
def list_runs(
    service: RunServiceDep,
    settings: SettingsDep,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    status: str | None = None,
    verdict: str | None = None,
    run_mode: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    return service.list_runs(
        limit=min(limit, settings.api_max_limit),
        offset=offset,
        status=status,
        verdict=verdict,
        run_mode=run_mode,
        query=q,
    )


@router.post("/investigations", status_code=202)
@router.post("/runs", status_code=202)
def create_run(body: IncidentBody, service: RunServiceDep) -> dict[str, Any]:
    return service.create(body.model_dump())


@router.get("/investigations/{run_id}")
@router.get("/runs/{run_id}")
def get_run(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    return service.describe(run_id)


@router.get("/investigations/{run_id}/report")
@router.get("/runs/{run_id}/report")
def get_report(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    return service.get_report(run_id)


@router.get("/investigations/{run_id}/profiles")
@router.get("/runs/{run_id}/profiles")
def get_profiles(run_id: str, service: ProfileServiceDep) -> dict[str, Any]:
    return service.for_run(run_id)


@router.get("/investigations/{run_id}/report.md", response_class=PlainTextResponse)
@router.get("/runs/{run_id}/report.md", response_class=PlainTextResponse)
def get_markdown_report(run_id: str, service: RunServiceDep) -> PlainTextResponse:
    return PlainTextResponse(
        service.get_markdown(run_id),
        media_type="text/markdown; charset=utf-8",
    )


@router.get("/investigations/{run_id}/artifacts/{artifact_path:path}")
@router.get("/runs/{run_id}/artifacts/{artifact_path:path}")
def get_artifact(run_id: str, artifact_path: str, service: RunServiceDep) -> FileResponse:
    return FileResponse(service.get_artifact(run_id, artifact_path))


@router.get("/investigations/{run_id}/evidence")
@router.get("/runs/{run_id}/evidence")
def get_evidence(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    evidence = service.evidence(run_id)
    return {"run_id": run_id, "evidence": evidence, "total": len(evidence)}


@router.get("/investigations/{run_id}/events")
@router.get("/runs/{run_id}/events")
async def events(run_id: str, service: RunServiceDep) -> EventSourceResponse:
    session = service.active_session(run_id)
    if session is None:
        snapshot = service.describe(run_id)
        archived = service.archived_events(run_id)

        async def archived_stream():
            yield {"event": "hello", "data": json.dumps(snapshot, default=str)}
            for index, event in enumerate(archived):
                payload = {**event, "seq": event.get("seq", index)}
                yield {"event": "progress", "data": json.dumps(payload, default=str)}
            yield {"event": "done", "data": json.dumps(snapshot, default=str)}

        return EventSourceResponse(archived_stream(), ping=15000)

    async def stream():
        index = 0
        last_status: str | None = None
        yield {"event": "hello", "data": json.dumps(session.snapshot(), default=str)}
        while True:
            emitted = list(session.context.emitted_events)
            while index < len(emitted):
                payload = {**emitted[index], "seq": emitted[index].get("seq", index)}
                yield {"event": "progress", "data": json.dumps(payload, default=str)}
                index += 1

            status = session.status
            if status != last_status:
                last_status = status
                yield {"event": "status", "data": json.dumps(session.snapshot(), default=str)}

            if status in TERMINAL:
                if status == "cancelled":
                    yield {"event": "cancelled", "data": json.dumps(session.snapshot(), default=str)}
                yield {"event": "done", "data": json.dumps(session.snapshot(), default=str)}
                break

            await asyncio.sleep(0.25)

    return EventSourceResponse(stream(), ping=15000)


@router.post("/investigations/{run_id}/approval", status_code=202)
@router.post("/runs/{run_id}/approval", status_code=202)
def approve(run_id: str, body: ApprovalBody, service: RunServiceDep) -> dict[str, Any]:
    return service.approve(
        run_id,
        {
            "approved": body.approved,
            "approver": body.approver,
            "comment": body.comment,
        },
    )


@router.post("/investigations/{run_id}/plan-approval", status_code=202)
@router.post("/runs/{run_id}/plan-approval", status_code=202)
def approve_plan(run_id: str, body: PlanApprovalBody, service: RunServiceDep) -> dict[str, Any]:
    return service.approve_plan(
        run_id,
        {
            "approved": body.approved,
            "approver": body.approver,
            "comment": body.comment,
            "edited_plan": body.edited_plan.model_dump() if body.edited_plan is not None else None,
            "edits": list(body.edits),
        },
    )


@router.post("/investigations/{run_id}/cancel", status_code=202)
@router.post("/runs/{run_id}/cancel", status_code=202)
def cancel(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    return service.cancel(run_id)


@router.get("/investigations/{run_id}/chat")
@router.get("/runs/{run_id}/chat")
def get_chat(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    return {"run_id": run_id, "messages": service.get_chat(run_id)}


@router.post("/investigations/{run_id}/chat")
@router.post("/runs/{run_id}/chat")
def post_chat(run_id: str, body: ChatBody, service: RunServiceDep) -> dict[str, Any]:
    return service.chat(run_id, body.message)
