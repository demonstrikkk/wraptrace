# WarpTrace — Implementation Plan

**Status:** implemented (2026-12-02); **extended 2026-12-06** with the adaptive
pipeline (planner, bounded delegation, replan, memory, context builder,
multi-seed verification, cancellation/budgets, subprocess safety). `README.md`
describes the current system; this file remains the design plan of record.
Where the implementation deliberately narrowed or changed a plan item, the
current-state note is at that section. See
`.kiro/specs/adaptive-intelligence/design.md` for the 2026-12-06 extension.
**Sources:** `docs/reference/01-blueprint-single-orchestrator.md`, `docs/reference/02-blueprint-multi-orchestrator.md`
**Date:** 2026-12-02 · **Extended:** 2026-12-06 · **Deadline:** 2026-12-07

---

## 1. Objective

Build WarpTrace: a hybrid engineering-investigation system for **existing** PyTorch training
repositories. It accepts an incident (a training failure or regression), gathers real evidence from
the repository and the GPU, runs a **multi-agent debate** over competing root causes, and either
recommends a fix or proposes a **minimal patch to existing files only** — which must pass a
deterministic verifier before it can be called successful.

Three layers, and the differentiator is the connection between them:

| Layer | What it is | Trust level |
|---|---|---|
| 1. Specialized intelligence | SIE models (GLiNER2.5-Decide, extraction, embeddings, rerank) + optional fine-tuned GLiClass | Probabilistic — produces *decisions*, never facts |
| 2. Agentic reasoning | LangGraph + 3 specialist orchestrators + consensus orchestrator + dynamic tool forge | Probabilistic — produces *hypotheses and plans* |
| 3. Deterministic proof | PyTorch runs, profiler, Git, worktree patching, verifier | Authoritative — produces *verdicts* |

The rule that makes this trustworthy: **layers 1 and 2 may never overrule layer 3.**

---

## 2. Non-negotiable constraints

These are the rules the build must not violate, regardless of schedule pressure.

### 2.1 Product constraints (from the briefs)

1. WarpTrace operates on **existing files only**. It never generates a new model or a new training script.
2. A patch may only touch paths that already exist and are inside the approved repository.
3. No `PASS` verdict unless every mandatory verification gate genuinely ran and passed.
4. Majorities are not evidence. Consensus is evidence-weighted.
5. The verifier is deterministic Python, never an LLM.
6. Every claim in the final report carries an evidence ID.
7. Unsupported or low-confidence incidents go to human review, not to autonomous repair.
8. Level 4 tool permissions (delete, push, system mutation) are prohibited in the MVP.

### 2.2 Engineering constraints (this session's instruction)

9. **The pipeline is fully real.** There is no `if DEBUG: return fake_data` anywhere in business
   logic. Fake data is injected at the *transport/provider boundary* and nowhere else.
10. **A dummy API key selects fixture mode.** When a dummy key is present, the system serves recorded
    responses. When a real key is present, it makes real calls. Same code path, same interfaces.
11. **Silence is forbidden.** A missing key is a hard startup error. It never degrades to fake.
12. **Fake data can never produce a PASS.** Verifier gates that consumed fixture evidence force
    `INCONCLUSIVE`.
13. **Fixture mode is loud.** Startup banner, `/api/health`, every run record, every evidence item,
    and a persistent UI banner.

---

## 3. What exists today

```
C:\Users\asus\Downloads\wraptrace\
├── .env                 SIE_API_KEY (real), TESTIN_IE_API_KEY (ambiguous)
├── requirements.txt     sie-sdk, dotenv
├── quickstart.py        encode() smoke test against api.superlinked.com
└── venv\
```

Notes before we build:

- `quickstart.py` calls `client.encode("BAAI/bge-m3", {"text": ...})` positionally. The SDK shape in
  blueprint 01 uses `Item(text=...)`. **Verify the installed `sie-sdk` signature before writing the
  adapter** — do not trust either form blindly.
- `.env` holds a live-looking SIE key in plaintext and a second variable `TESTIN_IE_API_KEY` that
  looks like a typo'd copy of it. That second variable must **not** be treated as a dummy-key
  trigger; it is ambiguous. Treat it as a stray credential and delete it.
- Because the real key has been sitting in a plaintext file in a Downloads folder, **rotate it**
  before the demo, and keep the new one out of any committed file.
- There is no git repository yet. Initializing one is step 0 of the build (see §15, Day 0).

### 3.1 Post-2 Dec additions (2026-12-06)

The implemented system is broader than this plan. These layers were added after
the 2026-12-02 build and are described in `README.md` and
`.kiro/specs/adaptive-intelligence/design.md`:

| Addition | Location | Plan delta |
|---|---|---|
| Planner + `plan_gate` / `replan_check` / `replan` | `app/planner/`, `app/nodes/plan.py` | New pre-routing stage and post-debate replan branch. |
| Bounded delegation | `app/nodes/delegate.py`, `app/orchestration/` | New post-debate stage spawning depth-1 sub-agents (one depth-2). |
| Memory (SQLite + FTS5) | `app/memory/` | §13's store is realised as a local FTS5 corpus with recorded influence, not a vector DB. |
| Repository index / change map | `app/repo/` | New; feeds the planner and context builder. |
| Context builder | `app/context/` | New; token-budgeted prompt context. |
| Hypothesis ledger / agent results | `app/evidence/` | New; extends the weighted ledger. |
| Budgets + cancellation | `app/graph/guard.py`, `app/graph/cancellation.py` | New per-run caps and cooperative cancellation. |
| Multi-seed verification | `app/verification/verifier.py` | `verification_seed_count` (default 3); `PASS` requires every seed. |
| Subprocess safety | `app/verification/subprocess_safety.py` | Allowlisted env, bounded capture, process-tree kill on the verifier and CUDA training/compile paths. |

