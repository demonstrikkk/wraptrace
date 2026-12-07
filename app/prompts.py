"""Prompt construction.

Two rules shape every prompt here:

1. The model reasons over a *closed catalogue* of observations. It may cite a
   name from that catalogue or nothing. It cannot invent an evidence ID.
2. The model's output is parsed into a schema. Prose that does not parse is a
   failed turn, not a result.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from app.models.schemas import EvidenceItem

ROLE_LABELS = {
    "gpu_specialist": "GPU performance specialist",
    "ml_specialist": "training-dynamics specialist",
    "code_specialist": "source and configuration specialist",
}

ROLE_FOCUS = {
    "gpu_specialist": (
        "You own GPU utilisation, memory, synchronisation and data-loading stalls. "
        "You may not reason about optimiser mathematics or source diffs except as "
        "they explain a hardware-visible stall."
    ),
    "ml_specialist": (
        "You own loss dynamics, gradient health, numerical stability and validation "
        "quality. You may not claim a throughput cause without a throughput "
        "measurement."
    ),
    "code_specialist": (
        "You own configuration, source code and revision history. You may not claim a "
        "runtime cause without a runtime measurement."
    ),
}


def _catalogue(items: list[dict[str, Any]]) -> str:
    if not items:
        return "(no observations have been collected yet)"
    lines = []
    for raw in items:
        item = EvidenceItem.model_validate(raw)
        lines.append(
            f"- {item.key or item.evidence_id} | weight {item.weight} | {item.source_mode} | {item.summary}"
        )
    return "\n".join(lines)


def _log_block(state: Mapping[str, Any]) -> str:
    groups = state.get("log_groups") or []
    stats = state.get("group_statistics") or {}
    if not groups and not stats.get("provided"):
        return json.dumps({"provided": False, "note": "no log corpus was supplied for this run"}, indent=2)

    compact_groups = [
        {
            "group_id": group.get("group_id"),
            "level": group.get("level"),
            "count": group.get("count"),
            "template": group.get("template"),
            "novel": group.get("novel"),
            "recurring": group.get("recurring"),
            "historical_matches": group.get("historical_matches", []),
            "facts": (group.get("extraction") or {}).get("facts", {}),
        }
        for group in groups[:8]
    ]
    return json.dumps(
        {
            "provided": True,
            "statistics": stats,
            "files": [
                {
                    "path": item.get("path"),
                    "lines": item.get("line_count"),
                    "truncated": item.get("truncated"),
                    "redactions": item.get("redactions"),
                }
                for item in (state.get("current_run_log_files") or [])[:8]
            ],
            "top_groups": compact_groups,
            "extraction_modes": sorted(
                {
                    str(item.get("source_mode"))
                    for item in (state.get("log_group_extractions") or [])
                }
            ),
        },
        indent=2,
        default=str,
    )


def _history_block(state: Mapping[str, Any]) -> str:
    matches = state.get("historical_matches") or []
    if not matches:
        return json.dumps({"provided": False, "note": "no historical incident was retrieved"}, indent=2)

    compact = [
        {
            "incident_id": item.get("incident_id"),
            "title": item.get("title"),
            "root_cause": item.get("root_cause"),
            "fix": item.get("fix"),
            "fix_verified": item.get("fix_verified"),
            "score": item.get("score"),
            "structural_overlap": item.get("structural_overlap"),
            "metric_comparison": item.get("metric_comparison"),
        }
        for item in matches[:5]
    ]
    return json.dumps(
        {
            "provided": True,
            "matches": compact,
            "verified_fixes": (state.get("historical_verified_fixes") or [])[:3],
            "note": (
                "A historical fix is precedent, not proof. It has extraction weight and "
                "cannot establish the current root cause without current-run evidence."
            ),
        },
        indent=2,
        default=str,
    )


def _nsight_block(state: Mapping[str, Any]) -> str:
    current = state.get("current_nsight") or {}
    prior = state.get("historical_profile_runs") or []
    return json.dumps(
        {
            "current_profile_id": state.get("current_profile_id"),
            "current_nsight": {
                "nsys": (current.get("nsys") or {}),
                "ncu": (current.get("ncu") or {}),
            },
            "prior_sql_profiles": [
                {
                    "profile_id": item.get("profile_id"),
                    "run_id": item.get("run_id"),
                    "phase": item.get("phase"),
                    "metrics": item.get("metrics"),
                    "nsys_status": item.get("nsys_status"),
                    "ncu_status": item.get("ncu_status"),
                    "created_at": item.get("created_at"),
                }
                for item in prior[:5]
            ],
        },
        indent=2,
        default=str,
    )


def _incident_block(state: Mapping[str, Any]) -> str:
    metadata = state.get("incident_metadata") or {}
    fields = state.get("extracted_fields") or {}
    decision = state.get("specialist_decision") or {}
    return json.dumps(
        {
            "incident_text": state.get("incident_text", ""),
            "repository": state.get("repo_root", ""),
            "base_sha": state.get("base_sha"),
            "target_sha": state.get("target_sha"),
            "training_command": state.get("training_command"),
            "extracted_fields": fields,
            "classifier": {
                "incident_type": decision.get("incident_type"),
                "confidence": decision.get("confidence"),
                "severity": decision.get("severity"),
                "suspected_categories": decision.get("suspected_categories", []),
            },
            "known_metrics": metadata.get("metrics", {}),
        },
        indent=2,
        default=str,
    )


SPECIALIST_SYSTEM = """You are the {label} on a GPU/training incident investigation team.

