# Design Document: conversation-first-genui

## Overview

WrapTrace moves to a conversation-first UI. Backend producers emit typed, versioned **Artifacts** through a new `ArtifactEmitter`. Each artifact update is written as one Event (`node == "artifact"`) to the Run_Event_Log and forwarded as an `artifact` frame on the Chat_Stream. The transcript (schema v3) stores only references to artifacts. The frontend validates each envelope, merges it with a pure reducer keyed by Artifact_ID and `revision`, and renders it with hand-written cards inside one App_Shell.

Three data kinds stay separate everywhere:

| Kind | Identity | Mutability | Backend home | Frontend home |
|---|---|---|---|---|
| Event | `(run_id, seq)` | append-only | `RunContext.emitted_events`, `events.jsonl` | `RunEntry.events` |
| Artifact | `(run_id, id)` + `revision` | replaced in place by higher revision | Event with `node="artifact"` (latest revision wins on replay) | `RunEntry.artifacts` |
| Message | `message.id` | appended; parts appended during stream | `app/chat/store.py` transcript | `RunEntry.messages` |

### Fixed decisions

- `revision` is a per-Artifact_ID monotonic integer counter held by `ArtifactEmitter`, which `RunContext` owns. The first emission has `revision = 1`.
- `complete` and `failed` are terminal. The emitter rejects transitions out of them (returns `None`, logs a warning with `run_id` and artifact id). The frontend reducer applies the same rule.
- Artifact_ID = `art_{run_id}_{type}_{key}`. When `len(key) > 48`, `key` becomes `sha256(key.encode()).hexdigest()[:16]`.
- Narrow_Viewport breakpoint: `< 1024px` (Tailwind `lg`).
- Emitter module: **`app/graph/artifacts.py`**. `app/evidence/artifacts.py` already exists and is unrelated; do not touch or import it for this feature.
- Python property tests use `hypothesis`. It is not in `pyproject.toml` or any requirements file: **add `hypothesis` as a dev dependency** (same place `pytest` is declared). Frontend property tests use `fast-check` (add to `frontend/package.json` devDependencies).

### Stage map

| Stage | Requirements | Main files |
|---|---|---|
| 1 Contracts | 1–6 | `app/graph/artifacts.py`, `app/graph/context.py`, producer nodes, `app/chat/stream.py`, `app/chat/store.py`, `app/api/manager.py`, `frontend/src/genui/artifacts.ts`, `frontend/src/types/api.ts`, `frontend/src/api/client.ts`, RunStore, `useChatStream` |
| 2 Shell & conversation | 7–10 | `App.tsx`, `components/layout/*`, `components/chat/*`, `components/genui/MarkdownText.tsx` |
| 3 Cards & streaming | 11–14 | `genui/artifactRegistry.ts`, `components/artifacts/*` |
| 4 Views | 15–17 | `
components/inspector/ContextInspector.tsx`, `pages/InvestigationWorkspace.tsx`, `pages/Overview.tsx` |
| 5 Polish | 18–21 | `index.css`, `tailwind.config.*`, `api/mock/mockClient.ts`, motion hooks |
| All | 22–23 | safety rules below; verification gate checklist |

## Architecture

```mermaid
flowchart LR
  subgraph Backend
    N[Producer nodes<br/>recommend, run_experiment,<br/>patch_proposal, verify,<br/>approval_gate, gpu_diagnostics] -->|upsert/complete/fail| AE[ArtifactEmitter<br/>app/graph/artifacts.py]
    AE -->|ctx.emit node=artifact| RC[RunContext.emit]
    RC --> EL[(emitted_events + events.jsonl)]
    EL --> RE[/api/runs/:id/events SSE<br/>progress frames/]
    EL --> DP[drain_progress<br/>app/chat/stream.py]
    DP -->|artifact frame| CS[/chat/stream SSE/]
    DP -->|tool.progress seq+payload| CS
    TCH[Tool callback handler] -->|tool.result ok/error| CS
    TCH --> ACC[StreamAccumulator] --> TS[(transcript v3)]
  end
  subgraph Frontend
    CS --> DC[dispatchChatFrame] -->|onArtifact| RS[RunStore.applyArtifact]
    RE --> SE[subscribeRunEvents] -->|node==artifact| RS
    RS --> V[validateArtifact] --> R[reduceArtifact]
    R --> AR[ArtifactRenderer -> components/artifacts/*]
    AR --> CV[Conversation_View]
    AR --> IW[Investigation_Workspace]
    AR --> CI[Context_Inspector]
  end
```

Duplicate delivery is expected: one envelope arrives on both the Chat_Stream and the Run_Event_Log. The reducer is idempotent and order-independent, so no de-duplication is needed at the transport layer.

---

## Components and Interfaces

The components and interfaces are specified per delivery stage in the sections below (Stage 1 through Stage 5).

## Stage 1: Contracts

### 1.1 Artifact envelope (wire + storage)

JSON shape (identical in Python, SSE, `events.jsonl`, and TypeScript):

```json
{
  "id": "art_run_ab12_execution_experiment:2",
  "type": "execution",
  "schema_version": 1,
  "run_id": "run_ab12",
  "status": "pending",
  "provenance": "live",
  "related_event_ids": [14, 15],
  "payload": { "command": "benchmark_config_override", "started_at": "2026-01-01T00:00:00Z" },
  "actions": [],
  "revision": 1,
  "owner_call_id": "call_abc"
}
```

- `owner_call_id` is optional (`string | null`). It is the chat tool-call id that spawned the producing run, used for Req 4.4. It is not one of the required fields; the validator accepts it when absent.
- `actions`: list of `{ "id": str, "label": str, "method": "POST", "endpoint": str }`. Only endpoints from `ALLOWED_ACTION_ENDPOINTS` (below) may be emitted.

Schema versions (all 1 initially), in `app/graph/artifacts.py`:

```python
SCHEMA_VERSIONS: dict[str, int] = {
    "finding": 1, "execution": 1, "code_diff": 1, "verification_summary": 1,
    "approval": 1, "gpu_telemetry": 1, "benchmark": 1,
}
STATUSES = ("pending", "streaming", "complete", "failed")
TERMINAL = frozenset({"complete", "failed"})
PROVENANCES = ("live", "fixture", "mixed", "unknown")
ALLOWED_ACTION_ENDPOINTS = (
    re.compile(r"^/api/runs/[A-Za-z0-9_\-]+/approval$"),
    re.compile(r"^/api/patches/[A-Za-z0-9_\-]+/approval$"),
)
```

#### Per-type payload schemas (schema_version 1)

All fields optional unless marked (req). Renderers show "not available" for missing fields (Req 12.6).

