import { useCallback, useEffect, useMemo, useRef, useSyncExternalStore, type ReactNode } from "react";
import { Link, matchPath, useLocation } from "react-router-dom";
import { getRunEntry, subscribeRun, type RunEntry } from "../../data/RunStore";
import type { ArtifactEntry } from "../../genui/artifacts";
import { resolveCard } from "../../genui/registry";
import { cn, formatDateTime, humanize, runStatusTone } from "../../lib/utils";
import { selectArtifact, useInspector } from "../../state/inspectorStore";
import type { ChatToolPart, TimelineEvent } from "../../types/api";
import { ProvenanceBadge, StatusBadge } from "../artifacts/ArtifactFrame";
import { EventCard } from "../genui/EventCard";
import { Badge } from "../ui/Badge";

/**
 * Context_Inspector (design §3.4, §4.1).
 *
 * Shows backend-sourced context for the current run: run status and parent
 * link, the selected artifact, its related events, tool calls from the
 * conversation, and repository/runtime facts present on the snapshot. Every
 * section falls back to "not available". Fields that could carry model
 * chain-of-thought are never rendered (Req 15.5).
 *
 * Validates: Requirements 11.4, 15.3, 15.4, 15.5
 */

const NOT_AVAILABLE = "not available";

/** Keys never rendered anywhere in the inspector (Req 15.5). */
const HIDDEN_KEYS: ReadonlySet<string> = new Set(["reasoning", "thinking", "chain_of_thought"]);

export function isHiddenKey(key: string): boolean {
  return HIDDEN_KEYS.has(key.toLowerCase());
}

/** Deep copy with chain-of-thought keys removed from every object level. */
export function stripHiddenFields(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stripHiddenFields);
  if (typeof value === "object" && value !== null) {
    const out: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      if (isHiddenKey(key)) continue;
      out[key] = stripHiddenFields(item);
    }
    return out;
  }
  return value;
}

function formatJson(value: unknown): string {
  try {
    return JSON.stringify(stripHiddenFields(value), null, 2) ?? String(value);
  } catch {
    return String(value);
  }
}

function previewValue(value: unknown): string {
  if (value === null || value === undefined) return NOT_AVAILABLE;
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) return NOT_AVAILABLE;
    return trimmed.length > 80 ? `${trimmed.slice(0, 80)}…` : trimmed;
  }
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return `${value.length} item${value.length === 1 ? "" : "s"}`;
  if (typeof value === "object") {
    const count = Object.keys(value as object).filter((key) => !isHiddenKey(key)).length;
    return `${count} field${count === 1 ? "" : "s"}`;
  }
  return String(value);
}

const ROUTE_PATTERNS = ["/chat/:runId", "/investigations/:runId"];

function runIdFromPath(pathname: string): string | undefined {
  for (const pattern of ROUTE_PATTERNS) {
    const match = matchPath({ path: pattern, end: false }, pathname);
    if (match?.params.runId) return match.params.runId;
  }
  return undefined;
}

const noopSubscribe = () => () => {};

function useRunEntry(runId: string | undefined): RunEntry {
  const subscribe = useCallback(
    (listener: () => void) => (runId ? subscribeRun(runId, listener) : noopSubscribe()),
    [runId],
  );
  const getSnapshot = useCallback(() => getRunEntry(runId), [runId]);
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-b border-graphite-700 px-4 py-3 last:border-b-0">
      <h3 className="label-caps mb-2">{title}</h3>
      {children}
    </section>
  );
}

function NotAvailable({ children = NOT_AVAILABLE }: { children?: ReactNode }) {
  return <p className="text-[11px] text-ivory-600">{children}</p>;
}