The main graph now has **25 nodes** (the plan's N-numbering is diagram labels,
not the authoritative topology) and the debate subgraph has **12**.

---

## 4. Final architecture (merged v1 + v2)

v2 supersedes v1 **only** on the investigation stage. Everything else from v1 stands.

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│ FastAPI  ·  React/TS                                                        │
│ incident submit · run status · live node stream · evidence · diff · verdict │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │ astream(stream_mode="updates")
┌───────────────────────────────────▼─────────────────────────────────────────┐
│ LangGraph — main StateGraph                                                 │
│                                                                             │
│  N01 validate_input                                                         │
│  N02 preprocess_logs            (SIE redact)                                │
│  N03 extract_incident           (SIE GLiNER2)                               │
│  N04 classify_incident          (SIE GLiNER2.5-Decide)                      │
│  N05 route_incident             (deterministic Python)                      │
│  N06 retrieve_history           (SIE embed + rerank)                        │
│  N07 reproduce_incident         (tools)                                     │
│  N08 gpu_diagnostics  ─┐                                                    │
│  N09 training_diag    ─┼─ parallel join                                     │
│  N10 source_inspection ─┘                                                   │
│                                                                             │
│  N11 INVESTIGATION DEBATE  ◄── subgraph, see §8                             │
│                                                                             │
│  N12 recommend                  (reads consensus plan)                      │
│  N13 patch_proposal             (existing files only)                       │
│  N14 approval_gate              (interrupt)                                 │
│  N15 apply_patch                (git worktree)                              │
│  N16 independent_verifier       (deterministic, 4 gates)                    │
│  N17 retry_router                                                           │
│  N18 final_report                                                           │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼─────────────────────────────────────────┐
│ Runtime ports (injected, never in graph state)                              │
│   SIEPort      live | fixture                                               │
│   LLMPort      live | fixture        ← single place where modes are decided │
│   ToolPort     live | fixture                                               │
│   GitPort · ClockPort · ArtifactStore                                       │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Not building:** `create_supervisor()`, `langgraph-supervisor`, a swarm of five agents, or an
unrestricted code-execution agent.

---

## 5. Repository layout

```
wraptrace/
├── app/
│   ├── main.py                     FastAPI app + startup mode banner
│   ├── config/
│   │   ├── settings.py             pydantic-settings, all env in one class
│   │   └── providers.py            ★ THE ONLY place live/fixture is resolved
│   ├── api/
│   │   ├── routes.py
│   │   └── schemas.py              request/response models
│   ├── graph/
│   │   ├── state.py                WarpTraceState + reducers
│   │   ├── context.py              RunContext (ports, policy, budgets)
│   │   ├── builder.py              main StateGraph assembly
│   │   └── routing.py              every conditional-edge function, pure
│   ├── nodes/
│   │   ├── intake.py               N01
│   │   ├── preprocess.py           N02
│   │   ├── extract.py              N03
│   │   ├── classify.py             N04
│   │   ├── route.py                N05
│   │   ├── retrieve.py             N06
│   │   ├── reproduce.py            N07
│   │   ├── diagnostics.py          N08 + N09 + N10
│   │   ├── recommend.py            N12
│   │   ├── patch.py                N13
│   │   ├── approval.py             N14
│   │   ├── patch_apply.py          N15
│   │   ├── verify.py               N16
│   │   ├── retry.py                N17
│   │   ├── report.py               N18
│   │   └── debate/                 N11 subgraph — see §8
│   │       ├── graph.py
│   │       ├── specialists.py
│   │       ├── aggregate.py
│   │       └── consensus.py
│   ├── models/
│   │   ├── ports.py                SIEPort, LLMPort protocols
│   │   ├── sie_live.py
│   │   ├── sie_fixture.py
│   │   ├── llm_live.py
│   │   ├── llm_fixture.py
│   │   └── schemas.py              SpecialistResult, Hypothesis, Opinion, ...
│   ├── tools/
│   │   ├── registry.py             allowlist + per-agent tool grants
│   │   ├── policy.py               path/command/permission policy
│   │   ├── git_tools.py
│   │   ├── gpu_tools.py
│   │   ├── profiler_tools.py
│   │   ├── training_tools.py
│   │   ├── verification_tools.py
│   │   └── generated/              runtime-registered forged tools
│   ├── toolforge/
│   │   ├── proposal.py
│   │   ├── builder.py              LLM writes a single function
│   │   ├── validator.py            AST + policy + signature checks
│   │   ├── sandbox.py              subprocess, no net, no fs writes
│   │   └── registry.py             per-run lifetime, then archived
│   ├── mcp/
│   │   ├── gpu_server.py           FastMCP, Streamable HTTP, :8001
│   │   └── sie_connector.py        langchain-mcp-adapters client
│   ├── memory/
│   │   ├── store.py                SQLite: incidents, evidence, runs
│   │   ├── embeddings.py
│   │   └── retrieval.py
│   ├── verification/
│   │   ├── build_check.py
│   │   ├── correctness_check.py
│   │   ├── quality_check.py
│   │   └── performance_check.py
│   └── evidence/
│       ├── ledger.py               append-only, dedupe by evidence_id
│       └── refs.py
├── fixtures/                       ← all dev-time fake data lives here
│   ├── sie/                        recorded SIE responses, keyed by request hash
│   ├── llm/                        scripted model turns incl. tool_calls
│   ├── runs/                       gpu.json, profile.json, metrics.json per run
│   ├── repo/                       a small fake training repo (REPOSITORY_ROOT)
│   └── incidents/                  incident payloads for the demo
├── web/                            React + TS dashboard
├── tests/
├── scripts/
│   ├── record_fixtures.py          capture live responses → fixtures
│   └── demo.py                     the 90-second scripted run
├── artifacts/                      run outputs (gitignored)
├── docs/
│   ├── reference/                  the two stored blueprints
│   └── PLAN.md                     this file
├── .env.example                    ships with DUMMY keys by default
├── .gitignore
├── pyproject.toml
└── README.md
```

