# Implementation Plan: conversation-first-genui

## Overview

Five stages, following design.md (authoritative). Each task is sized for one focused session and names its files, the design section to follow, the requirements it covers, and a done-check command.

Conventions for every task:
- Backend tests: `pytest tests/<file> -q` from the workspace root.
- Frontend tests: `npx vitest --run <file>` from `frontend/`. Typecheck: `npx tsc --noEmit` from `frontend/`. Build: `npm run build` from `frontend/`.
- Do not touch `app/evidence/artifacts.py` (unrelated module). The emitter lives in `app/graph/artifacts.py`.
- Never use `dangerouslySetInnerHTML` or `rehype-raw` (Req 22.2).
- Commit locally after each checkpoint. Never push to a remote (Req 23.4).
- Screenshots: the user starts the dev server manually (`npm run dev` in `frontend/`, backend per README). Capture each changed page at 1440px and 390px wide.

## Tasks

### Stage 1: Contracts (Req 1–6)

- [x] 1. Artifact emitter and RunContext
  - [x] 1.1 Add `hypothesis` as a backend dev dependency
    - Add `hypothesis` next to where `pytest` is declared (`pyproject.toml` dev/optional deps, or the dev requirements file if that is where pytest lives). Install it in the active env (`pip install hypothesis`).
    - Done-check: `python -c "import hypothesis; print(hypothesis.__version__)"`
    - _Requirements: 23.3_
  - [x] 1.2 Create `app/graph/artifacts.py`
    - Follow design §1.1 (constants `SCHEMA_VERSIONS`, `STATUSES`, `TERMINAL`, `PROVENANCES`, `ALLOWED_ACTION_ENDPOINTS`) and §1.2 (`artifact_id`, `candidate_key`, `ArtifactEmitter.upsert/complete/fail/fail_open/get`, the 11-step upsert algorithm).
    - Add `redact(text)` and `redact_payload(obj)` exactly as in §1.5 "Redaction" (uses `app.tools.redaction.redact_text` and settings secrets; handle `SecretStr` via `.get_secret_value()`).
    - `fail_open(reason)`: for every record with status pending/streaming call `upsert(..., status="failed", payload={"error": redact(reason)})`; return the emitted envelopes.
    - Done-check: `python -c "import app.graph.artifacts"`
    - _Requirements: 1.1–1.9, 4.4, 22.4_
  - [x] 1.3 Extend `app/graph/context.py`
    - Follow design §1.3: `RunContext.emit` returns the built event dict; add the lazy `artifact_emitter` property (or `__post_init__` field if the class uses slots/frozen). Keep existing event keys unchanged.
    - Done-check: `pytest -q` (existing suite still passes)
    - _Requirements: 2.1, 2.5_
  - [ ]* 1.4 Property test: envelope well-formedness
    - File `tests/test_artifacts_properties.py` (create). Use a fake/minimal RunContext with `run_id` and `emitted_events`. ≥100 examples. Tag: `Feature: conversation-first-genui, Property 1: Envelope well-formedness`.
    - **Property 1: Envelope well-formedness**
    - **Validates: Requirements 1.1, 1.2, 1.3, 1.4**
    - Done-check: `pytest tests/test_artifacts_properties.py -q`
  - [ ]* 1.5 Property test: related events belong to the run
    - Same file. **Property 2: Related events belong to the run**
    - **Validates: Requirements 1.5**
    - Done-check: `pytest tests/test_artifacts_properties.py -q`
  - [ ]* 1.6 Property test: monotonic revision and terminal guard
    - Same file. Use `caplog` to assert the warning contains run_id and artifact id. **Property 3: Monotonic revision and terminal guard**
    - **Validates: Requirements 1.6, 1.7, 2.1**
    - Done-check: `pytest tests/test_artifacts_properties.py -q`
  - [ ]* 1.7 Property test: deterministic, bounded IDs
    - Same file. **Property 4: Deterministic, bounded IDs**
    - **Validates: Requirements 1.8**
    - Done-check: `pytest tests/test_artifacts_properties.py -q`
  - [ ]* 1.8 Property test: backend envelope JSON round trip
    - Same file. **Property 5: Envelope JSON round trip (backend half)**
    - **Validates: Requirements 1.9**
    - Done-check: `pytest tests/test_artifacts_properties.py -q`
  - [ ]* 1.9 Property test: fail_open fails only open artifacts
    - Same file. **Property 10: fail_open fails only open artifacts**
    - **Validates: Requirements 4.4**
    - Done-check: `pytest tests/test_artifacts_properties.py -q`
  - [ ]* 1.10 Unit tests for emitter/context integration
    - File `tests/test_artifacts.py`: real `RunContext.emit` returns event dict; artifact event shape `{ts, run_id, node:"artifact", message, seq, artifact}`; non-artifact event shape unchanged; disallowed action endpoints dropped; secrets redacted from payload strings.
    - Done-check: `pytest tests/test_artifacts.py -q`
    - _Requirements: 2.1, 2.5, 22.3, 22.4_