| type | payload fields |
|---|---|
| `finding` | `title` (req, str), `severity` (`"info"\|"low"\|"medium"\|"high"\|"critical"`), `summary` str, `decision` str, `consensus_status` str, `evidence_ids` str[], `affected_files` str[], `risks` str[], `next_action` str |
| `execution` | `command` (req, str), `tool` str, `started_at` ISO str, `elapsed_s` number, `exit_code` int, `output_excerpt` str (≤ 4000 chars, redacted), `error` str |
| `code_diff` | `candidate_id` (req, str), `files` str[], `diff` str (unified diff text) or `diff_ref` str, `lifecycle_state` str, `rationale` str, `error` str |
| `verification_summary` | `attempt` (req, int), `status` str, `checks` `{name: str, result: "passed"\|"failed"\|"skipped", detail?: str}[]`, `counts` `{passed:int, failed:int, skipped:int}`, `highlights` str[] |
| `approval` | `candidate_id` (req, str), `patch_ref` str, `decision` `"pending"\|"approved"\|"rejected"\|"auto_approved"`, `approver` str, `comment` str, `request` object (raw request dict, redacted) |
| `gpu_telemetry` | `status` str, `measurements` `Measurement[]`, `device` str, `note` str |
| `benchmark` | `experiment` (req, int), `measurements` `Measurement[]`, `source_mode` str |

`Measurement = { name: str, value: number, unit?: str | null, provenance?: Provenance }`.

### 1.2 `app/graph/artifacts.py` — ArtifactEmitter

```python
from __future__ import annotations
import hashlib, logging, re, threading
from dataclasses import dataclass, field
from typing import Any, Literal, TYPE_CHECKING
if TYPE_CHECKING:
    from app.graph.context import RunContext

log = logging.getLogger(__name__)
ArtifactStatus = Literal["pending", "streaming", "complete", "failed"]
Provenance = Literal["live", "fixture", "mixed", "unknown"]

def artifact_id(run_id: str, type_: str, key: str) -> str:
    if len(key) > 48:
        key = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return f"art_{run_id}_{type_}_{key}"

def candidate_key(candidate: str) -> str:
    """Stable key for patch candidates: sha256(candidate)[:16]."""
    return hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:16]

@dataclass
class _Record:
    envelope: dict[str, Any]
    revision: int

@dataclass
class ArtifactEmitter:
    ctx: "RunContext"
    owner_call_id: str | None = None
    _records: dict[str, _Record] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)

    def upsert(
        self, type_: str, key: str, *, status: ArtifactStatus,
        payload: dict[str, Any], provenance: Provenance = "live",
        related_event_ids: list[int] | None = None,
        actions: list[dict[str, str]] | None = None,
    ) -> dict[str, Any] | None: ...

    def complete(self, type_: str, key: str, payload: dict[str, Any], **kw) -> dict[str, Any] | None:
        return self.upsert(type_, key, status="complete", payload=payload, **kw)

    def fail(self, type_: str, key: str, error: str, payload: dict[str, Any] | None = None, **kw) -> dict[str, Any] | None:
        return self.upsert(type_, key, status="failed", payload={**(payload or {}), "error": redact(error)}, **kw)

    def fail_open(self, reason: str) -> list[dict[str, Any]]:
        """Mark every pending/streaming artifact as failed (Req 4.4). Returns emitted envelopes."""

    def get(self, artifact_id: str) -> dict[str, Any] | None: ...
```

`upsert` algorithm (under `self._lock`):

1. Validate `type_` is a non-empty str, `status in STATUSES`, `provenance in PROVENANCES`; else raise `ValueError` (programmer error).
2. `aid = artifact_id(self.ctx.run_id, type_, key)`.
3. `prev = self._records.get(aid)`. If `prev` and `prev.envelope["status"] in TERMINAL`: `log.warning("artifact transition rejected run_id=%s artifact_id=%s from=%s to=%s", ...)`; return `None`.
4. `revision = (prev.revision + 1) if prev else 1`.
5. `payload = redact_payload(payload)` (recursive: every `str` value passes through `redact()`; see 1.6).
6. Merge payload: `merged = {**prev.envelope["payload"], **payload}` if `prev` else `payload`. (Partial updates keep earlier fields.)
7. `related = sorted(set(prev related) | set(related_event_ids or []))`, ints only, filtered to `0 <= seq < len(ctx.emitted_events)` at call time.
8. Filter `actions` to those whose `endpoint` matches one of `ALLOWED_ACTION_ENDPOINTS`; drop others with a warning.
9. Build envelope with all 10 required fields plus `owner_call_id`. `schema_version = SCHEMA_VERSIONS.get(type_, 1)`.
10. `self._records[aid] = _Record(envelope, revision)`.
11. `self.ctx.emit("artifact", f"{type_} {status}", artifact=envelope)`; return `envelope`.

Re-running a producer in a new `RunContext` yields the same ids (Req 1.8) because the id only depends on `run_id`, `type_`, `key`.

### 1.3 `app/graph/context.py` changes

- `RunContext.emit(...)` returns the built event dict (currently returns `None`). Callers that ignore the return value are unaffected.
- Add field/property:

```python
@property
def artifact_emitter(self) -> ArtifactEmitter:
    em = self.__dict__.get("_artifact_emitter")
    if em is None:
        from app.graph.artifacts import ArtifactEmitter  # avoid import cycle
        em = ArtifactEmitter(ctx=self)
        self.__dict__["_artifact_emitter"] = em
    return em
```

If `RunContext` is a `@dataclass(slots=True)` or frozen, use a `field(default=None, init=False, repr=False)` named `_artifact_emitter` set in `__post_init__` instead. Do not change the existing event dict keys.

- The event produced is `{ts, run_id, node: "artifact", message: "<type> <status>", seq, artifact: <envelope>}`. Other nodes keep their current shape (Req 2.5).
- Existing `patch_proposal` events carry `artifact=diff_ref` (a string) on a non-`artifact` node. Leave them alone. Consumers detect artifact events by `node == "artifact"` only.

### 1.4 Producer wiring (node → artifact mapping)

`em = ctx.artifact_emitter`. Wrap every emitter call in the producer with `try/except Exception: log.exception(...)` so artifact emission can never fail a node.

