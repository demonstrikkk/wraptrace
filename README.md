# WarpTrace

WarpTrace investigates GPU and training incidents in an existing PyTorch
repository. It collects engineering evidence, runs a three-specialist debate
with evidence-weighted consensus, proposes a minimal patch to existing files,
applies it only to an isolated copy, verifies it with deterministic gates, and
promotes it to the original repository only after human approval.

Around that spine it is now an **adaptive agentic pipeline**:

- a **planner** proposes a typed plan after classification, pauses complex plans
  at a human gate, and **replans** when the debate leaves the plan in doubt;
- a **bounded delegation** stage spawns depth-1 sub-agents (and at most one
  depth-2 specialist) to work plan steps, with hard depth and count caps;
- a **memory store** (local SQLite + FTS5) learns from verified runs and feeds
  relevant prior incidents back into the plan prompt, with influence recorded;
- a **repository index / change map** and a **context builder** give prompts a
  budgeted view of the code instead of the whole tree;
- a **hypothesis ledger** and an **agent tree** make the reasoning auditable;
- per-run **budgets and cancellation** bound cost, and verification now runs
  **multiple seeds** against an allowlisted, process-tree-killed subprocess.

The system is built so that **the same pipeline runs in fixture mode and live
mode**. Only the three outbound ports change: SIE, the frontier model, and the
engineering tools. Nothing inside the graph knows which mode it is in.

## What the demo shows

The checked-in incident is a throughput regression: a commit raised
`batch_size` from 64 to 512 and set `num_workers` from 4 to 0. Throughput fell
from ~5,532 to ~2,575 samples/s.

```text
fixture tools  → INCONCLUSIVE   (all four gates pass, but the measured gates are recorded)
live tools     → PASS           (the same gates pass on measurements this host took)
```

Verified on 2026-12-06 with the rebuilt demo repository:

| Path | status | verdict | Evidence | Gates |
|---|---|---|---|---|
| `--tools fixture` | `inconclusive` | `INCONCLUSIVE` | 28 | build `live`; correctness, quality, performance `fixture` |
| `--tools live` | `completed` | `PASS` | 28 | all four `live` |

Both runs report `QUALIFIED_CONSENSUS` and the same one-line patch
(`num_workers: 0 → 4`). Multi-seed verification runs three seeds (7, 8, 9); the
fixture path returns `INCONCLUSIVE` for all three because the measured gates
consumed recorded evidence, and the live path returns `PASS` for all three. The
live performance gate measured **8820.19** patched vs **2574.82** current
samples/s (+242.6%, noise band 5.0%) and peak VRAM **2176 MB vs 2176 MB**.

With the template's dummy keys, `--tools live` makes only the *tools* live; SIE
and the frontier model stay on the fixture recordings, so the run mode is
`mixed` — that is the run behind the table above. With real keys, the same
command is fully live. Either way, the live-tools path runs the real training
script on CPU, so it works without a GPU. GPU telemetry reports `unavailable` on
such a host, and the debate proceeds without it rather than inventing a reading.

