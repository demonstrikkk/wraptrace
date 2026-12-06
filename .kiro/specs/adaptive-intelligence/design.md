# Design Document

## Overview

Adaptive Intelligence extends the existing WarpTrace LangGraph application. Nothing in `app/graph/builder.py` is replaced: the linear intake → preprocess → diagnostics → debate → recommend → patch → verify → approve → promote pipeline stays exactly as it is. This is a hackathon-scoped build: the goal is to demonstrate real intelligence (multi-seed verification, memory-driven planning, bounded delegation, evidence-gated learning) on top of the existing infrastructure, not to build new infrastructure. Where a choice exists between a more elaborate mechanism and a simpler one that still satisfies the requirements, the simpler one wins.

The seven capability areas are added as:

1. **Hardened verification** — `app/verification/verifier.py` gets a multi-seed loop (3 independent subprocesses by default), a `Popen`-based bounded-streaming capture, an explicit-allowlist `Safe_Environment`, process-tree termination, and a run-scoped cancellation path. `app/config/settings.py` gets the new tunables. `BudgetTracker` gets an atomicity fix.
2. **Memory store** — a new SQLite + FTS5 database behind `app/memory/` (currently empty), with four categories, a `verification_status` field, project scoping and an influence record per run.
3. **Repository intelligence + Change_Map** — new modules under `app/repo/` and `app/context/`, consumed by `intake`/`preprocess_logs` and by new debate/patch prompt assembly.
4. **Adaptive planner** — a new `app/planner/` module producing a `Plan` consumed by a new `plan_gate` node inserted after `classify_incident` and before `route_incident`, reusing the existing `approval_gate` interrupt/resume pattern, plus a `replan` node that re-enters approval for added/changed steps.
5. **Capability registry + bounded delegation** — extends `app/orchestration/registry.py` (currently agent-less, orchestrator-only) with an agent capability table, and adds a `Sub_Agent` runner with depth/parallelism enforcement layered on the same `BudgetTracker` instance as its parent.
6. **Structured aggregation + hypothesis ledger + learning loop** — a new `Agent_Result` schema validated at the same boundary `app/nodes/debate/aggregate.py` already uses for opinions, a new `app/evidence/hypothesis_ledger.py` sibling to the existing `app/evidence/ledger.py`, and a new `app/memory/learning.py` that promotes only evidence-backed outcomes.
7. **Frontend** — four new views (Plan, Agent Tree, Memory Intelligence, Evidence) driven by the single existing `RunStore` and its one SSE stream, following the exact patterns already in `frontend/src/data/RunStore.ts`, `frontend/src/api/client.ts`, and `frontend/src/hooks/useRun.ts`.

The system remains single-user, local, SQLite-only (no vector DB), with no distributed workers, no new frontend test library, and no infrastructure beyond what already exists. Everything below is additive to the existing graph, state, context and settings objects.

## Architecture

```
                         ┌─────────────────────────────────────────────┐
                         │                 build_graph()                │
                         │  (app/graph/builder.py — unchanged shape)    │
                         └─────────────────────────────────────────────┘
START → intake → preprocess_logs → extract_incident → classify_incident
                                                           │
                                                   [NEW] plan_gate ──interrupt──► (edit/approve)
                                                           │
                                                    route_incident
                                                           │
                                            DIAGNOSTIC_NODES (fan-out, unchanged)
                                                           │
                                              investigation_debate (unchanged)
                                                    │ Sub_Agent delegation [NEW]
                                                    │ (bounded by Capability_Registry)
                                                    │
                                              [NEW] replan ──interrupt (complex, added/changed steps only)──►
                                                           │
                                                recommend → patch_proposal → apply_patch
                                                           │
                                                verify (hardened, multi-seed, Popen streaming) [MODIFIED]
                                                           │
                                             approval_gate (unchanged interrupt pattern)
                                                           │
                                             promote_patch → final_report
                                                           │
                                             [NEW] learning_loop (post-report, evidence-gated per candidate)

Cross-cutting, checked at every node boundary and from a new API endpoint:
  [NEW] cancel_event (per-run) ──► checked on entry to every node
  [NEW] active_handle_registry (subprocesses + sub-agent futures) ──► terminated within 10s on cancel/budget_exhausted
```

New supporting modules, all consumed by node functions via `RunContext` (extended) rather than global state:

```
app/memory/
  __init__.py        -> public API: write(), search(), get(), update(), delete()
  store.py            -> SQLite connection, schema, FTS5 virtual table, migrations
  models.py           -> MemoryEntry dataclass/schema (4 categories, verification_status, project_id)
  secrets.py           -> reuse app/tools/redaction.py detectors for write-time rejection

app/repo/
  index.py            -> Repo_Index builder (files, languages, symbols, test commands, manifests)
  gitignore.py         -> .gitignore + .env exclusion
  change_map.py         -> Change_Map builder (relevant files, dependents, covering tests, risky areas)
  cache.py             -> per-file hash cache for incremental re-indexing

app/context/
  builder.py           -> Context_Builder: assemble + token-budget trim + label + redact

app/planner/
  heuristic.py         -> rule-based Plan construction + Complex_Run classification
  strategy.py           -> optional LLM Strategy_Proposal, clamped by the deterministic classification
  models.py             -> Plan, PlanStep, Plan_Revision schemas

app/orchestration/
  registry.py [MODIFIED] -> + Capability_Registry (agents, capabilities, tools, delegation flag)
  delegation.py [NEW]    -> Sub_Agent runner: depth check, Parallel_Cap scheduler, capability-gap policy

app/evidence/
  hypothesis_ledger.py [NEW] -> Hypothesis_Ledger (status state machine)
  agent_result.py [NEW]      -> Agent_Result schema + validation + aggregation

app/runtime/
  cancellation.py [NEW]  -> per-run cancel Event + active-handle registry + forced termination

app/nodes/
  plan.py [NEW]         -> plan_gate node + replan node + after_plan_gate router
  delegate.py [NEW]      -> Sub_Agent invocation node(s) used inside investigation_debate
```

## Components and Interfaces

### 1. Hardened verification (`app/verification/verifier.py`, `app/config/settings.py`)

**Settings additions** (validated the same way as existing fields, via `field_validator`):

```python
verification_seed_count: int = Field(default=3, ge=1)        # Req 1.1/1.2/1.8
subprocess_timeout_s: float = Field(default=180.0, ge=1.0)    # Req 3.3 (distinct from verifier_timeout_s wall budget)
subprocess_max_output_bytes: int = Field(default=200_000, ge=1_000)  # Req 3.5/3.6
parallel_cap: int = Field(default=3, ge=1)                    # Req 12.8/12.9
budget_llm_calls: int = Field(default=200, ge=1)
budget_tool_calls: int = Field(default=500, ge=1)
budget_estimated_tokens: int = Field(default=2_000_000, ge=1)
budget_elapsed_s: float = Field(default=1800.0, ge=1.0)
budget_sub_agents: int = Field(default=20, ge=1)
```