| Producer (file, location) | type | key | When / status | Payload source |
|---|---|---|---|---|
| `recommend` (`app/nodes/recommend.py` ~L45) | `finding` | `"recommendation"` | `complete` after recommendation built | `title` = decision headline, `decision`, `consensus_status`, `summary` = finding text, `evidence_ids`, `affected_files`, `risks`; `related_event_ids` = seq of the recommend event |
| `consensus_round` (`debate/consensus.py`) | `finding` | `"consensus"` | `streaming` per round; `complete` when plan.status final | `title` = "Consensus", `consensus_status` = `plan.status`, `next_action` |
| `run_experiment` (`debate/consensus.py` L255) | `execution` | `f"experiment:{ctx.budgets.used['experiments']}"` (read **before** the counter increments, so pending and complete share the key) | `pending` immediately before `call_tool(ctx, "benchmark_config_override", ...)`; `complete` if tool ok, else `failed` | `command` = `"benchmark_config_override"`, `started_at`, `elapsed_s`, `exit_code`, `status`, `output_excerpt` |
| `run_experiment` | `benchmark` | same key | `complete` after metrics parsed; `failed` on tool error | `experiment` n, `measurements` from metrics dict: each `k: v` numeric → `{name:k, value:v, unit: UNIT_HINTS.get(k)}` (`UNIT_HINTS = {"samples_per_second":"samples/s", "latency_ms":"ms", "elapsed_s":"s"}`); `provenance` = `"fixture"` if `source_mode == "fixture"`, `"live"` if `"live"`, `"mixed"` if `"mixed"`, else `"unknown"` |
| `patch_proposal` (`app/nodes/patch.py` L188 success) | `code_diff` | `candidate_key(candidate_id)` | `complete` | `candidate_id`, `files`, `diff_ref` (+ `diff` text if already in memory), `lifecycle_state`, `rationale` |
| `patch_proposal` failure branches L110/121/132/144/179 | `code_diff` | same, only when candidate id known at that point | `failed` via `em.fail(...)`; if no candidate id exists, emit nothing | `error` = reason |
| `verify` (`app/nodes/verify.py` L106, L217) | `verification_summary` | `f"attempt:{n}"` | `streaming` at start (L106), `complete` at L217 | `attempt`, `status`, `checks` from gate results, `counts`, `highlights`; `provenance = "fixture"` if `blocked_by_fixture` and no live gate ran, `"mixed"` if some gates live and some fixture, else `"live"` |
| `approval_gate` (`app/nodes/approval.py` L61/136/147/156) | `approval` | `candidate_key(candidate_id)` | `pending` **before** `interrupt()`; `complete` on decision or auto-approve | `candidate_id`, `patch_ref`, `decision`, `approver`, `comment`, `request` (redacted dict); `actions` = `[{id:"approve",label:"Approve",method:"POST",endpoint:f"/api/runs/{run_id}/approval"},{id:"reject",label:"Reject",...same endpoint}]` on the pending emission; empty on complete |
| `gpu_diagnostics` (`app/nodes/diagnostics.py` L31) | `gpu_telemetry` | `"gpu"` | `complete` | ok status → `measurements` from telemetry numeric fields with units; non-ok → `status`, `note`, **no** `measurements` |

LangGraph resume note for `approval_gate`: after `interrupt()` resumes, the node body re-executes from the top. The pending emission then targets an artifact that is already `pending` → it becomes revision n+1 with the same status (allowed). The completion emission follows. Do not emit pending again if the stored record is already terminal (the emitter rejects it anyway).

### 1.5 Chat stream (`app/chat/stream.py`, `app/api/routes/chat_stream.py`)

#### SSE frame shapes (all frames `event: <name>\ndata: <json>\n\n` via existing `_frame(event, payload)`)

| event | data |
|---|---|
| `message.start` | unchanged |
| `text.delta` | unchanged |
| `tool.start` | unchanged |
| `tool.progress` | existing fields **plus** `seq: int`, `payload: object` = event dict minus keys `ts, run_id, node, message, seq` |
| `tool.result` | existing fields **plus** `ok: bool`, `error?: string` (redacted) |
| `artifact` | `{ "artifact": <envelope>, "call_id": string \| null }` |
| `message.done` | unchanged |
| `error` | unchanged |

#### `drain_progress` change

```python
for event in new_events:
    if event.get("node") == "artifact":           # BEFORE the PROGRESS_NODES filter (Req 2.4)
        env = event.get("artifact")
        if isinstance(env, dict) and isinstance(env.get("id"), str):
            accumulator.add_artifact_ref(env["id"], str(env.get("type", "")), str(env.get("run_id", "")), owner_call_id)
            yield ("artifact", {"artifact": env, "call_id": owner_call_id})
        continue
    if event.get("node") not in PROGRESS_NODES:
        continue
    accumulator.add_progress_seq(owner_call_id, event["seq"])
    yield ("tool.progress", {...existing..., "seq": event["seq"], "payload": _event_payload(event)})
```

`_event_payload(event) = {k: v for k, v in event.items() if k not in {"ts","run_id","node","message","seq"}}`.

Set `child_ctx.artifact_emitter.owner_call_id = call_id` when the chat tool spawns/attaches to a child run so envelopes carry the owner.

#### Tool outcome detection

```python
def _tool_outcome(output: Any) -> tuple[bool, str | None]:
    """ok=False when output is an error. Returns (ok, redacted_error)."""
    status = getattr(output, "status", None)          # langchain ToolMessage
    content = getattr(output, "content", output)
    if isinstance(content, str):
        try: data = json.loads(content)
        except (ValueError, TypeError): data = None
    else:
        data = content
    if isinstance(data, dict):
        if data.get("status") == "error" or "error" in data:
            return False, redact(str(data.get("error") or "tool reported an error"))
    if status == "error":
        return False, redact(str(content)[:2000])
    return True, None
```

- `on_tool_end`: `ok, err = _tool_outcome(output)` → `tool.result {ok, error?}`; `accumulator.finish_tool(call_id, summary, ok=ok, error=err)`.
- `on_tool_error` (event kind, error in `data.get("error")`): `tool.result {ok: False, error: redact(str(error))}`; `finish_tool(..., ok=False, error=...)`.
- On any failure (`ok=False`): if a child RunContext is known for that call, call `child_ctx.artifact_emitter.fail_open(reason=err)`, then drain once more so the failed envelopes are forwarded.

#### Redaction (`redact`)

```python
def redact(text: str) -> str:
    from app.tools.redaction import redact_text
    from app.config.settings import get_settings  # use existing accessor
    out = redact_text(text).text
    s = get_settings()
    for secret in (s.sie_api_key, s.frontier_api_key):
        if isinstance(secret, str) and secret:
            out = out.replace(secret, "[REDACTED]")
    return out
```

Put `redact` in `app/graph/artifacts.py` and import it from `app/chat/stream.py` (one implementation). If the settings attributes are `SecretStr`, call `.get_secret_value()`.

#### StreamAccumulator

- `finish_tool(call_id, summary, ok=True, error: str | None = None)` → part gets `"ok"`, and `"error"` when not None.
- Tool part gains `"progressSeqs": list[int]` (append in `add_progress_seq`, de-duplicated, ascending).
- `add_artifact_ref(artifact_id, artifact_type, run_id, owner_call_id)`: if no artifact part with that `artifactId` exists in the current message, append `{"type":"artifact","artifactId":..., "artifactType":..., "runId":...}` at the current end of `parts` (preserves position, Req 9.4). Repeat calls are no-ops (Req 3.3).

### 1.6 Transcript v3 (`app/chat/store.py`)

`SCHEMA_VERSION = 3`.

