# Requirements Document

## Introduction

WrapTrace becomes a conversation-first application. The conversation is the primary surface. Structured, typed artifacts (findings, executions, diffs, verification summaries, approvals, telemetry and benchmark results) stream into the conversation and update in place by stable ID. The investigation workspace, overview and history are views of the same run data. All pages, including chat, live inside one App_Shell.

The backend (Python FastAPI, `app/`) gains a versioned artifact envelope that is written to the Run_Event_Log and emitted on the Chat_Stream. The Transcript_Store stores artifact references. Two backend contract gaps are fixed: tool failures are reported as failures, and runs record their parent run. The frontend (`frontend/src`, TypeScript React/Vite) validates envelopes and renders them with a fixed set of hand-written components. Unknown or invalid artifacts stay inspectable and are never rendered as raw HTML.

Three data kinds stay separate throughout the system:
- **Events**: append-only, `seq`-ordered progress records from RunContext.emit.
- **Artifacts**: typed, versioned results identified by a stable ID, updated in place.
- **Messages**: user and assistant conversation turns made of text, tool and artifact-reference parts.

Delivery is staged. Each stage ends with backend tests, frontend tests, typecheck, build, and a browser screenshot check. Existing modules are preserved and extended: RunStore, useRun, useChatStream, registry (resolveCard), EventCard, ToolPartCard, MarkdownText, ChatMessages, SSE streaming, transcript persistence with v1/v2 read compatibility, the backend permission and approval boundary, and demo mode (`api/mock/mockClient.ts`).

Out of scope: advanced visualizations (priority 10), LLM-generated React components, raw HTML rendering of model or tool output, display of model chain-of-thought, pushing to a remote repository.

### Delivery stages

- **Stage 1 — Contracts**: Requirements 1–6 (artifact envelope, event log and chat stream emission, transcript v3, tool failure reporting, run lineage, frontend validation and reducer).
- **Stage 2 — Shell and conversation**: Requirements 7–10 (App_Shell and navigation, conversation layout and typography, structured content, Composer).
- **Stage 3 — Artifact cards and streaming**: Requirements 11–14 (finding and execution cards, progressive streaming, diff/verification/approval cards, telemetry and benchmark rendering).
- **Stage 4 — Views**: Requirements 15–17 (Context_Inspector, Investigation_Workspace, Overview_Page).
- **Stage 5 — Polish**: Requirements 18–21 (motion, accessibility, visual system, demo mode).
- **All stages**: Requirements 22–23 (safety boundaries, stage verification gates).

## Glossary

