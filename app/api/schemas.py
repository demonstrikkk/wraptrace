"""HTTP request models."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class IncidentBody(BaseModel):
    incident_id: str | None = Field(default=None, max_length=64)
    text: str = Field(min_length=1)
    repo_root: str | None = None
    existing_script_paths: list[str] = Field(default_factory=list)
    base_sha: str | None = None
    target_sha: str | None = None
    training_command: str | None = None
    log_path: str | None = None
    log_dir: str | None = None
    orchestrator: str = Field(default="investigation", max_length=64)
    tools_mode: Literal["live", "fixture"] | None = None
    project_id: str | None = Field(default=None, max_length=200)


class MemoryCreateBody(BaseModel):
    category: Literal["user", "project", "engineering", "investigation_history"]
    content: str = Field(min_length=1, max_length=20_000)
    verification_status: Literal["user_approved", "observed", "verified", "failed"] = "user_approved"
    project_id: str | None = Field(default=None, max_length=200)
    conditions: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdateBody(BaseModel):
    category: Literal["user", "project", "engineering", "investigation_history"] | None = None
    content: str | None = Field(default=None, min_length=1, max_length=20_000)
    verification_status: Literal["user_approved", "observed", "verified", "failed"] | None = None
    project_id: str | None = Field(default=None, max_length=200)
    conditions: dict[str, Any] | None = None
    provenance: dict[str, Any] | None = None


class ProjectSelectBody(BaseModel):
    project_id: str | None = Field(default=None, max_length=200)


class ApprovalBody(BaseModel):
    approved: bool
    approver: str = Field(min_length=1, max_length=120)
    comment: str = Field(default="", max_length=2000)


class PlanStepBody(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=2000)
    assigned_agent: str = Field(default="orchestrator", min_length=1, max_length=80)
    capability: str = Field(default="", max_length=80)


class EditedPlanBody(BaseModel):
    steps: list[PlanStepBody] = Field(min_length=1, max_length=50)
    requires_patch: bool = False
    requires_verification: bool = False
    specialist_count: int = Field(default=0, ge=0, le=50)


class PlanApprovalBody(BaseModel):
    approved: bool
    approver: str = Field(default="operator", min_length=1, max_length=120)
    comment: str = Field(default="", max_length=2000)
    edited_plan: EditedPlanBody | None = None
    edits: list[Any] = Field(default_factory=list, max_length=200)


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class PickPathBody(BaseModel):
    kind: Literal["file", "folder"] = "file"
    initial_dir: str | None = None


__all__ = [
    "ApprovalBody",
    "ChatBody",
    "IncidentBody",
    "MemoryCreateBody",
    "MemoryUpdateBody",
    "PickPathBody",
    "ProjectSelectBody",
]
