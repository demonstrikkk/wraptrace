"""Tool registry.

Tools are constructed per run, bound to that run's repository, artifacts and
policy. An agent is handed *only* the tools it is permitted to use, so tool
permission is enforced by construction rather than by prompting.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from app.config.providers import LayerMode, ProviderModes
from app.config.settings import Settings
from app.evidence.artifacts import FileArtifactStore
from app.tools.policy import PathPolicy


@dataclass
class ToolDeps:
    run_id: str
    repo_root: Path
    fixture_root: Path
    artifacts: FileArtifactStore
    policy: PathPolicy
    modes: ProviderModes
    settings: Settings
    training_command: str | None = None
    log_path: str | None = None

    @property
    def tools_mode(self) -> LayerMode:
        return self.modes.tools

    def fixture_run_file(self, run_id: str, name: str) -> Path:
        return self.fixture_root / "runs" / run_id / name


@dataclass
class ToolSpec:
    name: str
    tool: BaseTool
    permission_level: int
    agents: tuple[str, ...]
    description: str
    fn: Callable[..., dict[str, Any]] = field(repr=False, default=None)  # type: ignore[assignment]
    origin: str = "builtin"
    group: str = "other"
    source: str = "app/tools/registry.py"
    artifact_path: str | None = None
    source_sha256: str | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def add(
        self,
        *,
        name: str,
        description: str,
        fn: Callable[..., dict[str, Any]],
        permission_level: int,
        agents: tuple[str, ...],
        origin: str = "builtin",
        group: str = "other",
        source: str = "app/tools/registry.py",
        artifact_path: str | None = None,
        source_sha256: str | None = None,
        args_schema: type[BaseModel] | None = None,
    ) -> None:
        if permission_level > 1:
            raise ValueError(f"tool {name}: permission level {permission_level} cannot be exposed to agents")
        if name in self._specs:
            raise ValueError(f"tool {name} is already registered")
        tool = StructuredTool.from_function(
            func=fn,
            name=name,
            description=description,
            args_schema=args_schema,
        )
        self._specs[name] = ToolSpec(
            name=name,
            tool=tool,
            permission_level=permission_level,
            agents=agents,
            description=description,
            fn=fn,
            origin=origin,
            group=group,
            source=source,
            artifact_path=artifact_path,
            source_sha256=source_sha256,
        )

    def add_generated(
        self,
        *,
        name: str,
        description: str,
        fn: Callable[..., dict[str, Any]],
        agents: tuple[str, ...],
        artifact_path: str,
        source_sha256: str,
        args_schema: type[BaseModel] | None = None,
    ) -> None:
        """Register a Toolforge tool. The source path and digest are part of the spec."""
        self.add(
            name=name,
            description=description,
            fn=fn,
            permission_level=1,
            agents=agents,
            origin="toolforge",
            group="generated",
            source=artifact_path,
            artifact_path=artifact_path,
            source_sha256=source_sha256,
            args_schema=args_schema,
        )

    def names(self) -> list[str]:
        return sorted(self._specs)

    def get(self, name: str) -> ToolSpec:
        if name not in self._specs:
            raise KeyError(f"unknown tool: {name}")
        return self._specs[name]

    def for_agent(self, agent_id: str) -> list[BaseTool]:
        return [spec.tool for spec in self._specs.values() if agent_id in spec.agents]

    def allowed_names(self, agent_id: str) -> list[str]:
        return sorted(spec.name for spec in self._specs.values() if agent_id in spec.agents)

    def invoke(self, name: str, **kwargs: Any) -> dict[str, Any]:
        spec = self.get(name)
        return spec.fn(**kwargs)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "permission_level": spec.permission_level,
                "agents": list(spec.agents),
                "origin": spec.origin,
                "group": spec.group,
                "source": spec.source,
                "artifact_path": spec.artifact_path,
                "source_sha256": spec.source_sha256,
            }
            for spec in self._specs.values()
        ]


def build_tool_registry(deps: ToolDeps) -> ToolRegistry:
    from app.tools.git_tools import register_git_tools
    from app.tools.gpu_tools import register_gpu_tools
    from app.tools.training_tools import register_training_tools

    registry = ToolRegistry()
    register_git_tools(registry, deps)
    register_gpu_tools(registry, deps)
    register_training_tools(registry, deps)
    return registry