- **Artifact**: A typed, versioned result produced during a run, identified by a stable Artifact_ID and updated in place.
- **Artifact_ID**: A string identifier that is unique within a run and stays the same across all updates to one Artifact.
- **Artifact_Envelope**: The versioned wire and storage shape of an Artifact, with the fields `id`, `type`, `schema_version`, `run_id`, `status`, `provenance`, `related_event_ids`, `payload`, `actions`, and an update sequence number `revision`.
- **Artifact_Status**: One of `pending`, `streaming`, `complete`, `failed`.
- **Artifact_Type**: One of the known types `finding`, `execution`, `code_diff`, `verification_summary`, `approval`, `gpu_telemetry`, `benchmark`, or any other string (an Unknown_Artifact).
- **Unknown_Artifact**: An Artifact_Envelope whose `type` or `schema_version` the frontend has no renderer for.
- **Provenance**: One of `live`, `fixture`, `mixed`, `unknown`, describing where an Artifact's data came from.
- **Artifact_Action**: A declared user action on an Artifact (for example approve, reject, open diff), given as an identifier, a label, and the backend endpoint it maps to.
- **Artifact_Emitter**: The backend component that builds Artifact_Envelopes and writes them to the Run_Event_Log and Chat_Stream.
- **Run_Context**: The backend object in `app/graph/context.py` whose `emit(node, message, **payload)` method records Events.
- **Run_Event_Log**: The per-run append-only JSONL log of Events, served over SSE at `/api/runs/{id}/events`.
- **Event**: A record `{ts, node, message, seq, ...}` in the Run_Event_Log.
- **Chat_Stream**: The SSE response of `POST /api/runs/{id}/chat/stream`, with frames `message.start`, `text.delta`, `tool.start`, `tool.progress`, `tool.result`, `message.done`, `error`, and the new `artifact` frame.
- **Tool_Callback_Handler**: The backend callback handler in `app/chat/stream.py` that turns agent tool callbacks into Chat_Stream frames.
- **Transcript_Store**: The backend module `app/chat/store.py` that reads and writes per-run chat transcripts.
- **Artifact_Part**: A message part of type `artifact` that holds an Artifact_ID and Artifact_Type reference, stored in a transcript message.
- **Run_Manager**: The backend module `app/api/manager.py` that creates and tracks runs.
- **Parent_Run_ID**: The `parent_run_id` field on a run that identifies the run which spawned the run.
- **Artifact_Validator**: The frontend function that checks an untrusted value against the Artifact_Envelope schema and returns either a valid envelope or a list of validation errors.
- **Artifact_Reducer**: The frontend pure function that merges an incoming Artifact_Envelope into the per-run artifact collection held in the RunStore.
- **Artifact_Renderer**: The frontend component that selects a hand-written card component by Artifact_Type and `schema_version`.
- **RunStore**: The existing frontend per-run store holding snapshot, Events, chat messages and stream status.
- **App_Shell**: The single frontend layout with left navigation, main content area and the Context_Inspector.
- **Navigation**: The left navigation in the App_Shell.
- **Conversation_View**: The page at `/`, `/chat` and `/chat/:runId` that shows the conversation for one run.
- **Composer**: The message input area of the Conversation_View.
- **Context_Inspector**: The collapsible right-side panel showing run context sourced from backend data.
- **Investigation_Workspace**: The page at `/investigations/:runId` that shows the same run as the Conversation_View with the Context_Inspector expanded.
- **Overview_Page**: The page summarising runs and their states.
- **Demo_Client**: The frontend mock client in `api/mock/mockClient.ts` that serves fixture data when demo mode is on.
- **Narrow_Viewport**: A viewport whose width is below 1024 CSS pixels.
- **Reduced_Motion**: The state where the user agent reports `prefers-reduced-motion: reduce`.

## Requirements

### Requirement 1: Versioned artifact envelope (Stage 1)

**User Story:** As a frontend developer, I want every structured result to arrive in one versioned envelope, so that I can render, update and store results without guessing their shape.

#### Acceptance Criteria

1. THE Artifact_Emitter SHALL produce Artifact_Envelopes containing the fields `id`, `type`, `schema_version`, `run_id`, `status`, `provenance`, `related_event_ids`, `payload`, `actions`, and `revision`.
2. THE Artifact_Emitter SHALL set `schema_version` to a positive integer per Artifact_Type.
3. THE Artifact_Emitter SHALL set `status` to one of `pending`, `streaming`, `complete`, or `failed`.
4. THE Artifact_Emitter SHALL set `provenance` to one of `live`, `fixture`, `mixed`, or `unknown`.
5. THE Artifact_Emitter SHALL set `related_event_ids` to a list of `seq` values of Events in the same run's Run_Event_Log.
6. WHEN the Artifact_Emitter emits an update for an existing Artifact, THE Artifact_Emitter SHALL reuse the Artifact_ID of that Artifact and set `revision` to a value greater than every previously emitted `revision` for that Artifact_ID.
7. IF the Artifact_Emitter receives an update that moves an Artifact out of `complete` or `failed` status, THEN THE Artifact_Emitter SHALL reject the update and log a warning containing the run ID and Artifact_ID.
8. THE Artifact_Emitter SHALL derive each Artifact_ID deterministically from the run ID, the Artifact_Type and a type-specific key, so that re-running the same producer step yields the same Artifact_ID.
9. THE Artifact_Emitter SHALL serialise each Artifact_Envelope to JSON that parses back to an equal envelope.

### Requirement 2: Artifact emission to event log and chat stream (Stage 1)

**User Story:** As an engineer following a run, I want artifacts recorded in the run log and streamed into the chat, so that live views and replays show the same results.

#### Acceptance Criteria