For a fully live run (SIE + frontier + tools), see
[Live providers](#live-providers-sie--deepseek).

## Quickstart

Python 3.12 is required.

```powershell
py -3.12 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env

# Build the two-commit demo repository (idempotent; also ensured by run_demo.py).
venv\Scripts\python.exe scripts\bootstrap_demo.py

# Fixture mode: no network, no spend, no GPU.
venv\Scripts\python.exe scripts\run_demo.py --no-approval
```

Expected result: `status: inconclusive`, `verdict: INCONCLUSIVE`, consensus
`QUALIFIED_CONSENSUS`, 28 evidence items, and four passing gates whose
`source_mode` is `fixture` for the measured gates.

> **`.env` is read, not ignored.** `run_demo.py` builds `Settings()` from `.env`
> (and the process environment), and the credential selects the mode. With the
> template's dummy keys the demo is free. **With real SIE/frontier keys in
> `.env`, even the plain `run_demo.py` calls SIE and the frontier model live and
> spends SIE credits** — the recorded fixture turns are used only when the
> credential is a dummy. The 2026-12-06 table above was produced with dummy
> provider keys, so no credits were spent. To force a guaranteed-free run
> regardless of `.env`:

```powershell
$env:SIE_API_KEY='dummy'; $env:FRONTIER_API_KEY='dummy'; $env:WARPTRACE_TOOLS='fixture'
venv\Scripts\python.exe scripts\run_demo.py --no-approval
```

Run the same graph with live engineering tools:

```powershell
venv\Scripts\python.exe scripts\run_demo.py --no-approval --tools live
```

Expected result: `status: completed`, `verdict: PASS`, a performance gate of
`8820.19` patched vs `2574.82` current samples/s, and a lifecycle that reaches
`PROMOTED` after approval. `run_demo.py` resets the tracked demo worktree to
the target commit and clears the demo run's artifacts and lifecycle record
before each run, so repeated demos start clean.

> **Rebuilding the demo repo.** `fixtures/repo` is generated and git-ignored.
> `ensure_demo_history` reuses an existing `.git` and never rewrites it, so if
> `fixtures/repo_src` changes, delete `fixtures/repo` and rerun
> `scripts/bootstrap_demo.py`. A stale built repo can make the recorded
> baseline (step count, loss) disagree with the recordings and fail the
> correctness/quality gates. `bootstrap_demo.py` also rewrites the incident's
> `base_sha`/`target_sha`, so those two lines in the tracked incident file
> change on every rebuild.

To exercise the human gate and the reject path:

```powershell
venv\Scripts\python.exe scripts\run_demo.py            # pauses, then a scripted approver resumes
venv\Scripts\python.exe scripts\run_demo.py --reject   # patch rejected, run ends rejected
```

The CLI demo resumes with a scripted approver (`demo-operator`). For an actual
operator decision, use the HTTP console below.

## Live providers (SIE + DeepSeek)

Every model boundary can run on the real Superlinked SIE account. One SIE key
serves both the SIE endpoints and the OpenAI-compatible chat gateway, so the
frontier model is DeepSeek running through SIE. Put placeholders — never a real
key — in `.env`:

```dotenv
# SIE: classifier, extractor, embeddings, reranker (and the chat gateway).
SIE_API_KEY=<your SIE key>
SIE_BASE_URL=https://api.superlinked.com
SIE_MODEL_CLASSIFIER=fastino/GLiNER2.5-Decide
SIE_MODEL_EXTRACTOR=gliner2-large-v1        # resolves to fastino/gliner2-large-v1
SIE_MODEL_EMBEDDING=Qwen/Qwen3-Embedding-4B
SIE_MODEL_RERANKER=Qwen/Qwen3-Reranker-4B
SIE_MODEL_REDACTOR=pii-redact               # configured, not wired (see below)

# Frontier model: DeepSeek via SIE's OpenAI-compatible gateway.
FRONTIER_API_KEY=<same SIE key>
FRONTIER_PROVIDER=openai
FRONTIER_BASE_URL=https://api.superlinked.com/v1
FRONTIER_MODEL=deepseek-ai/DeepSeek-V4.1-Flash-1017
# The gateway defaults to 1024 completion tokens and truncates structured JSON
# turns; raise the cap for reasoning + output.
FRONTIER_MAX_TOKENS=16384

# Engineering tools: live (no fixture recordings for novel incidents).
WARPTRACE_TOOLS=live
```

Why `FRONTIER_MAX_TOKENS` matters: on the 2026-12-02 run the gateway applied its
1024-token default, truncating every structured JSON turn before the cap was
set. With the cap raised, JSON turns and tool calls complete.

Why the extractor stays the short name: the fixture corpus records
`gliner2-large-v1`; `app/models/sie_live.py::resolve_model` maps that alias to
the owner-qualified live id, so fixture keys stay stable and live calls resolve.

Check the account and spend before a live run:

```powershell
# Health and settled balance/usage (Authorization: Bearer <SIE key>).
Invoke-RestMethod -Uri https://api.superlinked.com/v1/health -Headers @{ Authorization = "Bearer $env:SIE_API_KEY" }
Invoke-RestMethod -Uri https://api.superlinked.com/v1/usage  -Headers @{ Authorization = "Bearer $env:SIE_API_KEY" }
```

A fully live run uses the console/API (`POST /api/runs`), not `run_demo.py`,
because `run_demo.py` replays the recorded demo incident. On a host with no GPU,
the GPU and performance evidence is reported `unavailable`; the deterministic
verifier then refuses a `PASS` rather than inventing throughput. That rejection
is the system working, not a crash.

## Where SIE is used

Five SIE models do real work; the sixth configured id is not wired. All rows
below are exercised through `app/models/sie_live.py::LiveSIE`, and the observed
values come from the git-ignored `artifacts/` run reports and are summarised in
[`docs/LIVE_PROVIDERS.md`](docs/LIVE_PROVIDERS.md).

| Model | SIE call | Code path | Observed live result |
|---|---|---|---|
| `fastino/GLiNER2.5-Decide` | `SIE.extract` with `classification_request` (`INCIDENT_LABELS`) | `app/nodes/classify.py` → `app/nodes/common.py::sie_extract_resilient` | `THROUGHPUT_REGRESSION` at **0.95** (2026-12-06); **0.9107** (2026-12-02) |
| `fastino/gliner2-large-v1` | `SIE.extract` with `extraction_request` / `group_extraction_request` | `app/nodes/extract.py`, `app/logs/extract.py` | `symptoms: bottleneck` (2026-12-06); 12 in-run / 16 preflight entities (2026-12-02) |
| `Qwen/Qwen3-Embedding-4B` | `SIE.encode` | `app/nodes/history.py`, `app/logs/intelligence.py`, `app/nodes/logs.py`, `app/nodes/report.py` | 2560-dim vectors; embedding cosine for `HIST-001/002/003` was `0.82 / 0.54 / 0.42` in the 2026-12-06 live run `WT-20261206-170719-8c6d` |
| `Qwen/Qwen3-Reranker-4B` | `SIE.score` (rerank) | `app/nodes/history.py::retrieve_history` | preflight rerank scores `0.3610 / 0.00686 / 0.00301` (2026-12-02) |
| `deepseek-ai/DeepSeek-V4.1-Flash-1017` | OpenAI-compatible `POST /v1/chat/completions` | `LiveLLMFactory.for_role` — specialists, consensus, patch author, planner strategy, delegated sub-agents, chat | JSON turns and tool calls in live runs; a smoke turn returned `OK` in ~37 s |
| `superlinked/pii-redact` | **not called** | `app/models/sie_live.py::redact` uses local regex | Redaction is local (`app/tools/redaction.py`); the SIE redactor contract was not verified, so it is stated as unwired rather than claimed |

The classifier and extractor both use `SIE.extract` with a typed label set and
instruction; the difference is the label catalogue and output schema in
`app/sie_requests.py`. Retrieval embeds the incident and candidate incidents
with `SIE.encode`, then reranks with `SIE.score`; it is exact cosine over the
SQLite corpus, not an approximate-nearest-neighbour service.

On 2026-12-02, five full live runs (73 chat calls, 285,387 input / 143,733
output tokens, 25,841 credits) produced two `PASS` runs and exposed two real
bugs (the token cap and evidence-citation normalisation), both fixed and
regression-tested. See [`docs/LIVE_PROVIDERS.md`](docs/LIVE_PROVIDERS.md) for the
run matrix and the model-boundary evidence.

## HTTP console

```powershell
venv\Scripts\python.exe -m uvicorn app.api.main:app --port 8000
```

The React console lives in `frontend/`:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` to
`http://127.0.0.1:8000` by default; set `WARPTRACE_API_TARGET` to change it.
The backend also serves a minimal server-rendered console at
<http://127.0.0.1:8000> for API checks.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Modes, version, orchestrators, feature flags |
| `GET` | `/api/incidents` | Fixture and persisted incident summaries |
| `GET` | `/api/incidents/demo` | Demo incident payload |
| `GET` | `/api/incidents/{id}` | One fixture or persisted incident |
| `POST` | `/api/runs` | Start a run (202); optional `orchestrator` and per-run `tools_mode` |
| `GET` | `/api/runs` | Paginated runs; `status`, `verdict`, `run_mode`, `q` filters |
| `GET` | `/api/runs/{id}` | Session or persisted snapshot |
| `GET` | `/api/runs/{id}/report` | Final JSON report from artifacts |
| `GET` | `/api/runs/{id}/report.md` | Evidence-linked Markdown report |
| `GET` | `/api/runs/{id}/profiles` | Recorded profiles and deterministic comparison |
| `GET` | `/api/runs/{id}/evidence` | Evidence ledger |
| `GET` | `/api/runs/{id}/artifacts/{path}` | File under the run's artifact directory |
| `GET` | `/api/runs/{id}/events` | SSE timeline, including archived runs |
| `POST` | `/api/runs/{id}/approval` | Approve or reject the patch |
| `GET` | `/api/patches` | Runs with candidate or applied patches |
| `GET` | `/api/patches/{id}` | Patch, lifecycle, approval, and promotion detail |
| `GET` | `/api/patches/{id}/lifecycle` | Durable patch lifecycle record |
| `POST` | `/api/patches/{id}/approval` | Approval alias for the patch view |
| `GET` | `/api/verifications` | Runs with verification results |
| `GET` | `/api/verifications/{id}` | Verification gates and verdict |
| `GET` | `/api/tools` | Tool registry built from the real registrations |
| `GET` | `/api/orchestrators` | Registered workflows and nested orchestrators |
| `GET` | `/api/history` | Historical runs plus the fixture incident corpus |
| `GET` | `/api/history/incidents` | Historical incident corpus |
| `GET` | `/api/history/runs` | Historical run summaries |
| `GET` | `/api/settings` | Effective non-secret settings (model ids, budgets, flags) |
| `PUT` | `/api/settings` | Update a bounded subset of settings |
| `GET` | `/api/memory` | Memory entries (searchable) |
| `POST` | `/api/memory` | Write a memory entry |
| `GET` | `/api/memory/projects` | Known memory projects |
| `POST` | `/api/memory/projects/select` | Scope memory reads to a project |
| `GET` | `/api/memory/{id}` | One memory entry |
| `PATCH` | `/api/memory/{id}` | Edit a memory entry |
| `DELETE` | `/api/memory/{id}` | Delete a memory entry |
| `GET` | `/api/runs/{id}/memory` | Memory the run read and wrote |
| `POST` | `/api/runs/{id}/cancel` | Cooperative cancellation of an active run |
| `POST` | `/api/runs/{id}/plan-approval` | Approve/edit/reject a paused plan |

`/api/investigations` and `/api/investigations/{id}/...` are aliases for the
run endpoints. Run execution is selected through `app/orchestration`; the
`investigation` workflow is the HTTP entrypoint, while `debate` and `toolforge`
are nested orchestrators that require parent investigation state.

`POST /api/runs` accepts an optional `tools_mode` of `live` or `fixture` for that
run only. It overrides `WARPTRACE_TOOLS` without mutating server-wide settings;
omitting it uses the configured default. The effective layer is returned in the
snapshot's `layer_modes` and `tools_mode` fields.

A complex run pauses twice if both gates are enabled: once at `plan_gate`
(`POST /api/runs/{id}/plan-approval`) and once at the patch approval gate
(`POST /api/runs/{id}/approval`). `POST /api/runs/{id}/cancel` flips a
cooperative cancellation flag the graph checks between nodes and that the
bounded subprocess runner watches, so an in-flight training subprocess is killed
with its process tree.

`GET /api/runs/{id}/profiles` exposes recorded current/patched profiles and the
deterministic comparison. It is read-only and returns `disabled` when
`ENABLE_NSIGHT_PROFILING=false`. A missing, corrupt or unwritable profile database
is reported as `unavailable`, never as a run failure.

Run sessions are in-process. A finished run's report is also written to
`artifacts/<run_id>/report.json` and `artifacts/<run_id>/report.md`; an
interrupted run cannot be resumed after a process restart.

### Workspace views

The React console (`frontend/`) is a real workspace, not just a status page:

- **PlanView** — the proposed plan, its `simple`/`complex` class, and the
  approve/edit/reject controls for a paused `plan_gate`.
- **AgentTreeView** — the delegation tree (depth-1 sub-agents, one depth-2
  specialist) with each agent's status and findings.
- **EvidenceView** — the weighted ledger with `LIVE`/`FIXTURE` badges and
  artifact links.
- **MemoryRunPanel** — memory read by this run and memory it wrote.
- **ContextInspector** — the budgeted repository/memory context that reached the
  planner prompt.
- **CancelRunButton** — cooperative cancellation.
- **RunSettingsForm** — bounded settings edits via `GET/PUT /api/settings`.
- **DataModeBanner** — a persistent banner whenever any layer is not live.

## How a run works

```text
intake → preprocess/redact → SIE extract → SIE classify
      → plan_gate            (rule-based plan; live LLM may propose a strategy;
                              complex plans pause for human approval)
      → route
      → history, reproduction, GPU, training, source, log diagnostics (fan-out)
      → debate subgraph
            round 1: three specialists with their own read-only tools
            round 2: cross-agent critique, then each specialist answers the
                     critiques aimed at its own hypotheses
            consensus: support floor, contradiction check, dissent preserved
            optional: one discriminating experiment (config override)
            optional: Toolforge builds, sandboxes, registers, and runs one
                      whitelisted numeric tool when a calculation is missing
      → delegate_specialists (bounded depth-1 sub-agents, one depth-2 specialist)
      → replan_check         (replan only when the debate left the plan in doubt)
            └─ replan → re-gate added/changed steps of a complex plan
      → recommend → patch author → strict apply to an isolated copy
      → four verification gates over multiple seeds → human approval
      → promotion to the original repo → report
```

The log diagnostic fetches the current run's log directory, segments bursts,
collapses repeated templates, marks novel versus recurring groups, extracts
per-group facts with SIE (with a deterministic local fallback), and compares the
templates against a persistent historical incident index. The branch is additive:
the original five diagnostics and the debate structure are unchanged. See
[`docs/LOG_INTELLIGENCE.md`](docs/LOG_INTELLIGENCE.md) for the contracts.

The main graph is in `app/graph/builder.py`; the debate subgraph is in
`app/nodes/debate/graph.py`. The compiled main graph has **25 nodes**; the debate
subgraph has **12**.

### Adaptive layers

| Layer | Code | What it does |
|---|---|---|
| Planner | `app/planner/`, `app/nodes/plan.py` (`plan_gate`, `replan_check`, `replan`) | Builds a typed plan from the incident and change map; a live LLM may propose extra steps (clamped, and never in fixture mode); classifies `simple`/`complex`; pauses complex plans for approval when `PLAN_APPROVAL_REQUIRED` is on (the default). |
| Delegation | `app/nodes/delegate.py`, `app/orchestration/` | Spawns depth-1 sub-agents for plan steps and at most one depth-2 specialist, bounded by `budget_sub_agents` and the delegation depth cap. |
| Memory | `app/memory/` | Local SQLite + FTS5 store of verified fixes; retrieved entries reach the plan prompt and their influence is recorded per run. Not a vector store. |
| Repository index / change map | `app/repo/` | Indexes the repository and builds the change map the planner uses to scope steps. |
| Context builder | `app/context/` | Assembles a token-budgeted (`context_token_limit`, default 2000) repository + memory block for prompts. |
| Hypothesis ledger | `app/evidence/hypothesis_ledger.py`, `app/evidence/agent_result.py` | Tracks hypotheses, support, and resolution across the debate and delegation. |
| Budgets & cancellation | `app/graph/guard.py`, `app/graph/cancellation.py` | Per-run caps on LLM calls, tokens, tool calls, elapsed time, and sub-agents; cooperative cancellation that also kills subprocess trees. |
| Multi-seed verification | `app/verification/verifier.py` (`verification_seed_count`, default 3) | Runs the gates over several seeds and reports per-seed verdicts; a `PASS` requires all seeds to pass. |

### The diagram is checked, not drawn by hand

![WarpTrace pipeline](docs/graph.png)

`scripts/draw_graph.py` declares the node and edge sets explicitly, refuses to
draw an undeclared edge, and fails if a declared edge is missing. The test suite
compiles both graphs and asserts those sets are exactly the compiled topology:

```powershell
venv\Scripts\python.exe -m pytest tests/test_diagram_conformance.py -q
venv\Scripts\python.exe scripts\draw_graph.py
```

The end-to-end parity test asserts that the demo incident actually executes the
happy-path nodes — including `plan_gate` and `delegate_specialists` — in both
fixture and live-tool modes. `replan_check` is a pass-through node in the
compiled graph that emits no event, so it is asserted by diagram conformance
rather than by the runtime event stream. `tests/test_branches.py` drives the
branches the demo does not take (`human_review`, `retry_prepare`, and the
`decide_next` routing to experiment / toolforge / patch). Toolforge is a real
seven-stage subgraph: proposal, validation, source generation, sandbox
execution, registration, execution, and evidence.

### Evidence weighting

Every observation is written to one ledger with a fixed weight:

| Class | Weight | Example |
|---|---|---|
| measurement | 3 | benchmark, profiler, verifier gate |
| repository | 2 | git diff, source inspection |
| extraction | 1 | SIE classification or entity extraction |
| assertion | 0 | a model claim with no observation behind it |

Specialists cite **observation names** (`gpu.profile`, `code.diff`), never
runtime evidence IDs. The ledger resolves names to IDs; an invented name is
dropped and contributes zero. Consensus cannot upgrade a claim below the
support floor into a patch request. That rule is enforced in code
(`app/nodes/debate/consensus.py`), not only in the prompt.

### Verification

`app/verification/verifier.py` runs four gates against the patched worktree:

1. **build** — the script compiles and the config parses.
2. **correctness** — loss is finite and matches the baseline within tolerance.
3. **quality** — validation accuracy and loss do not regress beyond tolerance.
4. **performance** — patched throughput improves beyond the noise band and does
   not fall below the baseline.

The patched tree is measured with one warm-up run followed by
`performance_repeats` trials (default 3). Throughput is the median of the trials;
the gate reports the observed spread and widens the noise band to at least that
spread, capped at 25%, so a win smaller than the run-to-run variation cannot be
declared. Peak VRAM is compared against the baseline when the workload reports
it. Fixture mode replays one recorded metric set the same number of times and is
still blocked from producing `PASS`.

Verification runs over `verification_seed_count` seeds (default 3). Each seed
produces its own gate verdicts and the report records them in `seed_verdicts`;
the overall verdict is the worst seed. A `PASS` therefore requires every seed to
pass, which removes a lucky single-seed run as a false success.

The verdict matrix is deterministic:

- any failed mandatory gate → `REJECT`;
- all mandatory gates pass but any consumed fixture evidence → `INCONCLUSIVE`;
- all mandatory gates pass on live evidence → `PASS`.

The verifier is the only component allowed to return `PASS`. Subprocesses it
starts go through `app/verification/subprocess_safety.py::run_bounded`: an
allowlisted environment (no credentials), a timeout, a byte-capped capture, and
a process-tree kill on timeout or cancellation.

### CUDA and Nsight profiling

Profiling is optional and **disabled by default**. An ordinary run does not
create a profile database and does not require a GPU, `nvcc`, `nsys`, or `ncu`.
The GPU specialist receives two additional tools when the registry is built:

- `run_nsight_profiling` runs a bounded target under Nsight Systems (`nsys`) or
  Nsight Compute (`ncu`) and records the parsed kernel/counter summary.
- `query_profile_history` reads recorded current and patched profiles and the
  deterministic comparison (throughput, step time, VRAM, kernel time, SM/DRAM
  throughput and occupancy where present).

Enable live profiling explicitly:

```dotenv
WARPTRACE_TOOLS=live
ENABLE_NSIGHT_PROFILING=true
# Optional; empty means discover nsys/ncu on PATH.
NSYS_PATH=
NCU_PATH=
PROFILE_DB_PATH=./artifacts/profiles.sqlite3
```

On Windows, CUDA compilation needs the NVIDIA CUDA Toolkit (`nvcc`) and a Visual
Studio C++ toolchain (`vcvars64.bat`). `nsys` and `ncu` come from Nsight
Systems and Nsight Compute. If any of these is missing, the tool returns a
structured `unavailable` result; it never invents counters. An unwritable or
unavailable profile database is reported as a warning and does not fail an
otherwise valid benchmark.

The React workspace shows the same data in the **Profiling** tab, and patch
review shows the comparison beside the verification gates. These views are
read-only; unavailable profilers are labelled rather than simulated.

CUDA correctness is tri-state. `cuda_correct` is `true` only when the binary
prints an explicit pass marker, `false` only for an explicit failure marker,
and `null` otherwise. A transcript with timings but no correctness marker is
`inconclusive`, not a pass.

A tracked demo kernel lives at
`fixtures/cuda/vector_add_3d/vector_add_3D.cu`. The server-rendered console's
**Load CUDA demo** button points at that directory and uses
`vector_add_3D.cu` as the training command. It still requires
`WARPTRACE_TOOLS=live` and a working CUDA toolkit/GPU; otherwise the benchmark
reports `unavailable`. Do not rely on the untracked `live_tests/vector_add_3d`
directory.

### Repair routing

A rejection is not a generic retry. `app/verification/verifier.py` classifies it,
and `app/nodes/verify.py` retries only categories another patch can plausibly
fix:

| Category | Retryable | Meaning |
|---|---|---|
| `BUILD_FAILURE` | yes | the patched tree did not run |
| `CORRECTNESS_FAILURE` | yes | outputs changed beyond tolerance |
| `QUALITY_REGRESSION` | yes | validation quality dropped |
| `PERFORMANCE_REGRESSION` | yes | throughput still below baseline |
| `INCONCLUSIVE` | no | fixture evidence cannot prove a live claim |
| `FIXTURE_BLOCKED` | no | a mandatory gate consumed recorded evidence |
| `UNKNOWN` | no | no actionable gate failure |

The retry context carries the category, the failed gate rows, the failure
evidence IDs, the previous patch, and a category-specific repair instruction.
The repair budget is bounded by `MAX_REPAIR_ATTEMPTS`.

Before `git apply` runs, the patch is checked against `PatchPolicy` (existing
files only; no create, delete, or rename). A failing `git apply --check` gets one
deterministic `--recount` repair, which recomputes hunk counts from the diff body.
If that also fails, the patch is rejected and the attempts are recorded as
evidence. A patch is never guessed into place.

### Patch lifecycle and promotion

Every candidate is tracked in `artifacts/patch_lifecycle.sqlite3` with an explicit
state machine and append-only history. The graph moves through
`CANDIDATE_CREATED → APPLIED_TO_COPY → VERIFYING → VERIFICATION_* →
AWAITING_APPROVAL → APPROVED|REJECTED → PROMOTING → PROMOTED|PROMOTION_FAILED`.
Interrupted verification or promotion is reconciled to a non-promotable terminal
failure after a restart.

Promotion is a separate node with its own preflight. It accepts only lifecycle
`APPROVED`, verification `PASS` with no fixture-backed gates, an unchanged
candidate digest and diff artifact, an existing `git-worktree` copy, and an
unchanged repository snapshot. It backs up the affected files, applies the same
strict diff to the original repository, confirms each promoted file hash matches
the verified copy, and restores the backup on any partial failure. Non-git
repositories can be applied and verified in a directory copy but cannot be
promoted automatically. Inconclusive or rejected candidates remain visible for
audit and are never promoted.

### Toolforge: build, sandbox, register, execute

Toolforge runs only when consensus selects `FORGE_TOOL` and supplies a
`requested_tool`. The model does **not** author Python. It authors a typed
numeric expression in a fixed DSL (`input`, `const`, `add`, `sub`, `mul`,
`div`), and the builder compiles that expression into a fixed Python template. The restriction is deliberate: validation stays decidable instead of
depending on an AST allowlist trying to outguess generated code.

The subgraph is seven real stages:

```text
tool_proposal → tool_builder → tool_validator → tool_sandbox
              → tool_register → tool_execute → tool_evidence
```

- **Validation** checks the name, input/output schemas, declared inputs,
  expression depth and node count, and every input binding. Bindings are dotted
  selectors inside `reproduction_result`, `incident_metadata`,
  `specialist_decision`, or `verification_result` — never environment variables,
  files, or network access.
- **Generation** writes a real module and scans its source with an AST policy
  before anything runs.
- **Sandbox** runs the module in a separate process with `python -I -S`, a clean
  environment, a dedicated working directory, a wall-clock timeout, and a
  JSON `{"value": number}` stdout contract. It runs a synthetic case and the
  actual bound inputs.
- **Registration** adds the tool to the per-run registry for the requesting
  agent only, with its source hash and artifact path.
- **Execution** records the returned value as evidence. A computation has weight
  1: it is reproducible, but it is not a measurement of the system.
- A rejected proposal is recorded as untrusted evidence with weight 0, and no
  tool is registered.

`tests/test_toolforge.py` executes the compiled subgraph, including the accepted
path, a forbidden binding, a runtime division by zero caught by the sandbox, and
source-scanner rejection.

### MCP tool access

An external MCP server can be attached to a run. It is a real subprocess
speaking MCP over stdio, not an in-process function wearing an MCP label.

```powershell
$env:WARPTRACE_MCP_SERVER = "app.mcp.server"
$env:WARPTRACE_MCP_AGENTS = "code_specialist"
$env:WARPTRACE_MCP_TOOLS  = "read_repository_file,list_repository_files,repository_summary"
```

At run setup the runtime launches `python -m <module> --repo-root <repo>`, lists
the server's tools over MCP, filters them through the allowlist, and registers
only those for the configured agents. Every call consumes the `mcp_calls`
budget and is timed. A configured server that cannot start is a hard error; the
run never silently degrades to no tools.

`app/mcp/server.py` is a real read-only server for the investigated repository.
It enforces the same `PathPolicy` as the in-process tools, so a path escape is
refused on the server side. `tests/test_mcp.py` launches it as a subprocess,
discovers its tools, calls them, and checks the allowlist and path policy.

### Observability and reproducibility

Each run writes three separate artifacts under `artifacts/<run_id>/`:

- `manifest.json` — mode resolution, Python/platform, non-secret configuration
  fingerprint, incident text hash, base/target revisions, and the full executed
  graph node list, including subgraph paths. Credentials are excluded by
  construction: the manifest is built from an allowlist, not by dumping settings.
- `events.jsonl` — append-only events with `ts`, `run_id`, `node`, `message`, and
  optional structured fields, written while the run is executing.
- `metrics.json` — counters and observations with labels kept in the key
  (`llm_calls{role=gpu_specialist,turn=critique}`), plus the budget snapshot.

`report.json` embeds the metrics and the ledger, so the evidence and the cost of
producing it travel together.

## Provider modes and the fake-key contract

`app/config/providers.py` is the only place that classifies credentials.

A credential is a **test credential** only when it is one of the exact words
`dummy`, `fake`, `test`, `offline`, `changeme`, or starts with
`sk-sie-dummy-`, `sk-sie-test-`, `sk-dummy-`, `sk-test-`, `dummy-`, or
`fake-`.

- A test credential selects the fixture implementation for that port.
- A missing/empty credential is **not** dummy. It raises `ConfigError` in live
  mode instead of silently falling back.
- `WARPTRACE_TOOLS` selects the tool layer explicitly (`fixture` or `live`),
  because tools have no credential of their own.
- A live frontier provider also requires an explicit `FRONTIER_MODEL`.

The three ports are declared in `app/models/ports.py`:

- `SIEPort` — classify, extract, encode, score, redact;
- `LLMFactory` — one chat model per role;
- `ToolRegistry` — per-run tools bound to a repository and policy.

`ProviderModes.run_mode` is `fixture`, `live`, or `mixed`, and every report
records the three layer modes.

## Fixtures are recordings, not inventions

Fixture mode is not a mock of the pipeline. It replaces the network boundary:

- **SIE** replays a response only for an exact request key, computed as
  `sha256(model + items + labels + output_schema + instruction)[:16]`. A changed
  prompt changes the key and raises `FixtureMiss`; it never falls back to a
  nearby recording.
- **LLM** replays ordered turns per role from `fixtures/llm/<role>.json`. Running
  out raises `FixtureExhausted`.
- **Tools** read recorded measurements from `fixtures/runs/<run_id>/`.

The demo recordings are produced by `scripts/make_demo_fixtures.py`. The
counterfactual metrics are **measured** by running the real `train.py` with the
patched configuration, not copied from the baseline. Re-run the generator after
changing the incident text or the request builders.

There is no live-capture script in this build. Recordings are curated and
measured; capturing them from a live account is a documented next step, not a
hidden behaviour.

## Safety boundaries

These checks run before a filesystem read, a subprocess, or `git apply`:

- **Path policy** — relative paths only, inside the approved repository,
  allowlisted extensions, symlink escapes rejected.
- **Command policy** — only `python <script>.py ...`; shell metacharacters,
  absolute paths, and `..` arguments rejected.
- **Patch policy** — existing files only; no new files, deletions, renames, or
  `/dev/null`.
- **Artifact policy** — artifact references cannot be absolute or contain `..`.
- **Worktree isolation** — candidate patches are applied only to a disposable git
  worktree (or a directory copy for non-git repos); the investigated repository
  is untouched until promotion.
- **Redaction** — secrets, private keys, emails, IPs, and home paths are removed
  before text reaches a model.
- **Human gate** — only `PASS` candidates can reach promotion, and promotion
  requires an approved lifecycle record. Inconclusive and rejected candidates
  never promote. `approval_required=false` remains an explicit demo override.
- **Promotion revalidation** — the original repository HEAD, status, touched-file
  hashes, candidate digest, diff artifact, and verified copy are checked again
  immediately before promotion. Conflict and partial failures roll back.
- **Toolforge** — fixed expression grammar, schema/input validation, AST scan,
  separate-process sandbox, and a per-run registration for one agent.
- **MCP** — tool allowlist, configured agents only, per-call budget, server-side
  path policy, and a hard failure when a configured server is unreachable.
- **Budgets** — repair attempts, tool steps, debate rounds, specialist calls,
  experiments, MCP calls, generated-tool calls, and forged tools are bounded.
- **Delegation** — sub-agents are capped in depth (depth-1, plus at most one
  depth-2 specialist) and in count (`budget_sub_agents`, default 20); a
  delegated agent inherits the parent's policy and cannot widen it.
- **Per-run budgets** — `budget_llm_calls`, `budget_estimated_tokens`,
  `budget_tool_calls`, `budget_elapsed_s`, and `budget_sub_agents` bound cost;
  a run stops with preserved dissent rather than overspending.
- **Cancellation** — `POST /api/runs/{id}/cancel` sets a cooperative flag the
  graph checks between nodes; the bounded subprocess runner also kills the
  training process tree when the flag flips.
- **Subprocess safety** — the verifier and the CUDA runner's training/compile
  runs start processes through `run_bounded` with an allowlisted environment (no
  `*_KEY`/`*_TOKEN`/`*_SECRET` leakage), a timeout, a byte-capped capture, and a
  process-tree kill. The `cuda_runner` probes, `gpu_tools.py`, `nsight.py`,
  `patch_ops.py`, and `toolforge/sandbox.py` still use plain `subprocess.run`;
  see [`docs/EXECUTION_SECURITY.md`](docs/EXECUTION_SECURITY.md).
- **Memory scoping** — memory reads are scoped to a selected project, and a run
  records exactly which memory ids it read and wrote.
- **Multi-seed verification** — a `PASS` requires every verification seed to
  pass, not one lucky seed.

The unsafe-action tests live in `tests/test_policy.py` and
`tests/test_redaction.py`; subprocess and multi-seed safety are covered by
`tests/test_m1_verification_safety.py`.

## Tests and checks

```powershell
venv\Scripts\python.exe -m pytest tests -q
venv\Scripts\python.exe -m pytest tests -m slow -q
venv\Scripts\python.exe -m ruff check app scripts tests conftest.py
venv\Scripts\python.exe -m mypy
```

The suite covers reducers, ledger arithmetic, path/command/patch policy,
redaction, log normalisation/segmentation/grouping, historical retrieval and
novelty, patch recount repair, repeated-trial performance statistics, the
verifier matrix and failure categories, the HTTP approval flow, diagram
conformance against the compiled graphs, the branches the demo does not take,
critique/response grounding, the Toolforge subgraph, the real MCP client and
server, manifest/metrics/event-log artifacts, and an end-to-end parity test that
runs the same incident with fixture tools and live tools and asserts that only
provenance and the verdict differ.

Newer coverage added with the adaptive pipeline: `test_m1_verification_safety.py`
(multi-seed verdicts and bounded subprocess behaviour), `test_m2_memory.py`
(memory store, project scoping, and influence recording), `test_upstream_compat.py`
(pinned upstream API compatibility), and `test_chat_stream_transport.py`
(streaming chat transport). The `slow` marker covers the end-to-end runs.
Everything else is fast.

## Layout

```text
app/
  api/            FastAPI surface, run manager, server-rendered console
  config/         settings and the single mode-resolution function
  context/        token-budgeted repository/memory context builder
  evidence/       artifact store, weighted ledger, hypothesis ledger, agent results
  graph/          state schema, runtime context, main graph builder, budgets, cancellation
  logs/           bounded log fetch, bursts, templates, historical index
  mcp/            real stdio client and read-only repository server
  memory/         local SQLite + FTS5 memory store
  models/         ports, schemas, live and fixture SIE/LLM implementations
  nodes/          intake through report, planner/delegation, log intelligence, debate
  orchestration/  registered workflows and nested orchestrators
  planner/        typed plan model, heuristic builder, strategy proposal, revisions
  reporting/      evidence-linked Markdown report renderer
  repo/           repository index and change map
  toolforge/      expression schema, compiler, sandbox, and build subgraph
  tools/          policy, registry, git/GPU/training tools
  verification/   deterministic gates, failure categories, verdict matrix,
                  subprocess_safety.py (allowlisted env, process-tree kill)
  observability.py  manifest, labelled metrics, JSONL event log
fixtures/
  repo_src/       the two-commit demo repository's tracked sources
  repo/           the built demo repository (generated, with git history)
  incidents/      demo incident payload
  logs/           current-run multi-file log corpus for WT-001
  history/        historical incident corpus and per-run log directories
  runs/           recorded tool measurements
  sie/, llm/      recorded SIE responses and model turns
scripts/
  bootstrap_demo.py       rebuild the demo repository history
  make_demo_fixtures.py   regenerate recordings and measured metrics
  run_demo.py             end-to-end CLI runner
  draw_graph.py           checked topology in, PNG out
docs/
  PLAN.md                 architecture and build plan
  LOG_INTELLIGENCE.md     log/history contracts and upgrade record
  reference/              source blueprints
```

## Known limitations

- **Toolforge computes, it does not read or execute.** The forge supports one
  pure numeric expression tool over already-recorded state. Repository reads,
  shell execution, and file writes remain in-process tools under policy.
- **The bundled MCP server is read-only.** It exposes repository reads over
  stdio. It intentionally has no write path and no credential. Log intelligence
  is fetched by the run itself, not through MCP.
- **Log input is a bounded local directory.** The fetcher reads `.log`, `.txt`,
  `.out`, `.err`, and `.jsonl` under approved roots with byte/file caps. There is
  no object-store, syslog, or streaming ingestion path.
- **The historical index is SQLite, not a vector database.** It is sized for a
  demo corpus and uses exact embedding scans plus deterministic structural and
  metric scoring; it is not an approximate-nearest-neighbour service.
- **Fixture log extraction falls back locally.** SIE extraction is attempted
  first; a fixture miss produces a deterministic local classification stamped
  `local`, never a fabricated model response. At the node boundary a fixture
  miss is returned as a `call_error` rather than crashing the run (the strict
  `FixtureSIE` still raises, and strictness tests are unchanged).
- **Fixtures stay curated.** Live runs are not captured back into fixtures.
  Fixtures are curated and measured; capturing them from a live account remains
  a documented next step, not a hidden behaviour.
- **The plan strategy is live-LLM-only.** A live LLM may add clamped steps to
  the rule-based plan; fixture runs stay deterministic and never call the
  strategy model. Plan and replan edits are validated, not trusted.
- **Memory is local FTS5, not a vector store.** It is a small SQLite corpus for
  the demo, not a semantic retrieval service, and it is not shared across hosts.
- **The performance gate needs a runnable training command.** Without a real
  throughput/training command (for example a GPU-less host with no benchmark
  path), the performance gate reports `unavailable` and the deterministic
  verifier returns `REJECT` rather than a false `PASS`.
- **In-process run manager.** Completed runs persist as artifacts; active runs
  do not survive a restart.
- **CPU-only live tools.** `nvidia-smi` is optional; when absent, GPU evidence is
  marked unavailable rather than synthesised.
- **`create_react_agent` is deprecated upstream.** LangGraph 1.2.25 still ships
  it; migrating to `langchain.agents.create_agent` requires the `langchain`
  package and is deferred.