```jsonc
{
  "schema_version": 3,
  "run_id": "run_ab12",
  "messages": [
    {
      "id": "msg_1", "role": "assistant", "status": "complete",   // "complete" | "stopped" | "error"
      "parts": [
        {"type": "text", "text": "..."},
        {"type": "tool", "callId": "call_1", "name": "start_run", "ok": false,
         "error": "timeout", "summary": "...", "progressSeqs": [3, 4]},
        {"type": "artifact", "artifactId": "art_run_cd_finding_recommendation",
         "artifactType": "finding", "runId": "run_cd"},
        {"type": "opaque", "originalType": "image", "data": {"type": "image", "url": "..."}}
      ]
    }
  ]
}
```

Keep existing keys of v2 messages and tool parts as they are today; the above only lists additions. Tool parts keep whatever name/summary keys v2 uses.

`normalise(raw) -> dict` rules:

1. Detect version: `raw.get("schema_version")` missing → v1; otherwise int.
2. Convert v1 → v2 with the existing logic, then v2 → v3 by mapping each part through `_normalise_part`.
3. `_normalise_part(p)`:
   - `type == "text"` → keep.
   - `type == "tool"` → keep all existing keys; set `ok` (default `True` if absent), keep `error` only if a non-empty str, `progressSeqs` = sorted unique ints (default `[]`).
   - `type == "artifact"` with str `artifactId`, `artifactType`, `runId` → keep these three keys only.
   - `type == "opaque"` with `originalType` str → keep as-is (idempotence).
   - anything else (including malformed artifact parts) → `{"type":"opaque","originalType": str(p.get("type","unknown")), "data": p}`.
4. Never drop messages; preserve `id`, `role`, text content and tool parts (Req 3.8).
5. Output `schema_version = 3`.

Idempotence: `normalise(normalise(x)) == normalise(x)` for all inputs that `normalise` accepts.

### 1.7 Run lineage (`app/api/manager.py`)

- `RunSession` dataclass: `parent_run_id: str | None = None`.
- `RunManager.create(payload)`: `parent = payload.pop("parent_run_id", None)` **before** `RunRequest.from_incident(payload)`; set `session.parent_run_id = parent if isinstance(parent, str) and parent else None`.
- `RunSession.snapshot()` includes `"parent_run_id": self.parent_run_id` → persisted to `session.json` by `_persist_session`.
- `describe()` for persisted runs and `_summary_from_report`: `session.get("parent_run_id")` (default `None`).
- `_summary_from_session`: `session.parent_run_id`.
- `_prepare_chat_turn` (~L745), inside `_payload()`: add `"parent_run_id": turn.run_id`. `run_and_wait` already calls `self.create(payload)`.
- API schemas (`app/api/schemas.py`): add `parent_run_id: str | None = None` to the run snapshot and summary models if they are Pydantic models.

### 1.8 Frontend types (`frontend/src/types/api.ts`)

```ts
export type ArtifactStatus = "pending" | "streaming" | "complete" | "failed";
export type ArtifactProvenance = "live" | "fixture" | "mixed" | "unknown";
export const KNOWN_ARTIFACT_TYPES = [
  "finding", "execution", "code_diff", "verification_summary",
  "approval", "gpu_telemetry", "benchmark",
] as const;
export type KnownArtifactType = (typeof KNOWN_ARTIFACT_TYPES)[number];

export interface ArtifactAction { id: string; label: string; method: "POST"; endpoint: string }

export interface ArtifactEnvelope {
  id: string;
  type: string;                 // KnownArtifactType or unknown string
  schema_version: number;       // positive integer
  run_id: string;
  status: ArtifactStatus;
  provenance: ArtifactProvenance;
  related_event_ids: number[];
  payload: Record<string, unknown>;
  actions: ArtifactAction[];
  revision: number;             // positive integer
  owner_call_id?: string | null;
}

export interface Measurement { name: string; value: number; unit?: string | null; provenance?: ArtifactProvenance }

export type ChatPart =
  | ChatTextPart
  | ChatToolPart                          // existing; add: ok?: boolean; error?: string; progressSeqs?: number[]
  | { type: "artifact"; artifactId: string; artifactType: string; runId: string }
  | { type: "opaque"; originalType: string; data: unknown };

// TimelineEvent.artifact?: string  →  artifact?: unknown
// ChatProgressEvent: add seq: number; payload: Record<string, unknown>
// ChatStreamHandlers: add onArtifact?(frame: { artifact: unknown; call_id: string | null }): void
// onToolResult payload: add error?: string
// RunSnapshot, RunSummary: add parent_run_id: string | null
// ChatMessage: add status?: "streaming" | "complete" | "stopped" | "error"
```

### 1.9 Validator and reducer (`frontend/src/genui/artifacts.ts`)

```ts
export type ValidationResult =
  | { ok: true; envelope: ArtifactEnvelope }
  | { ok: false; errors: string[]; raw: unknown };

export type ArtifactEntry =
  | { kind: "valid"; envelope: ArtifactEnvelope }
  | { kind: "invalid"; id: string; raw: unknown; errors: string[] };

export type ArtifactCollection = Readonly<Record<string, ArtifactEntry>>;

export function validateArtifact(value: unknown): ValidationResult;
export function reduceArtifact(coll: ArtifactCollection, incoming: ArtifactEntry): ArtifactCollection;
export function reduceAll(coll: ArtifactCollection, entries: ArtifactEntry[]): ArtifactCollection;
export function toEntry(value: unknown): ArtifactEntry | null; // validate + wrap; null when invalid and no usable id
export const TERMINAL_STATUSES: ReadonlySet<ArtifactStatus>;
```

#### Validator rules (collect all errors, never throw)

| field | rule | error string |
|---|---|---|
| (root) | plain object (`typeof === "object"`, not null, not array) | `"envelope: not an object"` (stop) |
| `id` | non-empty string, length ≤ 256 | `"id: required non-empty string"` |
| `type` | non-empty string | `"type: required non-empty string"` |
| `schema_version` | `Number.isInteger && > 0` | `"schema_version: positive integer"` |
| `run_id` | non-empty string | `"run_id: required non-empty string"` |
| `status` | in `STATUSES` | `"status: invalid"` |
| `provenance` | in `PROVENANCES` | `"provenance: invalid"` |
| `related_event_ids` | array of non-negative integers | `"related_event_ids: integer array"` |
| `payload` | plain object | `"payload: object"` |
| `actions` | array; each item has string `id`, `label`, `endpoint`; `method === "POST"`; `endpoint` matches `/^\/api\/(runs\|patches)\/[A-Za-z0-9_\-]+\/approval$/` | `"actions[i]: invalid"` |
| `revision` | `Number.isInteger && > 0` | `"revision: positive integer"` |
| `owner_call_id` | absent, null, or string | `"owner_call_id: string or null"` |

On success return a **new** object containing exactly these fields (strip unknown keys) so stored values cannot carry extra data into components. Per-type payload schemas are not enforced by the validator; card components handle missing fields. Unknown `type` strings are valid envelopes (rendered by the generic card).