1. WHEN the Artifact_Emitter emits an Artifact_Envelope, THE Run_Context SHALL append one Event with `node` equal to `artifact` and an `artifact` field holding the Artifact_Envelope to the Run_Event_Log.
2. WHILE a Chat_Stream is open for a run, WHEN the Artifact_Emitter emits an Artifact_Envelope for that run, THE Chat_Stream SHALL send one `artifact` frame holding the Artifact_Envelope.
3. THE Chat_Stream SHALL include `seq` and the Event payload in every `tool.progress` frame.
4. THE Chat_Stream SHALL forward `artifact` Events independently of the PROGRESS_NODES label filter.
5. THE Run_Event_Log SHALL keep Events with `node` values other than `artifact` unchanged in shape, so that existing EventCard rendering continues to work.
6. WHEN a client reconnects to `/api/runs/{id}/events`, THE Run_Event_Log SHALL replay `artifact` Events in `seq` order together with all other Events.

### Requirement 3: Transcript schema v3 with artifact references (Stage 1)

**User Story:** As a user reopening a conversation, I want the artifacts and tool outcomes from earlier turns to reappear, so that the history matches what I saw live.

#### Acceptance Criteria

1. THE Transcript_Store SHALL write transcripts with `schema_version` equal to 3.
2. THE Transcript_Store SHALL read transcripts stored in v1, v2 and v3 formats.
3. WHEN the Transcript_Store saves an assistant message that received `artifact` frames, THE Transcript_Store SHALL store one Artifact_Part per distinct Artifact_ID containing the Artifact_ID and Artifact_Type.
4. THE Transcript_Store SHALL store the latest Artifact_Envelope only in the Run_Event_Log, and the Artifact_Part SHALL hold a reference only.
5. WHEN the Transcript_Store saves a tool part, THE Transcript_Store SHALL store the tool name, the ok or failed outcome, the error message when present, the tool summary, and the `seq` values of the tool's progress Events.
6. IF the Transcript_Store reads a part with an unrecognised type, THEN THE Transcript_Store SHALL keep the part as an opaque part with its original type and data instead of dropping the part.
7. THE Transcript_Store SHALL produce the same normalised transcript when normalising an already-normalised transcript a second time.
8. WHEN the Transcript_Store reads a v1 or v2 transcript, THE Transcript_Store SHALL preserve every message ID, role, text content and tool part present in the source.

### Requirement 4: Tool failure reporting (Stage 1)

**User Story:** As an engineer, I want failed tool calls shown as failures, so that I am not misled by results that look successful.

#### Acceptance Criteria

1. WHEN an agent tool call raises an error, THE Tool_Callback_Handler SHALL send a `tool.result` frame with `ok` equal to false and an `error` field holding the error message.
2. WHEN an agent tool call returns output that the tool marks as an error, THE Tool_Callback_Handler SHALL send a `tool.result` frame with `ok` equal to false.
3. WHEN an agent tool call completes without error, THE Tool_Callback_Handler SHALL send a `tool.result` frame with `ok` equal to true.
4. WHEN a tool call fails, THE Artifact_Emitter SHALL set the status of every Artifact owned by that tool call that is in `pending` or `streaming` status to `failed`.
5. IF the Tool_Callback_Handler includes an error message in a frame, THEN THE Tool_Callback_Handler SHALL redact values matching configured secret names before sending.

### Requirement 5: Run lineage (Stage 1)

**User Story:** As an engineer, I want to see which run spawned another run, so that I can follow an investigation across runs.

#### Acceptance Criteria

1. WHEN a chat turn spawns a new run, THE Run_Manager SHALL record the originating run ID as the Parent_Run_ID of the new run.
2. THE Run_Manager SHALL include `parent_run_id` in run snapshot and run list responses, with value null for runs without a parent.
3. WHEN the Run_Manager loads a run persisted before this feature, THE Run_Manager SHALL return `parent_run_id` equal to null for that run.

### Requirement 6: Frontend artifact validation and reducer (Stage 1)

**User Story:** As a frontend developer, I want artifacts validated and merged in one place, so that cards update in place and malformed data cannot break the UI.

#### Acceptance Criteria