Rationale for deviations from blueprint 01:

- `config/providers.py` is new and is the single most important file in the project.
- `evidence/` is promoted out of `nodes/` because the ledger is cross-cutting.
- `toolforge/` is separated from `tools/` because generated code must never share a directory with
  hand-written, trusted tools.
- `nodes/investigate.py` becomes `nodes/debate/` per blueprint 02.

---

## 6. Provider modes — the fake-key contract

This is the section the whole "real pipeline, fake data" requirement rests on.

### 6.1 Principle

The pipeline has exactly three outbound boundaries:

| Boundary | Port | Live implementation | Fixture implementation |
|---|---|---|---|
| SIE inference | `SIEPort` | `sie-sdk` `SIEClient` | `FixtureSIE` reads `fixtures/sie/*.json` |
| Frontier reasoning | `LLMPort` (`BaseChatModel`) | Anthropic / OpenAI via LangChain | `FixtureChatModel` replays `fixtures/llm/*.json` |
| Engineering tools | `ToolPort` | real GPU, profiler, Git | `FixtureTools` reads `fixtures/runs/*` |

Everything above those boundaries — every node, every prompt, every route, every reducer, the whole
debate protocol, the whole verifier — is identical in both modes. **No node knows which mode is
active.** That is the guarantee.

### 6.2 Key classification

```python
# app/config/providers.py
class LayerMode(str, Enum):
    LIVE = "live"
    FIXTURE = "fixture"

_DUMMY_EXACT = {"dummy", "fake", "test", "offline", "changeme"}
_DUMMY_PREFIXES = ("sk-sie-dummy-", "sk-sie-test-", "sk-dummy-", "sk-test-")

def is_dummy_credential(value: str | None) -> bool:
    if not value:
        return False
    v = value.strip().lower()
    return v in _DUMMY_EXACT or v.startswith(_DUMMY_PREFIXES)
```

`TESTIN_IE_API_KEY` is deliberately **not** matched. It is not a documented convention and its
current value looks like a real key with a truncated tail. Ambiguous keys are the worst possible
trigger because they can silently turn a production run into a fixture run.

### 6.3 Resolution — one function, one call site

```python
@dataclass(frozen=True)
class ProviderModes:
    sie: LayerMode
    llm: LayerMode
    tools: LayerMode

    @property
    def run_mode(self) -> str:
        modes = {self.sie, self.llm, self.tools}
        if modes == {LayerMode.LIVE}:
            return "live"
        if modes == {LayerMode.FIXTURE}:
            return "fixture"
        return "mixed"


def resolve_modes(settings: Settings) -> ProviderModes:
    sie = LayerMode.FIXTURE if is_dummy_credential(settings.sie_api_key) else LayerMode.LIVE
    llm = LayerMode.FIXTURE if is_dummy_credential(settings.frontier_api_key) else LayerMode.LIVE
    tools = LayerMode(settings.tools_mode)  # explicit: live | fixture

    # Hard guard: live mode requires a real key. Never degrade to fake.
    if sie is LayerMode.LIVE and not settings.sie_api_key:
        raise ConfigError("SIE_API_KEY is unset. Set a real key, or use sk-sie-dummy-local.")
    if llm is LayerMode.LIVE and not settings.frontier_api_key:
        raise ConfigError("FRONTIER_API_KEY is unset. Set a real key, or use sk-dummy-local.")

    return ProviderModes(sie=sie, llm=llm, tools=tools)
```

Called exactly once, in `app/main.py` at startup, and the resulting `ProviderModes` is passed into
`build_providers()` and stamped into `RunContext`. No other module imports `is_dummy_credential`.

### 6.4 `SIEPort`

```python
class SIEPort(Protocol):
    mode: LayerMode
    def extract(self, model: str, items: Sequence[Item], schema: dict) -> list[dict]: ...
    def encode(self, model: str, items: Sequence[Item]) -> list[list[float]]: ...
    def score(self, model: str, pairs: Sequence[tuple[str, str]]) -> list[float]: ...
    def redact(self, text: str) -> RedactionResult: ...
    def health(self) -> ProviderHealth: ...
```

`FixtureSIE` resolves a response by:

1. `request_key = sha256(model + json(inputs, sort_keys=True))[:16]`
2. look up `fixtures/sie/<model_slug>/<request_key>.json`
3. if absent → raise `FixtureMiss(model, request_key, nearest_matches)`

**It never fabricates a response.** A miss is a loud test failure, not a silent success. This is what
stops fixture mode from hiding a real bug.

### 6.5 `LLMPort`

Use LangChain's own `BaseChatModel` interface so `ToolNode`, `bind_tools` and `tools_condition` work
unchanged:

```python
class FixtureChatModel(BaseChatModel):
    """Replays a scripted sequence of AIMessage turns, including tool_calls."""
```

Fixture files are ordered turn lists:

```json
[
  { "content": "I will inspect the dataloader config.", 
    "tool_calls": [{"name": "wt.inspect_existing_script", "args": {"path": "configs/train.yaml"}, "id": "c1"}] },
  { "content": "The worker count is unchanged; this does not support the dataloader hypothesis." }
]
```

Scripted `tool_calls` are what make a full agentic trace testable without spending tokens.

### 6.6 `ToolPort`

`WARPTRACE_TOOLS=live|fixture`. In fixture mode the GPU, profiler, training and Git tools read from
`fixtures/runs/<run_id>/` and `fixtures/repo/` instead of executing. Same miss-raises rule.

