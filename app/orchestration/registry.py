"""Orchestrator registry.

Selection is by stable id. Adding another runnable workflow means registering an
adapter here; the API and run manager do not change.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.orchestration.adapters import default_orchestrators
from app.orchestration.base import OrchestrationError, OrchestratorAdapter


class OrchestratorRegistry:
    def __init__(self, adapters: Iterable[OrchestratorAdapter] | None = None):
        self._adapters: dict[str, OrchestratorAdapter] = {}
        for adapter in adapters if adapters is not None else default_orchestrators():
            self.register(adapter)

    def register(self, adapter: OrchestratorAdapter) -> None:
        orchestrator_id = adapter.descriptor.id
        if not orchestrator_id:
            raise ValueError("orchestrator id must not be empty")
        if orchestrator_id in self._adapters:
            raise ValueError(f"orchestrator {orchestrator_id} is already registered")
        self._adapters[orchestrator_id] = adapter

    def resolve(self, orchestrator_id: str) -> OrchestratorAdapter:
        try:
            return self._adapters[orchestrator_id]
        except KeyError as exc:
            known = ", ".join(sorted(self._adapters)) or "none"
            raise OrchestrationError(
                f"unknown orchestrator {orchestrator_id!r}; registered: {known}"
            ) from exc

    def get(self, orchestrator_id: str) -> OrchestratorAdapter | None:
        return self._adapters.get(orchestrator_id)

    def describe(self) -> list[dict[str, Any]]:
        return [adapter.descriptor.as_dict() for adapter in self._adapters.values()]

    def entrypoints(self) -> list[dict[str, Any]]:
        return [
            adapter.descriptor.as_dict()
            for adapter in self._adapters.values()
            if adapter.descriptor.entrypoint
        ]

    def __contains__(self, orchestrator_id: str) -> bool:
        return orchestrator_id in self._adapters


__all__ = ["OrchestratorRegistry"]
