"""Concrete orchestrator adapters.

``investigation`` is the entrypoint workflow used by the HTTP API. ``debate`` and
``toolforge`` are real nested orchestrations owned by the investigation graph;
they are registered so callers can discover them, but they are not standalone
run entrypoints because they require parent investigation state.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.types import Command

from app.config.providers import ProviderModes
from app.config.settings import Settings
from app.nodes.debate.graph import build_debate_graph
from app.orchestration.base import (
    OrchestrationError,
    OrchestratorBundle,
    OrchestratorDescriptor,
)
from app.runtime import RunRequest, build_runtime, initial_state, run_config
from app.toolforge.graph import build_toolforge_graph


class InvestigationOrchestrator:
    descriptor = OrchestratorDescriptor(
        id="investigation",
        name="Investigation pipeline",
        description=(
            "Full intake, diagnostics, evidence-weighted debate, approval-gated repair "
            "and verification workflow."
        ),
        kind="workflow",
        entrypoint=True,
        capabilities=("streaming", "approval", "persistence", "nested-debate", "nested-toolforge"),
    )

    def build(
        self,
        settings: Settings,
        request: RunRequest,
        *,
        checkpointer: Any = None,
        modes: ProviderModes | None = None,
    ) -> OrchestratorBundle:
        graph, context = build_runtime(
            settings,
            request,
            checkpointer=checkpointer,
            modes=modes,
        )
        return OrchestratorBundle(graph=graph, context=context, config=self.config(request.run_id))

    def initial_input(self, request: RunRequest) -> Any:
        return initial_state(request)

    def resume_input(self, decision: dict[str, Any]) -> Any:
        return Command(resume=decision)

    def config(self, run_id: str) -> dict[str, Any]:
        return run_config(run_id)


class NestedOrchestrator:
    def __init__(
        self,
        *,
        descriptor: OrchestratorDescriptor,
        builder: Callable[[], Any],
    ):
        self.descriptor = descriptor
        self._builder = builder

    def build_subgraph(self) -> Any:
        return self._builder()

    def build(
        self,
        settings: Settings,
        request: RunRequest,
        *,
        checkpointer: Any = None,
        modes: ProviderModes | None = None,
    ) -> OrchestratorBundle:
        raise OrchestrationError(
            f"{self.descriptor.id} is a nested orchestrator and requires parent investigation state"
        )

    def initial_input(self, request: RunRequest) -> Any:
        raise OrchestrationError(f"{self.descriptor.id} cannot be started as a standalone run")

    def resume_input(self, decision: dict[str, Any]) -> Any:
        raise OrchestrationError(f"{self.descriptor.id} does not expose an approval resume")

    def config(self, run_id: str) -> dict[str, Any]:
        raise OrchestrationError(f"{self.descriptor.id} does not own a standalone run config")


def default_orchestrators() -> list[Any]:
    return [
        InvestigationOrchestrator(),
        NestedOrchestrator(
            descriptor=OrchestratorDescriptor(
                id="debate",
                name="Evidence-weighted debate",
                description=(
                    "Specialist debate, cross-agent critique, experiments and qualified consensus."
                ),
                kind="subgraph",
                entrypoint=False,
                capabilities=("specialist-debate", "experiments", "consensus"),
            ),
            builder=build_debate_graph,
        ),
        NestedOrchestrator(
            descriptor=OrchestratorDescriptor(
                id="toolforge",
                name="Toolforge",
                description=(
                    "Bounded generated-tool proposal, validation, sandbox execution and evidence."
                ),
                kind="subgraph",
                entrypoint=False,
                capabilities=("generated-tools", "sandbox", "evidence"),
            ),
            builder=build_toolforge_graph,
        ),
    ]


__all__ = [
    "InvestigationOrchestrator",
    "NestedOrchestrator",
    "default_orchestrators",
]