### 6.7 Provenance stamping and the PASS guard

Every `EvidenceRef` gains a field:

```python
source_mode: Literal["live", "fixture"]
```

The verifier enforces:

```python
def decide(gates: list[GateResult]) -> VerificationStatus:
    if any(g.source_mode == "fixture" for g in gates if g.mandatory):
        return "INCONCLUSIVE"      # never PASS on fake data
    if not all(g.passed for g in gates if g.mandatory):
        return "REJECT"
    return "PASS"
```

So a fixture-mode demo can show the full loop, and the loop will honestly end at `INCONCLUSIVE`
unless the mandatory gates ran live. That single line is the difference between a demo and a lie.

### 6.8 Visibility

| Surface | Shows |
|---|---|
| Startup log | `PROVIDER MODE: sie=fixture llm=fixture tools=fixture` |
| `GET /api/health` | `{"run_mode": "fixture", "layers": {...}}` |
| `RunRecord` | `run_mode` persisted on every run |
| Evidence API | `source_mode` per evidence item |
| UI | Persistent amber banner: "FIXTURE MODE — no real inference or GPU data" |

### 6.9 `.env.example` (ships dummy by default)

```dotenv
# --- Provider mode -------------------------------------------------------
# Any value matching the dummy convention switches that layer to fixtures.
# Use a real key to go live. Never leave this ambiguous.
SIE_API_KEY=sk-sie-dummy-local
FRONTIER_API_KEY=sk-dummy-local
WARPTRACE_TOOLS=fixture

# --- Live endpoints (ignored in fixture mode) ----------------------------
SIE_BASE_URL=https://api.superlinked.com
FRONTIER_MODEL=
ANTHROPIC_API_KEY=

# --- SIE MCP -------------------------------------------------------------
SIE_MCP_URL=http://127.0.0.1:8088/mcp
SIE_MCP_CONNECTOR_SECRET=

# --- WarpTrace -----------------------------------------------------------
REPOSITORY_ROOT=./fixtures/repo
ARTIFACT_ROOT=./artifacts

# --- Budgets -------------------------------------------------------------
MAX_REPAIR_ATTEMPTS=2
MAX_INVESTIGATION_TOOL_STEPS=8
MAX_DEBATE_ROUNDS=2
MAX_SPECIALIST_CALLS=9
MAX_FORGED_TOOLS=2
MAX_EXPERIMENTS=3
```

A fresh clone with `cp .env.example .env` runs the entire pipeline end to end at zero cost and with
no GPU. That is the development default.

---

## 7. State schema

Four domains, per blueprint 01 §4, extended with the debate fields from blueprint 02 §6.

```python
# app/graph/state.py
from typing import Annotated, Literal, TypedDict

IncidentType = Literal[
    "THROUGHPUT_REGRESSION", "GPU_MEMORY_OOM",
    "TRAINING_INSTABILITY", "CONFIGURATION_ERROR", "UNKNOWN",
]
Verdict = Literal["PASS", "REJECT", "INCONCLUSIVE"]
RepairDecision = Literal["RECOMMEND_ONLY", "PROPOSE_PATCH", "NEEDS_HUMAN"]
ConsensusStatus = Literal["CONSENSUS", "QUALIFIED_CONSENSUS", "UNRESOLVED"]


class EvidenceRef(TypedDict):
    evidence_id: str
    source: str
    source_mode: Literal["live", "fixture"]
    artifact_path: str | None
    summary: str
    observed_at: str
    git_sha: str | None
    trusted: bool


class Hypothesis(TypedDict):
    hypothesis_id: str
    agent_id: str
    claim: str
    confidence: float
    supporting_evidence_ids: list[str]
    contradicting_evidence_ids: list[str]
    proposed_experiments: list[str]
    status: Literal["PROPOSED", "SUPPORTED", "CONTRADICTED", "UNRESOLVED"]


class AgentOpinion(TypedDict):
    agent_id: str
    round_number: int
    hypotheses: list[Hypothesis]
    critique_of_others: list[dict]
    requested_evidence: list[str]
    proposed_next_actions: list[str]


class ToolProposal(TypedDict):
    proposal_id: str
    requested_by: str
    name: str
    purpose: str
    input_schema: dict
    output_schema: dict
    risk_level: Literal["low", "medium", "high"]
    execution_type: Literal["pure", "read_only"]
    status: Literal["PROPOSED", "BUILT", "REJECTED", "REGISTERED", "EXPIRED"]
    attempts: int


class WarpTraceState(TypedDict, total=False):
    # identity
    run_id: str
    thread_id: str
    run_mode: Literal["live", "fixture", "mixed"]
    run_status: str

    # input
    incident_text: str
    repo_root: str
    existing_script_paths: list[str]
    base_sha: str | None
    target_sha: str | None
    training_command: str | None

    # N01
    input_validation: dict
    repo_metadata: dict

    # N02–N05
    sanitized_log_ref: str | None
    redaction_summary: dict
    extracted_fields: dict
    incident_metadata: dict
    specialist_decision: dict
    routing_decision: dict

    # N06–N10
    historical_matches: list[dict]
    reproduction_result: dict
    gpu_observations: list[dict]
    training_observations: list[dict]
    code_context: dict
    suspect_commits: list[dict]

    # N11 debate
    opinions: Annotated[list[AgentOpinion], merge_opinions]   # dedupe (round, agent)
    debate_round: int
    tool_proposals: Annotated[list[ToolProposal], merge_by_id]
    consensus_status: ConsensusStatus | None
    consensus_plan: dict | None
    dissent: list[dict]
    investigation_experiments: list[dict]

    # N12–N18
    recommendations: list[dict]
    repair_decision: RepairDecision
    candidate_patch: dict | None
    patch_rationale: str | None
    approval_status: str | None
    worktree_id: str | None
    applied_patch_ref: str | None
    verification_result: dict | None
    retry_decision: str | None
    repair_attempt: int
    final_report: dict | None

    # cross-cutting
    evidence_refs: Annotated[list[EvidenceRef], merge_by_id]
    tool_events: Annotated[list[dict], append]
    errors: Annotated[list[dict], append]
```

