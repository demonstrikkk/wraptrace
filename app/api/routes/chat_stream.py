"""Streaming chat route.

POST (not GET) because the client sends a message body, so the browser cannot
use ``EventSource``; the client reads the response body as a stream instead.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

from app.api.deps import RunServiceDep
from app.api.schemas import ChatBody

router = APIRouter(prefix="/api", tags=["chat"])


def _frame(event: str, payload: dict[str, Any]) -> dict[str, str]:
    return {"event": event, "data": json.dumps(payload, default=str)}


@router.post("/investigations/{run_id}/chat/stream")
@router.post("/runs/{run_id}/chat/stream")
async def chat_stream(
    run_id: str, body: ChatBody, service: RunServiceDep
) -> EventSourceResponse:
    # Resolve the run before the response starts: once SSE headers are flushed a
    # missing run can no longer become a 404, it becomes a truncated stream.
    service.describe(run_id)

    async def generator() -> AsyncIterator[dict[str, str]]:
        async for event, payload in service.chat_stream(run_id, body.message):
            yield _frame(event, payload)

    return EventSourceResponse(generator(), ping=15000)


__all__ = ["router"]
