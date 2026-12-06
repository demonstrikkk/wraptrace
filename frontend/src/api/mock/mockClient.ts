import type {
  ApprovalDecision,
  ArtifactEnvelope,
  ChatMessage,
  ChatPart,
  ChatReplyResponse,
  ChatStreamHandlers,
  CreateRunPayload,
  HealthResponse,
  MemoryCreatePayload,
  MemoryEntry,
  MemoryProjectsResponse,
  MemorySearchParams,
  MemorySearchResponse,
  MemoryUpdatePayload,
  PatchLifecycleState,
  PickPathResponse,
  PlanApprovalPayload,
  RunMemoryRecord,
  RunSettings,
  RunSettingsResponse,
  RunSnapshot,
  RunSummary,
  TimelineEvent,
} from "../../types/api";
import type { RunProfilesResponse } from "../../types/profiles";
import type { Report } from "../../types/report";
import type { ToolCatalog } from "../../types/tools";
import { TOOL_CATALOG } from "../../data/toolCatalog";
import {
  ApiError,
  formatValidRange,
  type RunEventHandlers,
  type WarpTraceClient,
} from "../client";
import {
  buildMockReport,
  demoHealth,
  demoHistoryIncidents,
  demoIncident,
  getMockProfiles,
  initialEvents,
  initialSnapshots,
  mockMarkdownByRun,
  summarizeSnapshot,
} from "./data/mockData";
import { fixtureArtifacts } from "./artifactFixtures";