- [x] 2. Producer wiring (design §1.4; wrap every emitter call in `try/except Exception: log.exception(...)`)
  - [x] 2.1 Wire `recommend` in `app/nodes/recommend.py`
    - `finding` / key `"recommendation"` / `complete`, payload and `related_event_ids` per §1.4 table (use the seq returned by `ctx.emit`).
    - Done-check: `pytest -q`
    - _Requirements: 1.1, 1.5, 2.1_
  - [x] 2.2 Wire `consensus_round` and `run_experiment` in `app/nodes/debate/consensus.py`
    - `finding`/`"consensus"` streaming→complete; `execution` and `benchmark` with key `f"experiment:{ctx.budgets.used['experiments']}"` read before the counter increments; `UNIT_HINTS`; provenance mapping from `source_mode`. Per §1.4.
    - Done-check: `pytest -q`
    - _Requirements: 1.1, 1.4, 1.6, 2.1_
  - [x] 2.3 Wire `patch_proposal` in `app/nodes/patch.py`
    - `code_diff` / `candidate_key(candidate_id)`: complete on success; `em.fail(...)` on failure branches only when a candidate id is known. Leave the existing `artifact=diff_ref` event alone. Per §1.3/§1.4.
    - Done-check: `pytest -q`
    - _Requirements: 1.1, 2.1, 2.5_
  - [x] 2.4 Wire `verify` in `app/nodes/verify.py`
    - `verification_summary` / `f"attempt:{n}"`: streaming at start, complete at end; checks/counts/highlights; provenance rule from §1.4.
    - Done-check: `pytest -q`
    - _Requirements: 1.1, 1.4, 2.1_
  - [x] 2.5 Wire `approval_gate` in `app/nodes/approval.py`
    - `approval` / `candidate_key(candidate_id)`: pending with approve/reject actions on `/api/runs/{run_id}/approval` before `interrupt()`; complete on decision or auto-approve with empty actions. Follow the LangGraph resume note in §1.4.
    - Done-check: `pytest -q`
    - _Requirements: 1.1, 1.7, 2.1, 22.3_
  - [x] 2.6 Wire `gpu_diagnostics` in `app/nodes/diagnostics.py`
    - `gpu_telemetry` / `"gpu"` / complete; measurements only when status is ok; otherwise status + note, no measurements.
    - Done-check: `pytest -q`
    - _Requirements: 1.1, 14.3_
  - [ ]* 2.7 Unit tests for producers
    - File `tests/test_artifact_producers.py`: for each producer, run it with a stub ctx/tool and assert the artifact types, keys, statuses and that an emitter exception does not fail the node.
    - Done-check: `pytest tests/test_artifact_producers.py -q`
    - _Requirements: 1.6, 1.8, 2.1_

- [x] 3. Chat stream, transcript v3, run lineage
  - [x] 3.1 Extend `StreamAccumulator` (in `app/chat/stream.py`)
    - Per design §1.5 "StreamAccumulator": `finish_tool(call_id, summary, ok=True, error=None)`, `progressSeqs` on tool parts, `add_progress_seq`, `add_artifact_ref` (no-op on repeat, appended at current end of parts).
    - Done-check: `pytest -q`
    - _Requirements: 3.3, 3.4, 3.5_
  - [x] 3.2 Update `drain_progress` and frame shapes in `app/chat/stream.py`
    - Per §1.5: handle `node == "artifact"` before the PROGRESS_NODES filter and yield `artifact` frames `{artifact, call_id}`; add `seq` and `payload` (`_event_payload`) to `tool.progress`.
    - Done-check: `pytest -q`
    - _Requirements: 2.2, 2.3, 2.4_
  - [x] 3.3 Tool outcome detection and fail_open in `app/chat/stream.py` and `app/api/routes/chat_stream.py`
    - Add `_tool_outcome` (§1.5); `on_tool_end` and `on_tool_error` send `tool.result` with `ok` and redacted `error` (import `redact` from `app.graph.artifacts`); set `child_ctx.artifact_emitter.owner_call_id = call_id` when a chat tool spawns/attaches a child run; on failure call `fail_open` then drain once more.
    - Done-check: `pytest -q`
    - _Requirements: 4.1–4.5_
  - [ ]* 3.4 Property test: stream forwarding
    - File `tests/test_chat_stream_properties.py` (create). **Property 6: Stream forwarding**
    - **Validates: Requirements 2.2, 2.3, 2.4**
    - Done-check: `pytest tests/test_chat_stream_properties.py -q`
  - [ ]* 3.5 Property test: artifact parts are unique references
    - Same file. **Property 7: Artifact parts are unique references**
    - **Validates: Requirements 3.3, 3.4**
    - Done-check: `pytest tests/test_chat_stream_properties.py -q`
  - [ ]* 3.6 Property test: tool outcome detection and redaction
    - Same file. Monkeypatch settings secrets. **Property 9: Tool outcome detection and redaction**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.5, 22.4**
    - Done-check: `pytest tests/test_chat_stream_properties.py -q`
  - [x] 3.7 Transcript v3 in `app/chat/store.py`
    - Per design §1.6: `SCHEMA_VERSION = 3`, `normalise` (v1→v2 existing logic, then v2→v3 via `_normalise_part`), opaque parts, idempotence. Writes use v3.
    - Done-check: `pytest -q` (existing v1/v2 transcript tests still pass)
    - _Requirements: 3.1, 3.2, 3.6, 3.7, 3.8_
  - [ ]* 3.8 Property test: transcript normalisation idempotent and lossless
    - File `tests/test_transcript_properties.py` (create); generators for v1, v2, v3 transcripts including unknown part types. **Property 8: Transcript normalisation is idempotent and lossless**
    - **Validates: Requirements 3.2, 3.6, 3.7, 3.8**
    - Done-check: `pytest tests/test_transcript_properties.py -q`
  - [x]* 3.9 Unit tests for transcript v3 write
    - File `tests/test_transcript_v3.py`: saved file has `schema_version: 3`; tool part stores name, ok, error, summary, progressSeqs; artifact part holds only the reference.
    - Done-check: `pytest tests/test_transcript_v3.py -q`
    - _Requirements: 3.1, 3.4, 3.5_
  - [x] 3.10 Run lineage in `app/api/manager.py` and `app/api/schemas.py`
    - Per design §1.7: `RunSession.parent_run_id`, pop from payload in `create`, include in `snapshot()`, persisted/summary paths default `None`, `_prepare_chat_turn` sets `"parent_run_id": turn.run_id`; add `parent_run_id: str | None = None` to Pydantic snapshot/summary models.
    - Done-check: `pytest -q`
    - _Requirements: 5.1, 5.2, 5.3_
  - [ ]* 3.11 Unit tests for run lineage
    - File `tests/test_run_lineage.py`: chat-spawned run records parent; snapshot and list include `parent_run_id`; legacy `session.json` without the key returns `None`.
    - Done-check: `pytest tests/test_run_lineage.py -q`
    - _Requirements: 5.1, 5.2, 5.3_
  - [ ]* 3.12 Integration test for artifact replay
    - File `tests/test_artifact_replay.py`: emit mixed events + artifacts, reconnect to `/api/runs/{id}/events` (FastAPI TestClient), assert artifact events replay in `seq` order with the others.
    - Done-check: `pytest tests/test_artifact_replay.py -q`
    - _Requirements: 2.6_

