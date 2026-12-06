"""N18 — compose the final report.

The report is deterministic. The model's contribution was the debate and the
patch; the verdict, the gate table and the evidence index are rendered from state
so they cannot drift from what actually happened.

Two representations are written:

* ``report.json`` — the machine contract, unchanged in shape and extended with
  ``log_intelligence`` and ``historical_intelligence`` sections;
* ``report.md`` — an evidence-linked narrative for humans.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.logs.index import HistoricalIndex
from app.reporting.markdown import render_markdown


def _run_status(state: WarpTraceState) -> str:
    if state.get("plan_approval_status") == "REJECTED":
        return "plan_rejected"
    verification = state.get("verification_result") or {}
    if verification.get("status") == "INCONCLUSIVE":
        return "inconclusive"
    lifecycle = state.get("patch_lifecycle_state")
    if lifecycle == "PROMOTED":
        return "completed"
    if lifecycle == "PROMOTION_FAILED":
        return "promotion_failed"
    if state.get("approval_status") == "REJECTED":
        return "rejected"
    if state.get("repair_decision") == "NEEDS_HUMAN":
        return "needs_human"
    verification = state.get("verification_result") or {}
    status = verification.get("status")
    if status == "PASS":
        return "completed" if state.get("promoted_to_repo") else "verification_passed"
    if status == "INCONCLUSIVE":
        return "inconclusive"
    if status == "REJECT":
        return "rejected"
    if state.get("approval_status") == "NO_PATCH":
        return "recommendation_only"
    return "completed"


def _current_metrics(state: WarpTraceState) -> dict[str, Any]:
    metrics = (state.get("reproduction_result") or {}).get("metrics") or {}
    result: dict[str, Any] = {}
    for key in ("samples_per_second", "peak_vram_mb", "val_loss", "val_accuracy"):
        value = metrics.get(key)
        if isinstance(value, int | float):
            result[key] = float(value)
    loss = metrics.get("loss")
    if isinstance(loss, list) and loss and isinstance(loss[-1], int | float):
        result["final_loss"] = float(loss[-1])
    return result


def _record_verified_fix(ctx: RunContext, state: WarpTraceState) -> dict[str, Any] | None:
    verification = state.get("verification_result") or {}
    if (
        verification.get("status") != "PASS"
        or not state.get("applied_patch_ref")
        or not state.get("promoted_to_repo")
    ):
        return None

    plan = state.get("consensus_plan") or {}
    patch = state.get("candidate_patch") or {}
    decision = state.get("specialist_decision") or {}
    fields = state.get("extracted_fields") or {}
    incident_text = state.get("incident_text_sanitized") or state.get("incident_text") or ""
    fix = str(patch.get("diff") or "")
    if not fix:
        recommendations = state.get("recommendations") or []
        fix = "\n".join(str(item.get("finding", "")) for item in recommendations)
    if not fix.strip():
        return None

    index = HistoricalIndex(
        ctx.settings.history_index_db,
        ctx.settings.fixture_root / "history" / "incidents.json",
        ctx.settings.historical_logs_root,
    )
    try:
        vector = ctx.sie.encode(
            ctx.settings.sie_model_embedding,
            [{"id": ctx.run_id, "text": incident_text}],
        )[0]
        recorded = index.record_verified_fix(
            incident_id=ctx.run_id,
            title=f"{decision.get('incident_type', 'INCIDENT')}: {plan.get('agreed_diagnosis') or ctx.run_id}",
            summary=plan.get("agreed_diagnosis") or "verified repair recorded from a completed run",
            root_cause=plan.get("agreed_diagnosis") or "",
            fix=fix,
            metrics=_current_metrics(state),
            tags=[
                str(decision.get("incident_type", "")),
                *[str(value) for value in (fields.get("components") or [])],
                *[str(value) for value in (fields.get("config_keys") or [])],
            ],
            groups=state.get("log_groups") or [],
            vector=vector,
            embedding_model=ctx.settings.sie_model_embedding,
        )
    except Exception as exc:  # noqa: BLE001 - write-back must not break reporting
        ctx.emit("final_report", f"verified-fix write-back failed: {type(exc).__name__}")
        return {"recorded": False, "error": str(exc)}

    if recorded:
        ctx.emit("final_report", "verified fix recorded in the historical index", run_id=ctx.run_id)
    return {"recorded": bool(recorded)}


def final_report(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    plan = state.get("consensus_plan") or {}
    verification = state.get("verification_result") or {}
    patch = state.get("candidate_patch") or {}
    decision = state.get("specialist_decision") or {}
    log_stats = state.get("group_statistics") or {}
    log_groups = state.get("log_groups") or []
    historical = state.get("historical_matches") or []

    writeback = _record_verified_fix(ctx, state)
    evidence = ctx.ledger.all()

    claims = []
    if plan.get("agreed_diagnosis"):
        claims.append(
            {
                "claim": plan["agreed_diagnosis"],
                "evidence_ids": plan.get("supporting_evidence_ids", []),
                "supported": bool(plan.get("supporting_evidence_ids")),
            }
        )
    for gate in verification.get("gates", []):
        claims.append(
            {
                "claim": f"{gate['gate']} gate {'passed' if gate['passed'] else 'failed'}: {gate.get('detail', '')}",
                "evidence_ids": [
                    item["evidence_id"] for item in evidence if item.get("key") == f"verify.{gate['gate']}"
                ],
                "supported": True,
            }
        )
    if log_stats.get("provided"):
        claims.append(
            {
                "claim": (
                    f"{log_stats.get('group_count', 0)} log template group(s): "
                    f"{log_stats.get('novel_group_count', 0)} novel, "
                    f"{log_stats.get('recurring_group_count', 0)} recurring"
                ),
                "evidence_ids": [
                    item["evidence_id"]
                    for item in evidence
                    if item.get("key") in {"log.groups", "log.history"}
                ],
                "supported": bool(log_groups),
            }
        )
    if historical:
        claims.append(
            {
                "claim": (
                    "historical precedent: "
                    + ", ".join(str(item.get("incident_id")) for item in historical[:3])
                ),
                "evidence_ids": [
                    item["evidence_id"]
                    for item in evidence
                    if item.get("key") == "history.match"
                ],
                "supported": True,
            }
        )

    metrics = {
        "metrics": ctx.metrics.snapshot(),
        "budgets": ctx.budgets.snapshot(),
    }
    metrics_artifact = ctx.artifacts.write_json(ctx.run_id, "metrics.json", metrics)

    log_artifact = (state.get("log_artifacts") or {}).get("analysis")
    report = {
        "run_id": ctx.run_id,
        "run_mode": ctx.modes.run_mode,
        "layer_modes": ctx.modes.as_dict(),
        "status": _run_status(state),
        "incident": {
            "text": state.get("incident_text", ""),
            "repository": state.get("repo_root"),
            "base_sha": state.get("base_sha"),
            "target_sha": state.get("target_sha"),
            "type": decision.get("incident_type"),
            "severity": decision.get("severity"),
            "confidence": decision.get("confidence"),
        },
        "diagnosis": {
            "consensus_status": plan.get("status"),
            "root_cause_hypothesis_id": plan.get("root_cause_hypothesis_id"),
            "agreed_diagnosis": plan.get("agreed_diagnosis"),
            "rationale": plan.get("rationale"),
            "dissent": plan.get("dissent", []),
            "missing_evidence": plan.get("missing_evidence", []),
            "next_action": plan.get("next_action"),
        },
        "hypotheses": [
            hypothesis
            for opinion in state.get("opinions", [])
            for hypothesis in opinion.get("hypotheses", [])
        ],
        "experiments": state.get("investigation_experiments", []),
        "log_intelligence": {
            "provided": bool(log_stats.get("provided")),
            "files": state.get("current_run_log_files", []),
            "burst_metadata": state.get("burst_metadata", {}),
            "group_statistics": log_stats,
            "groups": log_groups[:25],
            "novel_groups": state.get("novel_log_groups", [])[:10],
            "recurring_groups": state.get("recurring_log_groups", [])[:10],
            "extractions": state.get("log_group_extractions", []),
            "historical_log_groups": state.get("historical_log_groups", [])[:10],
            "artifacts": state.get("log_artifacts", {}),
            "artifact": log_artifact,
            "errors": state.get("log_fetch_errors", []),
        },
        "historical_intelligence": {
            "matches": historical,
            "structural": state.get("historical_log_groups", []),
            "metric_comparison": state.get("historical_metric_comparison", {}),
            "verified_fixes": state.get("historical_verified_fixes", []),
            "retrieval_scores": state.get("historical_retrieval_scores", {}),
            "writeback": writeback,
        },
        "patch": {
            "proposed": bool(patch.get("diff")),
            "changed_existing_files": patch.get("changed_existing_files", []),
            "rationale": state.get("patch_rationale"),
            "diff": patch.get("diff", ""),
            "candidate_sha256": state.get("candidate_sha256"),
            "applied": bool(state.get("applied_patch_ref")),
            "worktree": state.get("worktree_id"),
            "diff_artifact": state.get("applied_patch_ref"),
            "approval": state.get("approval_status"),
            "lifecycle_state": state.get("patch_lifecycle_state"),
            "promoted": bool(state.get("promoted_to_repo")),
            "promotion": state.get("promotion_result")
            or {"status": "not_attempted"},
            "validation": state.get("patch_validation", {}),
            "promoted_to_repo": bool(state.get("promoted_to_repo")),
        },
        "profiling": {
            "current_profile_id": state.get("current_profile_id"),
            "patched_profile_id": state.get("patched_profile_id"),
            "current_nsight": state.get("current_nsight", {}),
            "patched_nsight": state.get("patched_nsight", {}),
            "comparison": state.get("profile_comparison", {}),
            "historical_profile_runs": state.get("historical_profile_runs", []),
        },
        "verification": verification,
        "recommendations": state.get("recommendations", []),
        "metrics": metrics,
        "metrics_artifact": metrics_artifact,
        "claims": claims,
        "evidence": [
            {
                "evidence_id": item["evidence_id"],
                "key": item.get("key"),
                "source": item["source"],
                "source_mode": item["source_mode"],
                "kind": item["kind"],
                "weight": item["weight"],
                "trusted": item["trusted"],
                "summary": item["summary"],
                "artifact_path": item.get("artifact_path"),
            }
            for item in evidence
        ],
        "errors": state.get("errors", []),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    report.update(_adaptive_sections(ctx, state))

    memory_written_ids: list[str] = []
    try:
        from app.memory.learning import promote

        memory_written_ids = [entry.id for entry in promote(ctx, report) if entry.id]
    except Exception as exc:  # noqa: BLE001 - learning never fails the report
        ctx.emit("final_report", f"learning loop skipped: {type(exc).__name__}")
    record = ctx.memory_influence
    report["memory_written_ids"] = record.written_ids if record is not None else memory_written_ids
    report["memory_influence"] = record.as_dict() if record is not None else None
    if memory_written_ids:
        ctx.emit(
            "final_report",
            f"{len(memory_written_ids)} memory entr(ies) learned from this run",
            kind="memory_written",
            memory_written_ids=memory_written_ids,
        )

    artifact = ctx.artifacts.write_json(ctx.run_id, "report.json", report)
    report["artifact_path"] = artifact
    markdown = render_markdown(report)
    markdown_artifact = ctx.artifacts.write_text(ctx.run_id, "report.md", markdown)
    report["markdown_artifact"] = markdown_artifact
    # Re-write so the JSON on disk also points at its Markdown sibling.
    artifact = ctx.artifacts.write_json(ctx.run_id, "report.json", report)
    report["artifact_path"] = artifact

    ctx.emit(
        "final_report",
        f"report complete: {report['status']} ({report['run_mode']} mode)",
        status=report["status"],
        artifact=artifact,
        markdown=markdown_artifact,
    )
    return {
        "final_report": report,
        "run_status": report["status"],
        "memory_written_ids": list(report.get("memory_written_ids") or []),
        "current_node": "final_report",
    }


def _adaptive_sections(ctx: RunContext, state: WarpTraceState) -> dict[str, Any]:
    """Additive report fields: plan, sub-agents, hypothesis ledger, memory use."""
    ledger = getattr(ctx, "hypothesis_ledger", None)
    return {
        "plan": state.get("plan"),
        "plan_edits": state.get("plan_edits") or [],
        "plan_revisions": state.get("plan_revisions") or [],
        "run_type": state.get("run_type"),
        "agents": state.get("agents") or list(getattr(ctx, "agents", []) or []),
        "agent_aggregate": state.get("agent_aggregate"),
        # ``hypotheses`` above keeps the specialists' debate hypotheses; the
        # ledger records the proposed/confirmed/failed/unresolved lifecycle.
        "hypothesis_ledger": ledger.as_list() if ledger is not None else (state.get("hypotheses") or []),
        "memory_included_ids": list(getattr(ctx, "context_included_memory_ids", []) or []),
    }


__all__ = ["final_report"]