function clone<T>(value: T): T {
  return structuredClone(value);
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

// ---------------------------------------------------------------------------
// Cancellable timers. Every simulated push (pipeline progress, artifact
// replay, approval completion, chat frames) goes through `schedule`, so tests
// can drive them with fake timers and `cancelMockTimers()` stops all of them.
// ---------------------------------------------------------------------------

const pendingTimers = new Set<number>();

function schedule(fn: () => void, ms: number): number {
  const id = window.setTimeout(() => {
    pendingTimers.delete(id);
    fn();
  }, ms);
  pendingTimers.add(id);
  return id;
}

/** Clears every pending simulated push scheduled by the mock client. */
export function cancelMockTimers(): void {
  for (const id of pendingTimers) window.clearTimeout(id);
  pendingTimers.clear();
}

function abortError(): DOMException {
  return new DOMException("The operation was aborted.", "AbortError");
}

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError());
      return;
    }
    const onAbort = () => {
      window.clearTimeout(id);
      pendingTimers.delete(id);
      reject(abortError());
    };
    const id = schedule(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

// ---------------------------------------------------------------------------
// Demo-mode artifacts (design §5.3).
// ---------------------------------------------------------------------------

const ARTIFACT_RUN_ID = /^[A-Za-z0-9_-]+$/;

/** Delay between frames in the mock chat stream. */
export const MOCK_CHAT_FRAME_MS = 40;

/**
 * Deterministic replay order for a run's fixture artifacts: every type's r1,
 * then every type's r2, then every type's r3, so each card moves
 * pending → streaming → complete in revision order. Empty when `runId` cannot
 * produce valid envelopes (the approval endpoint must match the allow-list).
 */
export function mockArtifactReplay(runId: string): ArtifactEnvelope[] {
  if (!ARTIFACT_RUN_ID.test(runId)) return [];
  const sequences = fixtureArtifacts(runId);
  const depth = Math.max(0, ...sequences.map((seq) => seq.length));
  const ordered: ArtifactEnvelope[] = [];
  for (let index = 0; index < depth; index += 1) {
    for (const seq of sequences) {
      const envelope = seq[index];
      if (envelope) ordered.push(envelope);
    }
  }
  return ordered;
}

/** Complete approval revision 4 recording the operator's decision. */
export function mockApprovalDecisionArtifact(
  runId: string,
  approved: boolean,
  approver?: string,
): ArtifactEnvelope | null {
  if (!ARTIFACT_RUN_ID.test(runId)) return null;
  const approval = fixtureArtifacts(runId).find((seq) => seq[0]?.type === "approval");
  const last = approval?.[approval.length - 1];
  if (!last) return null;
  return {
    ...last,
    status: "complete",
    revision: last.revision + 1,
    payload: {
      ...last.payload,
      decision: approved ? "approved" : "rejected",
      ...(approver ? { approver } : {}),
    },
    // A decided approval has nothing left to act on.
    actions: [],
  };
}

function artifactParts(runId: string): ChatPart[] {
  const seen = new Set<string>();
  const parts: ChatPart[] = [];
  for (const envelope of mockArtifactReplay(runId)) {
    if (seen.has(envelope.id)) continue;
    seen.add(envelope.id);
    parts.push({ type: "artifact", artifactId: envelope.id, artifactType: envelope.type, runId });
  }
  return parts;
}

function maxSeq(bucket: TimelineEvent[]): number {
  let max = -1;
  for (const event of bucket) {
    if (typeof event.seq === "number" && event.seq > max) max = event.seq;
  }
  return max;
}

function artifactEvent(runId: string, envelope: ArtifactEnvelope, seq: number): TimelineEvent {
  return {
    ts: new Date().toISOString(),
    run_id: runId,
    node: "artifact",
    message: `${envelope.type} ${envelope.status}`,
    seq,
    artifact: clone(envelope),
  };
}

/**
 * Seeds archived artifact events for bundled runs that reached the approval
 * gate, so `getArchivedEvents` (and therefore `loadRunArtifacts`) returns
 * cards for them. Decided runs also get the approval revision 4.
 */
function seedArtifactEvents(snapshot: RunSnapshot, bucket: TimelineEvent[]): TimelineEvent[] {
  if (!snapshot.approval_request && !snapshot.approval_decision) return bucket;
  const runId = snapshot.run_id;
  const envelopes = mockArtifactReplay(runId);
  if (snapshot.approval_decision) {
    const decided = mockApprovalDecisionArtifact(
      runId,
      snapshot.approval_decision.approved,
      snapshot.approval_decision.approver,
    );
    if (decided) envelopes.push(decided);
  }
  let seq = maxSeq(bucket);
  return [...bucket, ...envelopes.map((envelope) => artifactEvent(runId, envelope, (seq += 1)))];
}

const snapshots = new Map<string, RunSnapshot>(
  initialSnapshots.map((snapshot) => [snapshot.run_id, clone(snapshot)]),
);
const events = new Map<string, TimelineEvent[]>(
  Object.entries(initialEvents).map(([runId, entries]) => {
    const snapshot = snapshots.get(runId);
    const bucket = clone(entries);
    return [runId, snapshot ? seedArtifactEvents(snapshot, bucket) : bucket];
  }),
);
const listeners = new Map<string, Set<RunEventHandlers>>();
const simulationStarted = new Set<string>();
const chatThreads = new Map<string, ChatMessage[]>();
/** Runs whose chat stream has already replayed the fixture artifacts. */
const chatArtifactsStreamed = new Set<string>();

let mockMessageSeq = 0;

function nextMessageId(): string {
  mockMessageSeq += 1;
  return `mock_msg_${mockMessageSeq}`;
}

function appendMockChat(
  runId: string,
  message: string,
  snapshot: RunSnapshot,
  extraParts: ChatPart[] = [],
): { reply: string; updated: ChatMessage[]; messageId: string; parts: ChatPart[] } {
  const existing = chatThreads.get(runId) ?? [];
  const now = new Date().toISOString();
  const diag = snapshot.final_report?.diagnosis;
  const ver = snapshot.final_report?.verification;
  const replyLines = [
    `[demo summary for ${runId}] status: ${snapshot.status}.`,
    diag?.agreed_diagnosis ? `Diagnosis: ${diag.agreed_diagnosis}` : "Diagnosis pending.",
    ver?.status ? `Verification: ${ver.status} (${ver.reason ?? ""}).` : "",
    `Question received: ${JSON.stringify(message)}. Connect the live backend with FRONTIER_API_KEY in .env for interactive tool execution.`,
  ].filter(Boolean);
  const reply = replyLines.join("\n");
  const messageId = nextMessageId();
  const parts: ChatPart[] = [{ type: "text", text: reply }, ...extraParts];
  const updated: ChatMessage[] = [
    ...existing,
    { id: nextMessageId(), role: "user", parts: [{ type: "text", text: message }], content: message, ts: now },
    {
      id: messageId,
      role: "assistant",
      parts,
      content: reply,
      mode: "fixture",
      ts: now,
    },
  ];
  chatThreads.set(runId, updated);
  return { reply, updated, messageId, parts };
}

function emitSnapshot(runId: string): void {
  const snapshot = snapshots.get(runId);
  if (!snapshot) return;
  for (const listener of listeners.get(runId) ?? []) {
    listener.onSnapshot?.(clone(snapshot));
  }
}

function emitEvent(runId: string, event: TimelineEvent): void {
  const bucket = events.get(runId) ?? [];
  bucket.push(event);
  events.set(runId, bucket);
  for (const listener of listeners.get(runId) ?? []) {
    listener.onEvent?.(clone(event));
  }
}

function emitStatus(runId: string, state: "live" | "done" | "connecting"): void {
  for (const listener of listeners.get(runId) ?? []) {
    listener.onStatus?.({ state });
  }
}

function pushMockEvent(runId: string, node: string, message: string, extra: Record<string, unknown> = {}): void {
  emitEvent(runId, {
    ts: new Date().toISOString(),
    run_id: runId,
    node,
    message,
    ...extra,
  });
}

function nextEventSeq(runId: string): number {
  return maxSeq(events.get(runId) ?? []) + 1;
}

/** Appends one `node: "artifact"` event, as the backend's ArtifactEmitter does. */
function pushArtifactEvent(runId: string, envelope: ArtifactEnvelope): void {
  emitEvent(runId, artifactEvent(runId, envelope, nextEventSeq(runId)));
}

function schedulePipelineSimulation(runId: string): void {
  if (simulationStarted.has(runId)) return;
  simulationStarted.add(runId);

  const progress = [
    ["intake", "incident accepted and validated"],
    ["preprocess_logs", "incident text redacted and normalised"],
    ["extract_incident", "engineering facts extracted"],
    ["classify_incident", "classified as THROUGHPUT_REGRESSION with HIGH severity"],
    ["route_incident", "specialist diagnostics selected"],
    ["analyze_logs", "2 log files, 2 bursts, 13 template groups"],
    ["gpu_specialist", "profiler trace collected: mean 29.6% utilisation"],
    ["ml_specialist", "training metrics healthy; no NaN or Inf observed"],
    ["code_specialist", "commit diff isolates the loader configuration change"],
    ["consensus_round", "QUALIFIED_CONSENSUS: run the num_workers=4 counterfactual"],
    ["run_experiment", "counterfactual benchmark completed: 8,820 samples/s"],
    ["consensus_round", "QUALIFIED_CONSENSUS: PROPOSE_PATCH"],
    ["patch_proposal", "patch proposed for configs/train.yaml"],
    ["apply_patch", "patch applied to an isolated worktree"],
    ["verify", "verification finished: INCONCLUSIVE (fixture evidence)"],
    ["approval_gate", "human review required before promotion"],
  ] as const;

  // Spread the fixture artifact revisions across the progress steps in replay
  // order: step k carries the artifacts whose index maps to k.
  const replay = mockArtifactReplay(runId);
  const artifactsByStep = progress.map(() => [] as ArtifactEnvelope[]);
  replay.forEach((envelope, index) => {
    const step = Math.floor((index * progress.length) / replay.length);
    artifactsByStep[step]?.push(envelope);
  });

  progress.forEach(([node, message], index) => {
    schedule(() => {
      pushMockEvent(runId, node, message, {
        seq: nextEventSeq(runId),
        ...(node === "patch_proposal" ? { files: ["configs/train.yaml"] } : {}),
      });
      for (const envelope of artifactsByStep[index] ?? []) pushArtifactEvent(runId, envelope);
    }, 220 * (index + 1));
  });

  schedule(() => {
    const snapshot = snapshots.get(runId);
    if (!snapshot) return;
    const base = snapshots.get("WT-001")?.approval_request;
    snapshot.status = "awaiting_approval";
    snapshot.approval_request = base
      ? { ...base, run_id: runId, promotable: false }
      : {
          run_id: runId,
          diff: "",
          changed_existing_files: [],
          rationale: "Demo patch proposal",
          consensus: "QUALIFIED_CONSENSUS",
          promotable: false,
        };
    snapshot.lifecycle = {
      run_id: runId,
      state: "AWAITING_APPROVAL",
      candidate_id: `${runId}:demo`,
      candidate_sha256: snapshot.approval_request.candidate_sha256 ?? null,
      verification_status: "INCONCLUSIVE",
      approval_status: "PENDING",
      promotion_status: null,
      details: {},
      history: [],
      created_at: snapshot.created_at ?? new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    snapshot.patch_lifecycle_state = "AWAITING_APPROVAL";
    emitSnapshot(runId);
    emitStatus(runId, "live");
  }, 220 * (progress.length + 2));
}

function completeMockDecision(runId: string, approved: boolean): void {
  const snapshot = snapshots.get(runId);
  if (!snapshot) return;
  schedule(() => {
    const promotable = snapshot.lifecycle?.verification_status === "PASS";
    const report = buildMockReport(
      runId,
      snapshot.final_report?.incident.text ?? demoIncident.text,
      approved,
      promotable,
    );
    const promoted = approved && promotable;
    const lifecycleState: PatchLifecycleState = approved
      ? promoted
        ? "PROMOTED"
        : "APPROVED"
      : "REJECTED";
    snapshot.final_report = report;
    snapshot.status = "completed";
    snapshot.finished_at = new Date().toISOString();
    snapshot.approval_request = null;
    snapshot.patch_lifecycle_state = lifecycleState;
    snapshot.promotion_status = promoted ? "PROMOTED" : null;
    snapshot.lifecycle = snapshot.lifecycle
      ? {
          ...snapshot.lifecycle,
          state: lifecycleState,
          approval_status: approved ? "APPROVED" : "REJECTED",
          promotion_status: promoted ? "PROMOTED" : null,
          updated_at: snapshot.finished_at,
        }
      : null;
    emitSnapshot(runId);
    emitStatus(runId, "done");
  }, 1_400);
}

function generateMarkdown(report: Report): string {
  const verification = report.verification as { status?: string; reason?: string };
  return [
    `# WarpTrace incident report — ${report.run_id}`,
    "",
    `Status: **${report.status}** · Mode: **${report.run_mode}** · Verdict: **${verification.status ?? "none"}**`,
    "",
    "## Incident",
    "",
    report.incident.text,
    "",
    "## Diagnosis",
    "",
    report.diagnosis.agreed_diagnosis ?? "No agreed diagnosis.",
    "",
    "## Verification",
    "",
    verification.reason ?? "No verification gates ran.",
    "",
  ].join("\n");
}

// ---------------------------------------------------------------------------
// Demo memory store, active project and run settings. In-memory only, with
// the same validation rules the backend applies.
// ---------------------------------------------------------------------------

const mockMemory = new Map<string, MemoryEntry>();
let mockMemorySeq = 0;
let mockActiveProject: string | null = null;

const MOCK_SETTING_RANGES: RunSettingsResponse["ranges"] = {
  verification_seed_count: { ge: 1, le: 10 },
  parallel_cap: { ge: 1, le: 16 },
  budget_llm_calls: { ge: 1 },
  budget_estimated_tokens: { ge: 1 },
  budget_tool_calls: { ge: 1 },
  budget_elapsed_s: { ge: 1 },
  budget_sub_agents: { ge: 0 },
  plan_approval_required: { type: "boolean" },
};

let mockSettings: RunSettings = {
  verification_seed_count: 3,
  parallel_cap: 4,
  budget_llm_calls: 40,
  budget_estimated_tokens: 200_000,
  budget_tool_calls: 80,
  budget_elapsed_s: 900,
  budget_sub_agents: 6,
  plan_approval_required: true,
};

function validMockMemory(entry: MemoryEntry): MemoryEntry {
  if (!entry.content.trim()) throw new ApiError(422, "invalid memory entry: content must not be blank");
  if (entry.category !== "user" && !entry.project_id) {
    throw new ApiError(422, `invalid memory entry: category '${entry.category}' requires a project_id`);
  }
  return entry;
}

export const mockClient: WarpTraceClient = {
  kind: "mock",
  async getHealth(): Promise<HealthResponse> {
    return clone(demoHealth);
  },
  async getDemoIncident() {
    return clone(demoIncident);
  },
  async getTools(): Promise<ToolCatalog> {
    return {
      generatedAt: new Date().toISOString(),
      note: "Bundled demo catalog mirroring the built-in tool registrations.",
      tools: clone(TOOL_CATALOG),
      mcp_configured: false,
    };
  },
  async getHistoryIncidents() {
    return clone(demoHistoryIncidents);
  },
  async listRuns(limit = 100): Promise<RunSummary[]> {
    return [...snapshots.values()]
      .map(summarizeSnapshot)
      .sort((a, b) => (b.generated_at ?? "").localeCompare(a.generated_at ?? ""))
      .slice(0, limit);
  },
  async getRun(runId: string): Promise<RunSnapshot> {
    await delay(90);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    return clone(snapshot);
  },
  async getRunProfiles(runId: string): Promise<RunProfilesResponse> {
    await delay(70);
    if (!snapshots.has(runId)) throw new ApiError(404, `run ${runId} not found`);
    return clone(getMockProfiles(runId));
  },
  async getReport(runId: string): Promise<Report> {
    await delay(90);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    if (!snapshot.final_report) {
      throw new ApiError(409, `run ${runId} has no report yet`);
    }
    return clone(snapshot.final_report);
  },
  async getReportMarkdown(runId: string): Promise<string> {
    await delay(60);
    if (mockMarkdownByRun[runId]) return mockMarkdownByRun[runId];
    const snapshot = snapshots.get(runId);
    if (!snapshot?.final_report) throw new ApiError(409, `run ${runId} has no report yet`);
    return generateMarkdown(snapshot.final_report);
  },
  async createRun(payload: CreateRunPayload): Promise<RunSnapshot> {
    await delay(120);
    const stamp = new Date()
      .toISOString()
      .replaceAll("-", "")
      .replaceAll(":", "")
      .replaceAll("T", "")
      .slice(0, 14);
    let runId = payload.incident_id?.trim() || `WT-DEMO-${stamp}`;
    while (snapshots.has(runId)) {
      runId = `${runId}-${Math.floor(Math.random() * 90 + 10)}`;
    }
    const tools = payload.tools_mode ?? demoHealth.modes.tools;
    const layerModes = { ...demoHealth.modes, tools };
    const runMode =
      layerModes.sie === "live" && layerModes.llm === "live" && tools === "live"
        ? "live"
        : layerModes.sie === "fixture" && layerModes.llm === "fixture" && tools === "fixture"
          ? "fixture"
          : "mixed";
    const snapshot: RunSnapshot = {
      run_id: runId,
      status: "running",
      parent_run_id: null,
      run_mode: runMode,
      layer_modes: layerModes,
      tools_mode: tools,
      created_at: new Date().toISOString(),
      finished_at: null,
      error: null,
      approval_request: null,
      approval_decision: null,
      final_report: null,
      budgets: snapshots.get("WT-001")?.budgets ?? null,
      metrics: null,
      persisted: false,
    };
    snapshots.set(runId, snapshot);
    events.set(runId, []);
    schedule(() => schedulePipelineSimulation(runId), 150);
    return clone(snapshot);
  },
  async decideApproval(runId: string, decision: ApprovalDecision): Promise<RunSnapshot> {
    await delay(160);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    if (snapshot.status !== "awaiting_approval") {
      throw new ApiError(409, `run ${runId} is ${snapshot.status}, not awaiting approval`);
    }
    const promotable = snapshot.lifecycle?.verification_status === "PASS";
    snapshot.status = "running";
    snapshot.approval_decision = clone(decision);
    snapshot.approval_request = null;
    emitSnapshot(runId);
    emitStatus(runId, "live");
    const label = decision.approved ? "approved" : "rejected";
    pushMockEvent(runId, "approval_gate", `patch ${label} by ${decision.approver}`, {
      approver: decision.approver,
    });
    const decided = mockApprovalDecisionArtifact(runId, decision.approved, decision.approver);
    if (decided) pushArtifactEvent(runId, decided);
    if (decision.approved) {
      schedule(() => {
        pushMockEvent(
          runId,
          promotable ? "promote_patch" : "final_report",
          promotable
            ? "candidate revalidated and promoted in demo"
            : "verification did not permit promotion",
        );
      }, 400);
    }
    completeMockDecision(runId, decision.approved);
    return clone(snapshot);
  },
  async getArchivedEvents(runId: string): Promise<TimelineEvent[]> {
    await delay(50);
    return clone(events.get(runId) ?? []);
  },
  async getChat(runId: string): Promise<ChatMessage[]> {
    await delay(40);
    if (!snapshots.has(runId)) throw new ApiError(404, `run ${runId} not found`);
    return clone(chatThreads.get(runId) ?? []);
  },
  async sendChat(runId: string, message: string): Promise<ChatReplyResponse> {
    await delay(140);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    const { reply, updated } = appendMockChat(runId, message, snapshot);
    return {
      run_id: runId,
      reply,
      mode: "fixture",
      messages: clone(updated),
      spawned_run_id: null,
    };
  },
  async streamChat(
    runId: string,
    message: string,
    handlers: ChatStreamHandlers,
    signal?: AbortSignal,
  ): Promise<void> {
    await wait(80, signal);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);

    // The first streamed reply in a run replays the fixture artifacts; later
    // replies would only repeat the same revisions, which the reducer ignores.
    const replay = chatArtifactsStreamed.has(runId) ? [] : mockArtifactReplay(runId);
    if (replay.length > 0) chatArtifactsStreamed.add(runId);

    const { reply, updated, messageId, parts } = appendMockChat(
      runId,
      message,
      snapshot,
      replay.length > 0 ? artifactParts(runId) : [],
    );
    handlers.onStart?.({ message_id: messageId, run_id: runId, mode: "fixture" });
    // Demo mode has no model: the summary arrives line by line (labelled as
    // fixture content), interleaved with artifact frames in replay order.
    const lines = reply.split("\n").map((line, index, all) =>
      index < all.length - 1 ? `${line}\n` : line,
    );
    const frames = Math.max(lines.length, replay.length);
    for (let index = 0; index < frames; index += 1) {
      const line = lines[index];
      if (line !== undefined) handlers.onTextDelta?.(line);
      const envelope = replay[index];
      if (envelope) handlers.onArtifact?.({ artifact: clone(envelope), call_id: null });
      if (index < frames - 1) await wait(MOCK_CHAT_FRAME_MS, signal);
    }
    handlers.onDone?.({
      message_id: messageId,
      parts: clone(parts),
      mode: "fixture",
      spawned_run_id: null,
      messages: updated,
      failed: false,
    });
  },
  async pickLocalPath(): Promise<PickPathResponse> {
    return {
      path: null,
      cancelled: true,
      reason: "Filesystem browse requires a connected local backend.",
    };
  },
  subscribeRunEvents(runId: string, handlers: RunEventHandlers): () => void {
    const bucket = listeners.get(runId) ?? new Set<RunEventHandlers>();
    bucket.add(handlers);
    listeners.set(runId, bucket);
    handlers.onStatus?.({ state: "connecting" });

    const hello = window.setTimeout(() => {
      handlers.onStatus?.({ state: "live" });
      const snapshot = snapshots.get(runId);
      if (snapshot) handlers.onSnapshot?.(clone(snapshot));
      if (snapshot?.status === "running") schedulePipelineSimulation(runId);
    }, 60);

    return () => {
      window.clearTimeout(hello);
      bucket.delete(handlers);
      if (bucket.size === 0) listeners.delete(runId);
    };
  },
  async approvePlan(runId: string, decision: PlanApprovalPayload): Promise<RunSnapshot> {
    await delay(120);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    if (
      snapshot.status !== "awaiting_approval" ||
      snapshot.approval_request?.kind !== "plan_approval"
    ) {
      throw new ApiError(409, `run ${runId} is not awaiting plan approval`);
    }
    const proposed = snapshot.approval_request.plan ?? snapshot.plan ?? null;
    snapshot.plan = decision.edited_plan ? clone(decision.edited_plan) : proposed;
    snapshot.status = decision.approved ? "running" : "completed";
    snapshot.approval_request = null;
    emitSnapshot(runId);
    pushMockEvent(runId, "plan_gate", `plan ${decision.approved ? "approved" : "rejected"}`, {
      kind: "plan",
      plan: clone(snapshot.plan),
      run_type: snapshot.run_type ?? "complex",
    });
    return clone(snapshot);
  },
  async cancelRun(runId: string): Promise<RunSnapshot> {
    await delay(80);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    if (!["completed", "failed", "cancelled", "budget_exhausted"].includes(snapshot.status)) {
      snapshot.status = "cancelled";
      snapshot.finished_at = new Date().toISOString();
      emitSnapshot(runId);
    }
    return clone(snapshot);
  },
  async searchMemory(params: MemorySearchParams = {}): Promise<MemorySearchResponse> {
    await delay(60);
    const needle = (params.q ?? "").trim().toLowerCase();
    const entries = [...mockMemory.values()].filter(
      (entry) =>
        (!needle || entry.content.toLowerCase().includes(needle)) &&
        (!params.project_id || entry.project_id === params.project_id) &&
        (!params.category || entry.category === params.category),
    );
    const limited = params.limit ? entries.slice(0, params.limit) : entries;
    return {
      query: params.q ?? "",
      entries: clone(limited),
      scores: limited.map(() => 0),
      total: limited.length,
    };
  },
  async createMemory(payload: MemoryCreatePayload): Promise<MemoryEntry> {
    await delay(60);
    const entry = validMockMemory({
      id: `mem-${++mockMemorySeq}`,
      category: payload.category,
      content: payload.content,
      verification_status: payload.verification_status ?? "user_approved",
      project_id: payload.project_id ?? null,
      conditions: payload.conditions ?? {},
      provenance: payload.provenance ?? {},
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      last_used_at: null,
    });
    mockMemory.set(entry.id as string, entry);
    return clone(entry);
  },
  async updateMemory(entryId: string, changes: MemoryUpdatePayload): Promise<MemoryEntry> {
    await delay(60);
    const current = mockMemory.get(entryId);
    if (!current) throw new ApiError(404, `memory entry ${entryId} not found`);
    if (Object.keys(changes).length === 0) throw new ApiError(422, "no fields to update");
    const next = validMockMemory({
      ...current,
      ...changes,
      project_id: changes.project_id === undefined ? current.project_id : changes.project_id,
      conditions: changes.conditions ?? current.conditions,
      provenance: changes.provenance ?? current.provenance,
      updated_at: new Date().toISOString(),
    });
    mockMemory.set(entryId, next);
    return clone(next);
  },
  async deleteMemory(entryId: string): Promise<{ id: string; deleted: boolean }> {
    await delay(40);
    if (!mockMemory.delete(entryId)) throw new ApiError(404, `memory entry ${entryId} not found`);
    return { id: entryId, deleted: true };
  },
  async listProjects(): Promise<MemoryProjectsResponse> {
    await delay(40);
    const ids = new Set<string>();
    for (const entry of mockMemory.values()) if (entry.project_id) ids.add(entry.project_id);
    return {
      projects: [...ids].map((id) => ({
        id,
        name: id,
        root: null,
        created_at: null,
        last_seen_at: null,
      })),
      active_project: mockActiveProject,
    };
  },
  async selectProject(projectId: string | null): Promise<{ active_project: string | null }> {
    await delay(40);
    mockActiveProject = projectId || null;
    return { active_project: mockActiveProject };
  },
  async getRunMemory(runId: string): Promise<RunMemoryRecord> {
    await delay(50);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);
    return {
      run_id: runId,
      active_project: snapshot.active_project ?? mockActiveProject,
      memory_influence: clone(snapshot.memory_influence ?? null),
      memory_retrieved_ids: [...(snapshot.memory_retrieved_ids ?? [])],
      memory_written_ids: [...(snapshot.memory_written_ids ?? [])],
      memory_included_ids: [...(snapshot.memory_included_ids ?? [])],
    };
  },
  async getSettings(): Promise<RunSettingsResponse> {
    await delay(40);
    return { settings: { ...mockSettings }, ranges: clone(MOCK_SETTING_RANGES) };
  },
  async updateSettings(changes: Partial<RunSettings>): Promise<RunSettingsResponse> {
    await delay(60);
    const next = { ...mockSettings };
    for (const [name, value] of Object.entries(changes)) {
      if (!(name in MOCK_SETTING_RANGES)) {
        throw new ApiError(422, `${name} is not editable`, name, {});
      }
      const key = name as keyof RunSettings;
      const range = MOCK_SETTING_RANGES[key];
      if (key === "plan_approval_required") {
        if (typeof value !== "boolean") {
          throw new ApiError(422, `${name} must be true or false (valid range: type boolean)`, name, range);
        }
        next.plan_approval_required = value;
        continue;
      }
      const ge = typeof range.ge === "number" ? range.ge : -Infinity;
      const le = typeof range.le === "number" ? range.le : Infinity;
      if (typeof value !== "number" || !Number.isInteger(value) || value < ge || value > le) {
        throw new ApiError(
          422,
          `${name}=${String(value)} is outside the valid range (valid range: ${formatValidRange(range)})`,
          name,
          range,
        );
      }
      (next as Record<string, number | boolean>)[key] = value;
    }
    mockSettings = next;
    return { settings: { ...mockSettings }, ranges: clone(MOCK_SETTING_RANGES) };
  },
  artifactUrl(): string {
    return "";
  },
  reportMarkdownUrl(): string {
    return "";
  },
  reportJsonUrl(): string {
    return "";
  },
};
