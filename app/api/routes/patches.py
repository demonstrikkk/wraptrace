"""Patch and verification read routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.deps import RunServiceDep
from app.api.schemas import ApprovalBody

router = APIRouter(prefix="/api", tags=["patches", "verification"])


@router.get("/patches")
def list_patches(service: RunServiceDep) -> dict[str, Any]:
    return service.patches()


@router.get("/patches/{run_id}")
def get_patch(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    patch = service.patch(run_id)
    if patch is None:
        raise HTTPException(status_code=404, detail=f"run {run_id} has no candidate patch")
    return patch


@router.get("/patches/{run_id}/lifecycle")
def get_patch_lifecycle(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    return service.lifecycle(run_id)


@router.post("/patches/{run_id}/approval", status_code=202)
def approve_patch(run_id: str, body: ApprovalBody, service: RunServiceDep) -> dict[str, Any]:
    return service.approve(
        run_id,
        {
            "approved": body.approved,
            "approver": body.approver,
            "comment": body.comment,
        },
    )


@router.get("/verifications")
def list_verifications(service: RunServiceDep) -> dict[str, Any]:
    return service.verifications()


@router.get("/verifications/{run_id}")
def get_verification(run_id: str, service: RunServiceDep) -> dict[str, Any]:
    verification = service.verification(run_id)
    if verification is None:
        raise HTTPException(status_code=404, detail=f"run {run_id} has no verification result")
    return verification
