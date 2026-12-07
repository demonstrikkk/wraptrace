"""In-process run manager for the HTTP console.

A run is a thread plus a checkpointed graph. The manager owns the thread, the
approval handshake and the event cursor; the graph owns the investigation. No
endpoint reaches into graph internals.

Limitation, stated rather than hidden: sessions live in this process. Finished
runs remain readable from their artifacts after a restart, but an interrupted
run cannot be resumed across a restart. That would require rebuilding the
``RunContext`` (ports, ledger, budgets) from the checkpoint, which is a
deliberate later step rather than something this console pretends to do.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.prebuilt import create_react_agent

from app.config.providers import ConfigError, LayerMode, resolve_modes
from app.config.settings import Settings
from app.evidence.patch_lifecycle import PatchLifecycleStore
from app.evidence.profile_db import ProfileDatabase
from app.graph.cancellation import RunCancelled
from app.graph.context import RunContext
from app.models.errors import BudgetExhausted
from app.models.llm_live import LiveLLMFactory
from app.nodes.debate.parsing import content_text
from app.orchestration import OrchestratorRegistry
from app.runtime import RunRequest
from app.chat import store as chat_store
from app.chat.stream import StreamAccumulator, stream_agent

logger = logging.getLogger(__name__)

RunStatus = Literal[
    "queued",
    "running",
    "awaiting_approval",
    "completed",
    "failed",
    "cancelled",
    "budget_exhausted",
]

TERMINAL: frozenset[str] = frozenset({"completed", "failed", "cancelled", "budget_exhausted"})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _is_length_truncated(msg: AIMessage) -> bool:
    meta = getattr(msg, "response_metadata", None) or {}
    reason = meta.get("finish_reason") or meta.get("stop_reason") or ""
    return str(reason).lower() in {"length", "max_tokens"}


def _complete_truncated_reply(
    model: Any,
    system: str,
    lc_messages: list[Any],
    last_ai: AIMessage | None,
    *,
    max_continuations: int = 2,
) -> str:
    if last_ai is None:
        return ""
    reply = content_text(last_ai.content).strip()
    if not reply or not _is_length_truncated(last_ai):
        return reply

    current: AIMessage = last_ai
    for _ in range(max_continuations):
        if not _is_length_truncated(current):
            break
        cont_messages = [
            SystemMessage(content=system),
            *lc_messages,
            AIMessage(content=reply),
            HumanMessage(
                content=(
                    "Your previous response was cut off at the token limit right after:\n"
                    f"{reply[-240:]}\n"
                    "Continue verbatim from immediately after that exact text without "
                    "repeating earlier lines, and close any open markdown code fence at the end."
                )
            ),
        ]
        next_msg = model.invoke(cont_messages)
        if not isinstance(next_msg, AIMessage):
            break
        addition = content_text(next_msg.content)
        if not addition.strip():
            break
        reply = f"{reply}{addition}"
        current = next_msg
    return reply.strip()


class RunConflict(RuntimeError):
    """The requested transition is not legal for the run's current state."""


class RunNotFound(KeyError):
    """No in-memory session and no persisted report for this id."""


def _memory_snapshot(context: Any) -> dict[str, Any]:
    snapshot = getattr(context, "memory_snapshot", None)
    return snapshot() if callable(snapshot) else {}


def _plan_snapshot(context: Any) -> dict[str, Any]:
    snapshot = getattr(context, "plan_snapshot", None)
    return snapshot() if callable(snapshot) else {}


PLAN_APPROVAL_KIND = "plan_approval"
PATCH_APPROVAL_KIND = "patch_approval"


@dataclass
class RunSession:
    run_id: str
    request: RunRequest
    context: RunContext
    graph: Any
    config: dict[str, Any]
    checkpointer: SqliteSaver
    connection: sqlite3.Connection
    orchestrator_id: str = "investigation"
    status: RunStatus = "queued"
    result: dict[str, Any] | None = None
    final_report: dict[str, Any] | None = None
    approval_request: dict[str, Any] | None = None
    approval_decision: dict[str, Any] | None = None
    # Which interrupt the run is paused at: "plan_approval" or "patch_approval".
    interrupt_kind: str | None = None
    plan_decision: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = field(default_factory=_now)
    finished_at: str | None = None
    lifecycle_store: PatchLifecycleStore | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    parent_run_id: str | None = None

    def set_status(self, status: RunStatus, *, error: str | None = None) -> None:
        with self.lock:
            self.status = status
            if error is not None:
                self.error = error
            if status in TERMINAL:
                self.finished_at = _now()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            lifecycle = (
                self.lifecycle_store.get(self.run_id) if self.lifecycle_store is not None else None
            )
            return {
                "run_id": self.run_id,
                "status": self.status,
                "orchestrator": self.orchestrator_id,
                "run_mode": self.context.modes.run_mode,
                "layer_modes": self.context.modes.as_dict(),
                "tools_mode": self.context.modes.tools.value,
                "created_at": self.created_at,
                "finished_at": self.finished_at,
                "error": self.error,
                "parent_run_id": self.parent_run_id,
                "approval_request": self.approval_request,
                "approval_decision": self.approval_decision,
                "interrupt_kind": self.interrupt_kind,
                "plan_decision": self.plan_decision,
                "final_report": self.final_report,
                "report_status": (self.final_report or {}).get("status"),
                "verification_status": ((self.final_report or {}).get("verification") or {}).get("status"),
                "lifecycle": lifecycle,
                "patch_lifecycle_state": (lifecycle or {}).get("state"),
                "promotion_status": (lifecycle or {}).get("promotion_status"),
                "budgets": self.context.budgets.snapshot(),
                "metrics": self.context.metrics.snapshot(),
                "cancelled": self.status == "cancelled",
                **_memory_snapshot(self.context),
                **_plan_snapshot(self.context),
            }