`toEntry(value)`: valid → `{kind:"valid"}`. Invalid → if `value.id` is a non-empty string, `{kind:"invalid", id, raw:value, errors}`; else `id = "invalid:" + stableHash(JSON.stringify(value))` (simple FNV-1a hex) so the raw value is still stored and shown (Req 6.2).

#### Reducer algorithm (pure, no mutation)

```
reduceArtifact(coll, inc):
  id = inc.kind === "valid" ? inc.envelope.id : inc.id
  cur = coll[id]
  if cur is undefined: return {...coll, [id]: inc}
  if cur.kind === "valid" and inc.kind === "invalid": return coll           // never downgrade
  if cur.kind === "invalid" and inc.kind === "valid": return {...coll, [id]: inc}
  if both invalid: keep the one with lexicographically smaller JSON.stringify(errors)+JSON.stringify(raw) (deterministic); return
  // both valid
  a = cur.envelope; b = inc.envelope
  if winner(a, b) === a: return coll
  return {...coll, [id]: inc}

winner(a, b):     // total order, commutative choice → order-independent
  aT = a.status in TERMINAL; bT = b.status in TERMINAL
  if aT and not bT: return a          // terminal never left (Req 6.6)
  if bT and not aT: return b
  if a.revision !== b.revision: return higher revision      (Req 6.4/6.5)
  return a  if canonical(a) <= canonical(b) else b          // tie-break: canonical JSON with sorted keys
```

Notes for the implementer:
- The "terminal beats non-terminal" rule makes arrival order irrelevant: a `complete` rev 3 always wins over `streaming` rev 5 that the backend would never emit anyway (backend refuses it). This is what makes Property F2 hold.
- Equal revision + equal content = duplicate delivery → no change (`return coll` keeps referential equality, so React does not re-render).
- Writing `canonical` = `JSON.stringify` with recursively sorted object keys.

### 1.10 RunStore, client and hooks

`RunEntry` (existing store file under `frontend/src/` that defines RunStore; extend in place):

```ts
interface RunEntry {
  snapshot: RunSnapshot | null;
  events: TimelineEvent[];                         // unchanged; artifact events are NOT added here
  artifacts: ArtifactCollection;                   // new, keyed by artifact id
  artifactsLoaded: boolean;                        // new; true after loadRunArtifacts
  messages: ChatMessage[];
  streamStatus: ...;                               // unchanged
}
```

- `applyArtifact(raw: unknown): void` — `entry = toEntry(raw)`; target run = `entry.envelope.run_id` (valid) or `raw.run_id` if string, else the run currently streaming. Create the RunEntry for the target run if missing. `artifacts = reduceArtifact(...)`. Notify subscribers only if the collection reference changed.
- Event routing: in the existing `subscribeRunEvents` `onEvent` handler, `if (ev.node === "artifact") { applyArtifact(ev.artifact); return; }` else append to `events` as today (Req 6.9).
- `loadRunArtifacts(runId, client)`: calls `client.getArchivedEvents(runId)`, applies every `node === "artifact"` event, sets `artifactsLoaded = true`. Called by the Artifact_Renderer when an Artifact_Part references a `runId` whose entry lacks the artifact and `artifactsLoaded` is false (one call per run; guard with an in-flight Set).
- `api/client.ts` `dispatchChatFrame`: `case "artifact": handlers.onArtifact?.(data); break;`. `tool.progress` passes through new `seq`/`payload`; `tool.result` passes `error`.
- `useChatStream`:
  - `onArtifact: (f) => { store.applyArtifact(f.artifact); appendArtifactPart(msgId, f.artifact) }` where `appendArtifactPart` adds `{type:"artifact", artifactId, artifactType, runId}` if not already present in the message (mirrors backend accumulator).
  - `onToolProgress`: remove the fallback that creates a synthetic `pipeline` tool part when no owning call exists (Req 6.10). Progress without an owner is shown through the run activity display (the existing events timeline for the run).
  - On abort (AbortController): set the assistant message `status = "stopped"`, keep received parts (Req 10.9). On `error` frame: `status = "error"`.
- `isInterrupted(env, message)`: helper in `genui/artifacts.ts`: true when `env.status ∈ {pending, streaming}` and the owning message status is `stopped` or `error` (Req 12.5). This is a display state only; the stored envelope is not modified.


---

## Stage 2: Shell and conversation

### 2.1 Routing (`frontend/src/App.tsx`)

Remove the `isChat` branch that renders chat outside `AppShell`. All routes render inside `<AppShell>` except `/landing`.

| Route | Page | Notes |
|---|---|---|
| `/`, `/chat` | `ConversationPage` (no run selected → new conversation) | Navigation "Conversation" |
| `/chat/:runId` | `ConversationPage` | |
| `/investigations` | list of runs (reuse History list component) | Navigation "Investigations" |
| `/investigations/:runId` | `InvestigationWorkspace` | Stage 4 |
| `/overview` | `OverviewPage` | Stage 4 |
| `/history` | existing history page | |
| `/verification`, `/patches`, `/tools` | existing pages if present | Engineering group |
| `/environment`, `/settings` | only if backed by a working endpoint (check `api/client.ts` for a method calling it) | Environment group; hide entries otherwise (Req 7.4) |
| any pre-existing route not listed | keep it; if replaced, `<Navigate to=... replace />` | Req 7.10. Enumerate current `<Route>`s in App.tsx before editing and keep a mapping table in a code comment |
| `/landing` | existing landing, **outside** AppShell | |

### 2.2 Component tree

```
<AppShell>                                   components/layout/AppShell.tsx
  <SkipLink href="#main" />                  Req 19.7
  <Navigation />                             components/layout/Navigation.tsx (new)
     Workspace: Conversation | Overview | Investigations | History
       └─ <RunNavList />                     moved from ChatSidebar; nested by parent_run_id
     Engineering: Verification | Patch & approval | Tool registry
     Environment: (only working entries)
  <div class="flex-1 min-w-0">
    <PageHeader>                             nav drawer button (<lg), title, DataModeBanner "Demo data", inspector toggle
    <main id="main" tabIndex={-1}>{children}</main>
  </div>
  <ContextInspector />                       Stage 4; collapsed placeholder in Stage 2
  <Drawer side="left|right">                 radix Dialog on <lg (focus trap, Escape, focus return built in)
</AppShell>

<ConversationPage>                           components/chat/ChatConversation.tsx (extended)
  <ChatMessages>                             scroll container, max-w-[820px] mx-auto
     <MessageBubble role>                    sr-only "You said" / "Assistant said"
        parts.map → <MarkdownText> | <ToolPartCard> | <ArtifactRenderer ref> | <OpaquePartCard>
     <RunActivity />                         unowned progress events (Req 6.10)
  <JumpToLatest />                           visible when scrolled up
  <StreamStatusLive aria-live="polite" />    Req 19.3
  <ChatComposer />
```