1. WHEN the frontend receives an `artifact` frame or an `artifact` Event, THE Artifact_Validator SHALL check the value against the Artifact_Envelope schema before the RunStore stores the value.
2. IF the Artifact_Validator finds a value invalid, THEN THE RunStore SHALL store the raw value with its validation errors as an invalid artifact entry keyed by the `id` field when present.
3. WHEN the Artifact_Reducer receives an Artifact_Envelope whose Artifact_ID is new for the run, THE Artifact_Reducer SHALL add the Artifact_Envelope to the run's artifact collection.
4. WHEN the Artifact_Reducer receives an Artifact_Envelope whose Artifact_ID already exists with a lower `revision`, THE Artifact_Reducer SHALL replace the stored Artifact_Envelope with the received Artifact_Envelope.
5. WHEN the Artifact_Reducer receives an Artifact_Envelope whose `revision` is lower than or equal to the stored `revision` for the same Artifact_ID, THE Artifact_Reducer SHALL keep the stored Artifact_Envelope.
6. IF the Artifact_Reducer receives an update that moves a stored Artifact out of `complete` or `failed` status, THEN THE Artifact_Reducer SHALL keep the stored Artifact_Envelope.
7. THE Artifact_Reducer SHALL produce the same artifact collection for any arrival order of the same set of Artifact_Envelopes, including duplicated deliveries from the Chat_Stream and the Run_Event_Log.
8. THE Artifact_Reducer SHALL hold at most one entry per Artifact_ID in a run's artifact collection.
9. THE RunStore SHALL store Events, Artifacts and Messages in separate collections.
10. THE useChatStream hook SHALL stop creating the synthetic `pipeline` tool part for progress Events that have no owning tool call, and THE Conversation_View SHALL show such Events through the run activity display instead.

### Requirement 7: Single App_Shell and navigation (Stage 2)

**User Story:** As a user, I want one consistent layout across all pages, so that I can move between the conversation and other views without losing context.

#### Acceptance Criteria

1. THE App_Shell SHALL render every route, including `/`, `/chat` and `/chat/:runId`.
2. THE Navigation SHALL show a Workspace group with the entries Conversation, Overview, Investigations and History.
3. THE Navigation SHALL show an Engineering group with the entries Verification, Patch & approval and Tool registry.
4. THE Navigation SHALL show an Environment group containing only entries whose page is backed by a working backend endpoint, chosen from Repository & runtime and Settings.
5. THE Navigation SHALL show the run list that the ChatSidebar currently shows inside the Conversation section, with each item linking to `/chat/:runId`.
6. WHEN a run has a Parent_Run_ID, THE Navigation SHALL show the run nested under or linked to its parent run.
7. WHILE the viewport is at least 1024 CSS pixels wide, THE App_Shell SHALL show the Navigation at a width between 224 and 256 CSS pixels.
8. WHILE the viewport is a Narrow_Viewport, THE App_Shell SHALL show the Navigation and the Context_Inspector as drawers opened by buttons in the page header.
9. THE Navigation SHALL mark the entry for the current route with `aria-current="page"`.
10. WHEN a user opens a route that existed before this feature, THE App_Shell SHALL show the page for that route or redirect to the page that replaced it.

### Requirement 8: Conversation layout and typography (Stage 2)

**User Story:** As a user reading a conversation, I want comfortable line lengths and type sizes, so that long answers are easy to read.

#### Acceptance Criteria

1. THE Conversation_View SHALL limit the conversation column to a maximum width between 700 and 900 CSS pixels, centred in the main content area.
2. THE Conversation_View SHALL render assistant and user message body text at a font size of at least 16 CSS pixels with a line height of at least 1.5.
3. THE Conversation_View SHALL render prose in Geist Sans and code, identifiers, numbers with units and run IDs in Geist Mono.
4. THE Conversation_View SHALL distinguish user messages from assistant messages by alignment or background, with a visible role label for screen readers.
5. WHEN new content arrives while the user is scrolled to the bottom of the conversation, THE Conversation_View SHALL keep the newest content in view.
6. WHILE the user is scrolled up from the bottom of the conversation, THE Conversation_View SHALL keep the scroll position and show a control that scrolls to the newest content.

### Requirement 9: Structured content instead of text walls (Stage 2)

**User Story:** As a user, I want answers broken into readable structure, so that I can scan results instead of reading walls of text.

#### Acceptance Criteria