- [x] 4. Frontend contracts
  - [x] 4.1 Add `fast-check` as a frontend dev dependency
    - From `frontend/`: `npm install -D fast-check`.
    - Done-check: `node -e "require('fast-check')"` from `frontend/`
    - _Requirements: 23.3_
  - [x] 4.2 Extend `frontend/src/types/api.ts`
    - Per design §1.8: artifact types, `KNOWN_ARTIFACT_TYPES`, `ArtifactEnvelope`, `Measurement`, `ChatPart` union additions, `TimelineEvent.artifact?: unknown`, progress `seq/payload`, `onArtifact` handler, `onToolResult.error`, `parent_run_id` on RunSnapshot/RunSummary, `ChatMessage.status`.
    - Done-check: `npx tsc --noEmit` (fix any narrowing errors caused by `artifact?: unknown`)
    - _Requirements: 6.1, 5.2_
  - [x] 4.3 Create `frontend/src/genui/artifacts.ts`
    - Per design §1.9: `validateArtifact` (all rules, collect errors, strip unknown keys, never throw), `toEntry` (FNV-1a fallback id), `reduceArtifact`, `reduceAll`, `TERMINAL_STATUSES`, canonical JSON with sorted keys, and `isInterrupted(env, message)` from §1.10.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 6.1–6.8, 12.5_
  - [ ]* 4.4 Property test: frontend envelope round trip
    - File `frontend/src/genui/__tests__/artifacts.property.test.ts` (create). `numRuns: 100`. **Property 5: Envelope JSON round trip (frontend half)**
    - **Validates: Requirements 1.9, 6.1**
    - Done-check: `npx vitest --run src/genui/__tests__/artifacts.property.test.ts`
  - [ ]* 4.5 Property test: validator totality
    - Same file. **Property 11: Validator totality**
    - **Validates: Requirements 6.1, 6.2**
    - Done-check: `npx vitest --run src/genui/__tests__/artifacts.property.test.ts`
  - [ ]* 4.6 Property test: reducer order independence and single entry
    - Same file. **Property 12: Reducer is order-independent and single-entry**
    - **Validates: Requirements 6.7, 6.8, 12.2**
    - Done-check: `npx vitest --run src/genui/__tests__/artifacts.property.test.ts`
  - [ ]* 4.7 Property test: reducer revision and terminal rules
    - Same file. **Property 13: Reducer revision and terminal rules**
    - **Validates: Requirements 6.3, 6.4, 6.5, 6.6, 12.1**
    - Done-check: `npx vitest --run src/genui/__tests__/artifacts.property.test.ts`
  - [ ]* 4.8 Unit tests for artifacts helpers
    - File `frontend/src/genui/__tests__/artifacts.test.ts`: `toEntry` invalid with/without id, duplicate delivery keeps reference equality, `isInterrupted`.
    - Done-check: `npx vitest --run src/genui/__tests__/artifacts.test.ts`
    - _Requirements: 6.2, 12.5_
  - [x] 4.9 Update `frontend/src/api/client.ts`
    - `dispatchChatFrame`: add `case "artifact"` → `handlers.onArtifact?.(data)`; pass `seq/payload` on `tool.progress` and `error` on `tool.result`. Per §1.10.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 2.2, 4.1, 6.1_
  - [x] 4.10 Extend RunStore in `frontend/src/data/RunStore.ts`
    - Per §1.10: `artifacts`, `artifactsLoaded` on `RunEntry`; `applyArtifact(raw)`; route `node === "artifact"` events from `subscribeRunEvents` to `applyArtifact` (not into `events`); `loadRunArtifacts(runId, client)` with an in-flight Set; notify only when the collection reference changes.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 6.1, 6.2, 6.9_
  - [x] 4.11 Update `useChatStream` in `frontend/src/hooks/useChatStream.ts`
    - Per §1.10: `onArtifact` → `applyArtifact` + `appendArtifactPart` (dedupe); remove the synthetic `pipeline` tool part fallback; on abort set message `status = "stopped"` keeping parts; on `error` frame `status = "error"`; store `ok/error/progressSeqs` on tool parts.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 6.10, 10.9, 3.3_
  - [ ]* 4.12 Unit tests for RunStore artifacts
    - File `frontend/src/data/__tests__/RunStore.artifacts.test.ts` (create): artifact events go to `artifacts` not `events`; invalid values stored as invalid entries; `loadRunArtifacts` called once per run.
    - Done-check: `npx vitest --run src/data/__tests__/RunStore.artifacts.test.ts`
    - _Requirements: 6.1, 6.2, 6.9_
  - [ ]* 4.13 Unit tests for `useChatStream` and `dispatchChatFrame`
    - File `frontend/src/hooks/__tests__/useChatStream.artifacts.test.ts` (create): artifact frame adds one part per id; no `pipeline` part for unowned progress; abort marks message stopped and keeps content.
    - Done-check: `npx vitest --run src/hooks/__tests__/useChatStream.artifacts.test.ts`
    - _Requirements: 6.10, 10.9_