function Facts({ rows }: { rows: Array<[string, ReactNode]> }) {
  return (
    <dl className="space-y-1">
      {rows.map(([label, value]) => (
        <div key={label} className="flex items-baseline gap-2 text-[11px]">
          <dt className="w-24 shrink-0 text-ivory-600">{label}</dt>
          <dd className="min-w-0 flex-1 break-words text-ivory-200">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function JsonBlock({ value, summary }: { value: unknown; summary: string }) {
  return (
    <details className="mt-2 rounded-xs border border-graphite-700 bg-graphite-950">
      <summary className="cursor-pointer px-2 py-1 text-[10px] text-ivory-500 hover:text-ivory-200">
        {summary}
      </summary>
      <pre className="mono max-h-64 overflow-auto whitespace-pre-wrap break-words px-2 pb-2 text-[10px] leading-relaxed text-ivory-300 scroll-area">
        {formatJson(value)}
      </pre>
    </details>
  );
}

function RunSection({ runId, entry }: { runId: string | undefined; entry: RunEntry }) {
  const snapshot = entry.snapshot;
  if (!runId) {
    return (
      <Section title="Run">
        <NotAvailable>No run selected. Open a conversation or investigation.</NotAvailable>
      </Section>
    );
  }
  return (
    <Section title="Run">
      <Facts
        rows={[
          ["Run id", <span className="mono">{runId}</span>],
          [
            "Status",
            snapshot?.status ? (
              <Badge tone={runStatusTone(snapshot.status)}>{humanize(snapshot.status)}</Badge>
            ) : entry.loading ? (
              "loading…"
            ) : (
              NOT_AVAILABLE
            ),
          ],
          [
            "Parent run",
            snapshot?.parent_run_id ? (
              <Link
                to={`/chat/${encodeURIComponent(snapshot.parent_run_id)}`}
                className="mono text-brass-200 underline-offset-2 hover:underline"
              >
                {snapshot.parent_run_id}
              </Link>
            ) : (
              NOT_AVAILABLE
            ),
          ],
          ["Stream", entry.stream.state === "idle" ? NOT_AVAILABLE : humanize(entry.stream.state)],
        ]}
      />
      {snapshot?.error ? (
        <p className="mt-2 break-words text-[11px] text-rust-200">{snapshot.error}</p>
      ) : null}
      {entry.error ? <p className="mt-2 break-words text-[11px] text-rust-200">{entry.error}</p> : null}
    </Section>
  );
}

function ArtifactSection({ artifact, artifactId }: { artifact: ArtifactEntry | undefined; artifactId?: string }) {
  if (!artifactId) {
    return (
      <Section title="Selected artifact">
        <NotAvailable>Select an artifact card to see its details.</NotAvailable>
      </Section>
    );
  }
  if (!artifact) {
    return (
      <Section title="Selected artifact">
        <NotAvailable>
          Artifact <span className="mono">{artifactId}</span> is not loaded.
        </NotAvailable>
      </Section>
    );
  }
  if (artifact.kind === "invalid") {
    return (
      <Section title="Selected artifact">
        <Facts
          rows={[
            ["Id", <span className="mono break-all">{artifact.id}</span>],
            ["Validity", <Badge tone="rust">Invalid</Badge>],
          ]}
        />
        <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[10.5px] text-rust-200">
          {artifact.errors.map((error) => (
            <li key={error}>{error}</li>
          ))}
        </ul>
        <JsonBlock value={artifact.raw} summary="Raw value (JSON)" />
      </Section>
    );
  }

  const env = artifact.envelope;
  const payloadEntries = Object.entries(env.payload).filter(([key]) => !isHiddenKey(key));
  return (
    <Section title="Selected artifact">
      <Facts
        rows={[
          ["Type", <span className="mono">{env.type}</span>],
          ["Id", <span className="mono break-all">{env.id}</span>],
          ["Status", <StatusBadge status={env.status} />],
          ["Provenance", <ProvenanceBadge provenance={env.provenance} />],
          ["Revision", <span className="mono">{env.revision}</span>],
          ["Schema", <span className="mono">v{env.schema_version}</span>],
          ["Tool call", env.owner_call_id ? <span className="mono break-all">{env.owner_call_id}</span> : NOT_AVAILABLE],
        ]}
      />
      <div className="mt-3">
        <div className="text-[10px] uppercase tracking-[0.08em] text-ivory-600">Payload</div>
        {payloadEntries.length === 0 ? (
          <NotAvailable />
        ) : (
          <dl className="mt-1 max-h-40 space-y-0.5 overflow-y-auto scroll-area">
            {payloadEntries.map(([key, value]) => (
              <div key={key} className="flex items-baseline gap-2 text-[10.5px]">
                <dt className="mono w-24 shrink-0 truncate text-ivory-500" title={key}>
                  {key}
                </dt>
                <dd className="min-w-0 flex-1 break-words text-ivory-300">{previewValue(value)}</dd>
              </div>
            ))}
          </dl>
        )}
        <JsonBlock value={env.payload} summary="Full payload (JSON)" />
      </div>
    </Section>
  );
}

function RelatedEventsSection({
  artifact,
  events,
}: {
  artifact: ArtifactEntry | undefined;
  events: TimelineEvent[];
}) {
  const seqs = artifact?.kind === "valid" ? artifact.envelope.related_event_ids : [];
  const bySeq = useMemo(() => {
    const map = new Map<number, TimelineEvent>();
    for (const event of events) if (typeof event.seq === "number") map.set(event.seq, event);
    return map;
  }, [events]);

  return (
    <Section title="Related events">
      {seqs.length === 0 ? (
        <NotAvailable />
      ) : (
        <ul className="max-h-80 space-y-1.5 overflow-y-auto scroll-area">
          {seqs.map((seq) => {
            const event = bySeq.get(seq);
            return (
              <li key={seq}>
                {event ? (
                  <EventCard spec={resolveCard(stripHiddenFields(event) as TimelineEvent)} />
                ) : (
                  <NotAvailable>event {seq} not loaded</NotAvailable>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Section>
  );
}

function ToolCallsSection({ entry }: { entry: RunEntry }) {
  const tools = useMemo(() => {
    const out: ChatToolPart[] = [];
    for (const message of entry.chat) {
      for (const part of message.parts ?? []) if (part.type === "tool") out.push(part);
    }
    return out;
  }, [entry.chat]);

  return (
    <Section title="Tool calls">
      {tools.length === 0 ? (
        <NotAvailable />
      ) : (
        <ul className="max-h-64 space-y-1.5 overflow-y-auto scroll-area">
          {tools.map((tool) => {
            const failed = tool.state === "error" || tool.ok === false;
            const running = tool.state === "input-streaming";
            return (
              <li
                key={tool.callId}
                className="rounded-xs border border-graphite-700 bg-graphite-950 px-2 py-1.5"
              >
                <div className="flex items-center gap-2">
                  <span className="mono min-w-0 flex-1 truncate text-[11px] text-ivory-200" title={tool.name}>
                    {tool.label || tool.name}
                  </span>
                  <Badge tone={failed ? "rust" : running ? "steel" : "sage"} className="text-[9px]">
                    {failed ? "failed" : running ? "running" : "ok"}
                  </Badge>
                </div>
                {tool.summary ? (
                  <p className="mt-0.5 line-clamp-3 break-words text-[10.5px] text-ivory-400">{tool.summary}</p>
                ) : null}
                {tool.error ? (
                  <p className="mt-0.5 break-words text-[10.5px] text-rust-200">{tool.error}</p>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </Section>
  );
}

/** Snapshot keys rendered as repository/runtime facts, in display order. */
const RUNTIME_KEYS: Array<[string, string]> = [
  ["repo_root", "Repository"],
  ["repository_root", "Repository"],
  ["branch", "Branch"],
  ["base_sha", "Base SHA"],
  ["worktree", "Worktree"],
  ["orchestrator", "Orchestrator"],
  ["run_mode", "Run mode"],
  ["tools_mode", "Tools mode"],
  ["created_at", "Created"],
  ["finished_at", "Finished"],
];

function RuntimeSection({ entry }: { entry: RunEntry }) {
  const rows = useMemo(() => {
    const snapshot = entry.snapshot as unknown as Record<string, unknown> | null;
    if (!snapshot) return [];
    const out: Array<[string, ReactNode]> = [];
    const seenLabels = new Set<string>();
    for (const [key, label] of RUNTIME_KEYS) {
      const value = snapshot[key];
      if (value === null || value === undefined || value === "" || seenLabels.has(label)) continue;
      if (typeof value === "object") continue;
      seenLabels.add(label);
      const text = key.endsWith("_at") ? formatDateTime(String(value)) : String(value);
      out.push([label, <span className="mono break-all">{text}</span>]);
    }
    const layers = snapshot.layer_modes;
    if (layers && typeof layers === "object") {
      for (const [layer, mode] of Object.entries(layers as Record<string, unknown>)) {
        if (isHiddenKey(layer) || mode === null || mode === undefined || typeof mode === "object") continue;
        out.push([`${humanize(layer)} layer`, <span className="mono">{String(mode)}</span>]);
      }
    }
    return out;
  }, [entry.snapshot]);

  return (
    <Section title="Repository & runtime">
      {rows.length === 0 ? <NotAvailable /> : <Facts rows={rows} />}
    </Section>
  );
}

export function ContextInspector({ className, inDrawer = false }: { className?: string; inDrawer?: boolean }) {
  const location = useLocation();
  const routeRunId = runIdFromPath(location.pathname);
  const { selectedArtifact } = useInspector();

  // A selection belongs to the run being viewed; clear it when the route moves
  // to another run so stale artifacts are not shown against it.
  const previousRouteRun = useRef(routeRunId);
  useEffect(() => {
    if (previousRouteRun.current !== routeRunId) {
      previousRouteRun.current = routeRunId;
      selectArtifact(null);
    }
  }, [routeRunId]);

  const runId = selectedArtifact?.runId ?? routeRunId;
  const entry = useRunEntry(runId);
  const artifact = selectedArtifact ? entry.artifacts[selectedArtifact.id] : undefined;

  return (
    <div className={cn("flex h-full flex-col", className)}>
      <div
        className={cn(
          "flex h-14 shrink-0 items-center gap-2 border-b border-graphite-700 px-4",
          inDrawer && "pr-12",
        )}
      >
        <span className="label-caps">Context inspector</span>
        {runId ? (
          <span className="mono ml-auto min-w-0 truncate text-[10px] text-ivory-600" title={runId}>
            {runId}
          </span>
        ) : null}
      </div>
      <div className="flex-1 overflow-y-auto scroll-area">
        <RunSection runId={runId} entry={entry} />
        <ArtifactSection artifact={artifact} artifactId={selectedArtifact?.id} />
        <RelatedEventsSection artifact={artifact} events={entry.events} />
        <ToolCallsSection entry={entry} />
        <RuntimeSection entry={entry} />
      </div>
    </div>
  );
}