Layout widths: Navigation `w-60` (240px) at `lg+`; Context_Inspector `w-[300px]` expanded at `lg+`; conversation column `max-w-[820px]`.

`RunNavList` nesting: build `children: Record<parentId, RunSummary[]>`; render roots (no parent, or parent not in list) sorted by `updated_at` desc; render children indented under their parent with an `aria-label="Spawned from <parent>"`. Each item is a `NavLink` to `/chat/:runId`. `NavLink` sets `aria-current="page"` automatically; ensure custom links do the same.

### 2.3 Scroll behaviour (`ChatMessages`)

- `atBottom` = `scrollHeight - scrollTop - clientHeight < 48`, updated on `scroll`.
- On content change (messages, parts, artifacts length/revision): if `atBottom`, `scrollTop = scrollHeight` (use `useLayoutEffect`). Otherwise leave it and show `JumpToLatest` button (`aria-label="Jump to latest"`).

### 2.4 MarkdownText

- `react-markdown` + `remark-gfm` + `rehype-highlight`. **Do not** add `rehype-raw`; raw HTML is escaped by default (`skipHtml` must stay false so HTML shows as literal text). Verify with a test containing `<script>` and `<img onerror>`.
- `components` overrides: `h1–h4`, `ul/ol/li`, `table/thead/tbody/tr/th/td` (wrapped in `overflow-x-auto`), `blockquote`, inline `code` (mono), fenced `pre` → `<CodeBlock language copy>`.
- `CodeBlock`: header with language label (from `className="language-xxx"`, fallback "text") and a Copy button calling `navigator.clipboard.writeText(text)`; button label changes to "Copied" for 1.5s; `aria-live="polite"` on the label.
- Body text: `text-base leading-relaxed` (16px / 1.625).

### 2.5 Composer (`ChatComposer.tsx`)

- `<textarea>` autosize: on input set `style.height = "auto"` then `min(scrollHeight, 0.4 * innerHeight)`; `overflow-y: auto` when capped.
- `onKeyDown`: `Enter && !shiftKey && !isComposing` → `preventDefault(); send()`; `Escape && streaming` → `abort()`.
- Send disabled when `value.trim() === ""`. While streaming, Stop button replaces Send and calls `abort()`.
- Footer row: run id (mono, truncated, `title` full id) and run status badge from the RunStore snapshot.
- Remove any control without a working action (attachments, model pickers without handlers, etc.).

### 2.6 Fonts and tokens (introduced in Stage 2, refined in Stage 5)

- Add `geist` npm package. In `main.tsx`: `import "geist/dist/fonts/geist-sans/style.css"` and `geist-mono` equivalents (check package export paths; if the package only ships Next.js loaders, use `@fontsource/geist-sans` and `@fontsource/geist-mono` instead). Fonts must load from local package assets, not a CDN.
- Tailwind `fontFamily.sans = ["Geist", ...defaults]`, `fontFamily.mono = ["Geist Mono", ...defaults]`.

---

## Stage 3: Artifact cards and streaming

### 3.1 Registry (`frontend/src/genui/artifactRegistry.ts`)

```ts
type ArtifactCardProps = { envelope: ArtifactEnvelope; interrupted: boolean; onSelect(): void };
const REGISTRY: Record<string, Record<number, React.ComponentType<ArtifactCardProps>>> = {
  finding: { 1: FindingCard },
  execution: { 1: ExecutionCard },
  code_diff: { 1: CodeDiffCard },
  verification_summary: { 1: VerificationSummaryCard },
  approval: { 1: ApprovalCard },
  gpu_telemetry: { 1: TelemetryCard },
  benchmark: { 1: BenchmarkCard },
};
export function resolveArtifactCard(type: string, schemaVersion: number): React.ComponentType<ArtifactCardProps> | null;
```

`resolveArtifactCard` returns `null` for unknown type or version → `GenericArtifactCard` (Req 11.5). It is total and never throws.

### 3.2 Components (`frontend/src/components/artifacts/`)

| File | Content |
|---|---|
| `ArtifactRenderer.tsx` | Props `{runId, artifactId}` (from Artifact_Part) or `{entry}`. Reads entry from RunStore; triggers `loadRunArtifacts` if missing; picks card; wraps with `ArtifactFrame` |
| `ArtifactFrame.tsx` | Single card shell: header (type label, `StatusBadge`, `ProvenanceBadge`), body slot, actions row, `aria-live="polite"` sr-only status text. `role="button" tabIndex=0` on header area (Enter/Space/click → `onSelect` sets selected artifact in inspector store) |
| `StatusBadge.tsx` | Text + colour: pending "Pending · incomplete", streaming "In progress · incomplete" with spinner (static dot under reduced motion), complete "Complete", failed "Failed", interrupted "Interrupted" |
| `ProvenanceBadge.tsx` | Reuses `provenanceTone`/`provenanceLabel` from `genui/registry.ts` |
| `FindingCard.tsx` | title, severity, summary, evidence ids list, affected files, risks |
| `ExecutionCard.tsx` | command/tool (mono), status, `started_at`, duration (`elapsed_s`, only if `status==="complete"`), exit code if present, `<details>` output excerpt in `<pre>` |
| `CodeDiffCard.tsx` | files, lifecycle state, rationale; diff via existing `components/report/DiffViewer.tsx` + `lib/diff.ts` (text rendering, line numbers, +/- markers). If only `diff_ref`, show the ref and an "Open diff" link to the existing patch page |
| `VerificationSummaryCard.tsx` | counts row (passed/failed/skipped, computed from `checks` when `counts` missing), checks list; reuse `components/report/VerificationGates.tsx` rows where props fit |
| `ApprovalCard.tsx` | decision, patch ref, Approve/Reject; reuse `components/report/ApprovalRequestCard.tsx` layout |
| `MeasurementTable.tsx` | Shared by Telemetry/Benchmark: table name/value/unit/provenance; unit missing → "unit unknown"; optional simple bar (`div` width % of max in group) |
| `TelemetryCard.tsx`, `BenchmarkCard.tsx` | `measurements` empty/missing → text "No measurements recorded", no table, no bar |
| `GenericArtifactCard.tsx` | type, schema version, status, errors list (invalid entries), payload as `JSON.stringify(payload ?? raw, null, 2)` in `<pre>` |
| `OpaquePartCard.tsx` | for transcript opaque parts: originalType + JSON text |

Display rules:
- Missing field → literal text "not available" (helper `na(v)`), Req 12.6. Never compute or invent values beyond simple counts from `checks`.
- Every card has exactly one `ArtifactFrame`; bodies do not nest frames or card-styled boxes (Req 20.4). Reused report components must be rendered with a `bare`/`embedded` prop or wrapped so their own border is removed; add such a prop if missing.
- Complete styling only when `status === "complete"` and not interrupted (Req 12.4).
- All text from payload rendered as React text nodes. No `dangerouslySetInnerHTML` anywhere in `components/artifacts/` (Req 22.2).