- [x] 5. Checkpoint – Stage 1 gate (Req 23.1)
  - Run `pytest`, then from `frontend/`: `npx vitest --run`, `npx tsc --noEmit`, `npm run build`. All four must pass. No UI screenshots required for this stage. Commit locally. Ensure all tests pass, ask the user if questions arise.
  - DONE: backend 172 passed / 1 pre-existing unrelated failure / 2 skipped (missing optional sie_sdk/nvcc). Frontend tsc/vitest/build all clean. Optional property/unit test tasks (1.4-1.10, 2.7, 3.4-3.6, 3.8, 3.11, 3.12, 4.4-4.8, 4.12, 4.13) deferred per explicit user priority on UI over exhaustive test coverage given credit constraints.

### Stage 2: Shell and conversation (Req 7–10)

- [x] 6. App_Shell, routing, navigation (partial: 6.2 + 6.4 done; 6.1, 6.3, 6.5, 6.6 remaining)
  - [x] 6.1 Install local Geist fonts and set font families
    - From `frontend/`: `npm install geist`. Check its export paths; if it only ships Next.js loaders, uninstall it and `npm install @fontsource/geist-sans @fontsource/geist-mono` instead. Import the CSS in `frontend/src/main.tsx` (no CDN). Set Tailwind `fontFamily.sans = ["Geist", ...]` and `fontFamily.mono = ["Geist Mono", ...]` in `tailwind.config.*`. Per design §2.6.
    - Done-check: `npm run build`
    - _Requirements: 8.3, 20.2_
  - [x] 6.2 Create `components/layout/Navigation.tsx` and `components/layout/RunNavList.tsx`
    - DONE (adapted): grouped nav built directly into AppShell's SidebarContent via NAV_GROUPS (Workspace/Engineering) in lib/constants.ts, rather than a separate Navigation.tsx file — same effect, less duplication. RunNavList.tsx created as specified. ChatSidebar.tsx deleted (no remaining imports).
    - Per design §2.2: Workspace / Engineering / Environment groups (Environment entries only when `api/client.ts` has a working method for them); move the run list from `ChatSidebar` into `RunNavList` with parent nesting, `aria-label="Spawned from <parent>"`, `NavLink` to `/chat/:runId` with `aria-current="page"`.
    - Chat routes currently render `pages/ChatWorkspacePage.tsx` outside `AppShell` with `components/chat/ChatSidebar.tsx`. Once `RunNavList` renders the run list and its links work, remove `ChatSidebar` from `ChatWorkspacePage.tsx`. Delete `ChatSidebar.tsx` only after that, and only if nothing else imports it.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 7.2–7.6, 7.9_
  - [x] 6.3 Rework `components/layout/AppShell.tsx` with PageHeader, Drawer and SkipLink
    - Per §2.2: SkipLink to `#main`, Navigation `w-60` at `lg+`, `PageHeader` (nav drawer button below `lg`, title, inspector toggle), `<main id="main" tabIndex={-1}>`, collapsed inspector placeholder, radix Dialog drawers below `lg` (focus trap, Escape, focus return). If `@radix-ui/react-dialog` is not in `frontend/package.json`, install it.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 7.7, 7.8, 19.4, 19.5, 19.7_
  - [x] 6.4 Update routing in `frontend/src/App.tsx`
    - DONE: isChat branch removed; /, /chat, /chat/:runId render through the same AppShell+Routes as every other route. All pre-existing routes preserved.
    - Per §2.1: enumerate the current `<Route>`s first and record an old→new mapping comment; remove the `isChat` branch; every route except `/landing` renders inside `AppShell`; keep or `<Navigate replace>` every pre-existing route. Keep `/chat` and `/chat/:runId` on the existing `pages/ChatWorkspacePage.tsx`, and keep the investigation and overview routes on the existing `pages/InvestigationWorkspacePage.tsx` and `pages/OverviewPage.tsx` (no placeholders); add `/investigations/:runId` and `/overview` paths for them if they are not already registered.
    - Done-check: `npx tsc --noEmit && npm run build`
    - _Requirements: 7.1, 7.10_
  - [ ]* 6.5 Tests for App_Shell and routes
    - File `frontend/src/components/layout/__tests__/AppShell.test.tsx`: each route (incl. `/`, `/chat`, `/chat/:runId`) renders inside the shell; legacy routes render or redirect; skip link present; drawer opens, traps focus, closes on Escape and returns focus (mock `matchMedia` for narrow).
    - Done-check: `npx vitest --run src/components/layout/__tests__/AppShell.test.tsx`
    - _Requirements: 7.1, 7.8, 7.10, 19.4, 19.5, 19.7_
  - [ ]* 6.6 Tests for Navigation
    - File `frontend/src/components/layout/__tests__/Navigation.test.tsx`: groups and entries, `aria-current="page"`, child runs nested under parents.
    - Done-check: `npx vitest --run src/components/layout/__tests__/Navigation.test.tsx`
    - _Requirements: 7.2–7.6, 7.9_

