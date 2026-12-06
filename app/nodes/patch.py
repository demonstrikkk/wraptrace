"""N13 — author a minimal patch to existing files.

The model writes the diff. Python validates it before it can reach a worktree:
existing files only, inside the repository, no creation, deletion or rename.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from app.evidence.patch_lifecycle import PatchLifecycleStore
from app.graph.artifacts import candidate_key
from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.models.schemas import PatchProposal
from app.nodes.debate.parsing import OutputParseError, content_text, parse_model
from app.nodes.debate.turns import PatchTurn
from app.prompts import PATCH_AUTHOR_SYSTEM, patch_user
from app.tools.patch_ops import diff_sha256, repository_snapshot
from app.tools.policy import PatchPolicy

log = logging.getLogger(__name__)


def _extract_patch_response_text(response: Any) -> str:
    text = content_text(response.content)
    if text.strip():
        return text
    extra = getattr(response, "additional_kwargs", None) or {}
    reasoning = extra.get("reasoning_content")
    return str(reasoning) if isinstance(reasoning, str) else ""


def _invoke_patch_turn(
    model: Any,
    user_prompt: str,
    *,
    compact_retry_prompt: str | None = None,
    allow_empty_retry: bool = False,
) -> PatchTurn:
    messages = [SystemMessage(content=PATCH_AUTHOR_SYSTEM), HumanMessage(content=user_prompt)]
    response = model.invoke(messages)
    raw = _extract_patch_response_text(response)
    try:
        turn = parse_model(raw, PatchTurn)
    except OutputParseError as exc:
        if compact_retry_prompt:
            retry_messages = [
                SystemMessage(content=PATCH_AUTHOR_SYSTEM),
                HumanMessage(content=compact_retry_prompt),
            ]
        else:
            retry_messages = [
                *messages,
                HumanMessage(
                    content=(
                        f"Your previous response could not be parsed ({exc}). "
                        "Keep reasoning minimal and output ONLY one valid JSON object with keys "
                        '"diff", "changed_existing_files", and "rationale".'
                    )
                ),
            ]
        retry_response = model.invoke(retry_messages)
        turn = parse_model(_extract_patch_response_text(retry_response), PatchTurn)

    if allow_empty_retry and not turn.diff.strip():
        nudge = HumanMessage(
            content=(
                "You returned an empty diff, but consensus chose PROPOSE_PATCH and CURRENT FILE CONTENT "
                "contains the source file(s). Emit a minimal, valid unified diff implementing the consensus "
                "optimization so isolated verification can benchmark it."
            )
        )
        retry_response = model.invoke([*messages, nudge])
        turn = parse_model(_extract_patch_response_text(retry_response), PatchTurn)
    return turn


def patch_proposal(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    plan = state.get("consensus_plan") or {}
    model = ctx.llm.for_role("patch_author")

    user = patch_user(
        state=state,
        consensus=plan,
        observations=ctx.ledger.all(),
    )
    files = (state.get("code_context") or {}).get("files") or {}
    has_files = bool(files)
    should_nudge_empty = plan.get("next_action") == "PROPOSE_PATCH" and has_files
    diagnosis_note = str(plan.get("agreed_diagnosis") or state.get("incident_text") or "")[:800]
    compact_retry = (
        "Keep internal reasoning brief (under 200 words) and output the JSON immediately.\n"
        f"Goal: {diagnosis_note}\n\n"
        f"CURRENT FILE CONTENT:\n{json.dumps(files, indent=2, default=str)}"
        if has_files
        else None
    )

    try:
        turn = _invoke_patch_turn(
            model,
            user,
            compact_retry_prompt=compact_retry,
            allow_empty_retry=should_nudge_empty,
        )
    except Exception as exc:  # noqa: BLE001
        ctx.emit("patch_proposal", f"patch authoring failed: {exc}")
        return {
            "candidate_patch": None,
            "repair_decision": "NEEDS_HUMAN",
            "patch_validation": {"status": "rejected", "reason": str(exc), "attempts": []},
            "errors": [{"node": "patch_proposal", "error": str(exc)}],
            "current_node": "patch_proposal",
        }

    if not turn.diff.strip():
        reason = turn.rationale or "model returned an empty diff"
        ctx.emit("patch_proposal", f"model returned an empty diff: {reason[:160]}")
        return {
            "candidate_patch": None,
            "repair_decision": "RECOMMEND_ONLY",
            "patch_validation": {"status": "empty", "reason": reason, "attempts": []},
            "current_node": "patch_proposal",
        }

    try:
        touched = PatchPolicy(ctx.policy).validate(turn.diff)
    except Exception as exc:  # noqa: BLE001
        ctx.emit("patch_proposal", f"patch rejected by policy: {exc}")
        return {
            "candidate_patch": None,
            "repair_decision": "NEEDS_HUMAN",
            "patch_validation": {"status": "rejected", "reason": str(exc), "attempts": []},
            "errors": [{"node": "patch_proposal", "error": str(exc)}],
            "current_node": "patch_proposal",
        }

    declared = sorted(set(turn.changed_existing_files)) if turn.changed_existing_files else touched
    if declared != touched:
        message = f"declared files {declared} do not match diff files {touched}"
        ctx.emit("patch_proposal", message)
        return {
            "candidate_patch": None,
            "repair_decision": "NEEDS_HUMAN",
            "patch_validation": {"status": "rejected", "reason": message, "attempts": []},
            "errors": [{"node": "patch_proposal", "error": message}],
            "current_node": "patch_proposal",
        }

    diff_ref = ctx.artifacts.write_text(ctx.run_id, "patch.diff", turn.diff)
    proposal = PatchProposal(
        diff=turn.diff,
        changed_existing_files=touched,
        rationale=turn.rationale,
        base_sha=state.get("target_sha") or state.get("base_sha"),
    )
    digest = diff_sha256(turn.diff)
    repo_snapshot = repository_snapshot(ctx.repo_root, touched)
    try:
        lifecycle = PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")
        record = lifecycle.start_candidate(
            ctx.run_id,
            candidate_id=f"{ctx.run_id}:{digest[:16]}",
            candidate_sha256=digest,
            details={
                "diff_ref": diff_ref,
                "changed_existing_files": touched,
                "rationale": turn.rationale,
                "base_sha": state.get("target_sha") or state.get("base_sha"),
                "repo_root": str(ctx.repo_root),
                "repo_snapshot": repo_snapshot,
            },
        )
    except Exception as exc:  # noqa: BLE001 - an untracked patch must not proceed
        message = f"patch lifecycle could not be recorded: {exc}"
        ctx.emit("patch_proposal", message)
        try:
            ctx.artifact_emitter.fail(
                "code_diff",
                candidate_key(digest),
                error=message,
                payload={"files": touched},
            )
        except Exception:  # noqa: BLE001 - artifact emission must never fail the node
            log.exception("failed to emit failed code_diff artifact for run %s", ctx.run_id)
        return {
            "candidate_patch": None,
            "repair_decision": "NEEDS_HUMAN",
            "patch_validation": {"status": "rejected", "reason": message, "attempts": []},
            "errors": [{"node": "patch_proposal", "error": message}],
            "current_node": "patch_proposal",
        }

    proposed_event = ctx.emit(
        "patch_proposal",
        f"patch proposed for {', '.join(touched)}",
        files=touched,
        artifact=diff_ref,
        lifecycle_state=record["state"],
    )
    try:
        ctx.artifact_emitter.complete(
            "code_diff",
            candidate_key(digest),
            {
                "candidate_id": digest,
                "files": touched,
                "diff_ref": diff_ref,
                "lifecycle_state": record["state"],
                "rationale": turn.rationale,
            },
            related_event_ids=[proposed_event["seq"]],
        )
    except Exception:  # noqa: BLE001 - artifact emission must never fail the node
        log.exception("failed to emit completed code_diff artifact for run %s", ctx.run_id)

    return {
        "candidate_patch": proposal.model_dump(),
        "candidate_sha256": digest,
        "candidate_repo_snapshot": repo_snapshot,
        "patch_rationale": turn.rationale,
        "patch_lifecycle_state": record["state"],
        "patch_validation": {
            "status": "policy-passed",
            "files": touched,
            "checks": ["existing-files-only", "no-create", "no-delete", "no-rename"],
            "attempts": [],
        },
        "current_node": "patch_proposal",
    }


__all__ = ["patch_proposal"]
