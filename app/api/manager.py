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
from app.graph.context import RunContext
from app.models.llm_live import LiveLLMFactory
from app.nodes.debate.parsing import content_text
from app.orchestration import OrchestratorRegistry
from app.runtime import RunRequest

logger = logging.getLogger(__name__)

RunStatus = Literal["queued", "running", "awaiting_approval", "completed", "failed"]

TERMINAL: frozenset[str] = frozenset({"completed", "failed"})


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
    error: str | None = None
    created_at: str = field(default_factory=_now)
    finished_at: str | None = None
    lifecycle_store: PatchLifecycleStore | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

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
                "approval_request": self.approval_request,
                "approval_decision": self.approval_decision,
                "final_report": self.final_report,
                "report_status": (self.final_report or {}).get("status"),
                "verification_status": ((self.final_report or {}).get("verification") or {}).get("status"),
                "lifecycle": lifecycle,
                "patch_lifecycle_state": (lifecycle or {}).get("state"),
                "promotion_status": (lifecycle or {}).get("promotion_status"),
                "budgets": self.context.budgets.snapshot(),
                "metrics": self.context.metrics.snapshot(),
            }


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
            session.status = "running"
            session.approval_request = None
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

    def _invoke(self, session: RunSession, graph_input: Any) -> None:
        try:
            result = session.graph.invoke(
                graph_input,
                config=session.config,
                context=session.context,
            )
        except Exception as exc:  # noqa: BLE001 - the session records failure
            session.set_status("failed", error=f"{type(exc).__name__}: {exc}")
            self._persist_session(session)
            return

        if "__interrupt__" in result:
            interrupts = result.get("__interrupt__") or ()
            payload = interrupts[0].value if interrupts else {}
            with session.lock:
                session.approval_request = payload if isinstance(payload, dict) else {}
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

    def _persist_session(self, session: RunSession) -> None:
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
            "approval_request": None,
            "approval_decision": session.get("approval_decision"),
            "final_report": report,
            "verification_status": verification.get("status"),
            "lifecycle": lifecycle,
            "patch_lifecycle_state": (lifecycle or {}).get("state"),
            "promotion_status": (lifecycle or {}).get("promotion_status"),
            "request": request,
            "persisted": True,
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
        path = self._chat_path(run_id)
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        return data if isinstance(data, list) else []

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
        request_meta = self._load_request_meta(run_id)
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
            "incident": report.get("incident") or {},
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

    def run_and_wait(self, payload: dict[str, Any], *, timeout_s: float = 240.0) -> dict[str, Any]:
        session = self.create(payload)
        self.start(session)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            snap = session.snapshot()
            if snap["status"] not in {"queued", "running"}:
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

    def chat(self, run_id: str, message: str) -> dict[str, Any]:
        ctx_payload = self._chat_context_payload(run_id)
        history = self.get_chat(run_id)
        modes = resolve_modes(self.settings)
        spawned_run_ids: list[str] = []

        if modes.llm is LayerMode.LIVE:
            model = LiveLLMFactory(self.settings).for_role("chat")
            req_meta = ctx_payload.get("request") or {}

            def _run_live_pipeline(
                incident_prompt: str,
                cuda_or_training_command: str | None = None,
                repo_root: str | None = None,
                file_paths: list[str] | None = None,
            ) -> str:
                """Run a fresh live diagnosis, isolated patch, profiling, and verification pass."""
                cmd = (cuda_or_training_command or "").strip() or req_meta.get("training_command")
                chosen_repo = (repo_root or "").strip() or req_meta.get("repo_root") or str(self.settings.repository_root)
                chosen_scripts = (
                    list(file_paths)
                    if file_paths
                    else list(req_meta.get("existing_script_paths") or [])
                )
                payload: dict[str, Any] = {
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
                }
                try:
                    result = self.run_and_wait(payload, timeout_s=360.0)
                except Exception as exc:  # noqa: BLE001
                    return json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
                spawned_run_ids.append(str(result["run_id"]))
                return json.dumps(result, indent=2, default=str)

            live_tool = StructuredTool.from_function(
                func=_run_live_pipeline,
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
                HumanMessage(content="RUN CONTEXT:\n" + json.dumps(ctx_payload, indent=2, default=str)),
            ]
            for item in history[-10:]:
                if item.get("role") == "user":
                    lc_messages.append(HumanMessage(content=str(item.get("content", ""))))
                elif item.get("role") == "assistant":
                    lc_messages.append(AIMessage(content=str(item.get("content", ""))))
            lc_messages.append(HumanMessage(content=message))

            agent = create_react_agent(model, tools=[live_tool], prompt=system)
            agent_state = agent.invoke({"messages": lc_messages}, config={"recursion_limit": 8})
            last_ai: AIMessage | None = None
            for msg in reversed(agent_state.get("messages") or []):
                if isinstance(msg, AIMessage) and content_text(msg.content).strip():
                    last_ai = msg
                    break
            reply = _complete_truncated_reply(model, system, lc_messages, last_ai)
            if not reply:
                reply = "(model returned an empty response)"
        else:
            reply = self._fixture_chat_reply(message, ctx_payload)

        now = _now()
        spawned = spawned_run_ids[-1] if spawned_run_ids else None
        assistant_entry: dict[str, Any] = {
            "role": "assistant",
            "content": reply,
            "mode": modes.llm.value,
            "ts": now,
        }
        if spawned:
            assistant_entry["spawned_run_id"] = spawned
        updated = [
            *history,
            {"role": "user", "content": message, "ts": now},
            assistant_entry,
        ]
        chat_path = self._chat_path(run_id)
        chat_path.parent.mkdir(parents=True, exist_ok=True)
        chat_path.write_text(json.dumps(updated, indent=2, default=str), encoding="utf-8")
        if spawned and not self._chat_path(spawned).exists():
            handoff = [
                {"role": "user", "content": message, "ts": now},
                assistant_entry,
            ]
            sp_path = self._chat_path(spawned)
            sp_path.parent.mkdir(parents=True, exist_ok=True)
            sp_path.write_text(json.dumps(handoff, indent=2, default=str), encoding="utf-8")
        return {
            "run_id": run_id,
            "reply": reply,
            "mode": modes.llm.value,
            "messages": updated,
            "spawned_run_id": spawned,
        }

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