### 3.3 Actions and approval flow

- `ActionButtons` render `envelope.actions` (already filtered by validator to allowed endpoints). Unknown action ids with allowed endpoints render as generic buttons calling `POST endpoint` with `{}`—but in v1 only approve/reject exist.
- Approval: on click → `pending = true`, both buttons disabled → `client.decideApproval(runId, {approved, approver: currentUserLabel || "operator", comment: ""}, signal)`.
  - Success → show outcome from the returned `RunSnapshot` (approval status) until an updated `approval` artifact arrives; the artifact then drives display.
  - Error → show `error.message` in `role="alert"` text under the buttons; keep the artifact as-is; re-enable buttons.
- Frontend never sets the decision locally before backend success (Req 13.7).

### 3.4 Inspector selection

`selectedArtifact: {runId, id} | null` lives in a small store (`frontend/src/state/inspectorStore.ts` or inside RunStore UI slice). `onSelect` sets it and opens the inspector (drawer on narrow). Inspector lists `related_event_ids` resolved against `RunEntry.events` by `seq`; unresolved seqs show "event <seq> not loaded".

---

## Stage 4: Views

### 4.1 Context_Inspector (`components/inspector/ContextInspector.tsx`)

Sections, each shows "not available" when it has no data:
1. Run: status, run id, `parent_run_id` link (`/chat/:parent`).
2. Selected artifact: header fields, provenance, revision, payload JSON (collapsible).
3. Related events: list of `TimelineEvent` via existing `EventCard`.
4. Tool calls: from messages' tool parts (name, ok/failed, error, summary).
5. Repository & runtime: from snapshot fields the backend already returns (repo path, branch, runtime); show only present keys.

Collapse state: `localStorage["wraptrace.inspector.expanded"]` (`"1"`/`"0"`), default expanded at `lg+`. Narrow → right drawer. No chain-of-thought: never render fields named `reasoning`, `thinking`, or `chain_of_thought` (filter in payload JSON view as well).

### 4.2 Investigation_Workspace (`pages/InvestigationWorkspace.tsx`)

- `useRun(runId)` (same hook and RunStore entry as Conversation_View; the hook already opens a single shared SSE subscription per run—keep refcounted subscribe, Req 16.2).
- Forces inspector expanded while mounted (does not overwrite persisted preference).
- Left column: artifacts grouped by type (order = `KNOWN_ARTIFACT_TYPES`, then unknown types alphabetically, then invalid), each item is the card; selecting sets inspector selection. Right/bottom: events sorted by `seq` via `EventCard`.
- Header links: "Open conversation" → `/chat/:runId`. Conversation_View header gets "Open investigation" → `/investigations/:runId`.

### 4.3 Overview_Page (`pages/OverviewPage.tsx`)

- `client.listRuns()` → counts by `status` (only statuses present), list top 10 by `updated_at` desc: run id (mono), status, relative + absolute time (`title`), link `/chat/:id`.
- Error → message + Retry button that refetches. Loading → skeleton without numbers.

---

## Stage 5: Polish

### 5.1 Motion