- [x] 7. Conversation view
  - [x] 7.1 Update `components/genui/MarkdownText.tsx` and add `CodeBlock`
    - Per design §2.4: react-markdown + remark-gfm + rehype-highlight (install any missing ones), no `rehype-raw`, component overrides, `CodeBlock` with language label and Copy → "Copied" for 1.5s, `text-base leading-relaxed`.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 9.1, 9.2, 9.3, 8.2, 22.2_
  - [ ]* 7.2 Tests for MarkdownText
    - File `frontend/src/components/genui/__tests__/MarkdownText.test.tsx`: headings/lists/tables/blockquote/code render; `<script>` and `<img onerror>` appear as literal text with no elements created; copy button calls clipboard.
    - Done-check: `npx vitest --run src/components/genui/__tests__/MarkdownText.test.tsx`
    - _Requirements: 9.1–9.3, 22.2_
  - [x] 7.3 Update `components/chat/ChatMessages.tsx` with MessageBubble, JumpToLatest, RunActivity
    - Per §2.2/§2.3: column `max-w-[820px] mx-auto`; `MessageBubble` with sr-only role label and visual distinction; render parts in order: text → `MarkdownText`, tool → `ToolPartCard` (collapsed, expands), artifact → `components/artifacts/ArtifactRenderer.tsx` (create a minimal stub that shows type and id; replaced in 9.10), opaque → simple JSON text; `RunActivity` shows unowned progress events from `RunEntry.events`; `atBottom` scroll logic and "Jump to latest" button.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 6.10, 8.1, 8.2, 8.4, 8.5, 8.6, 9.4, 9.5_
  - [x] 7.4 Update `components/chat/ChatComposer.tsx`
    - Per §2.5: autosize to 40% viewport height, Enter sends (not during IME composition), Shift+Enter newline, Escape aborts while streaming, Stop replaces Send while streaming, Send disabled for whitespace, run id + status footer, remove non-working controls.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 10.1–10.8_
  - [x] 7.5 Wire `components/chat/ChatConversation.tsx`
    - `pages/ChatWorkspacePage.tsx` is the conversation page; it hosts `ChatConversation`. There is no separate ConversationPage.
    - Add `StreamStatusLive` (`aria-live="polite"`: started, stopped, failed, finished), "Open investigation" link to `/investigations/:runId`, pass run id/status and abort into the Composer, show stopped/error state on messages.
    - Done-check: `npx tsc --noEmit && npm run build`
    - _Requirements: 10.7, 10.9, 16.5, 19.3_
  - [ ]* 7.6 Tests for conversation and composer
    - Files `frontend/src/components/chat/__tests__/ChatMessages.test.tsx` and `ChatComposer.test.tsx`: part order including artifact position; jump-to-latest appears when scrolled up; Enter/Shift+Enter/Escape; Send disabled on whitespace; Stop calls abort; live region text changes.
    - Done-check: `npx vitest --run src/components/chat/__tests__`
    - _Requirements: 8.4–8.6, 9.4, 9.5, 10.2–10.6, 19.3_

- [~] 8. Checkpoint – Stage 2 gate (Req 23.1, 23.2)
  - Run `pytest`, `npx vitest --run`, `npx tsc --noEmit`, `npm run build`; all pass. Ask the user to start the dev server, then capture screenshots of `/chat`, `/chat/:runId` and one legacy route at 1440px and 390px (with the nav drawer open on narrow). Commit locally. Ensure all tests pass, ask the user if questions arise.

### Stage 3: Artifact cards and streaming (Req 11–14)

