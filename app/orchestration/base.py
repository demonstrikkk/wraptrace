"""Orchestrator contracts.

The API starts work through a registry rather than importing one concrete graph.
An orchestrator adapter owns graph assembly, the initial input, resume input and
the LangGraph config for a single orchestration implementation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.config.providers import ProviderModes
from app.config.settings import Settings
from app.graph.context import RunContext
from app.runtime import RunRequest


class OrchestrationError(RuntimeError):
    """The requested orchestrator cannot be used for this operation."""


@dataclass(frozen=True)
class OrchestratorDescriptor:
    id: str
    name: str
    description: str
    kind: str
    entrypoint: bool
    capabilities: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "kind": self.kind,
            "entrypoint": self.entrypoint,
            "capabilities": list(self.capabilities),
        }


@dataclass
class OrchestratorBundle:
    graph: Any
    context: RunContext
    config: dict[str, Any]


class OrchestratorAdapter(Protocol):
    descriptor: OrchestratorDescriptor

    def build(
        self,
        settings: Settings,
        request: RunRequest,
        *,
        checkpointer: Any = None,
        modes: ProviderModes | None = None,
    ) -> OrchestratorBundle: ...

    def initial_input(self, request: RunRequest) -> Any: ...

    def resume_input(self, decision: dict[str, Any]) -> Any: ...

    def config(self, run_id: str) -> dict[str, Any]: ...


__all__ = [
    "OrchestrationError",
    "OrchestratorAdapter",
    "OrchestratorBundle",
    "OrchestratorDescriptor",
]