Reducer notes (blueprint 02 §6 is explicit about this, and it matters):

- `append` is safe only for `tool_events` and `errors`, which are genuinely append-only logs.
- `opinions` must **not** use raw `append`. Three specialists running in parallel in the same
  superstep would append duplicate logical entries across rounds. `merge_opinions` keys on
  `(round_number, agent_id)` and replaces.
- `evidence_refs` and `tool_proposals` key on their IDs and replace on collision.
- Large payloads never enter state: profiler traces, log bodies and repo contents live in
  `artifacts/`; state holds `artifact_path` + hash + a one-line summary.

`RunContext` (immutable, injected at `invoke`) carries `sie`, `llm`, `tools`, `git`, `artifacts`,
`policy`, `budgets`, `modes`, and `clock`. **No credential ever enters graph state** — that is also
why the key never appears in a checkpoint or in a LangSmith trace.

---

## 8. The investigation debate subgraph (N11)

Blueprint 02 §1–§5, §9. This is the differentiator and the part most likely to be under-built, so
the protocol is specified concretely rather than left to prompt vibes.

### 8.1 Nodes

```text
debate_entry
   │  Send × 3   (parallel, isolated context)
   ├──────────────► gpu_specialist      (Agent A)
   ├──────────────► ml_specialist       (Agent B)
   └──────────────► code_specialist     (Agent C)
                        │
                  aggregate_opinions      ← dedupe, build shared evidence view
                        │
             ┌──────────┴───────────┐
             ▼                      ▼
      increment_round          consensus_round   ← Agent D: conflicts + evidence gaps
             │                      │
   cross_agent_critique             ├──► run_experiment ──┐
             │                      ├──► toolforge ───────┤
   specialist_response              └──► debate_exit      │
             │                          ▲                 │
             └──► aggregate_opinions ───┘◄────────────────┘
                  (bounded round loop)     (experiment/tool return to consensus)
```

The compiled graph has exactly twelve nodes: `debate_entry`,
`gpu_specialist`, `ml_specialist`, `code_specialist`, `aggregate_opinions`,
`increment_round`, `cross_agent_critique`, `specialist_response`,
`consensus_round`, `run_experiment`, `toolforge`, `debate_exit`. The older
`decide_next` / `critique_round` / `select_experiment` / `maybe_forge_tool`
names are gone; `decide_next` survives only as a routing function inside
`consensus_round`. `tests/test_diagram_conformance.py` asserts this shape.

### 8.2 Round semantics

| Round | What happens | Why |
|---|---|---|
| 1 | Three specialists analyse **independently**. They do not see each other. | Prevents anchoring on the first confident-sounding hypothesis. |
| 2 | Each specialist sees the others' hypotheses and must state: what it finds plausible, what is unsupported, what contradicts its own view, and which experiment would discriminate. | Forces engagement rather than parallel monologues. |
| 3 (only if gaps remain) | Consensus orchestrator selects **one discriminating experiment**, not "more data". | An experiment that cannot separate hypotheses is wasted budget. |
| Exit | `CONSENSUS` / `QUALIFIED_CONSENSUS` / `UNRESOLVED`, plus preserved dissent. | Honest stopping. |

### 8.3 Evidence weighting

The consensus orchestrator is instructed, and the code enforces, that a hypothesis's effective
support is:

```
support = Σ over supporting evidence: weight(source, kind)
weight:  profiler trace / benchmark / test result  = 3
         git diff / source inspection / config     = 2
         log-derived extraction                    = 1
         agent assertion with no evidence id       = 0
```

`weight = 0` items are recorded as `UNRESOLVED` claims and **cannot** be cited as support. This is
what makes "evidence-weighted, not majority-voted" a mechanism instead of a slogan.

### 8.4 Budgets (configurable, never hard-coded in the graph)

```python
MAX_DEBATE_ROUNDS = 2
MAX_SPECIALIST_CALLS = 9      # 3 agents × 3 rounds
MAX_FORGED_TOOLS = 2
MAX_TOOL_ATTEMPTS = 2
MAX_EXPERIMENTS = 3
```

A `BudgetTracker` lives on `RunContext`. Nodes call `budget.consume(...)` and the tracker raises
`BudgetExhausted`, which `decide_next` converts into a stop with preserved dissent — not into an
exception that kills the run.

### 8.5 Tool grants per specialist

| Agent | Read tools | Never |
|---|---|---|
| GPU | `collect_gpu_telemetry`, `capture_profiler_trace`, `run_training_benchmark` | patch, git push |
| ML | `inspect_training_metrics`, `detect_nan_inf`, `inspect_validation_quality` | patch, git push |
| Code | `inspect_existing_script`, `inspect_git_history`, `get_git_diff` | patch, git push |
| Consensus | none — it reads opinions and evidence only | all execution |

`patch`, `git push`, `git merge`, `delete_artifact` and arbitrary command execution are granted to
**no** agent in the debate. Repair is a separate stage with a human gate.

---

## 9. Dynamic tool creation (Toolforge)

Blueprint 02 §4. Scope for the MVP is deliberately narrow: **one demonstrated Level-0 tool**.

