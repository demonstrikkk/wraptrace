import type {
  ApprovalDecision,
  ChatMessage,
  ChatReplyResponse,
  ChatStreamHandlers,
  CreateRunPayload,
  HealthResponse,
  PatchLifecycleState,
  PickPathResponse,
  RunSnapshot,
  RunSummary,
  TimelineEvent,
} from "../../types/api";
import type { RunProfilesResponse } from "../../types/profiles";
import type { Report } from "../../types/report";
import type { ToolCatalog } from "../../types/tools";
import { TOOL_CATALOG } from "../../data/toolCatalog";
import { ApiError, type RunEventHandlers, type WarpTraceClient } from "../client";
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

function clone<T>(value: T): T {
  return structuredClone(value);
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

const snapshots = new Map<string, RunSnapshot>(
  initialSnapshots.map((snapshot) => [snapshot.run_id, clone(snapshot)]),
);
const events = new Map<string, TimelineEvent[]>(
  Object.entries(initialEvents).map(([runId, entries]) => [runId, clone(entries)]),
);
const listeners = new Map<string, Set<RunEventHandlers>>();
const simulationStarted = new Set<string>();
const chatThreads = new Map<string, ChatMessage[]>();

let mockMessageSeq = 0;

function nextMessageId(): string {
  mockMessageSeq += 1;
  return `mock_msg_${mockMessageSeq}`;
}

function appendMockChat(
  runId: string,
  message: string,
  snapshot: RunSnapshot,
): { reply: string; updated: ChatMessage[]; messageId: string } {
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
  const updated: ChatMessage[] = [
    ...existing,
    { id: nextMessageId(), role: "user", parts: [{ type: "text", text: message }], content: message, ts: now },
    {
      id: messageId,
      role: "assistant",
      parts: [{ type: "text", text: reply }],
      content: reply,
      mode: "fixture",
      ts: now,
    },
  ];
  chatThreads.set(runId, updated);
  return { reply, updated, messageId };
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

  progress.forEach(([node, message], index) => {
    window.setTimeout(() => {
      pushMockEvent(runId, node, message, {
        seq: index,
        ...(node === "patch_proposal" ? { files: ["configs/train.yaml"] } : {}),
      });
    }, 220 * (index + 1));
  });

  window.setTimeout(() => {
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
  window.setTimeout(() => {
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
    window.setTimeout(() => schedulePipelineSimulation(runId), 150);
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
    if (decision.approved) {
      window.setTimeout(() => {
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
  ): Promise<void> {
    await delay(80);
    const snapshot = snapshots.get(runId);
    if (!snapshot) throw new ApiError(404, `run ${runId} not found`);

    const { reply, updated, messageId } = appendMockChat(runId, message, snapshot);
    handlers.onStart?.({ message_id: messageId, run_id: runId, mode: "fixture" });
    // Demo mode has no model, so the summary arrives in one frame and is
    // labelled as fixture content rather than pretending to be token-stretched.
    handlers.onTextDelta?.(reply);
    handlers.onDone?.({
      message_id: messageId,
      parts: [{ type: "text", text: reply }],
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