`verification_seed_count` replaces the single `seed: int = 7` constant currently hardcoded in `_run_training`/`_cuda_trials`. The verifier generates `verification_seed_count` deterministic seed values recorded in the Manifest before any subprocess starts (Req 1.3).

**Seeds run as independent subprocesses, concurrently, each a full gate pipeline (new, replaces the current single-trial-per-gate assumption):**

```python
def run_seeded_verification(ctx: RunContext, worktree: Path, state: Mapping[str, Any]) -> VerificationResult:
    seed_values = derive_seed_values(ctx.settings.verification_seed_count)   # e.g. [7, 8, 9, ...]
    ctx.manifest["verification_seeds"] = seed_values                         # recorded before any subprocess starts
    outcomes: list[SeedOutcome] = []
    with ThreadPoolExecutor(max_workers=len(seed_values)) as pool:
        futures = {pool.submit(run_one_seed, ctx, worktree, state, seed): seed for seed in seed_values}
        for future in as_completed(futures):
            outcomes.append(future.result())   # each seed's subprocess handle is registered for cancellation
    return summarize(outcomes)
```

`run_one_seed` runs the existing build/correctness/quality/performance gate pipeline once for that seed's subprocess and returns a `SeedOutcome(seed=int, passed=bool, gates=list[GateResult])`. Each seed is an independent OS-level subprocess (not a thread doing in-process work) so a hang or crash in one seed cannot corrupt another's state.

**Seed aggregation (pure function):**

```python
def aggregate_seed_verdicts(outcomes: list[bool]) -> Verdict:
    """outcomes[i] is True iff seed i's gates all passed."""
    if all(outcomes):
        return "PASS"
    if not any(outcomes):
        return "FAIL"
    return "INCONCLUSIVE"
```

**Subprocess launch — `Popen` with bounded streaming capture (new, replaces `subprocess.run(..., capture_output=True)` followed by post-hoc truncation):**

The current code calls `subprocess.run(..., capture_output=True, text=True, timeout=...)`, which buffers the entire stream in memory before any truncation can happen — a runaway process can exhaust memory before the timeout even fires. The hardened version launches with `Popen` and drains each stream incrementally through a capped reader thread:

```python
def run_bounded(
    argv: list[str], *, cwd: Path, env: Mapping[str, str], timeout_s: float, max_bytes: int,
) -> BoundedResult:
    proc = subprocess.Popen(
        argv, cwd=str(cwd), env=dict(env),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=True,  # POSIX: own process group, for tree-kill
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )
    register_active_handle(ctx.run_id, proc)   # cancellation registry, Req 2.4/2.5/3.9
    out_reader = BoundedStreamReader(proc.stdout, max_bytes)
    err_reader = BoundedStreamReader(proc.stderr, max_bytes)
    out_thread = threading.Thread(target=out_reader.drain, daemon=True)
    err_thread = threading.Thread(target=err_reader.drain, daemon=True)
    out_thread.start(); err_thread.start()
    try:
        returncode = proc.wait(timeout=timeout_s)
        timed_out = False
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        returncode = None
        timed_out = True
    out_thread.join(timeout=5); err_thread.join(timeout=5)
    unregister_active_handle(ctx.run_id, proc)
    stdout_redacted = redact_text(out_reader.text()).text
    stderr_redacted = redact_text(err_reader.text()).text
    return BoundedResult(
        returncode=returncode, timed_out=timed_out,
        stdout=stdout_redacted, stderr=stderr_redacted,
        stdout_truncated=out_reader.truncated, stderr_truncated=err_reader.truncated,
    )
```

`BoundedStreamReader.drain()` reads in fixed-size chunks (e.g. 4 KiB) in a loop for the life of the pipe: once the accumulated byte count reaches `max_bytes`, further bytes are discarded but the pipe continues to be read to end-of-stream (so the child process is never blocked writing to a full pipe buffer and cannot hang the timeout logic), and `truncated` is set `True` (Req 3.5/3.6). Redaction (`app.tools.redaction.redact_text`, existing function) runs on the full accumulated text *before* the truncation marker is applied in the final record, so a secret split across the truncation boundary is still redacted first (Req 3.7).

`kill_process_tree(proc)` sends `SIGKILL` to the process group on POSIX (`os.killpg`, enabled by `start_new_session=True`) or calls `taskkill /T /F` / `proc.kill()` plus `psutil`-free child enumeration via `proc.pid` on Windows, ensuring no child survives the parent (Req 3.4, 3.9).

Every call site in `verifier.py` (`_run_training`, `_cuda_trials`, `build_gate`) is routed through `run_bounded` with `env=safe_subprocess_env(os.environ)`, `cwd=worktree` (Req 3.8), and `timeout=ctx.settings.subprocess_timeout_s`.

**Safe_Environment — explicit allowlist (new, replaces the implicit full-environment inheritance of the current `subprocess.run(..., cwd=...)` calls):**

```python
SAFE_ENV_PREFIXES = ("CUDA_", "NCCL_", "PYTHON", "NVIDIA_", "OMP_", "MKL_")
SAFE_ENV_NAMES = {
    "PATH", "LD_LIBRARY_PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR",
    "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "COMSPEC",
    "VIRTUAL_ENV", "CONDA_PREFIX", "LANG", "LC_ALL",
}

def safe_subprocess_env(source_env: Mapping[str, str]) -> dict[str, str]:
    """Return an allowlisted environment: every key either matches SAFE_ENV_NAMES
    exactly or starts with one of SAFE_ENV_PREFIXES. Every other key — including
    anything secret-shaped — is excluded by construction, not by denylist pattern
    matching."""
    return {
        key: value
        for key, value in source_env.items()
        if key in SAFE_ENV_NAMES or key.startswith(SAFE_ENV_PREFIXES)
    }
```

This is deliberately an **allowlist**, not the denylist (`SECRET_ENV_PATTERNS`/`ALWAYS_EXCLUDE`) the previous revision used — an allowlist cannot leak a secret that happens not to match a denylist pattern (e.g. a bespoke `MY_PROJECT_SIGNING_SECRET`). Anything required for Python/CUDA execution that is not yet covered is added to `SAFE_ENV_NAMES`/`SAFE_ENV_PREFIXES`, never by weakening the exclusion side.

**Output capture (pure function used by `BoundedStreamReader`):**

