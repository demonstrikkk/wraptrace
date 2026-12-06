import type { WarpTraceClient } from "../api/client";
import { reduceArtifact, toEntry } from "../genui/artifacts";
import type { ArtifactCollection } from "../genui/artifacts";
import { describeApiError } from "../lib/errors";
import type {
  AgentAggregate,
  AgentLifecycle,
  ChatMessage,
  MemoryInfluence,
  Plan,
  PlanRevision,
  RunSnapshot,
  StreamStatus,
  TimelineEvent,
} from "../types/api";

/**
 * One run, one object.
 *
 * Every page used to own its own `useRun` instance, so opening the same
 * investigation in chat and in the technical workspace produced two fetches,
 * two event streams and two diverging copies of the run. The run is a single
 * domain object here: pages subscribe, the store owns fetching, caching and
 * the one SSE connection per run.
 *
 * Entries are immutable snapshots so `useSyncExternalStore` sees a stable
 * reference between mutations. Data survives unmount; the SSE connection does
 * not, because a background tab should not hold a socket per visited run.
 */

const TERMINAL_STATUSES = new Set([
  "completed",
  "failed",
  "cancelled",
  "canceled",
  "budget_exhausted",
]);

/**
 * Fields the adaptive-intelligence SSE events maintain on the snapshot. A
 * `status` frame that omits one of them must not wipe what the stream already
 * delivered, so `mergeRunSnapshot` carries them over when absent.
 */
const STREAMED_SNAPSHOT_FIELDS = [
  "plan",
  "plan_revisions",
  "run_type",
  "agents",
  "agent_aggregate",
  "hypotheses",
  "memory_influence",
  "memory_retrieved_ids",
  "memory_included_ids",
  "memory_written_ids",
] as const satisfies readonly (keyof RunSnapshot)[];

