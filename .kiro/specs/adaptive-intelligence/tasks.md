# Implementation Plan: Adaptive Intelligence

## Overview

Seven sequential milestones (M1 to M7) preceded by a read-only pre-flight (M0). Each milestone ends with a checkpoint that runs that milestone's tests. All changes are additive to the existing LangGraph backend (Python) and React/TypeScript frontend.

Testing approach:
- One focused, combined test file per milestone. Critical-invariant tests are REQUIRED (no `*`). Only extra edge-case tests are optional (`*`).
- Python property tests use Hypothesis (at least 100 examples) and are tagged `Feature: adaptive-intelligence, Property N: <text>`, using the 17 properties in design.md. Properties are grouped into the milestone's combined test file, not one file each.
- Frontend tests use the existing vitest setup only. Do not add fast-check or any new test library.

Property-to-milestone map: M1 = P1, P2, P4, P5, P6. M2 = P7, P8. M4 = P9, P10, P11. M5 = P12, P13. M6 = P3, P14, P15, P16, P17. M3 and M7 have no numbered properties.

Reconciliation note (hypothesis status name): requirements.md uses the status `failed` (with experiment conditions recorded). design.md says `failed_under_conditions` in the Hypothesis_Ledger type and in Properties 15 and 16. The implementation MUST use `failed` (the requirements' name) with the conditions stored in a `conditions` field. Treat every "failed_under_conditions" in design.md as "failed with conditions recorded". design.md and requirements.md are not edited.

Other conventions:
- `build_plan` (M4) accepts an optional registry and falls back to `"orchestrator"` when it is `None` or has no match. M5 supplies the real registry.
- Memory `verification_status` values are `user_approved`, `observed`, `verified`, `failed`.

## Tasks

- [x] 1. M0 Pre-flight (read-only)
  - [x] 1.1 Inspect the repo and branch, and record findings
    - Run `git status` and `git branch --show-current`. Note the branch and any uncommitted changes. Do not modify source files.
    - Verify which proposed defects still exist: hardcoded `seed = 7` in `app/verification/verifier.py`; `subprocess.run(..., capture_output=True)` with no allowlisted `env`, `timeout` or process-tree kill; `BudgetTracker.consume` committing before raising in `app/graph/context.py`; no cancel path or active-handle registry; no debate quorum gate in `app/nodes/debate/`; swallowed exceptions in the patch lifecycle nodes (`patch_proposal`, `apply_patch`, `promote_patch`); no repo-root allowlist on user-supplied workspace paths.
    - List reusable modules to extend rather than rewrite: `app/tools/redaction.py` (`redact_text`), `app/evidence/ledger.py`, `app/orchestration/registry.py`, `app/orchestration/adapters.py`, `app/api/manager.py`, the existing approval endpoint and `approval_gate` interrupt/resume pattern, `frontend/src/data/RunStore.ts`, `frontend/src/api/client.ts`, `frontend/src/hooks/useRun.ts`.
    - Note schema and back-compat constraints: `WarpTraceState` additions must be optional; new run-record fields (`plan`, `plan_revisions`, `agents`, `memory_influence`, `memory_included_ids`, `hypotheses`) are additive; the existing SSE event shapes stay unchanged; the SQLite memory file is new, so migrations are additive only; the `.env` files in the workspace root must never be read, indexed or logged.
    - Only if the findings are non-trivial, write them to `.kiro/specs/adaptive-intelligence/preflight-notes.md`. Do not edit `requirements.md`, `design.md` or `.config.kiro`.
    - If a defect is already fixed on this branch, mark the matching M1 sub-task as "verify only" in the notes.
    - _Requirements: 1.4, 2.1, 2.4, 3.1, 3.3, 3.5, 3.9, 12.12, 14.5_

- [x] 2. M1 Verification, budgets, cancellation and subprocess safety
  - [x] 2.1 Add and validate settings in `app/config/settings.py`
    - Add `verification_seed_count` (default 3, `ge=1`), `subprocess_timeout_s`, `subprocess_max_output_bytes`, `parallel_cap` (default 3, `ge=1`), `memory_search_max_results`, the Budget limits (`budget_llm_calls`, `budget_estimated_tokens`, `budget_tool_calls`, `budget_elapsed_s`, `budget_sub_agents`) and `allowed_repo_roots`
    - A rejected value keeps the previous value; validation errors expose the valid range for the API
    - _Requirements: 1.1, 1.2, 1.8, 2.1, 12.8, 12.9, 19.3_

  - [x] 2.2 Make `BudgetTracker` check before commit in `app/graph/context.py`
    - `consume` never commits an amount that would pass the limit, is additive per name, and raises `BudgetExhausted`; add `exhausted(name)`
    - Track `llm_calls`, `estimated_tokens`, `tool_calls`, `elapsed_s` and `sub_agents`
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 2.3 Implement bounded, allowlisted subprocess execution in `app/verification/subprocess_safety.py` (new)
    - Pure `safe_subprocess_env` (allowlist of names and prefixes), `cap_bytes`, `BoundedStreamReader` (keeps draining the pipe after the cap and sets `truncated`), `kill_process_tree`, and `run_bounded` (`Popen`, `cwd` set to the workspace, timeout, own process group or `CREATE_NEW_PROCESS_GROUP`)
    - Redact captured output with `redact_text` on the full text before truncation markers are applied
    - Record `timeout` as the outcome when the timeout fires
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_

  - [x] 2.4 Add cancellation and the active-handle registry
    - Create `app/runtime/cancellation.py` with `RunCancellation` (cancel event, `register`/`unregister`, `terminate_all(timeout_s=10)`). Add it to `RunContext` and check it on entry to every node through the single node-dispatch helper.
    - On `BudgetExhausted`, call `terminate_all` and mark the run `budget_exhausted`; on cancel, mark the run `cancelled` and emit a `cancelled` SSE event
    - Add `POST /api/runs/{run_id}/cancel` using the run registry in `app/api/manager.py`
    - Skip the learning hook for runs that are not `completed`
    - _Requirements: 2.3, 2.4, 2.5, 2.6, 2.7, 3.9_

  - [x] 2.5 Rework `app/verification/verifier.py` for multi-seed verification
    - Replace `seed = 7` with N derived seed values, record the seed count and values in the Manifest before any subprocess starts, and run each seed as an independent subprocess through `run_bounded` (all call sites: `_run_training`, `_cuda_trials`, `build_gate`)
    - Add pure `aggregate_seed_verdicts` (all pass = PASS, all fail = FAIL, otherwise INCONCLUSIVE)
    - Register every handle with `RunCancellation`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 3.3, 3.4, 3.9_

  - [x] 2.6 Add the debate quorum gate and surface patch-lifecycle errors
    - In `app/nodes/debate/`, require a minimum number of valid specialist opinions before aggregation; below quorum, record the shortfall and return INCONCLUSIVE or fall back instead of fabricating a conclusion
    - In the patch lifecycle nodes, replace swallowed exceptions with recorded failures (a failure record in state and an SSE event), so a failed patch step is never reported as success
    - _Requirements: 14.5, 14.6, 18.7_

  - [x] 2.7 Enforce the repo-root allowlist
    - Resolve user-supplied workspace or repo paths to absolute real paths and reject any path outside `allowed_repo_roots` (including `..` and symlink escapes) at the API and in `app/nodes/intake.py`
    - Return an error that names the rejection reason
    - _Requirements: 3.8, 7.3_

  - [ ] 2.8 Write the combined M1 test file `tests/test_m1_verification_safety.py`
    - Property tests (tagged, 100+ examples): **Property 1: Seed verdict aggregation** and invalid seed count rejected (1.5, 1.6, 1.7, 1.8); **Property 2: Budget consumption is atomic and additive** (2.1, 2.2, 2.3); **Property 4: Safe_Environment excludes everything not on the allowlist** (3.1, 3.2); **Property 5: Bounded capture respects the size limit and truncation flag** (3.5, 3.6); **Property 6: Captured output is redacted regardless of truncation** (3.7)
    - Example tests: the seed count and seed values are in the Manifest before the first subprocess starts; a subprocess that sleeps past the timeout is killed together with its child process and recorded as `timeout`; cancel and budget exhaustion leave no live subprocess within 10 s; a secret in the parent environment never reaches the child's environment or the stored output; the quorum gate and the surfaced patch error; a path outside the repo-root allowlist is rejected
    - _Requirements: 1.3, 1.5, 1.6, 1.7, 1.8, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.4, 3.5, 3.6, 3.7, 3.9_

  - [ ]* 2.9 Write extra edge-case tests for M1
    - Default seed count is 3; settings API returns the valid range on rejection; cancel endpoint on an unknown run id; Windows-specific process-tree kill path
    - _Requirements: 1.1, 1.8, 2.5, 19.3_

- [x] 3. Checkpoint M1 - Ensure all tests pass
  - Run `pytest tests/test_m1_verification_safety.py` and the existing test suite. Ensure all tests pass, ask the user if questions arise.

- [x] 4. M2 Memory Intelligence backend
  - [x] 4.1 Implement the memory store in `app/memory/` (`models.py`, `secrets.py`, `store.py`, `__init__.py`)
    - SQLite schema with `memory_entries` (four categories, `verification_status`, `project_id`, `conditions`, `provenance`, timestamps, `last_used_at`), the `memory_fts` FTS5 table with sync triggers, a `memory_meta` schema-version row, and additive migrations only
    - `write`, `search` (bm25 ranked and capped by `memory_search_max_results`, updates `last_used_at` on returned rows), `get`, `update` (sets `updated_at`), `delete` (removes the entry and its FTS row), and `open_or_none()`
    - Reject writes whose origin is not `orchestrator` or `user`, and writes whose content has a secret (via `redact_text`), with `MemoryWriteRejected` (add it to `app/models/errors.py`) that names the reason; the rejected content is never persisted
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10_

  - [x] 4.2 Implement project scoping and influence records
    - `app/memory/projects.py`: identify the Active_Project from the request and workspace, support explicit selection and switching that applies to later runs, and return user-category entries only (plus a "no project identified" notice) when identification fails
    - `app/memory/influence.py`: `memory_influence_records` table access and a `MemoryInfluenceRecord` builder. It records `plan`, `specialist_selection`, `avoided_experiment` or `none` per retrieved entry, names the affected target, and persists the retrieved entry IDs at run end
    - Scope `search(project_id=...)` to the Active_Project plus `user`-category entries
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 6.1, 6.2, 6.3, 6.4_

  - [x] 4.3 Wire the memory store into the run
    - Add `memory: MemoryStore | None` (from `open_or_none()`), `active_project` and the influence record to `RunContext` and `app/runtime.py`; when the DB cannot be opened, emit a warning to the run log and continue without memory
    - Emit influence changes on the SSE stream
    - _Requirements: 4.11, 6.1, 6.5_

  - [x] 4.4 Add memory API routes in `app/api/routes/memory.py` and register them in `app/api/main.py`
    - `GET /api/memory` (list and FTS search), `POST /api/memory` (explicit user write), `PATCH`/`PUT` and `DELETE /api/memory/{id}`, project list/select routes, and `GET /api/runs/{id}/memory` (retrieved IDs, influence record, newly written IDs)
    - Return error messages the frontend can show
    - _Requirements: 4.6, 4.7, 4.8, 4.10, 5.2, 5.3, 6.4_

  - [x] 4.5 Write the combined M2 test file `tests/test_m2_memory.py`
    - Property tests (tagged): **Property 7: Memory write validation and round trip** (4.2, 4.3, 4.4, 4.8); **Property 8: Project-scoped retrieval** (5.4, 5.5)
    - Example tests: CRUD with FTS index kept in sync (an update changes search hits and a delete removes the FTS record); search is relevance ordered and capped; `last_used_at` updates on retrieval; provenance round trip; secret content rejected through the store and through the API; a non-orchestrator, non-user origin is rejected; project switching applies to the next run; `open_or_none` returns `None` on an unopenable path and the run continues with a warning; influence record persisted with retrieved IDs
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 5.1, 5.3, 5.4, 5.5, 6.1, 6.4_

  - [ ]* 4.6 Write extra API error-path tests for memory routes
    - Unknown id on update and delete; malformed payloads
    - _Requirements: 4.6, 4.7, 17.8_

- [x] 5. Checkpoint M2 - Ensure all tests pass
  - Run `pytest tests/test_m2_memory.py` plus the M1 tests. Ensure all tests pass, ask the user if questions arise.

- [ ] 6. M3 Repository indexing, change map and context assembly
  - [x] 6.1 Implement the repo index in `app/repo/` (`index.py`, `gitignore.py`, `cache.py`)
    - `build_or_refresh(repo_root, previous)` covering structure, languages, dependency manifests, entry points, classes and functions, API routes, tests, config files, architecture docs, git status and recent commits
    - Exclude `.gitignore` matches, `.env` and `.env.*`, generated files, virtual environments and build directories
    - Re-index only files whose content hash changed; record parse failures as `parsed=False` and keep going; omit git data when the workspace is not a git repo
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

  - [x] 6.2 Implement `app/repo/change_map.py`
    - `build_change_map(request_text, repo_index)` returning relevant files, dependent modules (import graph), covering tests (naming conventions) and risky areas, all derived from the index
    - _Requirements: 8.1, 8.2, 8.3_

  - [x] 6.3 Implement `app/context/builder.py`
    - `ContextItem` and `assemble(...)`: always keep the request, drop the lowest-relevance optional items first until within the token limit, label memory items with `verification_status` and conditions, run `redact_text` on every item, and return the included memory IDs
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

  - [x] 6.4 Wire the index, change map and context builder into the graph
    - Build or refresh the index once per run in `app/nodes/intake.py` (store it in `repo_metadata`), build the change map when the request involves code, add `change_map` and `context_included_memory_ids` to `WarpTraceState`, and use `assemble` (with `memory.search`) in `app/nodes/debate/specialist.py`
    - Persist the included memory IDs in the run record
    - _Requirements: 7.1, 8.1, 8.4, 9.1, 9.6_

  - [ ] 6.5 Write the combined M3 test file `tests/test_m3_repo_context.py`
    - Index contents and exclusions (gitignore, `.env*`, venv, build); incremental re-index touches only changed files; unparsable file recorded and indexing continues; non-git workspace omits git data; change map lists dependents and covering tests from the index; context assembly stays within the token limit and drops the lowest relevance first, labels memory items, excludes secrets, and returns the included memory IDs
    - Also cover: the index is built or refreshed once at run start; the change map is produced only for code-related requests and is handed to the planner and the context builder
    - Use Hypothesis for the token-limit and trimming cases (untagged, no numbered property)
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 8.1, 8.2, 8.3, 8.4, 9.2, 9.3, 9.4, 9.5, 9.6_

  - [ ]* 6.6 Write extra tests for large repos and symlink loops
    - _Requirements: 7.2, 7.3_

- [ ] 7. Checkpoint M3 - Ensure all tests pass
  - Run `pytest tests/test_m3_repo_context.py` plus earlier milestone tests. Ensure all tests pass, ask the user if questions arise.

- [ ] 8. M4 Adaptive planning and approval
  - [x] 8.1 Implement `app/planner/models.py` and `app/planner/heuristic.py`
    - `Plan`, `PlanStep`, `PlanRevision`; rule-based `build_plan(incident, change_map, registry=None)` that always returns at least one step and assigns `"orchestrator"` when the registry is `None` or has no match; pure `classify(plan)` that returns complex if patch or verification is required, specialists exceed 1, or steps exceed 3
    - _Requirements: 10.1, 10.2, 12.2, 12.3_

  - [x] 8.2 Implement `app/planner/strategy.py`
    - `propose_strategy` (optional, only when an LLM is available) and `apply_strategy_proposal`, which merges additively and can never lower `requires_patch`, `requires_verification`, `specialist_count` or the step count. `classify` runs on the merged plan only.
    - _Requirements: 10.3, 10.4_

  - [x] 8.3 Add the `plan_gate` and `replan` nodes and wire the graph
    - `app/nodes/plan.py`: `plan_gate` (simple runs proceed with no interrupt; complex runs `interrupt(...)` and resume with the edited plan; record the final plan and edits) and `replan` (preserve the previous plan as a `Plan_Revision` with a reason, re-apply classification, and re-interrupt only for added or changed steps of a complex run; emit the revision on SSE)
    - Add `plan`, `plan_edits`, `plan_revisions`, `run_type` and `replan_reason` to state, and insert `plan_gate` between `classify_incident` and `route_incident` in `app/graph/builder.py`
    - Use retrieved memory in planning and record how it influenced a step or specialist in the influence record
    - _Requirements: 6.2, 6.3, 10.5, 10.6, 10.7, 10.8, 10.9, 11.1, 11.2, 11.3, 11.4, 11.5_

  - [x] 8.4 Add the plan-approval endpoint
    - `POST /api/runs/{run_id}/plan-approval` following the existing approval endpoint pattern and `OrchestratorAdapter.resume_input`; validate the edited plan and persist the final plan and edits in the run record; expose `plan` and `plan_revisions` in the run record and SSE stream
    - _Requirements: 10.6, 10.8, 10.9, 11.5_

  - [ ] 8.5 Write the combined M4 test file `tests/test_m4_planning.py`
    - Property tests (tagged): **Property 9: Planner classification is deterministic and monotonic under Strategy_Proposal** (10.2, 10.4); **Property 10: Plan approval gates execution, and the edited plan is what executes** (10.5 to 10.9); **Property 11: Replanning preserves history and re-gates only changed steps** (11.2, 11.3, 11.4)
    - Example tests: a plan is never empty; with no LLM the planner still works; a simple run proceeds with no interrupt; a complex run executes no step before approval; an edited plan (add, remove, reorder, edit) is the plan that runs and the edits are recorded; a revision is emitted on SSE
    - _Requirements: 10.1, 10.2, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 11.2, 11.3, 11.4, 11.5_

  - [ ]* 8.6 Write extra tests for the plan-approval endpoint
    - Invalid plan payloads and approval for a run that is not waiting
    - _Requirements: 10.6, 10.9_

- [ ] 9. Checkpoint M4 - Ensure all tests pass
  - Run `pytest tests/test_m4_planning.py` plus earlier milestone tests. Ensure all tests pass, ask the user if questions arise.

- [ ] 10. M5 Capability registry and dynamic delegation
  - [x] 10.1 Add `CapabilityRegistry` in `app/orchestration/registry.py`
    - `AgentDescriptor` (name, capabilities, permitted tools, delegation permission), `match(step)`, `get`, `tool_allowed`, and a default agent table
    - Wrap the existing tool dispatch in `app/tools/registry.py` with a `tool_allowed` check that raises `PolicyViolation`
    - _Requirements: 12.1, 12.2, 12.3, 12.4_

  - [x] 10.2 Implement `app/orchestration/delegation.py`
    - `MAX_DELEGATION_DEPTH = 2` (depth 0 is the orchestrator; a request at depth 2 is rejected with a `DelegationError` returned to the requester), `request_delegation`, and `ParallelCapScheduler` (cap from `settings.parallel_cap`, FIFO queue for the excess, each request served exactly once)
    - Sub_Agents share the parent's `BudgetTracker`, and register their futures with `RunCancellation`
    - Orchestrator-only guard: final aggregation, patch approval and memory writes raise an error when the caller is at depth 1 or 2
    - _Requirements: 2.2, 12.6, 12.7, 12.8, 12.9, 12.10, 12.12, 12.13_

  - [x] 10.3 Implement Task_Context, lifecycle records and the capability-gap policy
    - `app/orchestration/task_context.py`: build the task-specific context only (no full conversation, repository or memory)
    - `app/orchestration/lifecycle.py`: `AgentLifecycleRecord` (why spawned, who spawned, objective, tools, discoveries, usefulness, why finished or failed) with change events for SSE
    - `app/orchestration/gap_policy.py`: evaluate a reported capability gap against the delegation policy (registry match, depth, cap, budget) and start the specialist only when it permits
    - _Requirements: 12.5, 12.11, 13.1, 13.2, 13.3, 13.4_

  - [x] 10.4 Wire delegation into the run
    - Add `capability_registry` and the scheduler to `RunContext` and `app/runtime.py`; add `app/nodes/delegate.py` and call it from `investigation_debate`; pass the registry to the planner; expose `agents` (tree by depth with lifecycle records) in the run record and SSE stream
    - _Requirements: 12.2, 12.4, 12.5, 12.11, 13.4_

  - [ ] 10.5 Write the combined M5 test file `tests/test_m5_delegation.py`
    - Property tests (tagged): **Property 12: Delegation depth and parallel cap are enforced** (12.6 to 12.10); **Property 13: Orchestrator-only operations reject sub-agent callers** (12.13)
    - Example tests: tool permission enforcement raises `PolicyViolation`; a step with no matching agent goes to the orchestrator; a sub-agent's LLM, token and tool consumption lands on the parent tracker and its start counts toward `sub_agents`; the Task_Context contains no full conversation or memory; lifecycle records are created, appended and closed with events; a capability gap is accepted or refused per policy; the default parallel cap is 3
    - _Requirements: 2.2, 12.1, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9, 12.10, 12.11, 12.12, 12.13, 13.1, 13.2, 13.3_

  - [ ]* 10.6 Write extra tests for scheduler cancellation
    - Queued requests are dropped on cancel and active futures end within 10 s
    - _Requirements: 2.5, 12.10_

- [ ] 11. Checkpoint M5 - Ensure all tests pass
  - Run `pytest tests/test_m5_delegation.py` plus earlier milestone tests. Ensure all tests pass, ask the user if questions arise.

- [ ] 12. M6 Evidence aggregation, hypothesis lifecycle and verified learning loop
  - [x] 12.1 Implement `app/evidence/agent_result.py`
    - Pydantic `AgentResult` (status, findings, evidence refs, memory candidates), validation at the aggregation boundary (invalid results are excluded and listed in `invalid_results`), `aggregate_results` that keeps each source agent and evidence reference, conflict detection, and failed, timed-out or invalid agents contributing no findings
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6_

  - [x] 12.2 Implement `app/evidence/hypothesis_ledger.py`
    - `propose` (status `proposed`) and `resolve(verdict, conditions)`: PASS gives `confirmed`, FAIL gives `failed` with conditions recorded, INCONCLUSIVE gives `unresolved`. Use the requirements' status name `failed` (see the reconciliation note); add `confirmed_for` and `failed_for` helpers. Persist the ledger with the run.
    - _Requirements: 15.1, 15.3, 15.4, 15.5_

  - [x] 12.3 Implement `app/memory/learning.py`
    - `promote(ctx, final_report)`: a no-op for runs that are not `completed` (cancelled or `budget_exhausted`); promote each candidate only on its own non-empty supporting evidence, regardless of the run verdict (confirmed hypothesis to `verified`; failed hypothesis to `failed` with conditions); discard candidates with no evidence; never write `proposed` or `unresolved` hypotheses
    - Attach source run IDs and evidence provenance; when a candidate matches an existing entry, update it in place, merge run IDs and provenance, and create no duplicate. Writes use origin `orchestrator`.
    - _Requirements: 2.7, 15.2, 15.6, 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7_

  - [x] 12.4 Wire aggregation, the ledger and the learning loop
    - In `app/nodes/delegate.py` and `investigation_debate`: validate and aggregate `AgentResult`s, convert `DelegationError` or sub-agent failure into a recorded failure with an orchestrator fallback and no fabricated finding, and record hypotheses and resolve them from the verification verdict
    - Add `hypothesis_ledger` to `RunContext` and `app/runtime.py`; call `promote` from `app/nodes/report.py`; expose `hypotheses`, newly written memory IDs and the aggregate record in the run record and SSE
    - _Requirements: 14.3, 14.5, 14.6, 15.1, 15.3, 15.4, 15.5, 16.1, 16.6, 18.7_

  - [ ] 12.5 Write the combined M6 test file `tests/test_m6_learning.py`
    - Property tests (tagged): **Property 3: Cancelled or budget-exhausted runs produce no learned memory** (2.7); **Property 14: Agent_Result validation and aggregation integrity** (14.2, 14.3, 14.4, 14.6); **Property 15: Hypothesis lifecycle transitions follow the verdict** (15.1, 15.3 to 15.6, with `failed` as the status name); **Property 16: Learning promotion is gated per-candidate by its own evidence, independent of run verdict** (16.1 to 16.4); **Property 17: Promotion provenance and deduplication** (16.6, 16.7)
    - Example tests: invalid and failed sub-agents are excluded and recorded; conflicting findings are listed; a `proposed` or `unresolved` hypothesis is never written; a failed hypothesis with evidence is stored with `verification_status="failed"` and its conditions; an Agent_Result candidate with no evidence is dropped; a repeated candidate updates the entry in place
    - _Requirements: 2.7, 14.2, 14.3, 14.4, 14.5, 14.6, 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7_

  - [ ]* 12.6 Write extra tests for the ledger and the report node
    - The ledger persists with the run record; `promote` is not called for non-completed runs
    - _Requirements: 2.7, 15.1_

- [ ] 13. Checkpoint M6 - Ensure all tests pass
  - Run `pytest tests/test_m6_learning.py` plus earlier milestone tests. Ensure all tests pass, ask the user if questions arise.

- [ ] 14. M7 Frontend integration and end-to-end demonstrations
  - [x] 14.1 Add backend settings endpoints and finish run-record exposure
    - `GET`/`PUT` settings endpoints limited to seed count, Parallel_Cap and the Budget limits; values apply to subsequent runs; an out-of-range value is rejected with the valid range
    - Confirm the run record and SSE stream carry `plan`, `plan_revisions`, `agents`, `memory_influence`, `memory_included_ids`, `hypotheses` and `cancelled` state as additive optional fields
    - Add `tests/test_m7_settings_api.py`: defaults match design.md, a saved value applies to the next run, an out-of-range value is rejected with the valid range, and the settings surface contains only seed count, Parallel_Cap and the Budget limits
    - _Requirements: 6.5, 11.5, 13.4, 17.1, 19.1, 19.2, 19.3_

  - [x] 14.2 Extend the frontend data layer
    - `frontend/src/data/RunStore.ts`: add `plan`, `plan_revisions`, `agents`, `memory_influence`, `memory_included_ids`, written memory IDs, `hypotheses`, and `cancelled` handling, all driven by the single SSE stream
    - `frontend/src/api/client.ts` and new `frontend/src/hooks/useMemory.ts`: memory search, update and delete, project switch, plan approval, cancel, and settings calls
    - _Requirements: 17.1, 17.7, 17.13, 19.1_

  - [x] 14.3 Build `PlanView` with revisions
    - Show the plan with per-step status; for a complex run awaiting approval show Approve and Edit controls (add, remove, reorder and edit steps) and POST the final plan on Approve; list `Plan_Revisions` with their reasons
    - _Requirements: 10.6, 17.2, 17.3, 17.4_

  - [x] 14.4 Build `AgentTreeView`
    - Render agents as a tree by Delegation_Depth with status, lifecycle record and Agent_Result, updated live from the store
    - _Requirements: 13.4, 17.5_

  - [x] 14.5 Build the `MemoryIntelligence` view, the per-run panel and minimal settings UI
    - Page at `/memory` (register it in `App.tsx`): list entries (category, status, conditions, provenance), FTS search, update, delete, project switch, and request-error display
    - Per-run panel: retrieved entries, the influence record, newly learned entries and provenance
    - A minimal settings form for seed count, Parallel_Cap and Budget limits that shows the valid range on rejection
    - _Requirements: 5.2, 5.3, 6.2, 6.3, 17.6, 17.7, 17.8, 19.1, 19.3_

  - [x] 14.6 Build `EvidenceView` with deterministic renderers
    - One pure renderer per typed evidence item, no raw JSON as the primary view, and an interactive detail on selection
    - _Requirements: 17.9, 17.10_

  - [x] 14.7 Mount the views, add the cancel control and respect reduced motion
    - Mount `PlanView`, `AgentTreeView`, the per-run memory panel and `EvidenceView` in `InvestigationWorkspacePage`; add a Cancel control that calls the cancel endpoint and shows the cancelled state; disable non-essential animation under `prefers-reduced-motion`; keep the existing visual identity
    - _Requirements: 17.1, 17.11, 17.12, 17.13_

  - [ ] 14.8 Write core frontend component tests (existing vitest only)
    - `PlanView` (Approve and Edit shown for a complex run awaiting approval, Approve posts the edited plan, revisions and step status shown); `AgentTreeView` (tree by depth, status, lifecycle, result); `MemoryIntelligence` (list, search, delete, error display, influence panel with a mocked client); `EvidenceView` (each renderer output is deterministic, no raw JSON as the primary view, selection shows detail); `RunStore` handling of the new fields and `cancelled`; reduced-motion respected
    - _Requirements: 6.2, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.10, 17.11, 17.13_

  - [ ] 14.9 Write the end-to-end acceptance scenarios `tests/e2e/test_adaptive_scenarios.py`
    - Eight scenarios with a fake LLM, a temporary workspace and a temporary memory DB, one test per requirement 18 clause: (1) a simple question runs immediately with no plan approval; (2) a complex investigation shows an editable plan, waits for approval, then runs the approved plan; (3) several Sub_Agents are spawned dynamically and their valid results are aggregated into one record; (4) a relevant prior memory entry shows up in the influence record for specialist selection or strategy; (5) a failed hypothesis with evidence is kept with its conditions and a later run on the same project retrieves it; (6) a verification-confirmed finding is promoted to a `verified` entry; (7) a failing Sub_Agent leads to a graceful fallback with no fabricated finding; (8) the full cycle (retrieve, plan, delegate, aggregate, verify, learn) makes the learned entries available to a later investigation on the same project, which uses them as recorded in its influence record
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 18.8_

  - [ ]* 14.10 Write extra frontend tests for the settings form
    - Out-of-range rejection shows the valid range
    - _Requirements: 19.3_

- [ ] 15. Final checkpoint M7 - Ensure all tests pass
  - Run the full `pytest` suite (including `tests/e2e`) and the existing `vitest --run` frontend suite. Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked `*` are optional extra tests. All critical-invariant tests (2.8, 4.5, 6.5, 8.5, 10.5, 12.5, 14.8, 14.9) are required.
- Milestones are strictly sequential. Within a milestone, waves run in parallel only for tasks that edit different files: for example 2.1 (`settings.py`), 2.2 (`graph/context.py`) and 2.3 (new `subprocess_safety.py`).
- Each wiring task (2.4, 4.3, 6.4, 8.3, 10.4, 12.4, 14.7) connects its new module so nothing is left orphaned.
- The 17 properties come from design.md and are grouped by milestone into combined test files, each tagged `Feature: adaptive-intelligence, Property N: <text>`.
- No new frontend test dependencies. Do not add fast-check.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "2.2", "2.3"] },
    { "id": 2, "tasks": ["2.4", "2.6"] },
    { "id": 3, "tasks": ["2.5", "2.7"] },
    { "id": 4, "tasks": ["2.8", "2.9"] },
    { "id": 5, "tasks": ["4.1"] },
    { "id": 6, "tasks": ["4.2", "4.3"] },
    { "id": 7, "tasks": ["4.4"] },
    { "id": 8, "tasks": ["4.5", "4.6"] },
    { "id": 9, "tasks": ["6.1", "6.3"] },
    { "id": 10, "tasks": ["6.2"] },
    { "id": 11, "tasks": ["6.4"] },
    { "id": 12, "tasks": ["6.5", "6.6"] },
    { "id": 13, "tasks": ["8.1"] },
    { "id": 14, "tasks": ["8.2"] },
    { "id": 15, "tasks": ["8.3"] },
    { "id": 16, "tasks": ["8.4"] },
    { "id": 17, "tasks": ["8.5", "8.6"] },
    { "id": 18, "tasks": ["10.1"] },
    { "id": 19, "tasks": ["10.2", "10.3"] },
    { "id": 20, "tasks": ["10.4"] },
    { "id": 21, "tasks": ["10.5", "10.6"] },
    { "id": 22, "tasks": ["12.1", "12.2"] },
    { "id": 23, "tasks": ["12.3"] },
    { "id": 24, "tasks": ["12.4"] },
    { "id": 25, "tasks": ["12.5", "12.6"] },
    { "id": 26, "tasks": ["14.1", "14.2"] },
    { "id": 27, "tasks": ["14.3", "14.4", "14.5", "14.6"] },
    { "id": 28, "tasks": ["14.7"] },
    { "id": 29, "tasks": ["14.8", "14.9", "14.10"] }
  ]
}
```