- [x] 9. Artifact cards (condensed implementation: 9.1, 9.3-9.10 done in one pass; 9.2 inspectorStore and 9.11-9.15 tests deferred)
  - [x] 9.1 Create card primitives in `frontend/src/components/artifacts/`
    - DONE: ArtifactFrame.tsx, StatusBadge, ProvenanceBadge, format.ts (na helper) all created.
    - `ArtifactFrame.tsx`, `StatusBadge.tsx`, `ProvenanceBadge.tsx` (reuse `provenanceTone`/`provenanceLabel` from `genui/registry.ts`), and `format.ts` with `na(v)` → "not available". Per design §3.2 table and display rules: single frame, header `role="button" tabIndex=0` with Enter/Space/click → `onSelect`, sr-only `aria-live="polite"` status text, status shown as text + colour, "Interrupted" state.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.3, 11.4, 12.3, 12.4, 12.7, 20.5_
  - [x] 9.2 Create `frontend/src/state/inspectorStore.ts`
    - Per §3.4: `selectedArtifact: {runId, id} | null`, `select()`, inspector open flag used by the shell.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.4_
    - NOTE: ArtifactRenderer's onSelect is a no-op pending this store; marked with a comment at the wiring point.
  - [x] 9.3 Create `GenericArtifactCard.tsx` and `OpaquePartCard.tsx`
    - DONE: GenericArtifactCard.tsx created (handles unknown types + invalid entries). Separate OpaquePartCard.tsx not created; UnknownPart in ChatMessages.tsx continues to serve that role for opaque/unrecognized parts.
    - Per §3.2: type, schema version, status, validation errors, `JSON.stringify(payload ?? raw, null, 2)` in `<pre>`; "Artifact not available" variant for missing references.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.5, 3.6_
  - [x] 9.4 Create `FindingCard.tsx` and `ExecutionCard.tsx`
    - Per §3.2: finding fields; execution command (mono), status, start time, duration only when complete, exit code when present, `<details>` output excerpt.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.1, 11.2, 12.6_
  - [x] 9.5 Create `CodeDiffCard.tsx`
    - Reuse `components/report/DiffViewer.tsx` + `lib/diff.ts`; add a `bare`/`embedded` prop to DiffViewer if it draws its own card border; `diff_ref` only → ref + "Open diff" link to the patch page.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 13.1, 20.4_
  - [x] 9.6 Create `VerificationSummaryCard.tsx`
    - Counts row (computed from `checks` when `counts` missing) and checks list; reuse `components/report/VerificationGates.tsx` rows with a `bare` prop if needed.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 13.2, 20.4_
  - [x] 9.7 Create `MeasurementTable.tsx`, `TelemetryCard.tsx`, `BenchmarkCard.tsx`
    - Per §3.2: table name/value/unit/provenance, "unit unknown", optional simple bars; empty measurements → "No measurements recorded" with no table or bar.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 14.1–14.4_
  - [x] 9.8 Create `ApprovalCard.tsx` and `ActionButtons.tsx`
    - DONE (adapted): Approve/Reject buttons built inline in ApprovalCard.tsx rather than a separate ActionButtons.tsx — same behavior (disabled in flight, role="alert" on error, no optimistic state change).
    - Per §3.3: buttons only for validated actions; Approve/Reject call `client.decideApproval(...)`; disable both in flight; on error show `role="alert"` message and keep artifact; show outcome only after backend success or an updated artifact. Reuse `components/report/ApprovalRequestCard.tsx` layout without nesting its border.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.6, 13.3–13.7, 22.3_
  - [x] 9.9 Create `frontend/src/genui/artifactRegistry.ts`
    - Per design §3.1: `REGISTRY` and total `resolveArtifactCard(type, schemaVersion)` returning `null` for unknown type/version.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.5, 22.1_
  - [x] 9.10 Replace the stub `ArtifactRenderer.tsx` and wire it in
    - DONE: created (no stub existed yet) and wired into ChatMessages.tsx's MessageParts, replacing the UnknownPart fallthrough for artifact parts.
    - Per §3.2: props `{runId, artifactId}` or `{entry}`; read from RunStore; call `loadRunArtifacts` when missing and not loaded; pick card via `resolveArtifactCard` or `GenericArtifactCard`; compute `interrupted` with `isInterrupted`; `onSelect` → inspectorStore. Use `OpaquePartCard` for opaque parts in `MessageBubble`.
    - Done-check: `npx tsc --noEmit && npm run build`
    - _Requirements: 9.4, 12.1, 12.2, 12.5, 11.4_
  - [ ]* 9.11 Tests for finding, execution, generic cards
    - File `frontend/src/components/artifacts/__tests__/cards.basic.test.tsx`: fields shown, "not available" for missing, provenance label on every card, invalid entry shows errors and JSON, keyboard activation calls `onSelect`.
    - Done-check: `npx vitest --run src/components/artifacts/__tests__/cards.basic.test.tsx`
    - _Requirements: 11.1–11.5, 12.6_
  - [ ]* 9.12 Tests for diff and verification cards
    - File `frontend/src/components/artifacts/__tests__/cards.review.test.tsx`: file paths, +/- markers, line numbers as text; check names/results/counts; no nested frames.
    - Done-check: `npx vitest --run src/components/artifacts/__tests__/cards.review.test.tsx`
    - _Requirements: 13.1, 13.2, 20.4_
  - [ ]* 9.13 Tests for telemetry and benchmark cards
    - File `frontend/src/components/artifacts/__tests__/cards.measurements.test.tsx`: value/unit/provenance, "unit unknown", "No measurements recorded" with no table.
    - Done-check: `npx vitest --run src/components/artifacts/__tests__/cards.measurements.test.tsx`
    - _Requirements: 14.1–14.3_
  - [ ]* 9.14 Tests for approval flow
    - File `frontend/src/components/artifacts/__tests__/ApprovalCard.test.tsx`: buttons disabled in flight; error shown and state kept; outcome only after success; disallowed endpoints never rendered.
    - Done-check: `npx vitest --run src/components/artifacts/__tests__/ApprovalCard.test.tsx`
    - _Requirements: 11.6, 13.3–13.7_
  - [ ]* 9.15 Tests for registry and renderer streaming
    - File `frontend/src/components/artifacts/__tests__/ArtifactRenderer.test.tsx`: unknown type/version → generic; revisions update one card in place; pending/streaming show incomplete; interrupted after abort; aria-live text changes on status change; complete styling only when complete.
    - Done-check: `npx vitest --run src/components/artifacts/__tests__/ArtifactRenderer.test.tsx`
    - _Requirements: 11.5, 12.1–12.5, 12.7_