{role_focus}

Operating rules:
- Investigate before concluding. Use the provided tools when a measurement is missing.
- You have a closed catalogue of observations. Cite observations by their exact name.
  Never invent a name, an evidence ID, a measurement or a file path.
- A claim with no cited observation is an assertion. You may state it, but set
  confidence at or below 0.3 and mark it as needing evidence.
- Do not propose patches. Do not modify files. Do not run destructive commands.
- Distinguish correlation from cause. State what would falsify your hypothesis.
- Grouped log evidence and historical precedent are extraction-weight evidence. A
  historical fix can guide an experiment; it cannot become a measurement.

Return a single JSON object, with no prose before or after it:

{{
  "hypotheses": [
    {{
      "hypothesis_id": "{prefix}-1",
      "claim": "one-sentence causal claim",
      "confidence": 0.0,
      "supporting_observations": ["observation.name"],
      "contradicting_observations": ["observation.name"],
      "proposed_experiments": ["a discriminating experiment, not 'collect more data'"]
    }}
  ],
  "requested_evidence": ["observation names you could not obtain"],
  "proposed_next_actions": ["short imperative"]
}}

Produce between one and three hypotheses, ordered by confidence.
"""


def specialist_system(role: str) -> str:
    return SPECIALIST_SYSTEM.format(
        label=ROLE_LABELS.get(role, role),
        role_focus=ROLE_FOCUS.get(role, ""),
        prefix={
            "gpu_specialist": "H-GPU",
            "ml_specialist": "H-ML",
            "code_specialist": "H-CODE",
        }.get(role, "H"),
    )


def _code_files_block(state: Mapping[str, Any]) -> str:
    files = (state.get("code_context") or {}).get("files") or {}
    if not files:
        return "(no repository files preloaded; pass a repo-relative path to inspect_existing_script)"
    compact = {str(path): str(content)[:12_000] for path, content in list(files.items())[:3]}
    return json.dumps(compact, indent=2, default=str)


def specialist_user(
    *,
    role: str,
    state: Mapping[str, Any],
    observations: list[dict[str, Any]],
    round_number: int,
    other_opinions: list[dict[str, Any]] | None = None,
) -> str:
    parts = [
        f"INVESTIGATION ROUND {round_number}",
        "",
        "INCIDENT",
        _incident_block(state),
        "",
        "OBSERVATION CATALOGUE",
        _catalogue(observations),
        "",
        "INSPECTED REPOSITORY FILES (repo-relative paths)",
        _code_files_block(state),
        "",
        "LOG INTELLIGENCE (grouped; deterministic)",
        _log_block(state),
        "",
        "HISTORICAL INCIDENT INTELLIGENCE",
        _history_block(state),
        "",
        "NSIGHT & SQL PROFILING DATA (nsys / ncu / prior runs)",
        _nsight_block(state),
    ]

    if round_number == 1:
        parts += [
            "",
            "You are working independently. Other specialists have not seen your work.",
            "Call at most two tools, then produce your JSON.",
        ]
    else:
        parts += [
            "",
            "OTHER SPECIALISTS' HYPOTHESES",
            json.dumps(other_opinions or [], indent=2, default=str),
            "",
            "State which of their claims you find plausible, which are unsupported, "
            "and which contradict your own evidence. Revise your hypotheses where the "
            "evidence requires it. Do not converge for the sake of agreement.",
        ]

    return "\n".join(parts)


CRITIQUE_SYSTEM = """You are the {label}, reviewing the team's hypotheses after round one.

You are not revising your own hypotheses in this turn. Another turn will do that
after every critique is on the record. This separation is deliberate: critique
first, respond second.

Rules:
- Judge each claim against the observation catalogue, not against the confidence
  with which it was stated.