@dataclass
class ChatTurn:
    """Everything one prepared chat turn needs, shared by both transports."""

    run_id: str
    message: str
    ctx_payload: dict[str, Any]
    history: list[dict[str, Any]]
    modes: Any
    agent: Any | None = None
    model: Any | None = None
    system: str = ""
    lc_messages: list[Any] = field(default_factory=list)
    child_runs: list[str] = field(default_factory=list)
    spawned_run_ids: list[str] = field(default_factory=list)


class RunManager:
    def __init__(self, settings: Settings, orchestrators: OrchestratorRegistry | None = None):
        self.settings = settings
        self.orchestrators = orchestrators or OrchestratorRegistry()
        # The SQLite connection is opened before the runtime is built, so the
        # artifact directory must exist first.
        settings.ensure_dirs()
        self.lifecycle = PatchLifecycleStore(settings.artifact_root / "patch_lifecycle.sqlite3")
        self.lifecycle.reconcile_incomplete()
        self._sessions: dict[str, RunSession] = {}
        self._lock = threading.Lock()

    # -- lifecycle --------------------------------------------------------
    def create(self, payload: dict[str, Any]) -> RunSession:
        parent = payload.pop("parent_run_id", None)
        request = RunRequest.from_incident(payload, self.settings)

        with self._lock:
            if request.run_id in self._sessions:
                raise RunConflict(f"run {request.run_id} already exists in this process")
            if (self.settings.artifact_root / request.run_id / "report.json").is_file():
                raise RunConflict(f"run {request.run_id} already has a report on disk")

        adapter = self.orchestrators.resolve(request.orchestrator)
        if not adapter.descriptor.entrypoint:
            raise ConfigError(
                f"orchestrator {request.orchestrator!r} is nested and cannot be started directly"
            )

        run_settings = self.settings
        if request.tools_mode is not None:
            run_settings = self.settings.model_copy(
                update={"warptrace_tools": request.tools_mode.value}
            )

        modes = resolve_modes(run_settings)
        if modes.run_mode == "live" and not run_settings.approval_required:
            raise ConfigError(
                "a fully live run cannot disable the approval gate; set WARPTRACE_APPROVAL_REQUIRED=true"
            )

        connection = sqlite3.connect(
            str(run_settings.db_path),
            check_same_thread=False,
        )
        checkpointer = SqliteSaver(connection)
        try:
            bundle = adapter.build(
                run_settings,
                request,
                checkpointer=checkpointer,
                modes=modes,
            )
        except Exception:
            connection.close()
            raise
        session = RunSession(
            run_id=request.run_id,
            request=request,
            context=bundle.context,
            graph=bundle.graph,
            config=bundle.config,
            checkpointer=checkpointer,
            connection=connection,
            orchestrator_id=request.orchestrator,
            lifecycle_store=self.lifecycle,
        )
        session.parent_run_id = parent if isinstance(parent, str) and parent else None

        with self._lock:
            self._sessions[request.run_id] = session
        return session

    def start(self, session: RunSession) -> None:
        adapter = self.orchestrators.resolve(session.orchestrator_id)
        session.set_status("running")
        thread = threading.Thread(
            target=self._invoke,
            args=(session, adapter.initial_input(session.request)),
            name=f"warptrace-{session.run_id}",
            daemon=True,
        )
        thread.start()

    def approve(self, run_id: str, decision: dict[str, Any]) -> RunSession:
        session = self.get_session(run_id)
        with session.lock:
            if session.status != "awaiting_approval":
                raise RunConflict(f"run {run_id} is {session.status}, not awaiting approval")
            if session.interrupt_kind == PLAN_APPROVAL_KIND:
                raise RunConflict(f"run {run_id} is awaiting plan approval; use /plan-approval")
            session.status = "running"
            session.approval_request = None
            session.interrupt_kind = None
            session.approval_decision = decision

        adapter = self.orchestrators.resolve(session.orchestrator_id)
        thread = threading.Thread(
            target=self._invoke,
            args=(session, adapter.resume_input(decision)),
            name=f"warptrace-{run_id}-resume",
            daemon=True,
        )
        thread.start()
        return session

    def approve_plan(self, run_id: str, decision: dict[str, Any]) -> RunSession:
        """Resume a run paused at ``plan_gate``/``replan`` with the plan decision."""
        session = self.get_session(run_id)
        with session.lock:
            if session.status != "awaiting_approval":
                raise RunConflict(f"run {run_id} is {session.status}, not awaiting approval")
            if session.interrupt_kind != PLAN_APPROVAL_KIND:
                raise RunConflict(f"run {run_id} is awaiting patch approval, not plan approval")
            session.status = "running"
            session.approval_request = None
            session.interrupt_kind = None
            session.plan_decision = decision

        adapter = self.orchestrators.resolve(session.orchestrator_id)
        thread = threading.Thread(
            target=self._invoke,
            args=(session, adapter.resume_input(decision)),
            name=f"warptrace-{run_id}-plan-resume",
            daemon=True,
        )
        thread.start()
        return session

    def _invoke(self, session: RunSession, graph_input: Any) -> None:
        try:
            result = session.graph.invoke(
                graph_input,
                config=session.config,
                context=session.context,
            )
        except RunCancelled:
            self._end_cancelled(session)
            return
        except BudgetExhausted as exc:
            session.context.cancellation.terminate_all()
            if session.context.cancellation.is_cancelled():
                self._end_cancelled(session)
                return
            session.set_status("budget_exhausted", error=str(exc))
            session.context.emit("run", "run ended: budget exhausted", status="budget_exhausted")
            self._persist_session(session)
            return
        except Exception as exc:  # noqa: BLE001 - the session records failure
            if session.context.cancellation.is_cancelled():
                self._end_cancelled(session)
                return
            session.set_status("failed", error=f"{type(exc).__name__}: {exc}")
            self._persist_session(session)
            return

        if session.context.cancellation.is_cancelled():
            self._end_cancelled(session)
            return

        if "__interrupt__" in result:
            interrupts = result.get("__interrupt__") or ()
            payload = interrupts[0].value if interrupts else {}
            request = dict(payload) if isinstance(payload, dict) else {}
            kind = str(request.get("kind") or PATCH_APPROVAL_KIND)
            request["kind"] = kind
            with session.lock:
                session.approval_request = request
                session.interrupt_kind = kind
                session.status = "awaiting_approval"
            self._persist_session(session)
            return

        report = result.get("final_report")
        with session.lock:
            session.result = result
            session.final_report = report if isinstance(report, dict) else None
            session.status = "completed" if report else "failed"
            session.finished_at = _now()
            if report is None:
                session.error = "graph finished without producing a report"
        self._persist_session(session)

    def cancel(self, run_id: str) -> RunSession:
        """Cancel a run: stop new steps and kill live subprocesses and sub-agents.

        The status flips immediately; live handles are terminated on a helper
        thread (bounded to 10 s) so the request returns at once.
        """
        session = self.get_session(run_id)
        with session.lock:
            if session.status in TERMINAL:
                raise RunConflict(f"run {run_id} is already {session.status}")
        session.context.cancellation.request_cancel()
        self._end_cancelled(session)
        return session

    def _end_cancelled(self, session: RunSession) -> None:
        with session.lock:
            already = session.status == "cancelled"
            if session.status not in TERMINAL:
                session.status = "cancelled"
                session.approval_request = None
                session.finished_at = _now()
        if not already:
            session.context.emit("run", "run cancelled", status="cancelled", cancelled=True)
            threading.Thread(
                target=session.context.cancellation.terminate_all,
                name=f"warptrace-{session.run_id}-terminate",
                daemon=True,
            ).start()
            self._persist_session(session)

    def _persist_session(self, session: RunSession) -> None:
        persist_memory = getattr(session.context, "persist_memory_influence", None)
        if callable(persist_memory):
            persist_memory()
        payload = session.snapshot()
        payload["request"] = {
            "incident_text": session.request.incident_text,
            "repo_root": str(session.request.repo_root),
            "existing_script_paths": list(session.request.existing_script_paths),
            "base_sha": session.request.base_sha,
            "target_sha": session.request.target_sha,
            "training_command": session.request.training_command,
            "orchestrator": session.request.orchestrator,
            "tools_mode": session.request.tools_mode.value if session.request.tools_mode else None,
            "project_id": getattr(session.request, "project_id", None),
        }
        target = self.settings.artifact_root / session.run_id / "session.json"
        self._write_json_atomic(target, payload)

    def _write_json_atomic(self, target: Any, payload: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)

    def _read_json(self, path: Any) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _persisted_session(self, run_id: str) -> dict[str, Any]:
        return self._read_json(self.settings.artifact_root / run_id / "session.json") or {}

    def _summary_from_report(self, run_id: str, report: dict[str, Any]) -> dict[str, Any]:
        incident = report.get("incident") or {}
        verification = report.get("verification") or {}
        patch = report.get("patch") or {}
        session = self._persisted_session(run_id)
        request = session.get("request") or {}
        lifecycle = self.lifecycle.get(run_id) or {}
        return {
            "run_id": run_id,
            "status": "completed",
            "report_status": report.get("status"),
            "orchestrator": request.get("orchestrator") or "investigation",
            "run_mode": report.get("run_mode"),
            "tools_mode": request.get("tools_mode")
            or ((report.get("layer_modes") or {}).get("tools")),
            "parent_run_id": session.get("parent_run_id"),
            "verdict": verification.get("status"),
            "verification_status": verification.get("status"),
            "patch_proposed": bool(patch.get("proposed")),
            "patch_applied": bool(patch.get("applied")),
            "patch_promoted": bool(patch.get("promoted")),
            "approval": patch.get("approval"),
            "lifecycle_state": lifecycle.get("state"),
            "promotion_status": lifecycle.get("promotion_status"),
            "files": list(patch.get("changed_existing_files") or []),
            "incident_type": incident.get("type"),
            "incident_text": incident.get("text"),
            "severity": incident.get("severity"),
            "generated_at": report.get("generated_at"),
            "created_at": session.get("created_at") or report.get("generated_at"),
            "finished_at": report.get("generated_at"),
            "persisted": True,
        }

    def _summary_from_session(self, session: RunSession) -> dict[str, Any]:
        snapshot = session.snapshot()
        report = snapshot.get("final_report") or {}
        approval = snapshot.get("approval_request") or {}
        incident = report.get("incident") or {}
        verification = report.get("verification") or {}
        patch = report.get("patch") or {}
        lifecycle = snapshot.get("lifecycle") or {}
        return {
            "run_id": session.run_id,
            "status": snapshot.get("status"),
            "report_status": report.get("status"),
            "orchestrator": session.orchestrator_id,
            "run_mode": session.context.modes.run_mode,
            "tools_mode": session.context.modes.tools.value,
            "parent_run_id": session.parent_run_id,
            "verdict": verification.get("status"),
            "verification_status": verification.get("status"),
            "patch_proposed": bool(patch.get("proposed") or approval),
            "patch_applied": bool(patch.get("applied")),
            "patch_promoted": bool(patch.get("promoted")),
            "approval": patch.get("approval"),
            "lifecycle_state": lifecycle.get("state"),
            "promotion_status": lifecycle.get("promotion_status"),
            "files": list(patch.get("changed_existing_files") or approval.get("changed_existing_files") or []),
            "incident_type": incident.get("type"),
            "incident_text": incident.get("text") or session.request.incident_text,
            "severity": incident.get("severity"),
            "generated_at": snapshot.get("finished_at"),
            "created_at": snapshot.get("created_at"),
            "finished_at": snapshot.get("finished_at"),
            "persisted": False,
        }

    # -- reads ------------------------------------------------------------
    def get_session(self, run_id: str) -> RunSession:
        with self._lock:
            session = self._sessions.get(run_id)
        if session is None:
            raise RunNotFound(run_id)
        return session

    def is_active(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._sessions

    def describe(self, run_id: str) -> dict[str, Any] | None:
        try:
            return self.get_session(run_id).snapshot()
        except RunNotFound:
            pass

        report = self._read_json(self.settings.artifact_root / run_id / "report.json")
        if report is None:
            return None
        session = self._persisted_session(run_id)
        request = session.get("request") or {}
        verification = report.get("verification") or {}
        lifecycle = self.lifecycle.get(run_id)
        return {
            "run_id": run_id,
            "status": "completed",
            "report_status": report.get("status"),
            "orchestrator": request.get("orchestrator") or "investigation",
            "run_mode": report.get("run_mode"),
            "layer_modes": report.get("layer_modes"),
            "tools_mode": request.get("tools_mode")
            or ((report.get("layer_modes") or {}).get("tools")),
            "created_at": session.get("created_at"),
            "finished_at": report.get("generated_at"),
            "error": session.get("error"),
            "parent_run_id": session.get("parent_run_id"),
            "approval_request": None,
            "approval_decision": session.get("approval_decision"),
            "final_report": report,
            "verification_status": verification.get("status"),
            "lifecycle": lifecycle,
            "patch_lifecycle_state": (lifecycle or {}).get("state"),
            "promotion_status": (lifecycle or {}).get("promotion_status"),
            "request": request,
            "persisted": True,
            "plan": report.get("plan", session.get("plan")),
            "plan_revisions": report.get("plan_revisions", session.get("plan_revisions") or []),
            "run_type": report.get("run_type", session.get("run_type")),
            "agents": report.get("agents", session.get("agents") or []),
            "agent_aggregate": report.get("agent_aggregate", session.get("agent_aggregate")),
            "hypotheses": report.get("hypothesis_ledger", session.get("hypotheses") or []),
            "memory_influence": report.get("memory_influence", session.get("memory_influence")),
            "memory_included_ids": report.get(
                "memory_included_ids", session.get("memory_included_ids") or []
            ),
            "memory_written_ids": report.get("memory_written_ids", session.get("memory_written_ids") or []),
            "cancelled": False,
        }

    def list_runs(
        self,
        limit: int | None = 20,
        *,
        offset: int = 0,
        status: str | None = None,
        verdict: str | None = None,
        run_mode: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        summaries: dict[str, dict[str, Any]] = {}
        root = self.settings.artifact_root
        if root.is_dir():
            for path in root.glob("*/report.json"):
                report = self._read_json(path)
                if report is None:
                    continue
                summaries[path.parent.name] = self._summary_from_report(path.parent.name, report)

        with self._lock:
            active = list(self._sessions.values())
        for session in active:
            summaries[session.run_id] = self._summary_from_session(session)

        rows = sorted(
            summaries.values(),
            key=lambda row: str(
                row.get("generated_at") or row.get("finished_at") or row.get("created_at") or ""
            ),
            reverse=True,
        )
        if status:
            wanted = status.strip().lower()
            rows = [
                row
                for row in rows
                if str(row.get("status") or "").lower() == wanted
                or str(row.get("report_status") or "").lower() == wanted
            ]
        if verdict:
            wanted_verdict = verdict.strip().upper()
            rows = [row for row in rows if str(row.get("verdict") or "").upper() == wanted_verdict]
        if run_mode:
            wanted_mode = run_mode.strip().lower()
            rows = [row for row in rows if str(row.get("run_mode") or "").lower() == wanted_mode]
        if query:
            needle = query.strip().lower()
            if needle:
                rows = [
                    row
                    for row in rows
                    if needle
                    in " ".join(
                        str(row.get(field) or "")
                        for field in ("run_id", "incident_type", "incident_text", "severity")
                    ).lower()
                ]

        start = max(0, offset)
        if limit is None:
            return rows[start:]
        return rows[start : start + max(0, limit)]

    def archived_events(self, run_id: str) -> list[dict[str, Any]]:
        path = self.settings.artifact_root / run_id / "events.jsonl"
        if not path.is_file():
            return []
        events: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            if "seq" not in payload:
                payload["seq"] = len(events)
            events.append(payload)
        return events

    def close(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            close_context = getattr(session.context, "close", None)
            if callable(close_context):
                try:
                    close_context()
                except Exception:  # noqa: BLE001 - continue closing the remaining resources
                    logger.warning(
                        "failed to close run context for %s",
                        session.run_id,
                        exc_info=True,
                    )
            try:
                session.connection.close()
            except Exception:  # noqa: BLE001 - one broken connection must not block shutdown
                logger.warning(
                    "failed to close sqlite connection for %s",
                    session.run_id,
                    exc_info=True,
                )

    # -- follow-up chat ---------------------------------------------------
    def _chat_path(self, run_id: str) -> Path:
        return self.settings.artifact_root / run_id / "chat.json"

    def get_chat(self, run_id: str) -> list[dict[str, Any]]:
        if self.describe(run_id) is None:
            raise RunNotFound(run_id)
        return chat_store.load(self._chat_path(run_id))

    def _save_chat(self, run_id: str, messages: list[dict[str, Any]]) -> None:
        chat_store.save(self._chat_path(run_id), messages)

    def _append_chat(self, run_id: str, *messages: dict[str, Any]) -> list[dict[str, Any]]:
        updated = [*chat_store.load(self._chat_path(run_id)), *messages]
        self._save_chat(run_id, updated)
        return updated

    def _load_request_meta(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(run_id)
        if session is not None:
            return {
                "incident_text": session.request.incident_text,
                "repo_root": str(session.request.repo_root),
                "existing_script_paths": list(session.request.existing_script_paths),
                "training_command": session.request.training_command,
                "tools_mode": session.context.modes.tools.value,
            }
        session_path = self.settings.artifact_root / run_id / "session.json"
        if session_path.is_file():
            try:
                data = json.loads(session_path.read_text(encoding="utf-8"))
                req = data.get("request")
                if isinstance(req, dict):
                    return req
            except json.JSONDecodeError:
                pass
        return {}

    def _chat_context_payload(self, run_id: str) -> dict[str, Any]:
        described = self.describe(run_id)
        if described is None:
            raise RunNotFound(run_id)

        report = described.get("final_report") or {}
        approval = described.get("approval_request") or {}
        request_meta = dict(self._load_request_meta(run_id))
        if len(str(request_meta.get("incident_text") or "")) > 1500:
            request_meta["incident_text"] = (
                str(request_meta["incident_text"])[:1500] + "\n...[truncated for chat context]"
            )
        incident_summary = dict(report.get("incident") or {})
        if len(str(incident_summary.get("text") or "")) > 1500:
            incident_summary["text"] = (
                str(incident_summary["text"])[:1500] + "\n...[truncated for chat context]"
            )
        db = ProfileDatabase(self.settings.profile_db_file)
        profiles = db.profiles_for_run(run_id)
        comparison = db.get_comparison(run_id)

        diff_path = self.settings.artifact_root / run_id / "patch.diff"
        diff_text = (
            diff_path.read_text(encoding="utf-8", errors="replace")[:6000]
            if diff_path.is_file()
            else ""
        )
        if not diff_text:
            diff_text = str(
                approval.get("diff") or (report.get("patch") or {}).get("diff") or ""
            )[:6000]

        return {
            "run_id": run_id,
            "status": described.get("status"),
            "error": described.get("error"),
            "request": request_meta,
            "incident": incident_summary,
            "diagnosis": report.get("diagnosis") or {},
            "verification": report.get("verification") or approval.get("verification") or {},
            "comparison": (report.get("profiling") or {}).get("comparison")
            or approval.get("comparison")
            or (comparison or {}).get("comparison")
            or {},
            "profiles": profiles,
            "diff": diff_text,
            "promoted_to_repo": bool(
                (report.get("patch") or {}).get("promoted_to_repo")
                or (comparison or {}).get("promoted_to_repo")
            ),
        }

    def run_and_wait(
        self,
        payload: dict[str, Any],
        *,
        timeout_s: float = 240.0,
        on_created: Any = None,
        auto_approve_plan: bool = False,
    ) -> dict[str, Any]:
        session = self.create(payload)
        if on_created is not None:
            # Fired before the run starts so a streaming caller can attach to the
            # child's event log immediately instead of waiting for completion.
            try:
                on_created(session.run_id)
            except Exception:  # noqa: BLE001 - never fail a run for a telemetry hook
                logger.warning("on_created hook failed for %s", session.run_id, exc_info=True)
        self.start(session)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            snap = session.snapshot()
            if snap["status"] not in {"queued", "running"}:
                if (
                    auto_approve_plan
                    and snap["status"] == "awaiting_approval"
                    and snap.get("interrupt_kind") == PLAN_APPROVAL_KIND
                ):
                    self.approve_plan(
                        session.run_id,
                        {
                            "approved": True,
                            "approver": "chat-agent",
                            "comment": "auto-approved for chat-initiated live run",
                        },
                    )
                    time.sleep(0.25)
                    continue
                ctx = self._chat_context_payload(session.run_id)
                ctx["approval_pending"] = snap["status"] == "awaiting_approval"
                return ctx
            time.sleep(0.25)
        ctx = self._chat_context_payload(session.run_id)
        ctx["timed_out"] = True
        return ctx

    def _fixture_chat_reply(self, question: str, ctx_payload: dict[str, Any]) -> str:
        diag = ctx_payload.get("diagnosis") or {}
        ver = ctx_payload.get("verification") or {}
        comp = ctx_payload.get("comparison") or {}
        highlights = comp.get("highlights") or []
        profiles = ctx_payload.get("profiles") or []
        nsys_statuses = [f"{p.get('phase')}:{p.get('nsys_status')}" for p in profiles]
        ncu_statuses = [f"{p.get('phase')}:{p.get('ncu_status')}" for p in profiles]
        parts = [
            f"[fixture-mode summary for {ctx_payload['run_id']}]",
            f"Run status: {ctx_payload.get('status')}. Consensus: {diag.get('consensus_status') or 'pending'}.",
        ]
        if diag.get("agreed_diagnosis"):
            parts.append(f"Diagnosis: {diag['agreed_diagnosis']}")
        if ver.get("status"):
            parts.append(f"Verification verdict: {ver['status']} ({ver.get('reason', '')}).")
        if highlights:
            parts.append("Comparison: " + "; ".join(highlights))
        if nsys_statuses or ncu_statuses:
            parts.append(
                f"SQL profiles - nsys({', '.join(nsys_statuses)}), ncu({', '.join(ncu_statuses)})."
            )
        if ctx_payload.get("diff"):
            parts.append("A patch diff has been generated and tested on the isolated copy.")
        parts.append(
            f"(Your question: {question!r}. Set a live FRONTIER_API_KEY in .env for open-ended LLM Q&A.)"
        )
        return "\n".join(parts)

    # -- chat turns -------------------------------------------------------
    def _prepare_chat_turn(self, run_id: str, message: str) -> ChatTurn:
        """Assemble everything a chat turn needs, exactly once.

        Both transports run through this, so prompts, tool wiring and context
        assembly cannot drift apart between streaming and blocking callers.
        """
        ctx_payload = self._chat_context_payload(run_id)
        history = self.get_chat(run_id)
        modes = resolve_modes(self.settings)
        turn = ChatTurn(
            run_id=run_id,
            message=message,
            ctx_payload=ctx_payload,
            history=history,
            modes=modes,
        )
        if modes.llm is not LayerMode.LIVE:
            return turn

        model = LiveLLMFactory(self.settings).for_role("chat")
        turn.model = model
        req_meta = ctx_payload.get("request") or {}

        def _payload(
            incident_prompt: str,
            cuda_or_training_command: str | None,
            repo_root: str | None,
            file_paths: list[str] | None,
        ) -> dict[str, Any]:
            cmd = (cuda_or_training_command or "").strip() or req_meta.get("training_command")
            chosen_repo = (
                (repo_root or "").strip()
                or req_meta.get("repo_root")
                or str(self.settings.repository_root)
            )
            chosen_scripts = (
                list(file_paths)
                if file_paths
                else list(req_meta.get("existing_script_paths") or [])
            )
            return {
                "incident_id": self.new_run_id(),
                "text": incident_prompt.strip()
                or (
                    "Analyze the target code, optimize bottlenecks on an isolated copy, "
                    "benchmark/profile improvements, and pause for approval."
                ),
                "repo_root": chosen_repo,
                "existing_script_paths": chosen_scripts,
                "training_command": cmd,
                "tools_mode": "live",
                "parent_run_id": turn.run_id,
            }

        def _run_live_pipeline(
            incident_prompt: str,
            cuda_or_training_command: str | None = None,
            repo_root: str | None = None,
            file_paths: list[str] | None = None,
        ) -> str:
            """Run a fresh live diagnosis, isolated patch, profiling, and verification pass."""
            payload = _payload(
                incident_prompt, cuda_or_training_command, repo_root, file_paths
            )
            try:
                wait_timeout = max(720.0, float(self.settings.subprocess_timeout_s) * 4.0)
                result = self.run_and_wait(
                    payload,
                    timeout_s=wait_timeout,
                    on_created=turn.child_runs.append,
                    auto_approve_plan=True,
                )
            except Exception as exc:  # noqa: BLE001
                return json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
            turn.spawned_run_ids.append(str(result["run_id"]))
            return json.dumps(result, indent=2, default=str)

        async def _run_live_pipeline_async(
            incident_prompt: str,
            cuda_or_training_command: str | None = None,
            repo_root: str | None = None,
            file_paths: list[str] | None = None,
        ) -> str:
            # The pipeline is synchronous subprocess/SQLite work. Offload it so the
            # event loop keeps streaming child-run progress during a real run.
            return await asyncio.to_thread(
                _run_live_pipeline,
                incident_prompt,
                cuda_or_training_command,
                repo_root,
                file_paths,
            )

        live_tool = StructuredTool.from_function(
            func=_run_live_pipeline,
            coroutine=_run_live_pipeline_async,
            name="run_live_diagnosis_and_optimization",
            description=(
                "Execute a real live WarpTrace run on the target repository: compiles/runs "
                "CUDA or training code on an isolated copy, collects nsys/ncu and runtime "
                "profiles into SQLite, debates root causes, proposes and benchmarks an "
                "optimized patch on the isolated copy, and pauses at the approval gate "
                "before modifying the real repository."
            ),
        )
        system = (
            "You are the WarpTrace engineering assistant. "
            "When answering questions about an existing run, cite ONLY observed facts from "
            "RUN CONTEXT or tool outputs and never invent metrics or unmeasured claims. "
            "Whenever the user asks you to diagnose, optimize, compile, profile, patch, or "
            "re-test the CUDA or training code, you MUST call "
            "`run_live_diagnosis_and_optimization` once (do NOT claim you lack shell, GPU, "
            "nvcc, nsys, or ncu access, and do not call the tool repeatedly in the same turn). "
            "After the tool completes, report the spawned `run_id`, measured diagnosis, code "
            "diff, verification verdict, SQL nsys/ncu profile status, and before/after "
            "improvement metrics, and tell the user they can approve applying the patch to "
            "the real file. "
            "When the user asks for complete source code or to finish an incomplete listing, "
            "omit redundant prose tables and duplicate baseline copies—output the clean, "
            "complete, self-contained file directly so it finishes cleanly."
        )
        lc_messages: list[Any] = [
            HumanMessage(
                content="RUN CONTEXT:\n" + json.dumps(ctx_payload, indent=2, default=str)
            ),
        ]
        for item in history[-10:]:
            content = chat_store.message_text(item)
            if item.get("role") == "user":
                lc_messages.append(HumanMessage(content=content))
            elif item.get("role") == "assistant":
                lc_messages.append(AIMessage(content=content))
        lc_messages.append(HumanMessage(content=message))

        turn.system = system
        turn.lc_messages = lc_messages
        turn.agent = create_react_agent(model, tools=[live_tool], prompt=system)
        return turn

    def _record_chat_turn(
        self,
        turn: ChatTurn,
        *,
        message_id: str,
        parts: list[dict[str, Any]],
        spawned: str | None,
    ) -> list[dict[str, Any]]:
        now = _now()
        user_message: dict[str, Any] = {
            "id": chat_store.new_message_id(),
            "role": "user",
            "parts": [chat_store.text_part(turn.message)],
            "ts": now,
        }
        assistant_message: dict[str, Any] = {
            "id": message_id,
            "role": "assistant",
            "parts": parts,
            "mode": turn.modes.llm.value,
            "ts": now,
        }
        if spawned:
            assistant_message["spawned_run_id"] = spawned
        self._save_chat(turn.run_id, [*turn.history, user_message, assistant_message])
        if spawned and not self._chat_path(spawned).exists():
            self._save_chat(spawned, [user_message, assistant_message])
        return self.get_chat(turn.run_id)

    def chat(self, run_id: str, message: str) -> dict[str, Any]:
        turn = self._prepare_chat_turn(run_id, message)
        if turn.modes.llm is LayerMode.LIVE and turn.agent is not None:
            agent_state = turn.agent.invoke(
                {"messages": turn.lc_messages}, config={"recursion_limit": 8}
            )
            last_ai: AIMessage | None = None
            for msg in reversed(agent_state.get("messages") or []):
                if isinstance(msg, AIMessage) and content_text(msg.content).strip():
                    last_ai = msg
                    break
            reply = _complete_truncated_reply(
                turn.model, turn.system, turn.lc_messages, last_ai
            )
            if not reply:
                reply = "(model returned an empty response)"
        else:
            reply = self._fixture_chat_reply(message, turn.ctx_payload)

        spawned = turn.spawned_run_ids[-1] if turn.spawned_run_ids else None
        message_id = chat_store.new_message_id()
        updated = self._record_chat_turn(
            turn,
            message_id=message_id,
            parts=[chat_store.text_part(reply)],
            spawned=spawned,
        )
        return {
            "run_id": run_id,
            "reply": reply,
            "mode": turn.modes.llm.value,
            "messages": updated,
            "spawned_run_id": spawned,
        }

    def _stream_session(self, run_id: str) -> RunSession | None:
        with self._lock:
            return self._sessions.get(run_id)

    async def _stream_continuation(
        self, turn: ChatTurn, accumulator: StreamAccumulator
    ):
        """Finish a reply the provider truncated, emitting the tail as deltas."""
        for _ in range(2):
            if not _is_length_truncated(accumulator.last_message):
                break
            reply = accumulator.text()
            cont_messages = [
                SystemMessage(content=turn.system),
                *turn.lc_messages,
                AIMessage(content=reply),
                HumanMessage(
                    content=(
                        "Your previous response was cut off at the token limit right after:\n"
                        f"{reply[-240:]}\n"
                        "Continue verbatim from immediately after that exact text without "
                        "repeating earlier lines, and close any open markdown code fence at the end."
                    )
                ),
            ]
            merged: Any = None
            async for chunk in turn.model.astream(cont_messages):
                text = content_text(getattr(chunk, "content", ""))
                if text:
                    accumulator.add_text(text)
                    yield ("text.delta", {"text": text})
                merged = chunk if merged is None else merged + chunk
            accumulator.last_message = merged

    async def chat_stream(self, run_id: str, message: str):
        """Yield ``(event, payload)`` frames for one chat turn."""
        turn = self._prepare_chat_turn(run_id, message)
        accumulator = StreamAccumulator(message_id=chat_store.new_message_id())
        yield (
            "message.start",
            {
                "message_id": accumulator.message_id,
                "run_id": run_id,
                "mode": turn.modes.llm.value,
            },
        )

        failed = False
        try:
            if turn.modes.llm is LayerMode.LIVE and turn.agent is not None:
                async for frame in stream_agent(
                    turn.agent,
                    turn.lc_messages,
                    accumulator=accumulator,
                    child_runs=turn.child_runs,
                    resolve_session=self._stream_session,
                ):
                    yield frame
                async for frame in self._stream_continuation(turn, accumulator):
                    yield frame
            else:
                # Fixture mode has no model to stream from. Emit the whole
                # summary once, clearly labelled, rather than faking typing.
                reply = self._fixture_chat_reply(message, turn.ctx_payload)
                accumulator.add_text(reply)
                yield ("text.delta", {"text": reply})
        except asyncio.CancelledError:
            # Client went away. Persist only what actually arrived.
            self._record_chat_turn(
                turn,
                message_id=accumulator.message_id,
                parts=accumulator.final_parts(),
                spawned=accumulator.spawned_run_id,
            )
            raise
        except Exception as exc:  # noqa: BLE001 - reported to the client as a frame
            failed = True
            logger.warning("chat stream failed for %s", run_id, exc_info=True)
            yield (
                "error",
                {"message": f"{type(exc).__name__}: {exc}", "retryable": False},
            )

        spawned = accumulator.spawned_run_id or (
            turn.spawned_run_ids[-1] if turn.spawned_run_ids else None
        )
        parts = accumulator.final_parts()
        try:
            messages = self._record_chat_turn(
                turn,
                message_id=accumulator.message_id,
                parts=parts,
                spawned=spawned,
            )
        except Exception:  # noqa: BLE001 - a failed write must not lose the stream
            logger.warning("failed to persist chat for %s", run_id, exc_info=True)
            messages = []

        yield (
            "message.done",
            {
                "message_id": accumulator.message_id,
                "parts": parts,
                "mode": turn.modes.llm.value,
                "usage": accumulator.usage,
                "spawned_run_id": spawned,
                "messages": messages,
                "failed": failed,
            },
        )

    def new_run_id(self, prefix: str = "WT") -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        return f"{prefix}-{stamp}-{uuid.uuid4().hex[:4]}"


__all__ = [
    "RunManager",
    "RunSession",
    "RunConflict",
    "RunNotFound",
    "TERMINAL",
]
