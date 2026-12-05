"""HTTP request models."""

from __future__ import annotations

from typing import Literal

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


class ApprovalBody(BaseModel):
    approved: bool
    approver: str = Field(min_length=1, max_length=120)
    comment: str = Field(default="", max_length=2000)


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class PickPathBody(BaseModel):
    kind: Literal["file", "folder"] = "file"
    initial_dir: str | None = None


__all__ = ["ApprovalBody", "ChatBody", "IncidentBody", "PickPathBody"]
