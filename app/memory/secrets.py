"""Write-time secret detection for memory entries.

Reuses the deterministic detectors in ``app/tools/redaction.py``, but only the
credential kinds reject a write. Emails, IP addresses, home-directory paths and
40-hex strings (git commit SHAs) are not credentials: an engineering memory such
as "regression introduced in commit <sha> under C:\\Users\\me\\repo" must be
storable. The context builder and captured-output redaction still redact every
kind; this module narrows only the memory-write rejection.

The secret itself is never echoed, only the kinds that matched.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.tools.redaction import redact_text

# Detector kinds from ``redact_text`` that are genuine credentials.
CREDENTIAL_KINDS: frozenset[str] = frozenset(
    {
        "aws_access_key",
        "private_key",
        "bearer_token",
        "api_key",
        "huggingface_token",
        "github_token",
    }
)

# Secret assignments: ``password=...``, ``API_KEY: ...``, ``.env``-style
# ``SOME_TOKEN=value``. The key must name a secret and the value must be a
# literal (not empty, not a placeholder such as ``<redacted>`` or ``${VAR}``).
_SECRET_KEY = r"[A-Za-z0-9_.\-]*(?:password|passwd|pwd|secret|token|api[_\-]?key|access[_\-]?key|private[_\-]?key|credentials?)[A-Za-z0-9_.\-]*"
_ASSIGNMENT = re.compile(
    rf"(?im)(?:^|[\s,;{{(\"'])(?:export\s+)?(?P<key>{_SECRET_KEY})[\"']?\s*[:=]\s*[\"']?(?P<value>[^\s\"',;}}]+)"
)
_PLACEHOLDER = re.compile(r"^(?:<[^>]*>|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\*+|x+|null|none|true|false|\.\.\.)$", re.I)


def _assignment_kinds(text: str) -> set[str]:
    kinds: set[str] = set()
    for match in _ASSIGNMENT.finditer(text):
        value = match.group("value")
        # Numeric values are settings (``max_tokens=4096``), not credentials.
        if len(value) < 4 or _PLACEHOLDER.match(value) or re.fullmatch(r"[\d.]+", value):
            continue
        kinds.add("secret_assignment")
    return kinds


def secret_kinds(text: str) -> list[str]:
    """Return the sorted credential kinds found in ``text`` (empty when clean)."""
    outcome = redact_text(text)
    kinds = {span["kind"] for span in outcome.spans if span["kind"] in CREDENTIAL_KINDS}
    kinds |= _assignment_kinds(text)
    return sorted(kinds)


def secret_kinds_in(content: str, conditions: dict[str, Any] | None = None) -> list[str]:
    """Check the content and the conditions (keys and values) of an entry."""
    kinds = set(secret_kinds(content))
    if conditions:
        kinds.update(secret_kinds(json.dumps(conditions, sort_keys=True, default=str)))
        # ``{"api_key": "abcd1234"}`` serializes as ``"api_key": "abcd1234"``;
        # also check each pair rendered as an assignment.
        for key, value in conditions.items():
            if isinstance(value, (str, int, float)):
                kinds.update(_assignment_kinds(f"{key}={value}"))
    return sorted(kinds)


__all__ = ["CREDENTIAL_KINDS", "secret_kinds", "secret_kinds_in"]