- Tailwind `transitionDuration` default 150ms; no class above `duration-200`. framer-motion transitions `duration ≤ 0.25`.
- `useReducedMotion()` from framer-motion gates JS animations; CSS:

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
}
```
- Streaming spinner/typing dots → static dot when reduced.
- Card status change: animate `opacity`/`background-color`/`border-color` only. No height/position animation; ArtifactFrame reserves body min-height for pending state to avoid layout jumps.

### 5.2 Visual tokens (`frontend/src/index.css` + `tailwind.config`)

```css
:root {
  --graphite-950:#111214; --graphite-900:#18191c; --graphite-800:#222428; --graphite-700:#2e3035;
  --graphite-600:#41444b; --graphite-500:#5c6069; --graphite-400:#80848d; --graphite-300:#a7aab1;
  --graphite-200:#cfd1d5; --graphite-100:#e7e8ea; --graphite-50:#f5f5f6;
  --brass-500:#b8893b; --brass-400:#cfa45a; --brass-300:#e0c184;
  --sage-500:#6f8f6a;  --sage-400:#8aa985;  --sage-300:#b1c8ac;
  --rust-500:#b0533a;  --rust-400:#c86e55;  --rust-300:#e0a08d;
  --focus-ring: var(--brass-400);
}
```

Tailwind `theme.extend.colors`: `graphite`, `brass`, `sage`, `rust` mapped to the vars. Status colours: pending/streaming = brass, complete = sage, failed/interrupted = rust; text label always present. Provenance: live = sage, fixture = brass, mixed = graphite-300, unknown = graphite-400.

Rules: `border` 1px `graphite-700` (dark) surfaces flat (`bg-graphite-900`); no `bg-gradient-*`, `backdrop-blur*`, translucent `bg-*/NN` on surfaces, no purple/neon. Body text `graphite-100` on `graphite-900` (contrast > 12:1). Focus: `focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 outline-[var(--focus-ring)]` (brass-400 vs graphite-900 ≈ 7:1 ≥ 3:1). Add a lint test (grep in vitest) asserting no `backdrop-blur`, `bg-gradient`, `dangerouslySetInnerHTML` in `src/components/**` except existing whitelisted files.

### 5.3 Demo mode (`api/mock/mockClient.ts`)

- Fixture module `api/mock/artifactFixtures.ts`: `fixtureArtifacts(runId): ArtifactEnvelope[][]` — for each of the 7 types, a sequence `[pending r1, streaming r2, complete r3]` with `provenance: "fixture"` and realistic payloads (telemetry includes one measurement without unit; benchmark includes measurements; one approval with actions on `/api/runs/{runId}/approval`).
- `streamChat`: between `message.start` and `message.done`, interleave `text.delta` and `artifact` frames (`{artifact, call_id: null}`) with small delays; sequences per artifact in order.
- `schedulePipelineSimulation`: also push `{node:"artifact", artifact, seq, ...}` events so replay via `subscribeRunEvents`/`getArchivedEvents` works.
- `decideApproval` in mock: returns snapshot and pushes a `complete` approval artifact revision 4.
- `DataModeBanner` in PageHeader shows persistent "Demo data" when demo mode is on.

---

## Data Models

| Model | Location | Shape |
|---|---|---|
| Artifact_Envelope | `app/graph/artifacts.py`, `types/api.ts` | §1.1 |
| Artifact Event | `events.jsonl` | `{ts, run_id, node:"artifact", message, seq, artifact: Envelope}` |
| Chat `artifact` frame | SSE | `{artifact: Envelope, call_id: str\|null}` |
| Transcript v3 | `app/chat/store.py` | §1.6 |
| RunSession | `app/api/manager.py` | + `parent_run_id: str \| None` |
| ArtifactEntry | `genui/artifacts.ts` | valid \| invalid |
| RunEntry | RunStore | + `artifacts`, `artifactsLoaded` |

## Error Handling

| Situation | Behaviour |
|---|---|
| Emitter called with transition out of terminal | Returns `None`, `log.warning` with run_id + artifact_id; no event emitted |
| Emitter raises inside a producer | Caught in producer wrapper, `log.exception`; node continues |
| Tool returns `{"status":"error"}` / has `error` key / `ToolMessage.status=="error"` | `tool.result ok:false error:<redacted>`; `fail_open` on owned artifacts |
| `on_tool_error` | Same as above using `data["error"]` |
| Secrets in payload/error | `redact()` applied in emitter (payload strings) and stream (errors) |
| Invalid envelope on frontend | Stored as `invalid` entry, rendered with GenericArtifactCard showing errors |
| Artifact_Part references missing artifact | `loadRunArtifacts(runId)`; if still missing → GenericArtifactCard "Artifact not available" with id and type |
| Unknown transcript part | Stored/rendered as opaque |
| Approval POST fails | Error text shown, artifact unchanged, buttons re-enabled |
| Stream aborted/error | Message status stopped/error; non-terminal artifacts show "Interrupted" |
| Persisted run without `parent_run_id` | `null` |
| Overview list fails | Error + Retry |

## Safety boundaries (Req 22)

- Artifacts render only through `REGISTRY` components and `GenericArtifactCard` (bundled source).
- No `dangerouslySetInnerHTML`, no `rehype-raw`; enforced by the source-scan test.
- Actions: backend emitter and frontend validator both restrict endpoints to the two approval routes, which already go through backend permission/approval checks.
- Redaction in emitter for all payload strings and error messages; existing event payloads keep their current redaction.
- Never render chain-of-thought fields.


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Backend properties (B*) use `hypothesis` in `tests/test_artifacts_properties.py`, `tests/test_chat_stream_properties.py`, `tests/test_transcript_properties.py`. Frontend properties (F*) use `fast-check` in `frontend/src/genui/__tests__/artifacts.property.test.ts`. Minimum 100 runs each. Tag each test with `Feature: conversation-first-genui, Property <n>: <title>`.

### Property 1: Envelope well-formedness
For any type string, key, status in STATUSES, provenance in PROVENANCES and JSON-compatible payload, an accepted `upsert` returns an envelope with exactly the required fields (plus `owner_call_id`), `schema_version` a positive integer, and enum fields within their sets.
**Validates: Requirements 1.1, 1.2, 1.3, 1.4**

### Property 2: Related events belong to the run
For any sequence of `ctx.emit` calls followed by an upsert with arbitrary integer `related_event_ids`, every id in the envelope is the `seq` of an event in that context's `emitted_events`.
**Validates: Requirements 1.5**

### Property 3: Monotonic revision and terminal guard
For any sequence of upserts over a small set of keys with random statuses, per Artifact_ID the emitted revisions are strictly increasing, the id is reused, the number of `node=="artifact"` events equals the number of accepted upserts, and no accepted upsert follows a `complete`/`failed` one for the same id (rejected calls return None and log a warning containing run_id and artifact id).
**Validates: Requirements 1.6, 1.7, 2.1**

### Property 4: Deterministic, bounded IDs
For any run_id, type and key, `artifact_id` returns the same value across fresh contexts, and when `len(key) > 48` the key segment is 16 hex chars.
**Validates: Requirements 1.8**

### Property 5: Envelope JSON round trip
For any accepted envelope `e`, `json.loads(json.dumps(e)) == e` (backend) and `validateArtifact(JSON.parse(JSON.stringify(e)))` returns ok with an envelope deep-equal to `e` (frontend).
**Validates: Requirements 1.9, 6.1**

### Property 6: Stream forwarding
For any list of events with mixed nodes (including `artifact` and nodes outside PROGRESS_NODES), `drain_progress` yields exactly one `artifact` frame per artifact event in order, and every `tool.progress` frame carries `seq` and `payload` equal to the event minus `ts/run_id/node/message/seq`.
**Validates: Requirements 2.2, 2.3, 2.4**

### Property 7: Artifact parts are unique references
For any sequence of `add_artifact_ref` calls with duplicates, the message holds exactly one artifact part per distinct id, each with only `type, artifactId, artifactType, runId`, in first-arrival order.
**Validates: Requirements 3.3, 3.4**

### Property 8: Transcript normalisation is idempotent and lossless
For any v1, v2 or v3 transcript (including unknown part types), `normalise(normalise(x)) == normalise(x)`, output `schema_version == 3`, every message id, role, text and tool part is preserved, and unknown parts become opaque parts with original type and data.
**Validates: Requirements 3.2, 3.6, 3.7, 3.8**

### Property 9: Tool outcome detection and redaction
For any tool output that is an error dict, JSON error string or ToolMessage with status "error", `_tool_outcome` returns ok=False; for other outputs ok=True; and for any error text containing a configured secret, the returned error does not contain the secret.
**Validates: Requirements 4.1, 4.2, 4.3, 4.5, 22.4**

### Property 10: fail_open fails only open artifacts
For any emitter state, `fail_open` sets every pending/streaming artifact to failed and leaves complete/failed artifacts unchanged.
**Validates: Requirements 4.4**

### Property 11: Validator totality
For any JS value, `validateArtifact` never throws; it returns ok only when all field rules hold, and for any valid envelope with one field mutated to an invalid value it returns errors naming that field.
**Validates: Requirements 6.1, 6.2**

### Property 12: Reducer is order-independent and single-entry
For any multiset of entries (including duplicates and invalid entries), `reduceAll` over any permutation produces the same collection, with at most one entry per id.
**Validates: Requirements 6.7, 6.8, 12.2**

### Property 13: Reducer revision and terminal rules
For any stored valid envelope and incoming valid envelope with the same id, the result keeps the stored one when the incoming revision is ≤ stored or when stored is terminal and incoming is not, and otherwise takes the incoming one; new ids are added.
**Validates: Requirements 6.3, 6.4, 6.5, 6.6, 12.1**

Example tests (not PBT): lineage (5.1–5.3), v3 write (3.1), tool part fields (3.5), event shape unchanged (2.5), routes/App_Shell (7.x), Composer keys (10.x), markdown escaping (9.3, 22.2), card rendering incl. "not available", "unit unknown", "No measurements recorded" (11.x–14.x), approval flow (13.4–13.7), inspector/workspace/overview (15–17), reduced motion and a11y (18–19), demo fixtures (21). Replay (2.6) is an integration test on `/api/runs/{id}/events`.

## Testing Strategy

- Backend: `pytest` + `hypothesis` (add as dev dependency). Frontend: `vitest --run` + `fast-check` + Testing Library.
- Stage gate (Req 23): `pytest`, `npm run test -- --run`, `npm run typecheck` (or `tsc --noEmit`), `npm run build`, plus desktop (1440px) and narrow (390px) screenshots of changed pages. Local commits only; no push.
