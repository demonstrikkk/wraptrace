"""Memory entry schema.

Four categories, four verification statuses, optional project scoping. The
model validates shape only; secret and origin checks happen in the store.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import BaseModel, Field, model_validator

MemoryCategory = Literal["user", "project", "engineering", "investigation_history"]
VerificationStatus = Literal["user_approved", "observed", "verified", "failed"]
WriteOrigin = Literal["orchestrator", "user"]

CATEGORIES: tuple[str, ...] = get_args(MemoryCategory)
VERIFICATION_STATUSES: tuple[str, ...] = get_args(VerificationStatus)
WRITE_ORIGINS: tuple[str, ...] = get_args(WriteOrigin)

MAX_CONTENT_CHARS = 20_000


class MemoryEntry(BaseModel):
    """One stored piece of knowledge.

    ``id`` and the timestamps are assigned by the store on write; values passed
    in by a caller are ignored there.
    """

    id: str | None = None
    category: MemoryCategory
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS)
    verification_status: VerificationStatus
    project_id: str | None = Field(default=None, max_length=200)
    conditions: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None
    updated_at: str | None = None
    last_used_at: str | None = None

    @model_validator(mode="after")
    def _project_required(self) -> MemoryEntry:
        if not self.content.strip():
            raise ValueError("content must not be blank")
        if self.category != "user" and not self.project_id:
            raise ValueError(f"category {self.category!r} requires a project_id")
        return self


class ScoredMemoryEntry(BaseModel):
    """A search hit. Lower ``score`` is more relevant (SQLite bm25)."""

    entry: MemoryEntry
    score: float


__all__ = [
    "CATEGORIES",
    "MAX_CONTENT_CHARS",
    "MemoryCategory",
    "MemoryEntry",
    "ScoredMemoryEntry",
    "VERIFICATION_STATUSES",
    "VerificationStatus",
    "WRITE_ORIGINS",
    "WriteOrigin",
]
