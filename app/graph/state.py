"""Graph state.

Four domains, one schema:

* evidence      — what the engineering tools measured
* specialist    — what the SIE classifier decided
* orchestrator  — what the debate concluded
* verification  — what deterministic Python proved

Reducers matter here. ``append`` is safe only for genuine logs. Anything keyed by
an identity must merge on that key, otherwise three specialists running in the
same superstep would append duplicate logical entries.
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict


def append(left: list[Any] | None, right: list[Any] | None) -> list[Any]:
    return [*(left or []), *(right or [])]


def merge_by_id(
    left: list[dict[str, Any]] | None, right: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for item in left or []:
        key = (
            item.get("evidence_id")
            or item.get("proposal_id")
            or item.get("hypothesis_id")
            or item.get("critique_id")
            or item.get("critique_response_id")
            or str(id(item))
        )
        merged[key] = item
    for item in right or []:
        key = (
            item.get("evidence_id")
            or item.get("proposal_id")
            or item.get("hypothesis_id")
            or item.get("critique_id")
            or item.get("critique_response_id")
            or str(id(item))
        )
        merged[key] = item
    return list(merged.values())


def merge_by_incident(
    left: list[dict[str, Any]] | None, right: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Merge historical views keyed by incident.

    The retrieval branch and the log branch run in parallel and both contribute a
    view of the same historical incident. Merging on the incident ID keeps one
    entry and unions the fields instead of failing the superstep or dropping one
    branch's observations.
    """
    merged: dict[str, dict[str, Any]] = {}
    for item in [*(left or []), *(right or [])]:
        key = str(item.get("incident_id", ""))
        if not key:
            continue
        merged[key] = {**merged.get(key, {}), **item}
    return list(merged.values())


def merge_opinions(
    left: list[dict[str, Any]] | None, right: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Key on (round_number, agent_id).

    A specialist re-running a round replaces its previous opinion rather than
    stacking a second copy of it.
    """
    merged: dict[tuple[int, str], dict[str, Any]] = {}
    for opinion in left or []:
        merged[(int(opinion.get("round_number", 0)), str(opinion.get("agent_id", "")))] = opinion
    for opinion in right or []:
        merged[(int(opinion.get("round_number", 0)), str(opinion.get("agent_id", "")))] = opinion
    return list(merged.values())


def merge_unique(left: list[Any] | None, right: list[Any] | None) -> list[Any]:
    """Order-preserving union (parallel specialists report overlapping IDs)."""
    merged: list[Any] = []
    for item in [*(left or []), *(right or [])]:
        if item not in merged:
            merged.append(item)
    return merged


class WarpTraceState(TypedDict, total=False):
    # --- identity --------------------------------------------------------
    run_id: str
    run_mode: str
    run_status: str
    current_node: str

    # --- input -----------------------------------------------------------
    incident_text: str
    repo_root: str
    existing_script_paths: list[str]
    base_sha: str | None
    target_sha: str | None
    training_command: str | None
    log_path: str | None

    # --- N01 -------------------------------------------------------------
    input_validation: dict[str, Any]
    repo_metadata: dict[str, Any]
    # Change_Map for code-related requests (None otherwise); read by the
    # planner and the Context_Builder.
    change_map: dict[str, Any] | None
    # Memory entry IDs the Context_Builder actually put into a prompt.
    context_included_memory_ids: Annotated[list[str], merge_unique]

    # --- N02–N05 ---------------------------------------------------------
    incident_text_sanitized: str
    sanitized_log_ref: str | None
    redaction_summary: dict[str, Any]
    extracted_fields: dict[str, Any]
    incident_metadata: dict[str, Any]
    specialist_decision: dict[str, Any]
    routing_decision: dict[str, Any]

    # --- N06–N10 ---------------------------------------------------------
    historical_matches: list[dict[str, Any]]
    reproduction_result: dict[str, Any]
    gpu_observations: list[dict[str, Any]]
    training_observations: list[dict[str, Any]]
    code_context: dict[str, Any]
    suspect_commits: list[dict[str, Any]]
    current_nsight: dict[str, Any]
    current_profile_id: str | None
    historical_profile_runs: list[dict[str, Any]]

    # --- Log intelligence (append-only extension) ------------------------
    log_dir: str | None
    historical_log_dir: str | None
    current_run_log_files: list[dict[str, Any]]
    historical_run_log_files: list[dict[str, Any]]
    log_bursts: list[dict[str, Any]]
    burst_metadata: dict[str, Any]
    log_fetch_errors: Annotated[list[dict[str, Any]], append]
    log_groups: list[dict[str, Any]]
    group_statistics: dict[str, Any]
    novel_log_groups: list[dict[str, Any]]
    recurring_log_groups: list[dict[str, Any]]
    group_template_hashes: list[str]
    log_group_extractions: list[dict[str, Any]]
    log_artifacts: dict[str, Any]

    # --- Historical incident intelligence (append-only extension) ---------
    historical_run_matches: list[dict[str, Any]]
    historical_log_groups: Annotated[list[dict[str, Any]], merge_by_incident]
    historical_metric_comparison: dict[str, Any]
    historical_verified_fixes: list[dict[str, Any]]
    historical_retrieval_scores: dict[str, Any]

    # --- N11 debate ------------------------------------------------------
    active_role: str | None
    opinions: Annotated[list[dict[str, Any]], merge_opinions]
    critiques: Annotated[list[dict[str, Any]], merge_by_id]
    critique_responses: Annotated[list[dict[str, Any]], merge_by_id]
    debate_round: int
    debate_exit_reason: str | None
    tool_proposals: Annotated[list[dict[str, Any]], merge_by_id]
    consensus_status: str | None
    consensus_plan: dict[str, Any] | None
    dissent: list[dict[str, Any]]
    investigation_experiments: list[dict[str, Any]]
    forged_tools: list[str]

    # --- Toolforge (N11a) -------------------------------------------------
    toolforge: dict[str, Any]
    toolforge_result: dict[str, Any]

    # --- N12–N18 ---------------------------------------------------------
    recommendations: list[dict[str, Any]]
    repair_decision: str
    candidate_patch: dict[str, Any] | None
    candidate_sha256: str | None
    candidate_repo_snapshot: dict[str, Any] | None
    patch_rationale: str | None
    patch_validation: dict[str, Any]
    patch_lifecycle_state: str | None
    approval_status: str | None
    approval_request: dict[str, Any] | None
    worktree_id: str | None
    applied_patch_ref: str | None
    verification_result: dict[str, Any] | None
    patched_nsight: dict[str, Any]
    patched_profile_id: str | None
    profile_comparison: dict[str, Any]
    promotion_result: dict[str, Any] | None
    promotion_validation: dict[str, Any] | None
    promoted_to_repo: bool | None
    retry_decision: str | None
    retry_context: dict[str, Any] | None
    repair_attempt: int
    final_report: dict[str, Any] | None

    # --- Adaptive planner / delegation / learning (all optional) ----------
    plan: dict[str, Any] | None
    plan_edits: list[Any]
    plan_revisions: list[dict[str, Any]]
    run_type: str | None
    replan_reason: str | None
    plan_approval_status: str | None
    agents: list[dict[str, Any]]
    agent_aggregate: dict[str, Any] | None
    hypotheses: list[dict[str, Any]]
    memory_written_ids: list[str]

    # --- cross-cutting ---------------------------------------------------
    evidence_refs: Annotated[list[dict[str, Any]], merge_by_id]
    tool_events: Annotated[list[dict[str, Any]], append]
    errors: Annotated[list[dict[str, Any]], append]