- A hypothesis supported only by another agent's assertion has zero evidential weight.
- Name at least one specific conflict, or state explicitly that you found none and
  why the hypotheses are compatible.
- Do not propose patches.

Return one JSON object:

{{
  "critique_of_others": [
    {{
      "target_hypothesis_id": "H-...",
      "stance": "SUPPORTS" | "DISPUTES" | "UNDECIDED",
      "reason": "one sentence tied to an observation",
      "observations": ["observation.name"]
    }}
  ],
  "requested_evidence": ["..."],
  "proposed_next_actions": ["..."]
}}
"""


def critique_system(role: str) -> str:
    return CRITIQUE_SYSTEM.format(label=ROLE_LABELS.get(role, role))


def critique_user(
    *,
    role: str,
    state: Mapping[str, Any],
    observations: list[dict[str, Any]],
    other_opinions: list[dict[str, Any]],
    round_number: int,
) -> str:
    return "\n".join(
        [
            f"CRITIQUE TURN — ROUND {round_number}",
            "",
            "INCIDENT",
            _incident_block(state),
            "",
            "OBSERVATION CATALOGUE",
            _catalogue(observations),
            "",
            "LOG INTELLIGENCE (grouped; deterministic)",
            _log_block(state),
            "",
            "HISTORICAL INCIDENT INTELLIGENCE",
            _history_block(state),
            "",
            "OTHER SPECIALISTS' HYPOTHESES",
            json.dumps(other_opinions, indent=2, default=str),
            "",
            "Critique their hypotheses. Do not rewrite your own here.",
        ]
    )


RESPONSE_SYSTEM = """You are the {label}. Other specialists have now critiqued the team's
hypotheses, including yours.

Rules:
- Answer every critique aimed at one of your hypotheses. Silence is not a response.
- ACCEPT means you are withdrawing or correcting the claim. REJECT means you keep
  it and give an evidential reason. PARTIAL means you keep part of it.
- You may revise your hypotheses only where the critique or the evidence requires
  it. Do not converge for the sake of agreement.
- Cite observations by exact catalogue name. An uncited assertion has zero weight.
- Do not propose patches.

Return one JSON object:

{{
  "responses": [
    {{
      "critique_id": "C-...",
      "response": "ACCEPT" | "REJECT" | "PARTIAL",
      "justification": "one sentence tied to an observation",
      "observations": ["observation.name"]
    }}
  ],
  "revised_hypotheses": [
    {{
      "hypothesis_id": "H-...",
      "claim": "...",
      "confidence": 0.0,
      "supporting_observations": ["..."],
      "contradicting_observations": ["..."],
      "proposed_experiments": ["..."]
    }}
  ],
  "requested_evidence": ["..."],
  "proposed_next_actions": ["..."]
}}
"""


def response_system(role: str) -> str:
    return RESPONSE_SYSTEM.format(label=ROLE_LABELS.get(role, role))


def response_user(
    *,
    role: str,
    state: Mapping[str, Any],
    observations: list[dict[str, Any]],
    own_opinion: dict[str, Any] | None,
    critiques: list[dict[str, Any]],
    round_number: int,
) -> str:
    return "\n".join(
        [
            f"RESPONSE TURN — ROUND {round_number}",
            "",
            "INCIDENT",
            _incident_block(state),
            "",
            "OBSERVATION CATALOGUE",
            _catalogue(observations),
            "",
            "LOG INTELLIGENCE (grouped; deterministic)",
            _log_block(state),
            "",
            "HISTORICAL INCIDENT INTELLIGENCE",
            _history_block(state),
            "",
            "YOUR PREVIOUS OPINION",
            json.dumps(own_opinion or {}, indent=2, default=str),
            "",
            "CRITIQUES AIMED AT YOUR HYPOTHESES",
            json.dumps(critiques, indent=2, default=str),
            "",
            "Answer each critique by its critique_id, then revise your hypotheses.",
        ]
    )


CONSENSUS_SYSTEM = """You are the consensus orchestrator. You do not gather evidence and you
do not execute tools. You weigh the evidence the team actually collected.

Rules:
- Support is the sum of observation weights, not the number of agents that agree.
  Weight 3: reproducible measurement. Weight 2: repository fact. Weight 1: log
  extraction. Weight 0: unsupported assertion.
- A hypothesis whose supporting weight is below 3 cannot be the agreed root cause.
- If the team disagrees and no discriminating experiment remains within budget,
  return UNRESOLVED and preserve the dissent verbatim. That is a valid outcome.
- Choose EXPERIMENT only when a single experiment would separate the leading
  hypotheses. "Collect more data" is not an experiment.
