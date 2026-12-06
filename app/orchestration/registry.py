"""Orchestrator registry.

Selection is by stable id. Adding another runnable workflow means registering an
adapter here; the API and run manager do not change.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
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


ORCHESTRATOR_AGENT = "orchestrator"


@dataclass(frozen=True)
class AgentDescriptor:
    """One agent the Orchestrator may assign a step to or start as a Sub_Agent."""

    name: str
    capabilities: tuple[str, ...]
    permitted_tools: tuple[str, ...]
    can_delegate: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "capabilities": list(self.capabilities),
            "permitted_tools": list(self.permitted_tools),
            "can_delegate": self.can_delegate,
        }


class CapabilityRegistry:
    """Capability -> agent table with per-agent tool permissions.

    ``match`` is deterministic: agents are tried in registration order and the
    first one declaring the capability wins.
    """

    def __init__(self, agents: Iterable[AgentDescriptor] = ()):
        self._agents: dict[str, AgentDescriptor] = {}
        for agent in agents:
            self.register(agent)

    def register(self, agent: AgentDescriptor) -> None:
        if not agent.name:
            raise ValueError("agent name must not be empty")
        if agent.name in self._agents:
            raise ValueError(f"agent {agent.name} is already registered")
        self._agents[agent.name] = agent

    def match(self, required_capability: str | None) -> AgentDescriptor | None:
        if not required_capability:
            return None
        wanted = required_capability.strip().lower()
        for agent in self._agents.values():
            if wanted in (cap.lower() for cap in agent.capabilities):
                return agent
        return None

    def get(self, name: str) -> AgentDescriptor | None:
        return self._agents.get(name)

    def tool_allowed(self, agent_name: str, tool: str) -> bool:
        agent = self._agents.get(agent_name)
        return agent is not None and tool in agent.permitted_tools

    def agents(self) -> list[AgentDescriptor]:
        return list(self._agents.values())

    def as_list(self) -> list[dict[str, Any]]:
        return [agent.as_dict() for agent in self._agents.values()]

    def __contains__(self, name: str) -> bool:
        return name in self._agents


_GPU_TOOLS = (
    "collect_gpu_telemetry",
    "capture_profiler_trace",
    "run_training_benchmark",
    "benchmark_config_override",
    "run_nsight_profiling",
    "query_profile_history",
)
_ML_TOOLS = ("inspect_training_metrics", "detect_nan_inf", "inspect_validation_quality")
_CODE_TOOLS = ("inspect_existing_script", "inspect_git_history", "get_git_diff")


def default_capability_registry() -> CapabilityRegistry:
    """Default agent table. Tool names match those registered in ``app/tools``."""
    return CapabilityRegistry(
        [
            AgentDescriptor(
                name="gpu_specialist",
                capabilities=("gpu", "gpu_telemetry", "profiling", "benchmark"),
                permitted_tools=_GPU_TOOLS,
                can_delegate=True,
            ),
            AgentDescriptor(
                name="ml_specialist",
                capabilities=("ml", "training_metrics", "numerics", "validation"),
                permitted_tools=_ML_TOOLS,
                can_delegate=True,
            ),
            AgentDescriptor(
                name="code_specialist",
                capabilities=("code", "repository", "git_history", "diff"),
                permitted_tools=_CODE_TOOLS,
                can_delegate=True,
            ),
            AgentDescriptor(
                name="cuda_analyst",
                capabilities=("cuda", "cuda_kernel", "nsight"),
                permitted_tools=("run_nsight_profiling", "query_profile_history", "collect_gpu_telemetry"),
            ),
            AgentDescriptor(
                name="data_pipeline_analyst",
                capabilities=("data_pipeline", "dataloader", "input_pipeline"),
                permitted_tools=("inspect_existing_script", "inspect_training_metrics", "capture_profiler_trace"),
            ),
            AgentDescriptor(
                name="performance_analyst",
                capabilities=("performance", "throughput", "latency"),
                permitted_tools=(
                    "run_training_benchmark",
                    "benchmark_config_override",
                    "capture_profiler_trace",
                    "query_profile_history",
                    "inspect_training_metrics",
                ),
            ),
            AgentDescriptor(
                name="repository_analyst",
                capabilities=("repository_analysis", "code_search", "change_history"),
                permitted_tools=_CODE_TOOLS,
            ),
        ]
    )


__all__ = [
    "ORCHESTRATOR_AGENT",
    "AgentDescriptor",
    "CapabilityRegistry",
    "OrchestratorRegistry",
    "default_capability_registry",
]