1. THE MarkdownText component SHALL render headings, lists, tables, block quotes, inline code and fenced code blocks from assistant text as styled elements.
2. THE MarkdownText component SHALL render fenced code blocks with a language label and a copy control.
3. THE MarkdownText component SHALL escape raw HTML found in assistant text and render the HTML as literal text.
4. WHEN an assistant message contains Artifact_Parts, THE Conversation_View SHALL render each Artifact_Part as an Artifact_Renderer card at the position of the Artifact_Part within the message.
5. THE Conversation_View SHALL render tool parts with the ToolPartCard component showing tool name, status and summary in a collapsed state that expands on activation.

### Requirement 10: Composer (Stage 2)

**User Story:** As a user, I want a capable message input, so that I can write, send and stop turns from the keyboard.

#### Acceptance Criteria

1. THE Composer SHALL accept multiline input and grow in height up to 40% of the viewport height before scrolling.
2. WHEN the user presses Enter without Shift in the Composer, THE Composer SHALL send the message.
3. WHEN the user presses Shift+Enter in the Composer, THE Composer SHALL insert a line break.
4. WHILE a chat turn is streaming, THE Composer SHALL show a Stop control in place of the Send control.
5. WHEN the user activates the Stop control or presses Escape in the Composer while a chat turn is streaming, THE Composer SHALL abort the in-flight Chat_Stream request.
6. WHILE the Composer input is empty or contains only whitespace, THE Composer SHALL disable the Send control.
7. THE Composer SHALL show the current run ID and run status next to the input.
8. THE Composer SHALL contain only controls that perform a working action.
9. WHEN a chat turn is aborted, THE Conversation_View SHALL mark the assistant message as stopped and keep the content received before the abort.

### Requirement 11: Finding and execution cards (Stage 3)

**User Story:** As an engineer, I want findings and tool executions shown as clear cards, so that I can see what was found and what ran.

#### Acceptance Criteria

1. THE Artifact_Renderer SHALL render `finding` Artifacts with title, severity, summary, evidence references and Provenance.
2. THE Artifact_Renderer SHALL render `execution` Artifacts with command or tool name, Artifact_Status, start time, duration when complete, exit code when present, and an expandable output excerpt.
3. THE Artifact_Renderer SHALL show a Provenance label on every Artifact card.
4. WHEN an Artifact card is activated by keyboard or pointer, THE Context_Inspector SHALL show the related Events listed in `related_event_ids`.
5. WHEN the Artifact_Renderer receives an Unknown_Artifact or an invalid artifact entry, THE Artifact_Renderer SHALL render a generic card showing the type, schema version, status, validation errors when present, and the payload as formatted JSON text.
6. THE Artifact_Renderer SHALL render each Artifact_Action as a button only when the action maps to a backend endpoint, and the button SHALL call that endpoint.

### Requirement 12: Progressive artifact streaming (Stage 3)

**User Story:** As a user watching a run, I want artifacts to fill in as work progresses, so that I see progress without duplicated or misleading cards.

#### Acceptance Criteria

1. WHEN an Artifact_Envelope with an existing Artifact_ID arrives, THE Conversation_View SHALL update the existing card in place.
2. THE Conversation_View SHALL render at most one card per Artifact_ID per run.
3. WHILE an Artifact is in `pending` or `streaming` status, THE Artifact_Renderer SHALL show an in-progress indicator and label the Artifact as incomplete.
4. THE Artifact_Renderer SHALL show a complete state only for Artifacts whose `status` is `complete`.
5. WHEN a Chat_Stream ends with `error` or is aborted, THE Conversation_View SHALL show Artifacts still in `pending` or `streaming` status as interrupted instead of complete.
6. THE Artifact_Renderer SHALL display only values present in the Artifact payload, and SHALL show missing fields as "not available".
7. WHEN an Artifact_Envelope status changes, THE Artifact_Renderer SHALL announce the new status through an `aria-live="polite"` region.

### Requirement 13: Code diff, verification summary and approval cards (Stage 3)

**User Story:** As a reviewer, I want to see the proposed change, its verification and the approval decision in the conversation, so that I can review and approve without leaving the conversation.

#### Acceptance Criteria