> **Implemented design change.** The model does not author a Python function. It authors a typed
> numeric expression in a fixed DSL (`input`, `const`, `add`, `sub`, `mul`, `div`).
> `app/toolforge/` compiles that expression into a fixed template, scans the generated source with an
> AST policy, and runs it in a separate `python -I -S` process with a clean environment, an empty
> temporary working directory, a wall-clock timeout, and a JSON `{"value": number}` contract. The
> real subgraph is `tool_proposal → tool_builder → tool_validator → tool_sandbox → tool_register →
> tool_execute → tool_evidence`. This keeps validation decidable and avoids an open-ended Python
> allowlist. Repository reads and command execution remain in-process policy-controlled tools.

### 9.1 Pipeline

```text
proposal (LLM emits a ToolProposal + a single Python function)
  → builder      write to app/tools/generated/<name>.py in an isolated temp dir
  → validator    AST + policy + signature checks
  → sandbox      subprocess: no network, no writes, 5 s CPU cap, 256 MB
  → tests        must pass the golden case supplied by the proposal
  → register     per-run registry entry with TTL
  → use          agent calls it; output becomes evidence
  → expire       archived to artifacts/, removed from registry at run end
```

### 9.2 Validator rules (all must pass)

| Check | Rule |
|---|---|
| Imports | allowlist only: `json`, `math`, `statistics`, `collections`, `itertools`, `re`, `typing` |
| Forbidden names | `eval`, `exec`, `compile`, `__import__`, `open`, `os`, `sys`, `subprocess`, `socket`, `requests`, `pathlib`, `shutil` |
| Forbidden attributes | `__globals__`, `__subclasses__`, `__builtins__`, `__code__` |
| Shape | exactly one top-level function, name matches proposal, typed params, JSON-serialisable return |
| Size | ≤ 120 lines, no top-level side effects |
| Determinism | called twice with the same input in the sandbox, outputs must match |

### 9.3 Permission levels

| Level | Example | Gate |
|---|---|---|
| 0 pure | compare two metric dicts, compute deltas | automatic if validated |
| 1 read-only | read approved repo file / artifact | sandbox + path policy |
| 2 controlled exec | run benchmark | policy + resource limits |
| 3 modify files | apply patch | human approval |
| 4 destructive | delete, push | **prohibited** |

MVP implements Level 0 and Level 1 only. Levels 2–4 are represented in the enum and policy table so
the boundary is explicit, not implicit.

### 9.4 Demo scenario

The GPU specialist needs a capability that does not exist: comparing memory allocation snapshots
across two runs, grouped by category. It emits
`compare_memory_snapshots(baseline_run_id, candidate_run_id) -> {memory_delta_mb, largest_changes}`.
The tool is forged, validated, sandbox-tested against a golden fixture, registered, called, and its
output becomes evidence `GPU-OBS-003` that shifts the consensus. That is the demo moment.

---

## 10. SIE integration

### 10.1 Live path

- One `SIEClient` per application lifetime, constructed in `build_providers()`.
- Timeouts (60 s), bounded retries (2, exponential), structured error mapping.
- Model availability checked at startup via `health()`; unavailable model = startup warning, not a
  crash, so a partially available account still demos.
- Adapter per model. **Do not** assume the response shape from the blueprint sketch; capture one real
  response with `scripts/record_fixtures.py`, inspect it, then write the adapter.

| Task | Model | Port method |
|---|---|---|
| Classification | `fastino/GLiNER2.5-Decide` | `extract` |
| Field extraction | `gliner2-large-v1` | `extract` |
| Redaction | `pii-redact` | `redact` |
| Embeddings | `Qwen3-Embedding-4B` | `encode` |
| Reranking | `Qwen3-Reranker-4B` | `score` |

### 10.2 SIE MCP

Run `uvx --from "sie-mcp==0.11.1" sie-mcp serve --host 127.0.0.1 --port 8088`, bound to localhost,
authenticated with `SIE_MCP_CONNECTOR_SECRET`. Connect via `MultiServerMCPClient`. **Call
`get_tools()` and print the catalogue before trusting it** — the documented Serverless MCP exposes a
fixed tool set (`answer_questions`, `extract_entities`, `redact_pii`, `generate_structured`,
`extract_structured`), not arbitrary model IDs.

### 10.3 SDK vs MCP decision rule

- **SDK** for anything the graph calls deterministically with a known model ID.
- **MCP** only for redaction and for tool-discovery demos where interoperability is the point.

Do not route everything through MCP. The MCP layer is a boundary, not an architecture.

---

## 11. WarpTrace MCP server

> **Implemented design change.** The shipped server is a real **stdio** MCP server
> (`app/mcp/server.py`), not FastMCP over Streamable HTTP. The runtime launches it with
> `python -m app.mcp.server --repo-root <repo>`, lists its tools through `mcp.client`, filters them
> through an allowlist, and registers them for configured agents only. Every call consumes the
> `mcp_calls` budget. The bundled server is read-only and exposes `read_repository_file`,
> `list_repository_files`, and `repository_summary`. A configured server that cannot start is a hard
> error. FastMCP/HTTP deployment remains a future transport option, not a requirement for the main
> graph.

Planned FastMCP surface, Streamable HTTP on `127.0.0.1:8001`, tools prefixed `wt.`:

`inspect_existing_script`, `inspect_git_history`, `get_git_diff`, `run_training_benchmark`,
`collect_gpu_telemetry`, `capture_profiler_trace`, `inspect_training_metrics`,
`run_correctness_check`, `run_quality_check`, `create_existing_file_patch`, `verify_candidate`.

Every tool body delegates to the same `ToolPort` used by the nodes, so live/fixture behaves
identically over MCP. No tool takes a filesystem path from the model — it takes a repo-relative path
that is resolved and validated server-side.

---

## 12. Verifier

Four deterministic gates, each returning `GateResult(gate, passed, detail, artifact_path,
source_mode, mandatory)`:

| Gate | Question | Fail means |
|---|---|---|
| build | does the existing script still run? | REJECT |
| correctness | outputs within numerical tolerance of baseline? | REJECT |
| quality | validation metric not degraded beyond threshold? | REJECT |
| performance | throughput/memory improved beyond noise band? | REJECT, or INCONCLUSIVE if noisy |

```python
def decide(gates):
    if any(g.mandatory and g.source_mode == "fixture" for g in gates):
        return "INCONCLUSIVE"
    if not all(g.passed for g in gates if g.mandatory):
        return "REJECT"
    return "PASS"
```

Noise handling: run the benchmark N times, require the improvement to exceed 2σ of the baseline
spread. Otherwise `INCONCLUSIVE`. Never round noise up into a win.

---

## 13. Memory and retrieval

SQLite is the MVP store: `incidents`, `runs`, `evidence`, `patches`, `verdicts`, `tool_archive`.
Embeddings cached in a `vectors` table as BLOBs. Qdrant is deferred until the incident corpus is
large enough to justify it — with a handful of demo cases, brute-force cosine over a list is faster
and simpler.

Retrieved historical fixes are **evidence, not instructions**. The consensus orchestrator sees them
with `source: historical` and weight 1, and cannot promote one to a plan without current-run
evidence.

---

## 14. API and UI

| Endpoint | Purpose |
|---|---|
| `POST /api/incidents` | submit incident, returns `run_id` |
| `POST /api/runs/{id}/start` | start the graph |
| `GET /api/runs/{id}` | current state snapshot |
| `GET /api/runs/{id}/events` | SSE stream of `astream(stream_mode="updates")` |
| `GET /api/runs/{id}/evidence` | evidence ledger |
| `GET /api/runs/{id}/report` | final report |
| `POST /api/runs/{id}/approval` | resume an `interrupt` with `Command(resume=...)` |
| `GET /api/health` | mode, model availability, MCP status |

UI (single page, dark, dense — this is an engineering console, not a marketing site):

1. Incident form (repo, script paths, SHAs, log reference, command).
2. Live node rail showing the current node and debate round.
3. Debate panel: three columns of hypotheses with evidence chips, then the consensus verdict and
   preserved dissent.
4. Evidence drawer with artifact links and a `LIVE`/`FIXTURE` badge per item.
5. Diff viewer with approve/reject.
6. Verdict card: PASS / REJECT / INCONCLUSIVE with per-gate results.
7. Persistent mode banner when not fully live.

---

## 15. Build order

Six days, four people. The order below front-loads the **walking skeleton** so that integration risk
is retired on day 1 rather than day 5.

### Day 0 — today (½ day)

- `git init`, `.gitignore` (`.env`, `artifacts/`, `venv/`, `__pycache__`), first commit.
- Rotate the exposed SIE key.
- `pyproject.toml` via `uv`; pin versions from `uv lock`, not from the blueprint's unversioned list.
- **Verify installed `sie-sdk` API** against `quickstart.py`; fix or replace the smoke test.
- `app/config/settings.py` + `providers.py` + `models/ports.py` + two fixture providers.
- `tests/test_providers.py`: dummy key → fixture; real key → live; missing key → raises; ambiguous
  key → raises.

**Gate:** `pytest tests/test_providers.py` green. This is the contract everything else depends on.

### Day 1 — walking skeleton

- `WarpTraceState`, `RunContext`, reducers, `evidence/ledger.py`.
- `builder.py` with 5 nodes: intake → preprocess → extract → classify → report.
- Fixture SIE + fixture LLM produce a complete run.
- `POST /api/incidents`, `GET /api/runs/{id}`, `GET /api/health`.
- `scripts/record_fixtures.py` working against the real key (this is how fixtures get made honestly).

**Gate:** one incident travels intake → report, entirely in fixture mode, no manual intervention.

### Day 2 — real SIE + diagnostics

- Live SIE adapter written against a *captured* response, not a guessed one.
- `gpu_tools.py`, `profiler_tools.py`, `training_tools.py`, `git_tools.py` with real implementations.
- Fixture counterparts reading `fixtures/runs/`.
- Parallel fan-out N08/N09/N10 with a join edge.
- Fixture repo under `fixtures/repo/` (a small real training script + config + a bad commit).

**Gate:** same incident, now with GPU/training/source evidence in state, in both modes.

### Day 3 — the debate

- Debate subgraph: fan-out via `Send`, `aggregate_opinions`, `consensus_round`, `decide_next`,
  `critique_round`, `update_evidence`, bounded loop.
- Three specialist prompts + consensus prompt.
- Evidence weighting implemented in code, not just in the prompt.
- `BudgetTracker` + `BudgetExhausted` → preserved dissent.

**Gate:** fixture incident produces three distinct hypotheses, one contradiction, one discriminating
experiment, and a `QUALIFIED_CONSENSUS` or `CONSENSUS` with dissent recorded.

### Day 4 — repair, approval, verifier

- `patch_proposal` with path validation (existing files only, inside repo, clean apply).
- `interrupt()` approval + `Command(resume=...)`.
- `apply_patch` in a `git worktree`.
- Four verifier gates + `decide()` with the fixture-mode guard.
- `retry_router` with `MAX_REPAIR_ATTEMPTS=2`.

**Gate:** approve → apply → verify, and a deliberate bad patch correctly returns `REJECT`.

### Day 5 — Toolforge + integration

- `toolforge/` validator, sandbox, registry.
- One forged tool end-to-end (`compare_memory_snapshots`).
- WarpTrace MCP server + SIE MCP connector.
- React dashboard consuming the SSE stream.

**Gate:** the forged tool is proposed, built, validated, sandbox-tested, registered, called, and its
output appears as evidence that changes the consensus.