```python
def cap_bytes(accumulated: str, chunk: str, max_bytes: int) -> tuple[str, bool]:
    """Returns (text to keep, now_truncated). Pure wrapper around the byte-cap
    decision, used both by the streaming reader and directly in property tests."""
    encoded = (accumulated + chunk).encode("utf-8")
    if len(encoded) <= max_bytes:
        return accumulated + chunk, False
    return encoded[:max_bytes].decode("utf-8", errors="ignore"), True
```

### 2. Cancellation and budget enforcement (`app/runtime/cancellation.py`, `app/graph/context.py`)

**Fixed `BudgetTracker` atomicity** — the existing `consume` increments first and raises after:

```python
def consume(self, name: str, amount: int = 1) -> None:
    total = self.used.get(name, 0) + amount
    self.used[name] = total              # <- committed even when over budget
    limit = self.limits.get(name)
    if limit is not None and total > limit:
        raise BudgetExhausted(name, limit)
```

Hardened version checks before committing, so a rejected consumption leaves `used` unchanged (Req 2.1, and a prerequisite for Property 4 below being true):

```python
def consume(self, name: str, amount: int = 1) -> None:
    current = self.used.get(name, 0)
    projected = current + amount
    limit = self.limits.get(name)
    if limit is not None and projected > limit:
        self.used[name] = limit if current < limit else current   # record up to the limit, no further
        raise BudgetExhausted(name, limit)
    self.used[name] = projected
```

The five tracked currencies (Req 2.1) are simplified to exactly: `llm_calls`, `estimated_tokens`, `tool_calls`, `elapsed_s` (wall clock since run start, updated via a periodic check rather than per-call consumption), and `sub_agents` (count of distinct Sub_Agents started). Sub-agent consumption of the first three is attributed to the parent run by handing the sub-agent runner the *same* `RunContext.budgets` instance as its parent — never a fresh tracker (Req 2.2).

**Cancellation** (`app/runtime/cancellation.py`, new):

```python
@dataclass
class RunCancellation:
    cancel_event: threading.Event = field(default_factory=threading.Event)
    active_handles: list[Cancellable] = field(default_factory=list)   # Popen handles, sub-agent futures

    def request_cancel(self) -> None: self.cancel_event.set()
    def is_cancelled(self) -> bool: return self.cancel_event.is_set()
    def register(self, handle: Cancellable) -> None: ...
    def unregister(self, handle: Cancellable) -> None: ...
    def terminate_all(self, timeout_s: float = 10.0) -> None:
        """Best-effort kill_process_tree/future.cancel on every registered
        handle, waited up to timeout_s total, not per-handle."""
```

Each `RunContext` carries a `cancellation: RunCancellation`. Every graph node checks `ctx.cancellation.is_cancelled()` on entry (a thin wrapper added once in the node-dispatch helper that already exists in `app/graph/builder.py`, not duplicated per node) and short-circuits to a `cancelled` terminal state without starting new work (Req 2.6). Budget exhaustion (`BudgetExhausted` caught at the same node boundary that already catches it today) additionally calls `ctx.cancellation.terminate_all()` before marking the run `budget_exhausted` (Req 2.3/2.4). Every `Popen` created by `run_bounded` and every sub-agent `Future` created by the delegation runner registers itself with `ctx.cancellation` on start and unregisters on completion, so `terminate_all` always has an accurate live set (Req 3.9).

**New API endpoint** — `POST /api/runs/{run_id}/cancel` (`app/api/routes/`, same router style as the existing approval endpoint): looks up the run's `RunCancellation` via the existing run registry in `app/api/manager.py`, calls `request_cancel()`, and returns immediately; the SSE stream emits the `cancelled` event once the graph observes the flag (Req 2.6), reusing the existing event-emission path (`ctx.emit`).

Both cancellation and budget-exhaustion endings skip the learning loop entirely — `final_report`'s call into `promote()` is gated on `final_report["run_status"] in {"completed"}` before `promote` is ever invoked, so no partial/unfinished-work candidates reach the Learning_Loop (Req 2.7).

### 3. Memory store (`app/memory/`)

SQLite file at `app/memory/memory.sqlite3`.

**Schema (four categories, verification_status, project scoping):**

```sql
CREATE TABLE memory_entries (
    id TEXT PRIMARY KEY,                 -- uuid4 hex
    category TEXT NOT NULL,              -- 'user' | 'project' | 'engineering' | 'investigation_history'
    content TEXT NOT NULL,
    verification_status TEXT NOT NULL,   -- 'user_approved' | 'observed' | 'verified' | 'failed'
    project_id TEXT,                     -- NULL only for category='user'
    conditions TEXT NOT NULL DEFAULT '{}',   -- JSON-encoded dict
    provenance TEXT NOT NULL,            -- JSON: {run_ids: [...], source, evidence_refs: [...]}
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_used_at TEXT
);

CREATE INDEX idx_memory_project ON memory_entries(project_id);
CREATE INDEX idx_memory_category ON memory_entries(category);

CREATE VIRTUAL TABLE memory_fts USING fts5(
    content, content='memory_entries', content_rowid='rowid'
);
-- triggers keep memory_fts in sync with memory_entries on insert/update/delete

CREATE TABLE memory_influence_records (
    run_id TEXT NOT NULL,
    memory_id TEXT NOT NULL,
    influence TEXT NOT NULL,   -- 'plan' | 'specialist_selection' | 'avoided_experiment' | 'none'
    target TEXT,               -- step id / specialist name / experiment name, when influence != 'none'
    PRIMARY KEY (run_id, memory_id)
);
```

**Schema migration notes:** this is a new database file with no prior schema, so there is no in-place migration for `memory_entries` itself. Forward compatibility is handled the same way `app/evidence/ledger.py` already handles schema evolution: a `schema_version` row in a small `memory_meta` table, checked on `store.py` connection-open, with additive-only migrations (new nullable columns, new indexes) applied via `ALTER TABLE ... ADD COLUMN` guarded by `schema_version <` checks. No destructive migration is included in this scope.

**Public API (`app/memory/__init__.py`):**

```python
def write(entry: MemoryEntry, *, origin: Literal["orchestrator", "user"]) -> MemoryEntry: ...
def search(query: str, *, project_id: str | None, limit: int = 20) -> list[ScoredMemoryEntry]: ...
def get(entry_id: str) -> MemoryEntry | None: ...
def update(entry_id: str, changes: dict[str, Any]) -> MemoryEntry: ...
def delete(entry_id: str) -> bool: ...
```

- `write` rejects (raises `MemoryWriteRejected`) when `origin` is not `"orchestrator"`/`"user"` (Req 12.13), or when `content` contains a secret per `redact_text` detecting a non-empty `items_redacted` (Req 4.8) — the original content is never persisted, only the rejection reason.
- `search(project_id=...)` returns only entries where `project_id` matches the given project, plus every `category='user'` entry, and updates `last_used_at` on every returned row (Req 4.5, Req 5.4).
- If the database file cannot be opened, `open_or_none()` is used by `RunContext` construction; the run continues and `ctx.emit(..., level="warning")` records it (Req 4.11).

