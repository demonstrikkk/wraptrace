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
from app.models.errors import PolicyViolation
from app.memory.influence import build_influence_record
from app.memory.projects import identify_active_project, valid_project_id
from app.memory.store import open_or_none
from app.evidence.hypothesis_ledger import HypothesisLedger
from app.tools.policy import PathPolicy, ensure_within_allowed_roots
from app.tools.registry import ToolDeps, build_tool_registry

_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_ORCHESTRATOR_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


def _strip_quotes(raw: Any) -> str:
    text = str(raw or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
        return text[1:-1].strip()
    return text


def _rebase_if_inside(raw_path: str, repo_root: Path) -> str:
    cleaned = _strip_quotes(raw_path)
    if not cleaned:
        return cleaned
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        try:
            resolved = candidate.resolve()
            if resolved.is_relative_to(repo_root):
                return str(resolved.relative_to(repo_root)).replace("\\", "/")
        except OSError:
            pass
    return cleaned


def _rebase_command(command: str | None, repo_root: Path) -> str | None:
    if not command or not command.strip():
        return command
    tokens = command.strip().split()
    rebased: list[str] = []
    for index, token in enumerate(tokens):
        cleaned = _strip_quotes(token)
        if index <= 1:
            candidate = Path(cleaned).expanduser()
            if candidate.is_absolute():
                try:
                    resolved = candidate.resolve()
                    if resolved.is_relative_to(repo_root):
                        rebased.append(str(resolved.relative_to(repo_root)).replace("\\", "/"))
                        continue
                except OSError:
                    pass
        rebased.append(cleaned if cleaned != token and " " not in cleaned else token)
    return " ".join(rebased)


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
    project_id: str | None = None

    @classmethod
    def from_incident(cls, payload: dict[str, Any], settings: Settings) -> RunRequest:
        run_id = str(payload.get("incident_id") or payload.get("run_id") or "").strip()
        if not _RUN_ID.match(run_id):
            raise ConfigError("incident_id must be 1-64 characters of letters, digits, '-' or '_'")

        text = str(payload.get("text") or payload.get("incident_text") or "").strip()
        if not text:
            raise ConfigError("incident text is required")

        scripts = payload.get("existing_script_paths") or []
        if not isinstance(scripts, list) or not all(isinstance(item, str) for item in scripts):
            raise ConfigError("existing_script_paths must be a list of repository-relative paths")

        training_command = _strip_quotes(payload.get("training_command")) or None
        raw_repo = _strip_quotes(payload.get("repo_root"))
        explicit_repo = bool(raw_repo)
        repo_value: str | Path = raw_repo or settings.repository_root
        repo_root = Path(repo_value).expanduser()
        if not repo_root.is_absolute():
            repo_root = settings.fixture_root.parent / repo_root

        normalized_scripts = [_strip_quotes(item) for item in scripts if _strip_quotes(item)]
        if not settings.allowed_repo_roots:
            if explicit_repo and repo_root.is_file():
                target_file = repo_root.resolve()
                repo_root = target_file.parent
                if target_file.name not in normalized_scripts:
                    normalized_scripts.insert(0, target_file.name)
                if not training_command and target_file.suffix.lower() == ".cu":
                    training_command = target_file.name
            elif not explicit_repo and len(normalized_scripts) >= 1:
                first_candidate = Path(normalized_scripts[0]).expanduser()
                if first_candidate.is_absolute() and first_candidate.is_file():
                    target_file = first_candidate.resolve()
                    repo_root = target_file.parent
                    rebased_scripts: list[str] = [target_file.name]
                    for extra in normalized_scripts[1:]:
                        rebased_scripts.append(_rebase_if_inside(extra, repo_root))
                    normalized_scripts = rebased_scripts
                    if not training_command and target_file.suffix.lower() == ".cu":
                        training_command = target_file.name
            elif not explicit_repo and training_command:
                for token in training_command.split():
                    cand = Path(_strip_quotes(token)).expanduser()
                    if cand.is_absolute() and cand.is_file() and cand.suffix.lower() in {".cu", ".py"}:
                        repo_root = cand.resolve().parent
                        break

        repo_root = repo_root.resolve()
        if not repo_root.is_dir():
            raise ConfigError(f"repository root does not exist: {repo_root}")
        try:
            repo_root = ensure_within_allowed_roots(repo_root, settings.allowed_repo_roots)
        except PolicyViolation as exc:
            raise ConfigError(f"repository root is outside the configured allowlist: {exc}") from exc

        if not settings.allowed_repo_roots:
            normalized_scripts = [_rebase_if_inside(item, repo_root) for item in normalized_scripts]
            training_command = _rebase_command(training_command, repo_root)

        if not training_command and len(normalized_scripts) == 1 and normalized_scripts[0].lower().endswith(".cu"):
            training_command = normalized_scripts[0]

        log_path_raw = _strip_quotes(payload.get("log_path")) or None
        log_dir_raw = _strip_quotes(payload.get("log_dir")) or None
        if log_path_raw and not settings.allowed_repo_roots:
            log_path_raw = _rebase_if_inside(log_path_raw, repo_root)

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

        project_id = str(payload.get("project_id") or "").strip() or None
        if project_id is not None and not valid_project_id(project_id):
            raise ConfigError("project_id must be 1-200 letters, digits, '.', '_', ':' or '-'")

        return cls(
            run_id=run_id,
            incident_text=text,
            repo_root=repo_root,
            existing_script_paths=normalized_scripts,
            base_sha=payload.get("base_sha"),
            target_sha=payload.get("target_sha"),
            training_command=training_command,
            log_path=log_path_raw,
            log_dir=log_dir_raw,
            orchestrator=orchestrator,
            tools_mode=tools_mode,
            project_id=project_id,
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


def _attach_memory(context: RunContext, settings: Settings, request: RunRequest) -> None:
    """Open the memory store, resolve the Active_Project and start the influence record.

    Memory never blocks a run: an unopenable store leaves ``context.memory``
    as ``None`` with a warning in the run log.
    """
    warnings: list[str] = []
    store = open_or_none(
        settings.memory_db,
        default_limit=settings.memory_search_max_results,
        warn=warnings.append,
    )
    context.memory = store
    for message in warnings:
        context.emit("memory", message, level="warning", memory_available=False)

    try:
        active = identify_active_project(store, explicit=request.project_id, repo_root=request.repo_root)
    except Exception as exc:  # noqa: BLE001 - project lookup must not fail the run
        context.emit("memory", f"project identification failed: {type(exc).__name__}", level="warning")
        active = identify_active_project(None, repo_root=None)
    context.active_project = active
    if active.notice:
        context.emit("memory", active.notice, level="warning", active_project=active.as_dict())

    def _on_change(snapshot: dict[str, Any]) -> None:
        context.emit("memory", "memory influence updated", kind="memory_influence", memory_influence=snapshot)

    context.memory_influence = build_influence_record(
        request.run_id,
        project_id=active.project_id,
        notice=active.notice,
        on_change=_on_change,
    )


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
                "llm_calls": settings.budget_llm_calls,
                "estimated_tokens": settings.budget_estimated_tokens,
                "tool_calls": settings.budget_tool_calls,
                "elapsed_s": settings.budget_elapsed_s,
                "sub_agents": settings.budget_sub_agents,
            }
        ),
        repo_root=request.repo_root,
        event_log=event_log,
        manifest=manifest,
        manifest_path=manifest_path,
    )
    _attach_memory(context, settings, request)
    # Imported here: ``app.orchestration`` imports this module (RunRequest).
    from app.orchestration.delegation import ParallelCapScheduler
    from app.orchestration.registry import default_capability_registry

    context.capability_registry = default_capability_registry()
    context.scheduler = ParallelCapScheduler(settings=settings, cancellation=context.cancellation)
    context.hypothesis_ledger = HypothesisLedger()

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