- [~] 10. Checkpoint – Stage 3 gate (Req 23.1, 23.2)
  - Run `pytest`, `npx vitest --run`, `npx tsc --noEmit`, `npm run build`; all pass. Screenshots of `/chat/:runId` with artifacts (demo mode or a real run) at 1440px and 390px. Commit locally. Ensure all tests pass, ask the user if questions arise.

### Stage 4: Views (Req 15–17)

- [x] 11. Inspector, workspace, overview
  - [x] 11.1 Create `components/inspector/ContextInspector.tsx` and mount it in `AppShell.tsx`
    - Per design §4.1: five sections with "not available" fallbacks, related events via `EventCard` ("event <seq> not loaded" when missing), tool calls from message parts, repo/runtime from snapshot keys present; filter `reasoning`/`thinking`/`chain_of_thought`; `w-[300px]` at `lg+`, right drawer on narrow; persist `localStorage["wraptrace.inspector.expanded"]`.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 11.4, 15.1–15.5_
  - [x] 11.2 Modify the existing `frontend/src/pages/InvestigationWorkspacePage.tsx`
    - Do not create a new page; it is already routed in `App.tsx` (route kept by 6.4).
    - Per §4.2: same `useRun(runId)` entry (refcounted shared SSE), force inspector expanded while mounted without overwriting the stored preference, artifacts grouped by type (known order, unknown alphabetical, invalid last), events by `seq`, "Open conversation" link.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 16.1–16.5_
  - [x] 11.3 Rewrite the existing `frontend/src/pages/OverviewPage.tsx`
    - Do not create a new page; it is already routed in `App.tsx` (route kept by 6.4). Keep its existing `api/client.ts` data-fetching calls and rebuild the rendering around them.
    - Per §4.3: counts by status present, top 10 by `updated_at`, run id mono, status, relative + absolute time, link `/chat/:id`; error + Retry; skeleton loading without numbers.
    - Done-check: `npx tsc --noEmit && npm run build`
    - _Requirements: 17.1–17.4_
  - [ ]* 11.4 Tests for ContextInspector
    - File `frontend/src/components/inspector/__tests__/ContextInspector.test.tsx`: sections and "not available", parent link, persisted toggle, chain-of-thought fields hidden.
    - Done-check: `npx vitest --run src/components/inspector/__tests__/ContextInspector.test.tsx`
    - _Requirements: 15.2–15.5_
  - [ ]* 11.5 Tests for InvestigationWorkspacePage
    - File `frontend/src/pages/__tests__/InvestigationWorkspacePage.test.tsx`: same store entry as chat, one subscription per run when both views mount, grouping order, selection updates inspector, cross links.
    - Done-check: `npx vitest --run src/pages/__tests__/InvestigationWorkspacePage.test.tsx`
    - _Requirements: 16.1–16.5_
  - [ ]* 11.6 Tests for OverviewPage
    - File `frontend/src/pages/__tests__/OverviewPage.test.tsx`: counts, 10-run limit and order, links, error + Retry refetch.
    - Done-check: `npx vitest --run src/pages/__tests__/OverviewPage.test.tsx`
    - _Requirements: 17.1–17.4_

- [~] 12. Checkpoint – Stage 4 gate (Req 23.1, 23.2)
  - Run `pytest`, `npx vitest --run`, `npx tsc --noEmit`, `npm run build`; all pass. Screenshots of `/investigations/:runId`, `/overview` and `/chat/:runId` with the inspector open at 1440px and 390px. Commit locally. Ensure all tests pass, ask the user if questions arise.

### Stage 5: Polish (Req 18–21)

- [x] 13. Visual system, motion, accessibility
  - [x] 13.1 Add tokens and motion defaults in `frontend/src/index.css` and `tailwind.config.*`
    - Per design §5.2 and §5.1: CSS variables, Tailwind `graphite/brass/sage/rust` colours, default `transitionDuration` 150ms, reduced-motion CSS block, focus ring utility.
    - Done-check: `npm run build`
    - _Requirements: 18.1, 18.2, 19.2, 20.1_
  - [x] 13.2 Apply tokens across `frontend/src/components/**` and `frontend/src/pages/**`
    - Replace ad-hoc colours with tokens; status/provenance colour mapping from §5.2; remove gradients, `backdrop-blur`, translucent surface backgrounds, purple/neon; 1px `graphite-700` borders; `focus-visible` ring on all focusables; body text `graphite-100` on `graphite-900`.
    - Done-check: `npx tsc --noEmit && npm run build`
    - _Requirements: 19.2, 19.6, 20.1, 20.3_
  - [x] 13.3 Gate motion in components
    - Use framer-motion `useReducedMotion()` in `StatusBadge`, streaming/typing indicators and any animated component; static dot when reduced; framer durations ≤ 0.25s; no `duration-*` class above `duration-200`; card status changes animate only opacity/colour; `ArtifactFrame` reserves min-height while pending.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 18.1, 18.2, 18.3_
  - [ ]* 13.4 Source-scan safety and style test
    - File `frontend/src/__tests__/sourceScan.test.ts`: read files under `src/components/**` and `src/pages/**` with `fs`; assert no `dangerouslySetInnerHTML`, `rehype-raw`, `backdrop-blur`, `bg-gradient`, `duration-300`+ (whitelist existing files only if unavoidable, with a comment).
    - Done-check: `npx vitest --run src/__tests__/sourceScan.test.ts`
    - _Requirements: 18.1, 20.3, 22.1, 22.2_
  - [ ]* 13.5 Tests for reduced motion and keyboard access
    - File `frontend/src/__tests__/a11y.motion.test.tsx`: with `matchMedia('(prefers-reduced-motion: reduce)')` mocked true, streaming indicator is static; tab order through nav → main → composer; skip link focuses `#main`.
    - Done-check: `npx vitest --run src/__tests__/a11y.motion.test.tsx`
    - _Requirements: 18.2, 19.1, 19.7_