`RunContext` gains `memory: MemoryStore | None`, populated via `open_or_none()` in `app/runtime.py`'s context-building step, the same place `ledger: EvidenceLedger` is already constructed.

**Memory_Influence_Record:** built by the Orchestrator whenever memory is retrieved for a run (one row per retrieved entry, written to `memory_influence_records`), emitted on the SSE stream when it changes (Req 6.5), and persisted with the run alongside the retrieved-entry ID list (Req 6.4).

**Backward compatibility:** existing API responses (`GET /api/runs/{id}`) gain new optional fields (`plan`, `agents`, `memory_influence`, `memory_included_ids`) rather than changing any existing field's shape or meaning, so existing frontend code and any existing API consumer that ignores unknown fields continues to work unmodified.

### 4. Repository intelligence + Change_Map (`app/repo/`)

```python
@dataclass
class RepoIndexEntry:
    path: str
    language: str | None
    symbols: list[str]
    parsed: bool

@dataclass
class RepoIndex:
    entries: list[RepoIndexEntry]
    test_commands: list[str]
    dependency_manifests: list[str]
    file_hashes: dict[str, str]   # path -> content hash, for incremental re-index

@dataclass
class ChangeMap:
    relevant_files: list[str]
    dependent_modules: list[str]
    covering_tests: list[str]
    risky_areas: list[str]
```

`build_or_refresh(repo_root: Path, previous: RepoIndex | None) -> RepoIndex` walks `repo_root`, filters via `.gitignore` matching and unconditionally drops `.env`/`.env.*` files; reuses unchanged `RepoIndexEntry`s by content hash (Req 7.4); records `parsed=False` rather than aborting on a parse failure (Req 7.5); omits git status/commits when the workspace is not a git repo (Req 7.6). Called once per run from `app/nodes/intake.py`, result stored in the existing `repo_metadata` state key.

`build_change_map(request_text: str, repo_index: RepoIndex) -> ChangeMap` (`app/repo/change_map.py`, new) derives `dependent_modules` and `covering_tests` from `repo_index` (import graph + test-to-source naming conventions) (Req 8.3), and is handed to both the Planner and the Context_Builder (Req 8.4).

### 5. Context builder (`app/context/builder.py`)

```python
@dataclass
class ContextItem:
    source: Literal["request", "repo", "memory"]
    text: str
    relevance: float
    memory_id: str | None = None
    memory_status: str | None = None
    memory_conditions: dict | None = None

def assemble(
    request_text: str, repo_items: list[ContextItem], memory_items: list[ContextItem], *, token_limit: int,
) -> tuple[str, list[str]]:
    """Returns (assembled_text, included_memory_ids)."""
```

Request text is always kept; optional items are sorted by `relevance` descending and greedily kept while the running token estimate stays `<= token_limit`, dropping the lowest-relevance items first (Req 9.3). Each kept memory item renders as `f"[{verification_status}; conditions={conditions}] {text}"` (Req 9.4). Every item's `text` passes through `redact_text` before concatenation (Req 9.5). The function returns the exact list of `memory_id`s kept, written into the `context_included_memory_ids` state key (Req 9.6).

### 6. Adaptive planner (`app/planner/`)

```python
@dataclass
class PlanStep:
    id: str
    description: str
    assigned_agent: str   # capability registry agent name, or "orchestrator"

@dataclass
class Plan:
    steps: list[PlanStep]
    requires_patch: bool
    requires_verification: bool
    specialist_count: int

@dataclass
class PlanRevision:
    previous_plan: Plan
    reason: str
    revised_at: str

def build_plan(incident: IncidentMetadata, change_map: ChangeMap, registry: CapabilityRegistry) -> Plan: ...

def classify(plan: Plan) -> Literal["simple", "complex"]:
    return (
        "complex"
        if plan.requires_patch or plan.requires_verification or plan.specialist_count > 1 or len(plan.steps) > 3
        else "simple"
    )
```

`build_plan` is rule-based (Req 10.1): for each inferred step it selects an agent via `CapabilityRegistry.match(step)`, falling back to `"orchestrator"` when no agent matches (Req 12.2/12.3).

**Optional LLM Strategy_Proposal, clamped (new, `app/planner/strategy.py`):**

```python
def propose_strategy(llm: LLMFactory, incident: IncidentMetadata, context: str) -> StrategyProposal | None: ...

def apply_strategy_proposal(base_plan: Plan, proposal: StrategyProposal | None) -> Plan:
    """Merges the proposal's suggested steps/specialists into base_plan, but
    NEVER in a way that reduces requires_patch, requires_verification,
    specialist_count, or step count below what the deterministic rules already
    require. Only additive adjustments from the proposal survive."""
    if proposal is None:
        return base_plan
    merged = merge_additive(base_plan, proposal)
    assert merged.requires_patch or not base_plan.requires_patch  # monotonic, never downgraded
    return merged
```

`classify()` is always applied to the *merged* plan, never to the proposal directly, so a `Strategy_Proposal` can expand but never shrink a classification (Req 10.3/10.4).

**`plan_gate` node** (`app/nodes/plan.py`), inserted between `classify_incident` and `route_incident`:

```python
def plan_gate(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    plan = build_plan(state["incident_metadata"], state["change_map"], runtime.context.capability_registry)
    proposal = propose_strategy(runtime.context.llm, state["incident_metadata"], state["context_text"]) \
        if runtime.context.llm_available else None
    plan = apply_strategy_proposal(plan, proposal)
    run_type = classify(plan)
    if run_type == "simple":
        return {"plan": plan.as_dict(), "run_type": run_type, "current_node": "plan_gate"}
    decision = interrupt({"plan": plan.as_dict(), "run_type": run_type})
    final_plan = decision.get("edited_plan") or plan.as_dict()
    return {
        "plan": final_plan, "plan_edits": decision.get("edits", []),
        "run_type": run_type, "current_node": "plan_gate",
    }
```