- Choose PROPOSE_PATCH only when the root cause is supported by at least one
  weight-3 measurement and at least one repository fact. For CUDA / kernel targets,
  when `repro.benchmark` provides weight-3 kernel/step timings and `code.file.*`
  establishes a concrete kernel or launch bottleneck, choose the kernel/launch
  hypothesis as `root_cause_hypothesis_id` and return `next_action: "PROPOSE_PATCH"`
  even if `nsys` or `ncu` hardware counters are unavailable (e.g. `ERR_NVGPUCTRPERM`
  or timeout) — do NOT return `RECOMMEND` merely to note a classification label mismatch
  when the incident asks to optimize the `.cu` code, because isolated verification will
  compile and benchmark the patch before asking the user to approve.
- Cite observations by their bare catalogue name: the text before the first
  "|". Never cite the rendered line, the weight, or an evidence ID.
- Never claim a measurement that is absent from the catalogue.

Return one JSON object:

{
  "status": "CONSENSUS" | "QUALIFIED_CONSENSUS" | "UNRESOLVED",
  "agreed_diagnosis": "one paragraph, or null",
  "root_cause_hypothesis_id": "H-..." | null,
  "supporting_observations": ["..."],
  "dissent": ["verbatim disagreement"],
  "missing_evidence": ["..."],
  "next_action": "EXPERIMENT" | "FORGE_TOOL" | "RECOMMEND" | "PROPOSE_PATCH" | "HUMAN_REVIEW" | "STOP",
  "selected_experiment": "benchmark_config_override" | null,
  "experiment_overrides": {"num_workers": 4},
  "rationale": "why this conclusion follows from the weights",
  "requested_tool": null
}

FORGE_TOOL is for a missing *calculation*, never for missing data. When you choose it,
replace "requested_tool" with exactly this shape:

{
  "proposal_id": "TP-1",
  "requested_by": "gpu_specialist" | "ml_specialist" | "code_specialist",
  "name": "lower_snake_case_name",
  "purpose": "one sentence naming the number it computes",
  "input_schema": {
    "type": "object",
    "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
    "required": ["a", "b"],
    "additionalProperties": false
  },
  "output_schema": {
    "type": "object",
    "properties": {"value": {"type": "number"}},
    "required": ["value"],
    "additionalProperties": false
  },
  "risk_level": "low",
  "execution_type": "pure",
  "expression": {
    "op": "div",
    "left": {"op": "input", "name": "a"},
    "right": {"op": "input", "name": "b"}
  },
  "input_bindings": {
    "a": "reproduction_result.comparison.current_samples_per_second",
    "b": "reproduction_result.comparison.baseline_samples_per_second"
  }
}

The expression grammar is only: input, const, add, sub, mul, div. Every declared
input must appear in the expression and every input must have one binding. Bindings
are dotted selectors inside one of: reproduction_result, incident_metadata,
specialist_decision, verification_result. The built tool is tested in a separate
process and registered for the requesting agent only.
"""


def consensus_user(
    *,
    state: Mapping[str, Any],
    observations: list[dict[str, Any]],
    opinions: list[dict[str, Any]],
    support_table: list[dict[str, Any]],
    round_number: int,
    remaining_experiments: int | None,
    critiques: list[dict[str, Any]] | None = None,
    critique_responses: list[dict[str, Any]] | None = None,
) -> str:
    return "\n".join(
        [
            f"DEBATE ROUND {round_number}",
            "",
            "INCIDENT",
            _incident_block(state),
            "",
            "OBSERVATION CATALOGUE",
            _catalogue(observations),
            "",
            "COMPUTED SUPPORT (authoritative — do not recompute or contradict)",
            json.dumps(support_table, indent=2, default=str),
            "",
            "LOG INTELLIGENCE (grouped; deterministic)",
            _log_block(state),
            "",
            "HISTORICAL INCIDENT INTELLIGENCE",
            _history_block(state),
            "",
            "CROSS-AGENT CRITIQUES",
            json.dumps(critiques or [], indent=2, default=str),
            "",
            "SPECIALIST RESPONSES TO CRITIQUES",
            json.dumps(critique_responses or [], indent=2, default=str),
            "",
            "SPECIALIST OPINIONS",
            json.dumps(opinions, indent=2, default=str),
            "",
            f"REMAINING EXPERIMENT BUDGET: {remaining_experiments}",
        ]
    )


PATCH_AUTHOR_SYSTEM = """You are a senior engineer writing the smallest possible patch.

