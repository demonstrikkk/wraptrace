"""Context_Builder: assemble request, repo and memory context within a token limit.

Rules:

* the request is always kept;
* optional items are ranked by relevance (descending, stable) and kept as a
  prefix of that ranking while the assembled text stays within
  ``token_limit``, so items are dropped lowest relevance first;
* memory items are labelled ``[<verification_status>; conditions=<json>]``;
* every rendered item, and the request, passes through ``redact_text``;
* the IDs of the memory items actually included are returned.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Literal

from app.tools.redaction import redact_text

Source = Literal["request", "repo", "memory"]
SEPARATOR = "\n"


@dataclass
class ContextItem:
    source: Source
    text: str
    relevance: float
    memory_id: str | None = None
    memory_status: str | None = None
    memory_conditions: dict | None = None


def estimate_tokens(text: str) -> int:
    """Conservative character-based estimate (about four characters per token)."""
    return math.ceil(len(text) / 4)


def render_item(item: ContextItem) -> str:
    if item.source == "memory":
        conditions = json.dumps(item.memory_conditions or {}, sort_keys=True, default=str)
        rendered = f"[{item.memory_status or 'unknown'}; conditions={conditions}] {item.text}"
    else:
        rendered = item.text
    return redact_text(rendered).text


def assemble(
    request_text: str,
    repo_items: list[ContextItem],
    memory_items: list[ContextItem],
    *,
    token_limit: int,
) -> tuple[str, list[str]]:
    """Returns ``(assembled_text, included_memory_ids)``."""
    request = redact_text(request_text or "").text
    optional = [*repo_items, *memory_items]
    ranked = sorted(enumerate(optional), key=lambda pair: (-float(pair[1].relevance), pair[0]))

    parts = [request]
    length = len(request)
    included_ids: list[str] = []
    for _, item in ranked:
        rendered = render_item(item)
        if not rendered.strip():
            continue
        projected = length + len(SEPARATOR) + len(rendered)
        if math.ceil(projected / 4) > token_limit:
            break  # every remaining item has lower (or equal) relevance
        parts.append(rendered)
        length = projected
        if item.source == "memory" and item.memory_id:
            included_ids.append(item.memory_id)
    return SEPARATOR.join(parts), included_ids


__all__ = ["ContextItem", "assemble", "estimate_tokens", "render_item"]