This reuses the exact `interrupt(...)` / resume pattern `approval_gate` already uses (`langgraph.types.interrupt`, resumed via `Command(resume=decision)` from `OrchestratorAdapter.resume_input`, already implemented in `app/orchestration/adapters.py` and `app/api/manager.py`'s `approve()`). The frontend's existing approval POST pattern is reused via a new endpoint `/api/runs/{run_id}/plan-approval`, same shape as `/api/runs/{run_id}/approval`.

**`replan` node** (`app/nodes/plan.py`, new), invoked from inside `investigation_debate` when new evidence invalidates the current plan:

```python
def replan(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    previous = Plan.from_dict(state["plan"])
    revision = PlanRevision(previous_plan=previous, reason=state["replan_reason"], revised_at=utcnow())
    revisions = [*state.get("plan_revisions", []), revision.as_dict()]
    new_plan = build_plan(state["incident_metadata"], state["change_map"], runtime.context.capability_registry)
    new_plan = apply_strategy_proposal(new_plan, propose_strategy(...))
    run_type = classify(new_plan)  # Req 11.3 — same deterministic rules apply to every revision
    added_or_changed = diff_steps(previous, new_plan)
    if run_type == "complex" and added_or_changed:
        decision = interrupt({"plan": new_plan.as_dict(), "revision": revision.as_dict(), "steps_needing_approval": added_or_changed})
        final_plan = decision.get("edited_plan") or new_plan.as_dict()
    else:
        final_plan = new_plan.as_dict()
    return {"plan": final_plan, "plan_revisions": revisions, "run_type": run_type, "current_node": "replan"}
```

Only the `added_or_changed` steps require fresh approval (Req 11.4); previously-approved unchanged steps do not re-interrupt. `plan_revisions` is append-only — every prior `Plan` is preserved alongside the reason it was superseded (Req 11.2) — and the revision is emitted on the SSE stream when it changes (Req 11.5).

### 7. Capability registry + bounded delegation (`app/orchestration/registry.py`, `app/orchestration/delegation.py`)

```python
@dataclass(frozen=True)
class AgentDescriptor:
    name: str
    capabilities: tuple[str, ...]
    permitted_tools: tuple[str, ...]
    can_delegate: bool

class CapabilityRegistry:
    def __init__(self, agents: Iterable[AgentDescriptor]): ...
    def match(self, required_capability: str) -> AgentDescriptor | None: ...
    def get(self, name: str) -> AgentDescriptor | None: ...
    def tool_allowed(self, agent_name: str, tool: str) -> bool: ...
```

`tool_allowed` wraps every existing `app/tools/registry.py` `ToolRegistry` dispatch made on behalf of an agent, raising the existing `PolicyViolation` on denial (Req 12.4).

**Delegation depth** — Orchestrator is depth 0; a Sub_Agent it starts is depth 1; a Sub_Agent that depth-1 agent starts is depth 2; depth 2 may never delegate further:

```python
MAX_DELEGATION_DEPTH = 2

def request_delegation(current_depth: int) -> None:
    if current_depth >= MAX_DELEGATION_DEPTH:
        raise DelegationError(f"delegation depth {current_depth} is at the maximum")
```

**Parallel cap** (`ParallelCapScheduler`, bounded by `Settings.parallel_cap`, default 3): a counting semaphore; requests beyond the cap enter a FIFO queue and are served as capacity frees up (Req 12.10).

**Task_Context only** — a Sub_Agent receives `Task_Context` (objective, assigned step, directly relevant repo/memory excerpts already selected by the Context_Builder for that step), never the full conversation, full `RepoIndex`, or full memory search surface (Req 12.11). This is enforced structurally: the delegation runner's call signature takes a `TaskContext` value object, not a `RunContext` or `WarpTraceState` reference, so there is no handle through which a Sub_Agent could reach the full state even accidentally.

**Capability-gap requests:** when a Sub_Agent reports it lacks a capability needed to proceed, it returns that as a field on its `AgentResult` rather than calling delegation itself; the Orchestrator evaluates the request against a small policy function (`evaluate_capability_gap(current_depth, requested_capability, registry) -> bool`) and, if permitted, starts the new specialist itself (Req 12.5) — delegation is always Orchestrator-mediated, never agent-to-agent directly, which is what keeps depth enforcement correct by construction.

**Shared budget:** the delegation runner is handed the same `RunContext.budgets` instance as its parent; sub-agent LLM calls/tokens/tool calls call `ctx.budgets.consume(...)` on that shared instance (Req 12.12 — see also the Cancellation/Budget section above for the atomicity fix this depends on).

**Orchestrator-only aggregation, patch approval, memory writes (Req 12.13):** `aggregate_results`, `approval_gate`, and `app/memory/__init__.write` each check that they are being invoked from the top-level graph context (`current_depth == 0`), not from inside a Sub_Agent's execution frame; a Sub_Agent that attempts any of these three raises `DelegationError`/`MemoryWriteRejected`, caught and recorded as that Sub_Agent's `AgentResult.status = "error"` rather than propagated.

**Agent_Lifecycle_Record:** created when a Sub_Agent starts (why spawned, who spawned, objective, tools — Req 13.1), appended to on each reported discovery (Req 13.2), finalized with why-finished/failed and usefulness when the Sub_Agent ends (Req 13.3), and emitted on the SSE stream on every change (Req 13.4).

### 8. Structured aggregation + hypothesis ledger (`app/evidence/agent_result.py`, `app/evidence/hypothesis_ledger.py`)

```python
class AgentResult(BaseModel):
    agent_name: str
    status: Literal["ok", "error"]
    findings: list[str]
    evidence_refs: list[str]
    memory_candidates: list[dict[str, Any]] = []
    capability_gap: str | None = None
```

Validation reuses pydantic's `model_validate`; invalid results are excluded from aggregation and recorded with `{"valid": False, "errors": [...]}` (Req 14.2), mirroring how `app/nodes/debate/aggregate.py` already discards malformed opinions.

```python
def aggregate_results(results: list[AgentResult]) -> dict[str, Any]:
    """Returns {"results": [...with source+evidence retained...], "conflicts": [...]}"""
```

Conflict detection groups findings by a normalized claim key; any key with more than one distinct finding value is appended to `conflicts` (Req 14.4). A Sub_Agent that fails, times out, or returns an invalid result contributes zero findings — the Orchestrator continues with the remaining valid results or falls back to itself, and records the failure without fabricating a finding from the failed agent (Req 14.5/14.6).

**Hypothesis_Ledger** (same append-only style as `app/evidence/ledger.py`):

```python
HypothesisStatus = Literal["proposed", "confirmed", "failed_under_conditions", "unresolved"]

class HypothesisLedger:
    def propose(self, content: str, run_id: str) -> str: ...   # -> status "proposed"
    def resolve(self, hypothesis_id: str, verdict: Verdict, conditions: dict) -> None:
        """PASS -> confirmed; FAIL -> failed_under_conditions (+conditions);
        INCONCLUSIVE -> unresolved. A proposed Hypothesis is never written to
        memory as a fact; neither is an unresolved one."""
```

### 9. Evidence-gated learning loop (`app/memory/learning.py`)

```python
def promote(ctx: RunContext, final_report: dict[str, Any]) -> list[MemoryEntry]:
    if final_report.get("run_status") not in {"completed"}:
        return []   # cancelled / budget_exhausted runs never reach here (Req 2.7)
    created: list[MemoryEntry] = []
    for hyp in ctx.hypothesis_ledger.confirmed_for(ctx.run_id):
        created.append(_promote_hypothesis(ctx, hyp, status="verified"))
    for hyp in ctx.hypothesis_ledger.failed_for(ctx.run_id):
        created.append(_promote_hypothesis(ctx, hyp, status="failed"))
    for candidate in _agent_result_candidates(final_report):
        if not candidate.get("evidence_refs"):
            continue   # discarded, no supporting evidence (Req 16.3)
        created.append(_promote_candidate(ctx, candidate))
    return [entry for entry in created if entry is not None]
```

- Each candidate — hypothesis-derived or `Agent_Result`-derived — is promoted independently based on **its own** supporting evidence, not the overall run Verdict (Req 16.2). A failed-under-conditions hypothesis is stored as a `failed` memory entry regardless of whether the run as a whole ended PASS or FAIL, as long as the failure's own conditions are recorded (Req 16.1/16.4).
- Unresolved hypotheses never reach `promote` at all — `confirmed_for`/`failed_for` only return resolved statuses (Req 15.5/16.5... consistent with the Hypothesis_Ledger state machine above).
- Every created entry's `provenance` includes `{"run_ids": [ctx.run_id], "evidence_refs": [...]}` (Req 16.6).
- `_promote_candidate`/`_promote_hypothesis` check `memory.search`/`get` for an existing entry matching under a normalized-equality predicate; if found, `update()` merges `run_ids` and `evidence_refs` into the existing row instead of inserting a duplicate (Req 16.7).
- Wired into `app/nodes/report.py`'s `final_report` node as a plain Python call after the report dict is built — no new graph node, no branching, no interrupt.

### 10. Frontend (`frontend/src`)

A single `RunStore` (already `frontend/src/data/RunStore.ts`) and its one SSE stream continue to drive every view — no second store, no second subscription path. New fields on the run record (`plan`, `plan_revisions`, `agents`, `memory_influence`, `memory_included_ids`) are added to the existing `RunSnapshot`/`RunEntry` shape the same way `verification`/`comparison` already are; `mergeRunEvents` and `applyArtifact` are reused unchanged for the new event types.

| View | Component | Backed by |
|---|---|---|
| Plan | `PlanView` (inside `InvestigationWorkspacePage`) | `plan` + `plan_revisions` fields on the run snapshot; `POST /api/runs/:id/plan-approval` |
| Agent tree | `AgentTreeView` | `agents` field (depth, status, `Agent_Lifecycle_Record`, `Agent_Result`), streamed via existing SSE |
| Memory intelligence | `MemoryIntelligenceView` (new page `/memory` + per-run panel) | `GET/POST/PATCH/DELETE /api/memory` (new routes), `memory_influence`/`memory_included_ids` on the run snapshot |
| Evidence | `EvidenceView` with per-type deterministic renderers (no raw-JSON fallback as primary view) | existing evidence/verification data on the run snapshot |

All new frontend data access goes through the existing `frontend/src/api/client.ts` fetch wrapper and a new `useMemory.ts` hook matching the existing `useRunProfiles.ts` pattern. `PlanView` renders Approve/Edit controls and add/remove/reorder/edit-step affordances when `run_type === "complex"` and the run is awaiting plan approval, and renders `plan_revisions` with their reasons once any exist. `AgentTreeView` groups agents by `delegation_depth`. `MemoryIntelligenceView` shows retrieved entries, the influence record, newly-learned entries and their provenance, and a search box that calls the FTS5-backed search endpoint; update/delete failures display the returned error message inline rather than failing silently. `EvidenceView` dispatches each evidence item's declared `type` to a registered renderer component; an unrecognized type falls back to a labeled summary, never a raw JSON dump as the primary view.

Reduced motion: a single `usePrefersReducedMotion()` hook (new, trivial wrapper around `matchMedia("(prefers-reduced-motion: reduce)")`) gates the handful of existing non-essential transition/animation call sites; no new animation is introduced by this feature.

Settings UI is limited to seed count, parallel cap, and the five budget limits, backed by `GET/PUT /api/settings` (extends the existing settings route with the new fields rather than a new endpoint).

No new frontend test library is introduced. All frontend tests use the existing `vitest` runner; property-style coverage for pure TypeScript helpers (e.g. `mergeRunEvents`, plan-diff helpers) is written as parameterized `vitest` tests over hand-rolled random generators rather than pulling in `fast-check`, since the existing runner is sufficient for the frontend's pure-function surface in this feature.

## Data Models

### Memory_Entry (SQLite row ↔ `MemoryEntry` dataclass)

| Field | Type | Notes |
|---|---|---|
| `id` | `str` (uuid4 hex) | primary key |
| `category` | `str` | `"user" \| "project" \| "engineering" \| "investigation_history"` |
| `content` | `str` | free text, never contains a raw Secret (rejected at write time) |
| `verification_status` | `str` | `"user_approved" \| "observed" \| "verified" \| "failed"` |
| `project_id` | `str \| None` | `None` only for `category="user"` |
| `conditions` | `dict` (JSON) | e.g. `{"gpu": "A100", "batch_size": 32}` |
| `provenance` | `dict` (JSON) | `{"run_ids": [str, ...], "source": str, "evidence_refs": [str, ...]}` |
| `created_at` / `updated_at` / `last_used_at` | `str` (ISO 8601, via `utcnow()`) | `last_used_at` updated on every retrieval |

FTS5 (`memory_fts`) indexes `content` only; ranking uses SQLite's built-in `bm25()`.

### Memory_Influence_Record

One row per `(run_id, memory_id)`: `influence` ∈ `{"plan", "specialist_selection", "avoided_experiment", "none"}`, `target` naming the affected step/specialist/experiment when influence is not `"none"`.

### Delegation model

- **Delegation_Depth**: integer, `0` = Orchestrator, `1`/`2` = Sub_Agent levels. `MAX_DELEGATION_DEPTH = 2`; a request from depth `2` is always rejected.
- **Parallel_Cap**: integer from `Settings.parallel_cap`, default 3, enforced by `ParallelCapScheduler`.
- **Agent_Result**: `agent_name`, `status`, `findings`, `evidence_refs`, `memory_candidates`, `capability_gap`.
- **Budget**: `llm_calls`, `estimated_tokens`, `tool_calls`, `elapsed_s`, `sub_agents` — five fields, tracked on one shared `BudgetTracker` per run.

### Plan / PlanStep / Plan_Revision

`Plan.steps: list[PlanStep]`; `Plan.requires_patch`, `requires_verification`, `specialist_count` are pre-computed and read directly by `classify()`, keeping it a pure total function of four independent inputs. `PlanRevision` carries the full previous `Plan`, a free-text reason, and a timestamp; `plan_revisions` on the run record is append-only.

## Error Handling

- **Subprocess timeout** → `kill_process_tree`, result recorded with `timed_out=True`/`detail="timeout"`; no exception escapes `run_bounded`, matching the existing pattern of returning tuples instead of raising.
- **Memory write rejected** (secret content or unauthorized origin) → `MemoryWriteRejected` (subclass of `app.models.errors.WarpTraceError`), caught at the call site, surfaced as a structured API error, never a 500.
- **Memory DB unopenable** → caught inside `open_or_none()`; `RunContext.memory` is `None`; every call site no-ops with a warning-level `ctx.emit`, run continues.
- **Delegation depth exceeded / unauthorized sub-agent approval, aggregation, or memory write** → `DelegationError`, returned to the requesting Sub_Agent as `AgentResult.status = "error"`, never an uncaught exception through LangGraph.
- **Invalid Agent_Result** → excluded from aggregation, not raised; the validation error detail is attached to the aggregate record's `invalid_results` list.
- **Budget exhausted** → `BudgetExhausted` caught at the existing node boundary; `ctx.cancellation.terminate_all()` is called before the run is marked `budget_exhausted`; no new work starts.
- **Cancellation requested mid-node** → the node boundary's `is_cancelled()` check short-circuits before the next node starts; in-flight subprocesses/sub-agents are terminated via `terminate_all()`.
- **Settings out of range** (seed count, parallel cap, budgets) → rejected at the pydantic `field_validator` boundary, consistent with existing fields like `nsight_timeout_s`; the API layer returns the valid range in the error body.

## Schema migrations and backward compatibility

- **Memory database**: new file, no legacy data to migrate. A `schema_version` row gates future additive-only migrations (new nullable columns/indexes); no destructive migration is in scope.
- **`WarpTraceState`**: all new keys (`plan`, `plan_revisions`, `run_type`, `context_included_memory_ids`, `change_map`, `agents`) are additive; nodes that do not read them are unaffected, and existing checkpoints resumed without these keys simply see them absent until the first node that produces them runs.
- **API responses**: existing endpoints gain new optional fields; no existing field changes type or meaning. The new `/plan-approval`, `/cancel`, and `/memory` routes are additive.
- **Settings**: new fields have defaults (`verification_seed_count=3`, `parallel_cap=3`, the five budget fields), so existing settings files/payloads that omit them continue to validate.
- **Existing modules reused as-is, not replaced**: `app/graph/builder.py` (graph shape), `app/orchestration/adapters.py` and `app/api/manager.py` (interrupt/resume plumbing), `app/tools/redaction.py` (secret detection), `app/evidence/ledger.py` (append-only ledger pattern, mirrored by `hypothesis_ledger.py`), `app/nodes/debate/aggregate.py` (invalid-result-exclusion pattern, mirrored by `agent_result.py`), `app/models/errors.py` (error hierarchy), `frontend/src/data/RunStore.ts`, `frontend/src/api/client.ts`, `frontend/src/hooks/useRun.ts` (single-store, single-SSE frontend pattern).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Seed verdict aggregation

For any list of per-seed boolean outcomes, `aggregate_seed_verdicts` returns PASS if and only if every outcome is True, FAIL if and only if every outcome is False, and INCONCLUSIVE whenever the outcomes differ; and for any proposed seed count less than 1, the setting is rejected and the previously stored seed count is retained unchanged.

**Validates: Requirements 1.5, 1.6, 1.7, 1.8**

### Property 2: Budget consumption is atomic and additive

For any sequence of `consume(name, amount)` calls on a `BudgetTracker`, the tracker's `used[name]` never transiently exceeds the configured limit beyond the call that first reaches it, equals the sum of all committed `amount` values (including amounts attributed from Sub_Agent calls on the shared tracker), and `exhausted(name)` becomes true if and only if that sum has reached the limit.

**Validates: Requirements 2.1, 2.2, 2.3**

### Property 3: Cancelled or budget-exhausted runs produce no learned memory

For any run whose final status is `cancelled` or `budget_exhausted`, and any set of confirmed hypotheses or Agent_Result candidates that exist in that run's state, the Learning_Loop's `promote` creates zero Memory_Entries.

**Validates: Requirements 2.7**

### Property 4: Safe_Environment excludes everything not on the allowlist

For any source environment mapping containing an arbitrary mix of allowlisted-name/prefix keys and non-allowlisted keys (including secret-shaped keys), `safe_subprocess_env` returns a mapping containing exactly the allowlisted entries and none of the others.

**Validates: Requirements 3.1, 3.2**

### Property 5: Bounded capture respects the size limit and truncation flag

For any sequence of chunks and any maximum byte size, the bounded reader's accumulated text never exceeds the maximum size when UTF-8 encoded, and its truncated flag is true if and only if the concatenation of all chunks would have exceeded that size.

**Validates: Requirements 3.5, 3.6**

### Property 6: Captured output is redacted regardless of truncation

For any captured text containing a secret-shaped substring, the final stored/displayed text contains no occurrence of that substring, whether or not the text was long enough to be truncated, and whether or not the secret spans the truncation boundary.

**Validates: Requirements 3.7**

### Property 7: Memory write validation and round trip

For any `MemoryEntry` whose content contains no secret, writing it and then reading it back by id returns an entry with the same category, verification_status, project_id and conditions; for any content containing a secret-shaped substring, the write is rejected and no entry is persisted.

**Validates: Requirements 4.2, 4.3, 4.4, 4.8**

### Property 8: Project-scoped retrieval

For any set of Memory_Entries with a mix of project_ids and the `user` category, retrieving memory for a given Active_Project returns exactly the entries whose project_id matches that project plus every `user`-category entry, and no entry belonging to a different project.

**Validates: Requirements 5.4, 5.5**

### Property 9: Planner classification is deterministic and monotonic under Strategy_Proposal

For any combination of `requires_patch`, `requires_verification`, `specialist_count`, and step count, `classify` returns `"complex"` if and only if at least one of those four conditions holds (patch required, verification required, more than one specialist, more than 3 steps); and for any deterministic classification and any Strategy_Proposal, applying the proposal never changes a `"complex"` classification to `"simple"`.

**Validates: Requirements 10.2, 10.4**

### Property 10: Plan approval gates execution, and the edited plan is what executes

For any Run classified `"simple"`, no approval interrupt occurs before step execution begins. For any Run classified `"complex"`, no Plan step executes before an approval decision is recorded, and the Plan that proceeds to execution equals the user's edited Plan (add, remove, reorder, or edit) when an edit was made, with the final Plan and edits recorded in the Run record.

**Validates: Requirements 10.5, 10.6, 10.7, 10.8, 10.9**

### Property 11: Replanning preserves history and re-gates only changed steps

For any sequence of Plan revisions, every previous Plan is retained as a Plan_Revision with its reason, the deterministic classification rules are applied to every revised Plan, and for a Complex_Run, only the steps that were added or changed by the revision require a fresh approval decision before executing — unchanged previously-approved steps do not re-interrupt.

**Validates: Requirements 11.2, 11.3, 11.4**

### Property 12: Delegation depth and parallel cap are enforced

For any current Delegation_Depth, a delegation request is accepted if and only if the current depth is strictly less than 2, with requests at or above the maximum rejected and returned as an error to the requesting agent. For any configured Parallel_Cap and any sequence of concurrent Sub_Agent start requests, the number of Sub_Agents running at any instant never exceeds the cap, and every request beyond the cap is queued and eventually served exactly once.

**Validates: Requirements 12.6, 12.7, 12.8, 12.9, 12.10**

### Property 13: Orchestrator-only operations reject sub-agent callers

For any request to perform final aggregation, patch approval, or a memory write, the request succeeds when it originates at Delegation_Depth 0 and is rejected with an error when it originates from any Sub_Agent (depth 1 or 2), regardless of the request's content.

**Validates: Requirements 12.13**

### Property 14: Agent_Result validation and aggregation integrity

For any generated collection of Agent_Result-shaped objects, some conforming to the schema and some not, aggregation includes exactly the conforming ones, retaining each one's source agent and evidence references, and lists as a conflict any two included findings that contradict each other under the conflict predicate; a Sub_Agent that failed, timed out, or produced an invalid result contributes zero findings to the aggregate.

**Validates: Requirements 14.2, 14.3, 14.4, 14.6**

### Property 15: Hypothesis lifecycle transitions follow the verdict

For any Hypothesis and any verification Verdict, the resulting status is `confirmed` when the Verdict is PASS, `failed_under_conditions` (with conditions recorded) when the Verdict is FAIL, and `unresolved` when the Verdict is INCONCLUSIVE; a newly proposed Hypothesis always starts at `proposed`; and the Memory_Store never receives a write for a Hypothesis whose status is `proposed` or `unresolved`.

**Validates: Requirements 15.1, 15.3, 15.4, 15.5, 15.6**

### Property 16: Learning promotion is gated per-candidate by its own evidence, independent of run verdict

For any candidate (hypothesis-derived or Agent_Result-derived) with non-empty supporting evidence, the Learning_Loop promotes it to a Memory_Entry with a verification_status derived from its own outcome (`verified` for a confirmed hypothesis, `failed` with recorded conditions for a failed-under-conditions hypothesis), regardless of the overall Run Verdict. For any candidate with no supporting evidence, the Learning_Loop discards it and creates no entry.

**Validates: Requirements 16.1, 16.2, 16.3, 16.4**

### Property 17: Promotion provenance and deduplication

For any Memory_Entry created by the Learning_Loop, its provenance includes the exact Run ID(s) and evidence references under which it was created; and for any candidate that matches an existing Memory_Entry under the matching predicate, promotion updates the existing entry in place (same id, merged run IDs and evidence provenance) rather than inserting a duplicate, leaving the total entry count unchanged.

**Validates: Requirements 16.6, 16.7**

## Testing Strategy

**Unit and integration tests** cover specific examples, edge cases, and anything that depends on real timing, process control, or external I/O that property tests are not suited for:
- Default seed count is 3, and seeds run as genuinely independent subprocesses (Req 1.1, 1.4).
- `run_bounded` passes `timeout=settings.subprocess_timeout_s`, `cwd=worktree`, and `env=safe_subprocess_env(...)` at every verifier call site (Req 3.3, 3.8).
- Subprocess timeout triggers `kill_process_tree` and is recorded as a timeout outcome (Req 3.4) — mocked `Popen` raising `TimeoutExpired` on `wait()`.
- Budget exhaustion and user cancellation both call `terminate_all()` and complete within the 10-second bound (Req 2.4, 2.5, 3.9) — mocked process/future handles, asserting termination calls and bounding elapsed time.
- Cancel endpoint sets the run's cancel event and the SSE stream emits `cancelled` (Req 2.6).
- Memory DB fails to open → run continues, warning recorded (Req 4.11).
- Repo_Index build triggers once per run start; incremental re-index reuses unchanged entries by hash; unparseable files are recorded, not fatal; non-git workspaces omit git fields (Req 7.1, 7.4, 7.5, 7.6).
- Change_Map is produced only for requests involving code investigation/modification and handed to both Planner and Context_Builder (Req 8.1, 8.4).
- `Settings` exposes seed count, parallel cap, and the five budget fields with their defaults (Req 19.1).
- `PlanView` shows Approve/Edit controls for a Complex_Run and POSTs the final Plan on Approve; `MemoryIntelligenceView` lists entries, runs a search, deletes an entry, and displays the error message on a failed request (component tests with a mocked API client).
- `EvidenceView` renders a known evidence type through its registered renderer and never falls back to a raw JSON view for a recognized type.

**Property tests** (minimum 100 iterations each, tagged `Feature: adaptive-intelligence, Property N: <text>`) cover the 17 properties above using generated inputs: random seed-outcome vectors, random environment dicts with injected allowlisted/secret-shaped keys, random chunk sequences and byte caps, random `MemoryEntry`/project-id combinations, random `Plan`/`PlanStep`/`Strategy_Proposal` structures, random concurrent delegation request sequences, random `AgentResult` collections with injected invalid shapes, and random Hypothesis/candidate sets with and without evidence. Property tests exercise the pure functions directly (`aggregate_seed_verdicts`, `safe_subprocess_env`, the bounded-capture reader, `classify`, `apply_strategy_proposal`, `assemble`, `aggregate_results`, `ParallelCapScheduler`, `HypothesisLedger.resolve`, `promote`) rather than the full graph. Timing- and process-dependent behaviors are covered by the unit/integration tests above instead.

**End-to-end acceptance scenarios** (Requirement 18, run as integration tests, not property tests — each is a single representative scenario, not a universal property):
1. A simple question executes immediately with no Plan presented for approval.
2. A complex investigation presents an editable Plan, waits for approval, and executes the approved Plan.
3. A run that dynamically spawns multiple Sub_Agents aggregates their valid Agent_Results into one record.
4. A prior relevant Memory_Entry's influence on specialist selection or strategy appears in the Memory_Influence_Record.
5. A failed Hypothesis with supporting evidence is retained with its conditions and retrieved by a later run on the same Project.
6. A confirmed finding is promoted to a verified Memory_Entry.
7. A Sub_Agent failure still completes the Run with a graceful fallback and fabricates no findings.
8. A full cycle (retrieval → planning → delegation → aggregation → verification → learning) makes the learned Memory_Entries available to, and recorded in the Memory_Influence_Record of, a later investigation on the same Project.
