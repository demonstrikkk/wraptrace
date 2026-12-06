"""Rule-based plan construction and classification (Req 10.1, 10.2, 12.2, 12.3).

Everything here is deterministic: the same incident, change map and registry
always yield the same plan.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from app.planner.models import Plan, PlanStep

ORCHESTRATOR = "orchestrator"

_TEXT_KEYS = ("request_text", "user_request", "request", "query", "title", "summary", "description", "message")

_PATCH_RE = re.compile(
    r"(?i)\b(fix(es|ed|ing)?|patch(es|ed|ing)?|optimi[sz](e|es|ed|ing|ation)|speed\s*up|"
    r"slow(er|down|ness)?|throughput|regress(ion|ed|ions)?|refactor|implement|rewrite|improve)\b"
)
_CHANGE_RE = re.compile(r"(?i)\b(change|modify|edit|update|bug|broken|crash|fail(s|ed|ing|ure)?|error)\b")
_VERIFY_RE = re.compile(
    r"(?i)\b(verify|verification|validate|benchmark|reproduce|slow(er|down|ness)?|throughput|latency|"
    r"regress(ion|ed|ions)?|perf(ormance)?|speed\s*up|optimi[sz](e|es|ed|ing|ation))\b"
)
_NON_SPECIALIST_TYPES = {"", "unknown", "general", "question", "simple", "other", "none"}

# Incident types and request keywords -> capabilities declared in
# ``app/orchestration/registry.py``. Checked in this order so the plan's step
# order is stable.
_CAPABILITY_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "performance",
        "Analyze the performance regression",
        re.compile(r"(?i)(throughput|\bslow(er|down|ness)?\b|\bregress(ion|ed|ions)?\b|latency|\bperf(ormance)?\b)"),
    ),
    (
        "data_pipeline",
        "Analyze the data loading pipeline",
        re.compile(r"(?i)(data[\s_-]?loader|data[\s_-]?loading|data[\s_-]?pipeline|input[\s_-]?pipeline|num_workers)"),
    ),
    (
        "cuda",
        "Analyze CUDA kernels and occupancy",
        re.compile(r"(?i)(\bcuda\b|\bkernels?\b|\boccupancy\b|\bnvcc\b)"),
    ),
    (
        "numerics",
        "Analyze training numerics (NaN, loss, divergence)",
        re.compile(r"(?i)(\bnan\b|\bloss\b|diverg(e|es|ed|ence|ing))"),
    ),
)
_CUDA_FILE_SUFFIXES = (".cu", ".cuh")
_CODE_FILE_SUFFIXES = (
    ".py", ".cu", ".cuh", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".rs", ".go", ".java", ".js", ".ts",
    ".sh", ".yaml", ".yml", ".toml", ".json", ".cfg", ".ini",
)


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _incident_text(incident: Any) -> str:
    if isinstance(incident, str):
        return incident
    parts = [str(_get(incident, k) or "") for k in _TEXT_KEYS]
    return " ".join(p for p in parts if p)


def _relevant_files(change_map: Any) -> list[str]:
    files = _get(change_map, "relevant_files") or []
    return [str(f) for f in files] if isinstance(files, (list, tuple)) else []


def _requires_patch(incident: Any, text: str, files: list[str]) -> bool:
    if bool(_get(incident, "requires_patch", False)):
        return True
    if _PATCH_RE.search(text):
        return True
    return bool(files) and bool(_CHANGE_RE.search(text))


def _requires_verification(incident: Any, text: str, requires_patch: bool) -> bool:
    if bool(_get(incident, "requires_verification", False)) or requires_patch:
        return True
    if _VERIFY_RE.search(text):
        return True
    metrics = _get(incident, "metrics") or {}
    return bool(_get(metrics, "observed_values")) and bool(_get(metrics, "expected_values"))


def _assign(registry: Any, capability: str) -> str:
    if registry is None:
        return ORCHESTRATOR
    try:
        match = registry.match(capability)
    except Exception:
        return ORCHESTRATOR
    name = getattr(match, "name", None) if match is not None else None
    return str(name) if name else ORCHESTRATOR


def mapped_capabilities(incident_type: str, text: str, files: list[str]) -> list[tuple[str, str]]:
    """Registry capabilities implied by the incident, as ``(capability, description)``.

    Deterministic: the incident type (underscores read as spaces), the request
    text and the change-map files are matched against fixed rules in a fixed order.
    """
    haystack = f"{incident_type.replace('_', ' ').replace('-', ' ')} {text}"
    lowered = [f.lower() for f in files]
    found: list[tuple[str, str]] = []
    for capability, description, pattern in _CAPABILITY_RULES:
        hit = bool(pattern.search(haystack))
        if capability == "cuda" and any(f.endswith(_CUDA_FILE_SUFFIXES) for f in lowered):
            hit = True
        if hit:
            found.append((capability, description))
    if any(f.endswith(_CODE_FILE_SUFFIXES) for f in lowered):
        found.append(("repository_analysis", "Analyze the relevant code and its change history"))
    return found


def build_plan(incident: Any, change_map: Any = None, registry: Any = None) -> Plan:
    """Infer the steps for ``incident`` and assign each to a registry agent.

    Always returns at least one step. Steps with no matching agent (or no
    registry) are assigned to ``"orchestrator"``.
    """
    text = _incident_text(incident)
    files = _relevant_files(change_map)
    incident_type = str(_get(incident, "incident_type") or "").strip().lower()
    requires_patch = _requires_patch(incident, text, files)
    requires_verification = _requires_verification(incident, text, requires_patch)

    # (id, description, capability)
    specs: list[tuple[str, str, str]] = [("analyze", "Analyze the request and gather evidence", "analysis")]
    specialist_caps: list[str] = []
    if incident_type not in _NON_SPECIALIST_TYPES:
        specs.append(("diagnose", f"Diagnose the {incident_type} incident", incident_type))
        specialist_caps.append(incident_type)
    if files:
        shown = ", ".join(files[:3]) + ("..." if len(files) > 3 else "")
        specs.append(("inspect_code", f"Inspect relevant files: {shown}", "code_analysis"))
        specialist_caps.append("code_analysis")
    for extra in _get(incident, "specialists") or []:
        cap = str(extra).strip().lower()
        if cap and cap not in specialist_caps:
            specialist_caps.append(cap)
            specs.append((f"specialist_{cap}", f"Consult the {cap} specialist", cap))
    for cap, description in mapped_capabilities(incident_type, text, files):
        if cap not in specialist_caps:
            specialist_caps.append(cap)
            specs.append((f"specialist_{cap}", description, cap))
    if requires_patch:
        specs.append(("patch", "Propose a patch for the identified cause", "patch"))
    if requires_verification:
        specs.append(("verify", "Verify the result against the reported metrics", "verification"))
    specs.append(("report", "Summarize findings and recommendations", "report"))

    steps = [PlanStep(id=i, description=d, assigned_agent=_assign(registry, c), capability=c) for i, d, c in specs]
    return Plan(
        steps=steps,
        requires_patch=requires_patch,
        requires_verification=requires_verification,
        specialist_count=len(specialist_caps),
    )


def classify(plan: Plan) -> Literal["simple", "complex"]:
    return (
        "complex"
        if plan.requires_patch or plan.requires_verification or plan.specialist_count > 1 or len(plan.steps) > 3
        else "simple"
    )


def diff_steps(prev: Plan | None, new: Plan) -> list[str]:
    """IDs of steps in ``new`` that are absent from ``prev`` or differ from it, in ``new`` order."""
    old = {s.id: s for s in (prev.steps if prev is not None else [])}
    return [s.id for s in new.steps if s.id not in old or old[s.id] != s]


__all__ = ["ORCHESTRATOR", "build_plan", "classify", "diff_steps", "mapped_capabilities"]