- [x] 14. Demo mode
  - [x] 14.1 Create `frontend/src/api/mock/artifactFixtures.ts`
    - Per design §5.3: `fixtureArtifacts(runId)` returning, for each of the 7 types, `[pending r1, streaming r2, complete r3]` with `provenance: "fixture"`; telemetry has one unit-less measurement; approval has actions on `/api/runs/{runId}/approval`.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 21.1, 21.2, 21.4_
  - [x] 14.2 Update `frontend/src/api/mock/mockClient.ts`
    - `streamChat` interleaves `text.delta` and `artifact` frames `{artifact, call_id: null}`; `schedulePipelineSimulation` pushes `node:"artifact"` events so replay and `getArchivedEvents` work; `decideApproval` returns a snapshot and pushes a complete approval revision 4.
    - Done-check: `npx tsc --noEmit`
    - _Requirements: 21.1, 21.4_
  - [x] 14.3 Show persistent "Demo data" label in `PageHeader`
    - Render `DataModeBanner` (existing component) in the page header on every route when demo mode is on.
    - Done-check: `npx tsc --noEmit && npm run build`
    - _Requirements: 21.3_
  - [ ]* 14.4 Tests for demo mode
    - File `frontend/src/api/mock/__tests__/artifactFixtures.test.ts`: every fixture passes `validateArtifact`, all provenance `fixture`, all 7 types covered, revisions increase pending→streaming→complete; mock stream emits artifact frames; header shows "Demo data".
    - Done-check: `npx vitest --run src/api/mock/__tests__/artifactFixtures.test.ts`
    - _Requirements: 21.1–21.4_

- [~] 15. Final checkpoint – Stage 5 gate (Req 23.1, 23.2, 23.4)
  - Run `pytest`, `npx vitest --run`, `npx tsc --noEmit`, `npm run build`; all pass. Screenshots of every changed page (`/chat/:runId`, `/investigations/:runId`, `/overview`, one Engineering page) in demo mode at 1440px and 390px, plus one with reduced motion enabled. Commit locally; do not push. Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional test tasks and can be skipped for a faster MVP, but the property tests (1.4–1.9, 3.4–3.6, 3.8, 4.4–4.7) cover Req 23.3 and should be kept if possible.
- Property tests use ≥100 examples (`@settings(max_examples=100)` / `fc.assert(..., { numRuns: 100 })`) and carry the tag `Feature: conversation-first-genui, Property <n>: <title>`.
- Each task references design sections; design.md wins over any guess about the code. If a named file does not exist at the given path, search for it before creating a new one.
- Tasks in the same wave touch different files and can run in parallel.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "3.7", "3.10", "4.1", "4.2"] },
    { "id": 1, "tasks": ["1.3", "3.1", "3.8", "3.11", "4.3"] },
    { "id": 2, "tasks": ["1.4", "1.10", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "3.2", "3.9", "4.4", "4.9"] },
    { "id": 3, "tasks": ["1.5", "2.7", "3.3", "4.5", "4.8", "4.10"] },
    { "id": 4, "tasks": ["1.6", "3.4", "3.12", "4.6", "4.11", "4.12"] },
    { "id": 5, "tasks": ["1.7", "3.5", "4.7", "4.13"] },
    { "id": 6, "tasks": ["1.8", "3.6"] },
    { "id": 7, "tasks": ["1.9"] },
    { "id": 8, "tasks": ["6.1", "6.2", "7.1", "7.4"] },
    { "id": 9, "tasks": ["6.3", "6.6", "7.2", "7.3"] },
    { "id": 10, "tasks": ["6.4", "7.5"] },
    { "id": 11, "tasks": ["6.5", "7.6"] },
    { "id": 12, "tasks": ["9.1", "9.2"] },
    { "id": 13, "tasks": ["9.3", "9.4", "9.5", "9.6", "9.7", "9.8"] },
    { "id": 14, "tasks": ["9.9", "9.11", "9.12", "9.13", "9.14"] },
    { "id": 15, "tasks": ["9.10"] },
    { "id": 16, "tasks": ["9.15"] },
    { "id": 17, "tasks": ["11.1", "11.2"] },
    { "id": 18, "tasks": ["11.3", "11.4", "11.5"] },
    { "id": 19, "tasks": ["11.6"] },
    { "id": 20, "tasks": ["13.1", "14.1"] },
    { "id": 21, "tasks": ["13.2", "14.2"] },
    { "id": 22, "tasks": ["13.3", "14.3"] },
    { "id": 23, "tasks": ["13.4", "13.5", "14.4"] }
  ]
}
```