1. THE Artifact_Renderer SHALL render `code_diff` Artifacts as a unified diff with file paths, added and removed line markers, and line numbers, using text rendering only.
2. THE Artifact_Renderer SHALL render `verification_summary` Artifacts with each check's name, result (passed, failed, skipped) and counts of each result.
3. THE Artifact_Renderer SHALL render `approval` Artifacts with the pending decision, the patch reference, and Approve and Reject controls.
4. WHEN the user activates Approve or Reject on an `approval` Artifact, THE frontend SHALL call the existing backend patch approval endpoint and leave the decision to the backend.
5. WHILE an approval request is in flight, THE Artifact_Renderer SHALL disable the Approve and Reject controls.
6. IF the backend rejects an approval request, THEN THE Artifact_Renderer SHALL show the backend error message and keep the `approval` Artifact in its prior state.
7. THE Artifact_Renderer SHALL show the approval outcome only after the backend emits an updated `approval` Artifact or returns a successful response.

### Requirement 14: Telemetry and benchmark rendering (Stage 3)

**User Story:** As a performance engineer, I want GPU telemetry and benchmark results shown only when real data exists, so that I am not shown invented numbers.

#### Acceptance Criteria

1. WHEN a `gpu_telemetry` or `benchmark` Artifact payload contains measurements, THE Artifact_Renderer SHALL render each measurement with its value, unit and Provenance.
2. IF a measurement in a `gpu_telemetry` or `benchmark` Artifact lacks a unit, THEN THE Artifact_Renderer SHALL show the value with the label "unit unknown".
3. IF a `gpu_telemetry` or `benchmark` Artifact payload contains no measurements, THEN THE Artifact_Renderer SHALL show the text "No measurements recorded" and no chart or numeric placeholder.
4. THE Artifact_Renderer SHALL render telemetry and benchmark measurements as tables or simple bars, and SHALL exclude advanced visualizations.

### Requirement 15: Context_Inspector (Stage 4)

**User Story:** As an engineer, I want a side panel with run context, so that I can check evidence without cluttering the conversation.

#### Acceptance Criteria

1. WHILE the viewport is at least 1024 CSS pixels wide, THE Context_Inspector SHALL render on the right of the main content at a width between 280 and 320 CSS pixels when expanded.
2. WHEN the user activates the Context_Inspector toggle, THE Context_Inspector SHALL switch between expanded and collapsed states and persist the state per browser.
3. THE Context_Inspector SHALL show run status, Parent_Run_ID link when present, selected Artifact details, related Events, and repository and runtime facts returned by the backend.
4. THE Context_Inspector SHALL show only data returned by the backend or the Demo_Client, and SHALL show "not available" for sections without data.
5. THE Context_Inspector SHALL show model-visible actions (tool calls, Events, Artifacts) and SHALL exclude model chain-of-thought.

### Requirement 16: Investigation_Workspace (Stage 4)

**User Story:** As an engineer, I want an investigation view of the same run, so that I can dig into details without a second copy of the data.

#### Acceptance Criteria

1. WHEN the user opens `/investigations/:runId`, THE Investigation_Workspace SHALL render the same run from the same RunStore entry as `/chat/:runId` with the Context_Inspector expanded.
2. THE Investigation_Workspace SHALL open one SSE connection per run shared with the Conversation_View.
3. THE Investigation_Workspace SHALL list the run's Artifacts grouped by Artifact_Type and the run's Events in `seq` order.
4. WHEN the user selects an Artifact in the Investigation_Workspace, THE Context_Inspector SHALL show that Artifact's details and related Events.
5. THE Investigation_Workspace SHALL provide a link to the Conversation_View of the same run, and THE Conversation_View SHALL provide a link to the Investigation_Workspace of the same run.

### Requirement 17: Simplified Overview_Page (Stage 4)

**User Story:** As a user, I want a short overview of my runs, so that I can find active and recent work quickly.

#### Acceptance Criteria

1. THE Overview_Page SHALL show counts of runs by status and a list of the 10 most recently updated runs.
2. THE Overview_Page SHALL show for each listed run the run ID, status, last update time and a link to the Conversation_View.
3. THE Overview_Page SHALL show only values returned by the backend or the Demo_Client.
4. IF the run list request fails, THEN THE Overview_Page SHALL show the error message and a Retry control.

### Requirement 18: Motion and reduced motion (Stage 5)

**User Story:** As a user sensitive to motion, I want animations to respect my settings, so that the interface is comfortable to use.

#### Acceptance Criteria

