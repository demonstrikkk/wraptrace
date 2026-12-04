"""Run assembly.

Everything that decides *which* implementation a run gets lives here, and every
node above it sees only ports. That is what makes fixture and live runs the same
pipeline rather than two pipelines that happen to share names.

The runtime also owns the two things a graph must never own: credentials and
budgets. Both live in ``RunContext``, outside the checkpoint.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config.providers import ConfigError, LayerMode, ProviderModes, resolve_modes
from app.config.settings import PROJECT_ROOT, Settings
from app.evidence.artifacts import FileArtifactStore
from app.evidence.ledger import EvidenceLedger
from app.graph.builder import build_graph
from app.graph.context import BudgetTracker, RunContext
from app.mcp.access import MCPToolAccess
from app.models.llm_fixture import FixtureLLMFactory
from app.models.llm_live import LiveLLMFactory
from app.models.sie_fixture import FixtureSIE
from app.models.sie_live import LiveSIE
from app.observability import EventLog, build_manifest
from app.tools.policy import PathPolicy
from app.tools.registry import ToolDeps, build_tool_registry

_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_ORCHESTRATOR_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


@dataclass
class RunRequest:
    run_id: str
    incident_text: str
    repo_root: Path
    existing_script_paths: list[str] = field(default_factory=list)
    base_sha: str | None = None
    target_sha: str | None = None
    training_command: str | None = None
    log_path: str | None = None
    log_dir: str | None = None
    orchestrator: str = "investigation"
    tools_mode: LayerMode | None = None

    @classmethod
    def from_incident(cls, payload: dict[str, Any], settings: Settings) -> RunRequest:
        run_id = str(payload.get("incident_id") or payload.get("run_id") or "").strip()
        if not _RUN_ID.match(run_id):
            raise ConfigError("incident_id must be 1-64 characters of letters, digits, '-' or '_'")

        text = str(payload.get("text") or payload.get("incident_text") or "").strip()
        if not text:
            raise ConfigError("incident text is required")

        repo_value = payload.get("repo_root") or settings.repository_root
        repo_root = Path(repo_value).expanduser()
        if not repo_root.is_absolute():
            repo_root = settings.fixture_root.parent / repo_root
        repo_root = repo_root.resolve()
        if not repo_root.is_dir():
            raise ConfigError(f"repository root does not exist: {repo_root}")
        if settings.allowed_repo_roots and not any(
            repo_root == root or repo_root.is_relative_to(root) for root in settings.allowed_repo_roots
        ):
            raise ConfigError(f"repository root is outside the configured allowlist: {repo_root}")

        scripts = payload.get("existing_script_paths") or []
        if not isinstance(scripts, list) or not all(isinstance(item, str) for item in scripts):
            raise ConfigError("existing_script_paths must be a list of repository-relative paths")

        orchestrator = str(payload.get("orchestrator") or "investigation").strip()
        if not _ORCHESTRATOR_ID.match(orchestrator):
            raise ConfigError("orchestrator must be a lowercase identifier")

        tools_mode: LayerMode | None = None
        raw_tools_mode = payload.get("tools_mode")
        if raw_tools_mode not in (None, ""):
            try:
                tools_mode = LayerMode(str(raw_tools_mode).strip().lower())
            except ValueError as exc:
                raise ConfigError("tools_mode must be one of: live, fixture") from exc

        return cls(
            run_id=run_id,
            incident_text=text,
            repo_root=repo_root,
            existing_script_paths=list(scripts),
            base_sha=payload.get("base_sha"),
            target_sha=payload.get("target_sha"),
            training_command=payload.get("training_command"),
            log_path=payload.get("log_path"),
            log_dir=payload.get("log_dir"),
            orchestrator=orchestrator,
            tools_mode=tools_mode,
        )


def initial_state(request: RunRequest) -> dict[str, Any]:
    return {
        "run_id": request.run_id,
        "incident_text": request.incident_text,
        "repo_root": str(request.repo_root),
        "existing_script_paths": request.existing_script_paths,
        "base_sha": request.base_sha,
        "target_sha": request.target_sha,
        "training_command": request.training_command,
        "log_path": request.log_path,
        "log_dir": request.log_dir,
    }


def _build_sie(settings: Settings, modes: ProviderModes):
    if modes.sie is LayerMode.LIVE:
        return LiveSIE(settings)
    return FixtureSIE(settings.fixtures_sie)


def _build_llm(settings: Settings, modes: ProviderModes):
    if modes.llm is LayerMode.LIVE:
        return LiveLLMFactory(settings)
    return FixtureLLMFactory(settings.fixtures_llm)


def build_context(
    settings: Settings,
    request: RunRequest,
    *,
    modes: ProviderModes | None = None,
    existing_evidence: list[dict[str, Any]] | None = None,
    graph_nodes: list[str] | None = None,
) -> RunContext:
    settings.ensure_dirs()
    resolved = modes or resolve_modes(settings)

    artifacts = FileArtifactStore(settings.artifact_root)
    policy = PathPolicy(request.repo_root)
    sie = _build_sie(settings, resolved)
    llm = _build_llm(settings, resolved)

    deps = ToolDeps(
        run_id=request.run_id,
        repo_root=request.repo_root,
        fixture_root=settings.fixture_root,
        artifacts=artifacts,
        policy=policy,
        modes=resolved,
        settings=settings,
        training_command=request.training_command,
        log_path=request.log_path,
    )
    tools = build_tool_registry(deps)

    manifest = build_manifest(
        run_id=request.run_id,
        settings=settings,
        modes=resolved,
        request=request,
        graph_nodes=graph_nodes,
    )
    manifest_path = artifacts.write_json(request.run_id, "manifest.json", manifest)
    event_log = EventLog(Path(artifacts.path_for(f"{request.run_id}/events.jsonl")))

    context = RunContext(
        run_id=request.run_id,
        settings=settings,
        modes=resolved,
        sie=sie,
        llm=llm,
        tools=tools,
        policy=policy,
        artifacts=artifacts,
        ledger=EvidenceLedger(request.run_id, resolved.sie, existing_evidence or []),
        budgets=BudgetTracker(
            limits={
                "specialist_calls": settings.max_specialist_calls,
                "debate_rounds": settings.max_debate_rounds,
                "forged_tools": settings.max_forged_tools,
                "experiments": settings.max_experiments,
                "mcp_calls": settings.max_mcp_calls,
                "generated_tool_calls": settings.max_generated_tool_calls,
            }
        ),
        repo_root=request.repo_root,
        event_log=event_log,
        manifest=manifest,
        manifest_path=manifest_path,
    )

    if settings.warptrace_mcp_server:
        module = settings.warptrace_mcp_server.strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_.]*$", module):
            raise ConfigError(f"warptrace_mcp_server is not a Python module name: {module!r}")
        agents = tuple(item.strip() for item in settings.warptrace_mcp_agents.split(",") if item.strip())
        if not agents:
            raise ConfigError("warptrace_mcp_agents must name at least one agent")
        allowlist = frozenset(
            item.strip() for item in settings.warptrace_mcp_tools.split(",") if item.strip()
        )
        if not allowlist:
            raise ConfigError("warptrace_mcp_tools must name at least one tool")

        mcp = MCPToolAccess(
            command=[sys.executable, "-m", module, "--repo-root", str(request.repo_root)],
            cwd=PROJECT_ROOT,
            agents=agents,
            allowlist=allowlist,
            timeout_s=settings.warptrace_mcp_timeout_s,
            budgets=context.budgets,
            emit=context.emit,
            metric=context.metric,
            observe=context.observe,
        )

        def _mcp_tool(name: str):
            def call(**kwargs: Any) -> dict[str, Any]:
                return mcp.call(name, kwargs)

            return call

        for tool in mcp.list_tools():
            context.tools.add(
                name=tool.name,
                description=tool.description or f"MCP tool {tool.name}",
                fn=_mcp_tool(tool.name),
                permission_level=1,
                agents=agents,
                origin="mcp",
                group="mcp",
                source=f"mcp:{module}",
                args_schema=mcp.args_schema(tool.name),
            )
        context.mcp = mcp

    return context


def run_config(run_id: str, *, recursion_limit: int = 100) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": run_id},
        "recursion_limit": recursion_limit,
    }


def build_runtime(
    settings: Settings,
    request: RunRequest,
    *,
    checkpointer: Any = None,
    modes: ProviderModes | None = None,
    existing_evidence: list[dict[str, Any]] | None = None,
):
    graph = build_graph(checkpointer=checkpointer)
    node_names = sorted(
        node for node in graph.get_graph(xray=True).nodes if node not in {"__start__", "__end__"}
    )
    context = build_context(
        settings,
        request,
        modes=modes,
        existing_evidence=existing_evidence,
        graph_nodes=node_names,
    )
    return graph, context


__all__ = [
    "RunRequest",
    "build_context",
    "build_runtime",
    "initial_state",
    "run_config",
]
