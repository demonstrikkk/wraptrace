import type {
  ApprovalDecision,
  ChatMessage,
  ChatReplyResponse,
  ChatStreamDone,
  ChatStreamHandlers,
  CreateRunPayload,
  DemoIncident,
  HealthResponse,
  HistoricalCorpusIncident,
  LayerMode,
  MemoryCreatePayload,
  MemoryEntry,
  MemoryProjectsResponse,
  MemorySearchParams,
  MemorySearchResponse,
  MemoryUpdatePayload,
  PickPathResponse,
  PlanApprovalPayload,
  RunMemoryRecord,
  RunMode,
  RunSettings,
  RunSettingsResponse,
  RunSnapshot,
  RunSummary,
  StreamStatus,
  TimelineEvent,
} from "../types/api";
import type { RunProfilesResponse } from "../types/profiles";
import type { Report } from "../types/report";
import type { ToolCatalog } from "../types/tools";

const RAW_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").trim();
export const API_BASE_URL = RAW_BASE.replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  /** Rejected field, when the server names one (settings 422 bodies). */
  readonly field: string | null;
  /** Accepted bounds for `field`, e.g. `{ ge: 1, le: 10 }`. */
  readonly validRange: Record<string, unknown> | null;

  constructor(
    status: number,
    detail: string,
    field: string | null = null,
    validRange: Record<string, unknown> | null = null,
  ) {
    super(`${status} ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.field = field;
    this.validRange = validRange;
  }
}

/** `{ ge: 1, le: 10 }` -> `ge 1, le 10`; empty or missing bounds -> "". */
export function formatValidRange(range: Record<string, unknown> | null | undefined): string {
  if (!range) return "";
  return Object.entries(range)
    .map(([key, value]) => `${key} ${typeof value === "string" ? value : JSON.stringify(value)}`)
    .join(", ");
}

/**
 * Reads a JSON error body. FastAPI uses `{detail}`; the settings route returns
 * `{field, valid_range, message}`. The valid range is folded into `detail` so
 * every existing `describeApiError` call site shows it without changes.
 */
function errorFromJsonBody(status: number, fallback: string, payload: unknown): ApiError {
  const body = payload && typeof payload === "object" ? (payload as Record<string, unknown>) : {};
  let detail = fallback;
  if (typeof body.message === "string" && body.message) detail = body.message;
  else if (typeof body.detail === "string") detail = body.detail;
  else if (body.detail !== undefined) detail = JSON.stringify(body.detail);

  const field = typeof body.field === "string" ? body.field : null;
  const validRange =
    body.valid_range && typeof body.valid_range === "object"
      ? (body.valid_range as Record<string, unknown>)
      : null;
  const range = formatValidRange(validRange);
  if (range && !detail.includes(range)) detail = `${detail} (valid range: ${range})`;
  return new ApiError(status, detail, field, validRange);
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  responseType?: "json" | "text";
}

function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export function encodeRunId(runId: string): string {
  return encodeURIComponent(runId);
}

export function artifactUrl(runId: string, artifactPath: string): string {
  let clean = artifactPath.replace(/^\/+/, "");
  const runPrefix = `${runId}/`;
  if (clean.startsWith(runPrefix)) clean = clean.slice(runPrefix.length);
  return apiUrl(
    `/api/runs/${encodeRunId(runId)}/artifacts/${clean
      .split("/")
      .map(encodeURIComponent)
      .join("/")}`,
  );
}

export function reportMarkdownUrl(runId: string): string {
  return apiUrl(`/api/runs/${encodeRunId(runId)}/report.md`);
}

export function reportJsonUrl(runId: string): string {
  return apiUrl(`/api/runs/${encodeRunId(runId)}/report`);
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, signal, timeoutMs = 15_000, responseType = "json" } = options;
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
  const abortListener = () => controller.abort();
  signal?.addEventListener("abort", abortListener);

  try {
    const headers: Record<string, string> = { Accept: "application/json, text/plain" };
    if (body !== undefined) headers["Content-Type"] = "application/json";

    const response = await fetch(apiUrl(path), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail = response.statusText || "request failed";
      const contentType = response.headers.get("content-type") ?? "";
      try {
        if (contentType.includes("application/json")) {
          throw errorFromJsonBody(response.status, detail, await response.json());
        } else {
          const text = await response.text();
          if (text) detail = text.slice(0, 500);
        }
      } catch (error) {
        if (error instanceof ApiError) throw error;
        // Keep the status text when the body cannot be parsed.
      }
      throw new ApiError(response.status, detail);
    }

    if (response.status === 204) return undefined as T;
    if (responseType === "text") return (await response.text()) as T;
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      return (await response.text()) as T;
    }
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(0, "Request timed out or was cancelled");
    }
    throw new ApiError(0, error instanceof Error ? error.message : "Network request failed");
  } finally {
    window.clearTimeout(timeout);
    signal?.removeEventListener("abort", abortListener);
  }
}

export interface RunEventHandlers {
  onSnapshot?: (snapshot: RunSnapshot) => void;
  onEvent?: (event: TimelineEvent) => void;
  onStatus?: (status: StreamStatus) => void;
  onMalformed?: (raw: string) => void;
  /** The run was cancelled; carries the final snapshot when the server sent one. */
  onCancelled?: (snapshot: RunSnapshot | null) => void;
}

function parsePayload<T>(raw: string, onMalformed?: (raw: string) => void): T | null {
  try {
    return JSON.parse(raw) as T;
  } catch {
    onMalformed?.(raw);
    return null;
  }
}

export function subscribeRunEvents(
  runId: string,
  handlers: RunEventHandlers,
): () => void {
  if (typeof EventSource === "undefined") {
    handlers.onStatus?.({ state: "unavailable", detail: "EventSource is not available" });
    return () => undefined;
  }

  handlers.onStatus?.({ state: "connecting" });
  const source = new EventSource(apiUrl(`/api/runs/${encodeRunId(runId)}/events`));
  let closed = false;

  source.addEventListener("open", () => {
    if (!closed) handlers.onStatus?.({ state: "live" });
  });

  source.addEventListener("hello", (event) => {
    const snapshot = parsePayload<RunSnapshot>((event as MessageEvent<string>).data, handlers.onMalformed);
    if (snapshot) handlers.onSnapshot?.(snapshot);
  });

  source.addEventListener("status", (event) => {
    const snapshot = parsePayload<RunSnapshot>((event as MessageEvent<string>).data, handlers.onMalformed);
    if (snapshot) handlers.onSnapshot?.(snapshot);
  });

  source.addEventListener("cancelled", (event) => {
    const raw = (event as MessageEvent<string>).data;
    const snapshot = raw ? parsePayload<RunSnapshot>(raw, handlers.onMalformed) : null;
    handlers.onCancelled?.(snapshot);
  });

  source.addEventListener("done", (event) => {
    const snapshot = parsePayload<RunSnapshot>((event as MessageEvent<string>).data, handlers.onMalformed);
    if (snapshot) handlers.onSnapshot?.(snapshot);
    handlers.onStatus?.({ state: "done" });
    source.close();
  });

  source.addEventListener("progress", (event) => {
    const parsed = parsePayload<TimelineEvent>(
      (event as MessageEvent<string>).data,
      handlers.onMalformed,
    );
    if (parsed) handlers.onEvent?.(parsed);
  });

  source.onerror = () => {
    if (closed) return;
    if (source.readyState === EventSource.CLOSED) {
      handlers.onStatus?.({
        state: "unavailable",
        detail: "Event stream closed; refresh to reconnect",
      });
    } else {
      handlers.onStatus?.({ state: "reconnecting", detail: "Waiting for the event stream" });
    }
  };

  return () => {
    closed = true;
    source.close();
  };
}

function dispatchChatFrame(frame: string, handlers: ChatStreamHandlers): void {
  let event = "";
  const dataLines: string[] = [];
  for (const line of frame.split("\n")) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (!event) return;
  const raw = dataLines.join("\n");
  if (!raw || raw === "[DONE]") return;

  let payload: unknown;
  try {
    payload = JSON.parse(raw);
  } catch {
    return;
  }

  switch (event) {
    case "message.start":
      handlers.onStart?.(payload as Parameters<NonNullable<ChatStreamHandlers["onStart"]>>[0]);
      return;
    case "text.delta": {
      const text = (payload as { text?: unknown }).text;
      if (typeof text === "string") handlers.onTextDelta?.(text);
      return;
    }
    case "tool.start":
      handlers.onToolStart?.(payload as { call_id: string; name: string; label: string });
      return;
    case "tool.progress":
      handlers.onToolProgress?.(
        payload as Parameters<NonNullable<ChatStreamHandlers["onToolProgress"]>>[0],
      );
      return;
    case "tool.result":
      handlers.onToolResult?.(
        payload as Parameters<NonNullable<ChatStreamHandlers["onToolResult"]>>[0],
      );
      return;
    case "artifact":
      handlers.onArtifact?.(payload as { artifact: unknown; call_id: string | null });
      return;
    case "message.done":
      handlers.onDone?.(payload as ChatStreamDone);
      return;
    case "error":
      handlers.onError?.(payload as { message: string; retryable: boolean });
      return;
    default:
      return;
  }
}

export function createSseParser(handlers: ChatStreamHandlers) {
  let buffer = "";
  return {
    push(chunk: string): void {
      buffer += chunk.replace(/\r\n/g, "\n");
      let index = buffer.indexOf("\n\n");
      while (index !== -1) {
        const frame = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        dispatchChatFrame(frame, handlers);
        index = buffer.indexOf("\n\n");
      }
    },
    flush(): void {
      if (buffer.trim()) dispatchChatFrame(buffer, handlers);
      buffer = "";
    },
  };
}

function asLayerMode(value: unknown): LayerMode {
  return value === "live" ? "live" : "fixture";
}

function asRunMode(value: unknown): RunMode {
  return value === "live" || value === "mixed" ? value : "fixture";
}

/**
 * Health is the first call the shell makes, and it renders fields directly.
 * A backend that predates a field (or a proxy that truncates the body) must
 * degrade to a readable, conservative state instead of throwing inside the
 * sidebar. Unknown or missing layer modes resolve to "fixture", which can
 * never make a demo value look like a live measurement.
 */
export function normaliseHealth(raw: unknown): HealthResponse {
  const payload =
    raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const modes =
    payload.modes && typeof payload.modes === "object"
      ? (payload.modes as Record<string, unknown>)
      : {};
  return {
    ok: payload.ok === true,
    version: typeof payload.version === "string" ? payload.version : "unknown",
    modes: {
      run_mode: asRunMode(modes.run_mode),
      sie: asLayerMode(modes.sie),
      llm: asLayerMode(modes.llm),
      tools: asLayerMode(modes.tools),
    },
    repository_root:
      typeof payload.repository_root === "string" ? payload.repository_root : "",
    fixture_root: typeof payload.fixture_root === "string" ? payload.fixture_root : "",
    approval_required: payload.approval_required === true,
    orchestrators: Array.isArray(payload.orchestrators)
      ? (payload.orchestrators as HealthResponse["orchestrators"])
      : [],
    features:
      payload.features && typeof payload.features === "object"
        ? (payload.features as Record<string, boolean>)
        : {},
    demo: payload.demo === true || undefined,
  };
}

export function memoryQuery(params: MemorySearchParams): string {
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.project_id) query.set("project_id", params.project_id);
  if (params.category) query.set("category", params.category);
  if (params.scoped) query.set("scoped", "true");
  if (typeof params.limit === "number" && params.limit >= 1) {
    query.set("limit", String(Math.floor(params.limit)));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

function parseJsonLines(text: string): TimelineEvent[] {
  const events: TimelineEvent[] = [];
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    try {
      const parsed = JSON.parse(line) as Partial<TimelineEvent>;
      if (typeof parsed.node === "string" && typeof parsed.message === "string") {
        events.push({
          ts: typeof parsed.ts === "string" ? parsed.ts : "",
          run_id: typeof parsed.run_id === "string" ? parsed.run_id : "",
          node: parsed.node,
          message: parsed.message,
          ...parsed,
        });
      }
    } catch {
      // Ignore malformed lines in an archived event log.
    }
  }
  return events;
}

export interface WarpTraceClient {
  readonly kind: "live" | "mock";
  getHealth(signal?: AbortSignal): Promise<HealthResponse>;
  getDemoIncident(signal?: AbortSignal): Promise<DemoIncident>;
  getTools(signal?: AbortSignal): Promise<ToolCatalog>;
  getHistoryIncidents(signal?: AbortSignal): Promise<HistoricalCorpusIncident[]>;
  listRuns(limit?: number, signal?: AbortSignal): Promise<RunSummary[]>;
  getRun(runId: string, signal?: AbortSignal): Promise<RunSnapshot>;
  getRunProfiles(runId: string, signal?: AbortSignal): Promise<RunProfilesResponse>;
  getReport(runId: string, signal?: AbortSignal): Promise<Report>;
  getReportMarkdown(runId: string, signal?: AbortSignal): Promise<string>;
  createRun(payload: CreateRunPayload, signal?: AbortSignal): Promise<RunSnapshot>;
  decideApproval(
    runId: string,
    decision: ApprovalDecision,
    signal?: AbortSignal,
  ): Promise<RunSnapshot>;
  getArchivedEvents(runId: string, signal?: AbortSignal): Promise<TimelineEvent[]>;
  getChat(runId: string, signal?: AbortSignal): Promise<ChatMessage[]>;
  sendChat(runId: string, message: string, signal?: AbortSignal): Promise<ChatReplyResponse>;
  streamChat(
    runId: string,
    message: string,
    handlers: ChatStreamHandlers,
    signal?: AbortSignal,
  ): Promise<void>;
  pickLocalPath(
    kind: "file" | "folder",
    initialDir?: string,
    signal?: AbortSignal,
  ): Promise<PickPathResponse>;
  subscribeRunEvents(runId: string, handlers: RunEventHandlers): () => void;
  approvePlan(
    runId: string,
    decision: PlanApprovalPayload,
    signal?: AbortSignal,
  ): Promise<RunSnapshot>;
  cancelRun(runId: string, signal?: AbortSignal): Promise<RunSnapshot>;
  searchMemory(params?: MemorySearchParams, signal?: AbortSignal): Promise<MemorySearchResponse>;
  createMemory(payload: MemoryCreatePayload, signal?: AbortSignal): Promise<MemoryEntry>;
  updateMemory(
    entryId: string,
    changes: MemoryUpdatePayload,
    signal?: AbortSignal,
  ): Promise<MemoryEntry>;
  deleteMemory(entryId: string, signal?: AbortSignal): Promise<{ id: string; deleted: boolean }>;
  listProjects(signal?: AbortSignal): Promise<MemoryProjectsResponse>;
  selectProject(
    projectId: string | null,
    signal?: AbortSignal,
  ): Promise<{ active_project: string | null }>;
  getRunMemory(runId: string, signal?: AbortSignal): Promise<RunMemoryRecord>;
  getSettings(signal?: AbortSignal): Promise<RunSettingsResponse>;
  updateSettings(
    changes: Partial<RunSettings>,
    signal?: AbortSignal,
  ): Promise<RunSettingsResponse>;
  artifactUrl(runId: string, artifactPath: string): string;
  reportMarkdownUrl(runId: string): string;
  reportJsonUrl(runId: string): string;
}

export const liveClient: WarpTraceClient = {
  kind: "live",
  getHealth: async (signal) =>
    normaliseHealth(
      await request<unknown>("/api/health", { signal, timeoutMs: 4_000 }),
    ),
  getDemoIncident: (signal) => request<DemoIncident>("/api/incidents/demo", { signal }),
  getTools: (signal) => request<ToolCatalog>("/api/tools", { signal }),
  getHistoryIncidents: async (signal) => {
    const payload = await request<{ incidents: HistoricalCorpusIncident[] }>(
      "/api/history/incidents",
      { signal },
    );
    return Array.isArray(payload.incidents) ? payload.incidents : [];
  },
  listRuns: async (limit = 100, signal) => {
    const payload = await request<{ runs: RunSummary[] }>(
      `/api/runs?limit=${Math.max(1, Math.min(limit, 100))}`,
      { signal },
    );
    return Array.isArray(payload.runs) ? payload.runs : [];
  },
  getRun: (runId, signal) =>
    request<RunSnapshot>(`/api/runs/${encodeRunId(runId)}`, { signal }),
  getRunProfiles: (runId, signal) =>
    request<RunProfilesResponse>(`/api/runs/${encodeRunId(runId)}/profiles`, { signal }),
  getReport: (runId, signal) =>
    request<Report>(`/api/runs/${encodeRunId(runId)}/report`, { signal }),
  getReportMarkdown: (runId, signal) =>
    request<string>(`/api/runs/${encodeRunId(runId)}/report.md`, {
      signal,
      responseType: "text",
    }),
  createRun: (payload, signal) =>
    request<RunSnapshot>("/api/runs", {
      method: "POST",
      body: payload,
      signal,
      timeoutMs: 30_000,
    }),
  decideApproval: (runId, decision, signal) =>
    request<RunSnapshot>(`/api/runs/${encodeRunId(runId)}/approval`, {
      method: "POST",
      body: decision,
      signal,
      timeoutMs: 30_000,
    }),
  getArchivedEvents: async (runId, signal) => {
    try {
      const text = await request<string>(
        `/api/runs/${encodeRunId(runId)}/artifacts/events.jsonl`,
        { signal, responseType: "text" },
      );
      return parseJsonLines(text);
    } catch (error) {
      if (error instanceof ApiError && (error.status === 404 || error.status === 409)) return [];
      throw error;
    }
  },
  getChat: async (runId, signal) => {
    const payload = await request<{ messages?: ChatMessage[] }>(
      `/api/runs/${encodeRunId(runId)}/chat`,
      { signal },
    );
    return Array.isArray(payload.messages) ? payload.messages : [];
  },
  sendChat: (runId, message, signal) =>
    request<ChatReplyResponse>(`/api/runs/${encodeRunId(runId)}/chat`, {
      method: "POST",
      body: { message },
      signal,
      timeoutMs: 390_000,
    }),
  streamChat: async (runId, message, handlers, signal) => {
    const response = await fetch(apiUrl(`/api/runs/${encodeRunId(runId)}/chat/stream`), {
      method: "POST",
      headers: { Accept: "text/event-stream", "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
      signal,
    });

    if (!response.ok) {
      let detail = response.statusText || "chat stream failed";
      try {
        const payload = (await response.json()) as { detail?: unknown };
        if (typeof payload.detail === "string") detail = payload.detail;
      } catch {
        // keep the status text
      }
      throw new ApiError(response.status, detail);
    }
    if (!response.body) {
      throw new ApiError(0, "Streaming is not supported by this browser");
    }

    const parser = createSseParser(handlers);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        parser.push(decoder.decode(value, { stream: true }));
      }
      parser.flush();
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError(0, error instanceof Error ? error.message : "stream interrupted");
    } finally {
      reader.releaseLock();
    }
  },
  pickLocalPath: (kind, initialDir, signal) =>
    request<PickPathResponse>("/api/fs/pick", {
      method: "POST",
      body: { kind, initial_dir: initialDir || undefined },
      signal,
      timeoutMs: 125_000,
    }),
  subscribeRunEvents,
  approvePlan: (runId, decision, signal) =>
    request<RunSnapshot>(`/api/runs/${encodeRunId(runId)}/plan-approval`, {
      method: "POST",
      body: decision,
      signal,
      timeoutMs: 30_000,
    }),
  cancelRun: (runId, signal) =>
    request<RunSnapshot>(`/api/runs/${encodeRunId(runId)}/cancel`, {
      method: "POST",
      signal,
      timeoutMs: 30_000,
    }),
  searchMemory: (params = {}, signal) =>
    request<MemorySearchResponse>(`/api/memory${memoryQuery(params)}`, { signal }),
  createMemory: (payload, signal) =>
    request<MemoryEntry>("/api/memory", { method: "POST", body: payload, signal }),
  updateMemory: (entryId, changes, signal) =>
    request<MemoryEntry>(`/api/memory/${encodeURIComponent(entryId)}`, {
      method: "PATCH",
      body: changes,
      signal,
    }),
  deleteMemory: (entryId, signal) =>
    request<{ id: string; deleted: boolean }>(`/api/memory/${encodeURIComponent(entryId)}`, {
      method: "DELETE",
      signal,
    }),
  listProjects: (signal) => request<MemoryProjectsResponse>("/api/memory/projects", { signal }),
  selectProject: (projectId, signal) =>
    request<{ active_project: string | null }>("/api/memory/projects/select", {
      method: "POST",
      body: { project_id: projectId },
      signal,
    }),
  getRunMemory: (runId, signal) =>
    request<RunMemoryRecord>(`/api/runs/${encodeRunId(runId)}/memory`, { signal }),
  getSettings: (signal) => request<RunSettingsResponse>("/api/settings", { signal }),
  updateSettings: (changes, signal) =>
    request<RunSettingsResponse>("/api/settings", { method: "PUT", body: changes, signal }),
  artifactUrl,
  reportMarkdownUrl,
  reportJsonUrl,
};