1. THE App_Shell SHALL limit UI transitions to durations of at most 250 milliseconds.
2. WHILE Reduced_Motion is active, THE App_Shell SHALL disable transitions and animations in both component logic and CSS, including streaming indicators, replacing animated indicators with static ones.
3. THE Artifact_Renderer SHALL animate card status changes using opacity or colour changes only, and SHALL keep card layout positions stable during updates.

### Requirement 19: Accessibility (Stage 5)

**User Story:** As a keyboard or screen reader user, I want full access to the conversation and cards, so that I can use the product without a mouse.

#### Acceptance Criteria

1. THE App_Shell SHALL make every interactive element reachable and operable by keyboard in visual order.
2. THE App_Shell SHALL show a visible focus indicator with a contrast ratio of at least 3:1 against adjacent colours on every focusable element.
3. THE Conversation_View SHALL announce stream status changes (started, stopped, failed, finished) through an `aria-live="polite"` region.
4. WHEN a drawer opens on a Narrow_Viewport, THE App_Shell SHALL move focus into the drawer, keep focus within the drawer, and return focus to the opening control when the drawer closes.
5. WHEN the user presses Escape while a drawer is open, THE App_Shell SHALL close the drawer.
6. THE App_Shell SHALL render body text at a contrast ratio of at least 4.5:1 against its background.
7. THE App_Shell SHALL provide a skip link that moves focus to the main content.

### Requirement 20: Visual system (Stage 5)

**User Story:** As a user, I want a calm and consistent visual style, so that the interface stays readable during long investigations.

#### Acceptance Criteria

1. THE App_Shell SHALL define colour tokens for a graphite neutral scale and brass, sage and rust accents, and all components SHALL use those tokens.
2. THE App_Shell SHALL use Geist Sans and Geist Mono loaded from local package assets.
3. THE App_Shell SHALL use single-pixel borders and flat surfaces, without purple gradients, neon colours, background blur or translucent glass surfaces.
4. THE Artifact_Renderer SHALL render cards one level deep, without cards nested inside other cards.
5. THE Artifact_Renderer SHALL encode Artifact_Status with both text and colour.

### Requirement 21: Demo mode (Stage 5)

**User Story:** As a presenter, I want demo mode to show artifacts clearly marked as fixtures, so that viewers do not mistake them for live results.

#### Acceptance Criteria

1. WHERE demo mode is enabled, THE Demo_Client SHALL serve fixture Artifact_Envelopes for every known Artifact_Type through the same `artifact` frame and Event shapes as the backend.
2. WHERE demo mode is enabled, THE Demo_Client SHALL set `provenance` to `fixture` on every Artifact_Envelope served.
3. WHERE demo mode is enabled, THE App_Shell SHALL show a persistent "Demo data" label in the page header.
4. WHERE demo mode is enabled, THE Demo_Client SHALL stream fixture Artifacts through `pending`, `streaming` and `complete` states with increasing `revision` values.

### Requirement 22: Safety boundaries (All stages)

**User Story:** As a security-conscious operator, I want the new UI to keep existing safety boundaries, so that rendering and approval stay safe.

#### Acceptance Criteria

1. THE Artifact_Renderer SHALL render Artifacts only through hand-written components bundled in the frontend source.
2. THE frontend SHALL render model and tool output as text or escaped Markdown, without `dangerouslySetInnerHTML` on that output.
3. THE frontend SHALL execute only Artifact_Actions that map to backend endpoints already protected by the backend permission and approval checks.
4. THE Artifact_Emitter SHALL exclude secret values from Artifact payloads, error messages and Event payloads.

### Requirement 23: Stage verification gates (All stages)

**User Story:** As a maintainer, I want every stage verified before the next begins, so that regressions are caught early.

#### Acceptance Criteria

1. WHEN a stage is finished, THE development process SHALL run the backend test suite, the frontend test suite, the frontend typecheck and the frontend production build, and all four SHALL pass.
2. WHEN a stage that changes the UI is finished, THE development process SHALL capture a browser screenshot of each changed page at a desktop width and a narrow width.
3. THE development process SHALL include property-based tests for the Artifact_Validator, the Artifact_Reducer and Transcript_Store normalisation.
4. THE development process SHALL keep changes in local commits and SHALL leave remote branches unchanged.
