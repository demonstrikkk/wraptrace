"""Application-service errors that are not HTTP-specific."""

from __future__ import annotations


class ServiceConflict(RuntimeError):
    """The resource exists but cannot satisfy the request yet."""


class ServiceUnavailable(RuntimeError):
    """A required local capability or configuration is unavailable."""


__all__ = ["ServiceConflict", "ServiceUnavailable"]
