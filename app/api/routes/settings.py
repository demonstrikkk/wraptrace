"""Run-tuning settings: read and update a small allowlist of knobs.

Updates are in-process and apply to runs created afterwards; a run already in
progress keeps the settings it was built with.
"""

from __future__ import annotations

import threading
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.config.settings import SettingRejected, Settings, apply_setting_update, setting_range

router = APIRouter(prefix="/api", tags=["settings"])

EDITABLE_SETTINGS: tuple[str, ...] = (
    "verification_seed_count",
    "parallel_cap",
    "budget_llm_calls",
    "budget_estimated_tokens",
    "budget_tool_calls",
    "budget_elapsed_s",
    "budget_sub_agents",
    "plan_approval_required",
)

_update_lock = threading.Lock()


def _payload(settings: Settings) -> dict[str, Any]:
    return {
        "settings": {name: getattr(settings, name) for name in EDITABLE_SETTINGS},
        "ranges": {name: setting_range(name) for name in EDITABLE_SETTINGS},
    }


def _rejection(field: str, valid_range: dict[str, object], message: str) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"field": field, "valid_range": valid_range, "message": message},
    )


def _install(request: Request, updated: Settings) -> None:
    """Make ``updated`` the settings used by subsequent ``RunManager.create`` calls."""
    state = request.app.state
    state.settings = updated
    for holder in (getattr(state, "manager", None), getattr(state, "run_service", None)):
        if holder is not None and hasattr(holder, "settings"):
            holder.settings = updated


@router.get("/settings")
def get_run_settings(request: Request) -> dict[str, Any]:
    return _payload(request.app.state.settings)


@router.put("/settings", response_model=None)
def put_run_settings(request: Request, body: dict[str, Any]) -> dict[str, Any] | JSONResponse:
    unknown = sorted(name for name in body if name not in EDITABLE_SETTINGS)
    if unknown:
        return _rejection(
            unknown[0],
            {},
            f"{unknown[0]} is not editable; editable settings: {', '.join(EDITABLE_SETTINGS)}",
        )
    with _update_lock:
        updated: Settings = request.app.state.settings
        for name, value in body.items():
            if name == "plan_approval_required" and not isinstance(value, bool):
                return _rejection(name, {"type": "boolean"}, f"{name} must be true or false")
            if name != "plan_approval_required" and (isinstance(value, bool) or not isinstance(value, int)):
                return _rejection(name, setting_range(name), f"{name} must be an integer")
            try:
                updated = apply_setting_update(updated, name, value)
            except SettingRejected as exc:
                return _rejection(name, exc.valid_range, str(exc))
        _install(request, updated)
    return _payload(updated)


__all__ = ["EDITABLE_SETTINGS", "router"]