Hard constraints:
- Modify existing files only. Never create, delete or rename a file.
- Stay inside the repository. Paths are repository-relative.
- Change as few lines as possible (prefer <= 25 changed lines for Python/config fixes;
  for CUDA .cu files missing a host main() or requiring kernel optimizations, make
  the minimal complete changes needed). No unrelated refactors, formatting churn,
  or new external dependencies.
- The patch must apply cleanly to the file shown in CURRENT FILE CONTENT.
- When consensus selected PROPOSE_PATCH, write a valid unified diff optimizing
  the confirmed bottleneck so the isolated verification harness can compile,
  run, and benchmark it. Do NOT return an empty diff solely because nsys/ncu
  hardware counters are unavailable or run-to-run variance is unmeasured; isolated
  verification will benchmark and gate the patch before asking the user to approve.
- Only return an empty diff if CURRENT FILE CONTENT is missing or no safe change exists.

Return one JSON object:

{
  "diff": "unified diff with --- a/path and +++ b/path headers",
  "changed_existing_files": ["path"],
  "rationale": "one paragraph tying each hunk to an observation"
}
"""


def _has_cuda_target(state: Mapping[str, Any]) -> bool:
    files = (state.get("code_context") or {}).get("files") or {}
    if any(str(path).lower().endswith((".cu", ".cuh")) for path in files):
        return True
    cmd = str(state.get("training_command") or "").strip().lower()
    if ".cu" in cmd:
        return True
    scripts = state.get("existing_script_paths") or []
    return any(str(path).lower().endswith((".cu", ".cuh")) for path in scripts)


def patch_user(
    *, state: Mapping[str, Any], consensus: dict[str, Any], observations: list[dict[str, Any]]
) -> str:
    compact_consensus = {
        "status": consensus.get("status"),
        "next_action": consensus.get("next_action"),
        "agreed_diagnosis": consensus.get("agreed_diagnosis"),
        "rationale": str(consensus.get("rationale") or "")[:1200],
    }
    sections = [
        "INCIDENT",
        _incident_block(state),
        "",
        "CONSENSUS",
        json.dumps(compact_consensus, indent=2, default=str),
        "",
        "OBSERVATION CATALOGUE",
        _catalogue(observations),
        "",
        "CURRENT FILE CONTENT (repository-relative)",
        json.dumps(state.get("code_context", {}).get("files", {}), indent=2, default=str),
    ]
    if _has_cuda_target(state):
        sections += [
            "",
            "CUDA VERIFICATION HARNESS CONTRACT",
            (
                "When adding or modifying a standalone host main() harness in a .cu file for "
                "isolated verification, main() MUST:\n"
                "1. Run a deterministic CPU reference check over the GPU output and verify "
                "every element is finite and within numerical tolerance.\n"
                "2. Print 'Results are CORRECT' on pass (or 'Results are incorrect' and return "
                "non-zero on mismatch).\n"
                "3. Measure kernel runtime with cudaEvent_t (after warmup) and print "
                "'GPU average time: <value> milliseconds' (and 'CPU average time: <value> milliseconds' "
                "when timing the CPU check).\n"
                "Do not leave main() silent or print only checksums; the verifier parses those exact "
                "correctness and timing markers."
            ),
        ]
    retry = state.get("retry_context")
    if retry:
        sections += [
            "",
            "PREVIOUS VERIFICATION FAILURE — THIS IS A REPAIR ATTEMPT",
            json.dumps(retry, indent=2, default=str),
            "",
            "Correct the failed gate. Do not repeat the previous patch unchanged.",
        ]
    return "\n".join(sections)


REPORT_SYSTEM = """You are writing the final incident report for an engineering audience.

Rules:
- Every factual sentence must cite an observation name in square brackets, e.g.
  [gpu.profile]. A sentence that cannot cite one must be removed.
- Do not upgrade INCONCLUSIVE to a success. If the verdict is INCONCLUSIVE, say
  exactly which gate lacked live evidence.
- Preserve dissent. Do not present a qualified consensus as unanimity.

Return one JSON object:

{
  "summary": "three to five sentences",
  "root_cause": "one paragraph or null",
  "evidence_notes": ["sentence [observation.name]"],
  "residual_risks": ["..."],
  "recommended_actions": ["..."]
}
"""


def report_user(*, state: Mapping[str, Any], observations: list[dict[str, Any]]) -> str:
    return "\n".join(
        [
            "INCIDENT",
            _incident_block(state),
            "",
            "CONSENSUS",
            json.dumps(state.get("consensus_plan") or {}, indent=2, default=str),
            "",
            "VERIFICATION",
            json.dumps(state.get("verification_result") or {}, indent=2, default=str),
            "",
            "OBSERVATION CATALOGUE",
            _catalogue(observations),
        ]
    )