### Day 6 — hardening and demo

- Three scripted incidents: throughput regression, CUDA OOM, NaN instability.
- Unsafe-action tests: path escape, new-file patch, `os.system` in a forged tool, prompt injection in
  a log line, majority-without-evidence.
- Record the demo. Write the README.

### Day 7 — freeze

No code changes. Verify the demo runs from a clean `.env.example`. Submit.

### What gets cut first if behind

1. React UI → server-rendered HTML + SSE. (Lowest risk to the story.)
2. SIE MCP + WarpTrace MCP → direct Python calls. (Keep the ports.)
3. Historical retrieval. (Optional per blueprint 01 §19.)
4. Fine-tuned GLiClass. (Already Phase 2 per blueprint 01 §11.)
5. Debate round 3.

**Never cut:** provider modes, evidence ledger, verifier, the fixture-mode PASS guard, or the human
approval gate. Those are the integrity of the system.

---

## 16. Ownership

| Area | Owner | Deliverables |
|---|---|---|
| Graph, state, debate, toolforge, SIE SDK | Yash Bansal | `builder.py`, `state.py`, `routing.py`, `debate/`, `toolforge/`, `sie_live.py`, `prompts.py` |
| GPU, profiler, benchmark, MCP server | Aarav | `gpu_tools.py`, `profiler_tools.py`, `mcp/gpu_server.py`, performance gate |
| Training diagnostics, quality, dataset | Riishabh | `training_tools.py`, `quality_check.py`, `correctness_check.py`, labelled incidents |
| API, UI, persistence, streaming | Yash Gupta | `api/`, `web/`, `memory/store.py`, SSE |

Interface freeze at end of Day 1: the four JSON contracts (`SpecialistResult`, `EvidenceRef`,
`AgentOpinion`, `GateResult`) are agreed and versioned. After that, changes are additive only.

---

## 17. Testing

| Level | What | Runs in CI |
|---|---|---|
| Provider | dummy→fixture, real→live, missing→raise, ambiguous→raise, `FixtureMiss` raises | yes |
| Reducers | parallel opinions dedupe by `(round, agent)`, evidence dedupe by id | yes |
| Nodes | each node's output against a golden state slice | yes |
| Routing | every conditional edge, including unsupported and exhausted-budget paths | yes |
| Debate | 3 hypotheses → contradiction → experiment → consensus; dissent preserved on exhaustion | yes |
| Toolforge | validator rejects `os`, `eval`, `__subclasses__`, wrong arity; sandbox timeout kills | yes |
| Verifier | PASS / REJECT / INCONCLUSIVE matrix, **including fixture→INCONCLUSIVE** | yes |
| Security | path escape, symlink escape, new-file patch, log prompt-injection | yes |
| E2E | fixture incident → report, full graph | yes |
| Live smoke | one real SIE call + one real GPU read | manual, nightly |

CI runs entirely in fixture mode. Zero credits, no GPU required.

---

## 18. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| 6 days, 4 people, large scope | High | Walking skeleton day 1; explicit cut list; P0 is one incident end-to-end |
| `sie-sdk` API differs from blueprint | Medium | Verify day 0 against installed package; adapters written from captured responses |
| Debate degrades into three monologues | High — kills the differentiator | Code-enforced contradiction requirement: consensus cannot exit without naming at least one conflict or explicitly asserting none was found |
| Dynamic tool creation is a security hole | High | AST allowlist + subprocess sandbox + golden test + per-run TTL + Level 0/1 only |
| Fixture mode masks a real bug | High | `FixtureMiss` raises; PASS impossible on fixture evidence |
| Real key leaked in `.env` | High | Rotate now; `.gitignore` before first commit |
| LLM produces a plausible but wrong patch | High | Human gate + deterministic verifier + existing-files-only validator |
| Verifier noise → fake wins | Medium | 2σ band; noisy → INCONCLUSIVE |
| Checkpointer state bloat | Low | Artifacts by reference only; no traces in state |

---

## 19. Open questions — need a decision before Day 1

1. **Frontier provider:** Anthropic (matches the Cookbook) or OpenAI? Affects `llm_live.py` and the
   `bind_tools` behaviour in the debate. Default if unanswered: Anthropic.
2. **Is a GPU physically available to Aarav during the build?** If not, every GPU path is fixture-only
   and the demo ends at `INCONCLUSIVE` by design. That is acceptable and honest, but it must be a
   stated choice, not a surprise.
3. **Is the demo judged on the debate, the tool forge, or the repair loop?** This determines whether
   the forged tool moves from Day 5 to Day 4.
4. **Does the fine-tuned GLiClass need to exist for the submission?** Blueprint 01 says Phase 2;
   confirm that is acceptable.
5. **`TESTIN_IE_API_KEY`** — can it be deleted? It is currently an ambiguous credential in `.env`.

---

## 20. Definition of done

- [ ] A fresh clone with `cp .env.example .env` runs a complete incident end to end with no GPU and
      no API spend.
- [ ] The same incident, with real keys and `WARPTRACE_TOOLS=live`, runs the identical code path.
- [ ] Three specialists produce independent hypotheses; at least one contradiction is surfaced and
      addressed; consensus or preserved dissent is recorded.
- [ ] One tool is proposed, forged, validated, sandboxed, registered and used as evidence.
- [ ] A patch to an existing file is proposed, approved by a human, applied in a worktree, and
      verified.
- [ ] A bad patch is correctly rejected. A fixture-mode run is correctly `INCONCLUSIVE`, never `PASS`.
- [ ] Path escape, new-file creation, and unsafe forged code are all blocked by tests.
- [ ] Every claim in the final report resolves to an evidence ID with a `source_mode`.
- [ ] `pytest` green. `ruff` and `mypy` clean.