export function mergeRunSnapshot(
  current: RunSnapshot | null,
  incoming: RunSnapshot,
): RunSnapshot {
  if (!current || current.run_id !== incoming.run_id) return incoming;
  let merged: RunSnapshot | null = null;
  for (const key of STREAMED_SNAPSHOT_FIELDS) {
    if (incoming[key] === undefined && current[key] !== undefined) {
      merged ??= { ...incoming };
      (merged as unknown as Record<string, unknown>)[key] = current[key];
    }
  }
  return merged ?? incoming;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function revisionKey(revision: PlanRevision): string {
  return `${revision.revised_at}|${revision.reason}`;
}

/**
 * Applies one adaptive-intelligence progress event (`kind` = plan,
 * plan_revision, agent, memory_influence) to a snapshot. Returns the same
 * reference when the event carries nothing for the snapshot, so callers can
 * skip a notify. Idempotent: the stream replays from seq 0 on reconnect.
 */
export function applyRunEventToSnapshot(
  snapshot: RunSnapshot,
  event: TimelineEvent,
): RunSnapshot {
  switch (event.kind) {
    case "plan": {
      if (!isRecord(event.plan)) return snapshot;
      const next: RunSnapshot = { ...snapshot, plan: event.plan as unknown as Plan };
      if (typeof event.run_type === "string") next.run_type = event.run_type;
      return next;
    }
    case "plan_revision": {
      let next = snapshot;
      if (isRecord(event.plan)) next = { ...next, plan: event.plan as unknown as Plan };
      if (isRecord(event.revision)) {
        const revision = event.revision as unknown as PlanRevision;
        const existing = next.plan_revisions ?? [];
        if (!existing.some((item) => revisionKey(item) === revisionKey(revision))) {
          next = { ...next, plan_revisions: [...existing, revision] };
        }
      }
      return next;
    }
    case "agent": {
      let next = snapshot;
      if (isRecord(event.agent) && typeof event.agent.agent_id === "string") {
        const agent = event.agent as unknown as AgentLifecycle;
        const agents = next.agents ?? [];
        const index = agents.findIndex((item) => item.agent_id === agent.agent_id);
        const upserted =
          index === -1
            ? [...agents, agent]
            : agents.map((item, i) => (i === index ? { ...item, ...agent } : item));
        next = { ...next, agents: upserted };
      }
      if (isRecord(event.agent_aggregate)) {
        next = { ...next, agent_aggregate: event.agent_aggregate as unknown as AgentAggregate };
      }
      return next;
    }
    case "memory_influence": {
      if (!isRecord(event.memory_influence)) return snapshot;
      const influence = event.memory_influence as unknown as MemoryInfluence;
      const next: RunSnapshot = { ...snapshot, memory_influence: influence };
      if (Array.isArray(influence.retrieved_ids)) next.memory_retrieved_ids = influence.retrieved_ids;
      if (Array.isArray(influence.written_ids)) next.memory_written_ids = influence.written_ids;
      return next;
    }
    default:
      return snapshot;
  }
}

/** Folds an adaptive event into the run's snapshot; no-op when nothing changes. */
export function applyRunEvent(runId: string, event: TimelineEvent): void {
  const current = getRunEntry(runId).snapshot;
  if (!current) return;
  const next = applyRunEventToSnapshot(current, event);
  if (next !== current) update(runId, { snapshot: next });
}

/** Marks the run cancelled, keeping streamed fields the final frame omits. */
export function applyRunCancelled(runId: string, snapshot: RunSnapshot | null): void {
  const current = getRunEntry(runId).snapshot;
  const base = snapshot ? mergeRunSnapshot(current, snapshot) : current;
  if (!base) return;
  update(runId, { snapshot: { ...base, status: "cancelled" } });
}

export interface RunEntry {
  runId: string;
  snapshot: RunSnapshot | null;
  events: TimelineEvent[];
  artifacts: ArtifactCollection;
  artifactsLoaded: boolean;
  chat: ChatMessage[];
  loading: boolean;
  error: string | null;
  stream: StreamStatus;
  malformedCount: number;
}

interface RunRuntime {
  refs: number;
  client: WarpTraceClient | null;
  controller: AbortController | null;
  unsubscribe: (() => void) | null;
  loadToken: number;
  loaded: boolean;
  inflight: boolean;
}

const EMPTY_ENTRY: RunEntry = {
  runId: "",
  snapshot: null,
  events: [],
  artifacts: {},
  artifactsLoaded: false,
  chat: [],
  loading: false,
  error: null,
  stream: { state: "idle" },
  malformedCount: 0,
};

const entries = new Map<string, RunEntry>();
const runtimes = new Map<string, RunRuntime>();
const listeners = new Map<string, Set<() => void>>();
const artifactLoadInFlight = new Set<string>();

function runtimeFor(runId: string): RunRuntime {
  let runtime = runtimes.get(runId);
  if (!runtime) {
    runtime = {
      refs: 0,
      client: null,
      controller: null,
      unsubscribe: null,
      loadToken: 0,
      loaded: false,
      inflight: false,
    };
    runtimes.set(runId, runtime);
  }
  return runtime;
}

export function getRunEntry(runId: string | undefined): RunEntry {
  if (!runId) return EMPTY_ENTRY;
  return entries.get(runId) ?? EMPTY_ENTRY;
}

export function subscribeRun(runId: string, listener: () => void): () => void {
  let set = listeners.get(runId);
  if (!set) {
    set = new Set();
    listeners.set(runId, set);
  }
  set.add(listener);
  return () => {
    set?.delete(listener);
    if (set && set.size === 0) listeners.delete(runId);
  };
}

function emit(runId: string): void {
  const set = listeners.get(runId);
  if (!set) return;
  for (const listener of set) listener();
}

function update(runId: string, patch: Partial<RunEntry>): void {
  const current = entries.get(runId) ?? { ...EMPTY_ENTRY, runId };
  entries.set(runId, { ...current, ...patch, runId });
  emit(runId);
}

function eventKey(event: TimelineEvent): string {
  if (typeof event.seq === "number") return `seq:${event.seq}`;
  if (event.key) return `key:${event.key}`;
  return `${event.ts}|${event.node}|${event.message}`;
}

function sortEvents(events: TimelineEvent[]): TimelineEvent[] {
  return [...events].sort((a, b) => {
    if (typeof a.seq === "number" && typeof b.seq === "number") return a.seq - b.seq;
    if (typeof a.seq === "number") return -1;
    if (typeof b.seq === "number") return 1;
    return (a.ts || "").localeCompare(b.ts || "");
  });
}

export function mergeRunEvents(
  current: TimelineEvent[],
  incoming: TimelineEvent[],
): TimelineEvent[] {
  const map = new Map<string, TimelineEvent>();
  for (const event of current) map.set(eventKey(event), event);
  for (const event of incoming) map.set(eventKey(event), event);
  return sortEvents([...map.values()]);
}

/**
 * Validates and merges one raw artifact value into the given run's artifact
 * collection. Every call site (live stream events, replayed events, chat
 * stream frames) already has the target `runId` in scope, so it is taken
 * explicitly rather than guessed from the raw payload.
 *
 * Notifies subscribers only when the collection reference actually changes,
 * since `reduceArtifact` returns the same reference on a no-op.
 */
export function applyArtifact(runId: string, raw: unknown): void {
  const entry = toEntry(raw);
  if (entry === null) return;
  const current = getRunEntry(runId).artifacts;
  const next = reduceArtifact(current, entry);
  if (next !== current) update(runId, { artifacts: next });
}

function startStreaming(runId: string, client: WarpTraceClient): void {
  const runtime = runtimeFor(runId);
  if (runtime.unsubscribe) return;
  const entry = getRunEntry(runId);
  const status = entry.snapshot?.status ?? "";
  if (!entry.snapshot || TERMINAL_STATUSES.has(status)) return;

  runtime.unsubscribe = client.subscribeRunEvents(runId, {
    onSnapshot: (snapshot) => {
      update(runId, { snapshot: mergeRunSnapshot(getRunEntry(runId).snapshot, snapshot) });
      if (TERMINAL_STATUSES.has(snapshot.status)) stopStreaming(runId);
    },
    onCancelled: (snapshot) => {
      applyRunCancelled(runId, snapshot);
      stopStreaming(runId);
    },
    onEvent: (event) => {
      if (event.node === "artifact") {
        applyArtifact(runId, event.artifact);
        return;
      }
      applyRunEvent(runId, event);
      const current = getRunEntry(runId).events;
      update(runId, { events: mergeRunEvents(current, [event]) });
    },
    onStatus: (stream) => update(runId, { stream }),
    onMalformed: () =>
      update(runId, { malformedCount: getRunEntry(runId).malformedCount + 1 }),
  });
}

function stopStreaming(runId: string): void {
  const runtime = runtimes.get(runId);
  if (!runtime?.unsubscribe) return;
  runtime.unsubscribe();
  runtime.unsubscribe = null;
  update(runId, { stream: { state: "done" } });
}

async function load(runId: string, client: WarpTraceClient, force: boolean): Promise<void> {
  const runtime = runtimeFor(runId);
  // Two components mounting in the same tick both call `acquireRun`; the
  // second must join the load already in flight rather than start its own.
  // An aborted controller is not a load to join: React StrictMode releases and
  // re-acquires on mount, and navigation can abandon a request at any time.
  const inflight = runtime.controller !== null && !runtime.controller.signal.aborted;
  if (!force && (runtime.loaded || (runtime.inflight && inflight))) return;

  // A newer load supersedes the old one; the token prevents a late response
  // from an aborted request overwriting fresher data.
  runtime.controller?.abort();
  const controller = new AbortController();
  runtime.controller = controller;
  runtime.inflight = true;
  const token = ++runtime.loadToken;

  update(runId, { loading: true, error: null });
  const [runResult, eventsResult, chatResult] = await Promise.allSettled([
    client.getRun(runId, controller.signal),
    client.getArchivedEvents(runId, controller.signal),
    client.getChat(runId, controller.signal),
  ]);

  if (token !== runtime.loadToken) return;

  // The last subscriber left mid-load. The entry is incomplete, so it must not
  // be treated as loaded: a later acquire has to fetch again rather than sit
  // on a permanent skeleton.
  if (controller.signal.aborted) {
    runtime.inflight = false;
    update(runId, { loading: false });
    return;
  }

  if (runResult.status === "fulfilled") {
    update(runId, { snapshot: runResult.value, error: null });
  } else {
    update(runId, { error: describeApiError(runResult.reason) });
  }

  if (eventsResult.status === "fulfilled" && eventsResult.value.length > 0) {
    const nonArtifact: TimelineEvent[] = [];
    for (const event of eventsResult.value) {
      if (event.node === "artifact") {
        applyArtifact(runId, event.artifact);
      } else {
        nonArtifact.push(event);
      }
    }
    if (nonArtifact.length > 0) {
      const current = getRunEntry(runId).events;
      update(runId, { events: mergeRunEvents(current, nonArtifact) });
    }
  }
  if (chatResult.status === "fulfilled") {
    update(runId, { chat: chatResult.value });
  }

  update(runId, { loading: false });
  runtime.loaded = true;
  runtime.inflight = false;

  if (!controller.signal.aborted) startStreaming(runId, client);
}

/**
 * Bind a component to a run. Returns the release function.
 *
 * The first acquire fetches; later acquires join the cached entry and restart
 * the event stream if the run is still live.
 */
export function acquireRun(runId: string, client: WarpTraceClient): () => void {
  const runtime = runtimeFor(runId);

  // A different transport (live <-> demo) cannot reuse the cached record.
  if (runtime.client && runtime.client !== client) {
    runtime.client = client;
    runtime.loaded = false;
    runtime.inflight = false;
    runtime.controller?.abort();
    runtime.unsubscribe?.();
    runtime.unsubscribe = null;
    entries.delete(runId);
    emit(runId);
  }
  runtime.client = client;
  runtime.refs += 1;

  if (!runtime.loaded) {
    void load(runId, client, false);
  } else {
    startStreaming(runId, client);
  }

  let released = false;
  return () => {
    if (released) return;
    released = true;
    runtime.refs = Math.max(0, runtime.refs - 1);
    if (runtime.refs > 0) return;
    runtime.controller?.abort();
    if (runtime.unsubscribe) {
      runtime.unsubscribe();
      runtime.unsubscribe = null;
    }
  };
}

/**
 * Fetches the run's archived events, applies every `node === "artifact"`
 * event into the run's artifact collection and marks `artifactsLoaded`.
 * Guarded by an in-flight set so concurrent callers (e.g. several
 * Artifact_Renderer instances mounting for the same run) share one fetch.
 */
export async function loadRunArtifacts(
  runId: string,
  client: WarpTraceClient,
): Promise<void> {
  if (artifactLoadInFlight.has(runId)) return;
  if (getRunEntry(runId).artifactsLoaded) return;
  artifactLoadInFlight.add(runId);
  try {
    const events = await client.getArchivedEvents(runId);
    for (const event of events) {
      if (event.node === "artifact") applyArtifact(runId, event.artifact);
    }
    update(runId, { artifactsLoaded: true });
  } finally {
    artifactLoadInFlight.delete(runId);
  }
}

export function reloadRun(runId: string, client: WarpTraceClient): void {
  const runtime = runtimeFor(runId);
  runtime.loaded = false;
  runtime.unsubscribe?.();
  runtime.unsubscribe = null;
  void load(runId, client, true);
}

export function applyRunSnapshot(runId: string, snapshot: RunSnapshot): void {
  update(runId, { snapshot: mergeRunSnapshot(getRunEntry(runId).snapshot, snapshot) });
  const runtime = runtimes.get(runId);
  if (runtime?.client) {
    if (TERMINAL_STATUSES.has(snapshot.status)) stopStreaming(runId);
    else startStreaming(runId, runtime.client);
  }
}

export function setRunChat(runId: string, chat: ChatMessage[]): void {
  update(runId, { chat });
}

export function appendRunChat(runId: string, message: ChatMessage): void {
  update(runId, { chat: [...getRunEntry(runId).chat, message] });
}
