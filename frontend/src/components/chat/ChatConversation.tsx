import {
  Activity,
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  FileCode2,
  GitPullRequest,
  Loader2,
  Radio,
  RefreshCw,
  Sparkles,
  WifiOff,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { isVerification } from "../report/VerificationGates";
import { ApprovalDecisionNotice, ApprovalRequestCard } from "../report/ApprovalRequestCard";
import { PlanView } from "../investigation/adaptive/PlanView";
import { applyRunSnapshot } from "../../data/RunStore";
import { usePrefersReducedMotion } from "../../hooks/usePrefersReducedMotion";
import { ChatComposer } from "./ChatComposer";
import { ChatMessages } from "./ChatMessages";
import type { ArtifactCollection } from "../../genui/artifacts";
import { EventCard } from "../genui/EventCard";
import { resolveCard } from "../../genui/registry";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { SkeletonRows } from "../ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../ui/StatusBadge";
import {
  cn,
  formatDateTime,
  formatDuration,
  formatNumber,
  humanize,
  timeAgo,
} from "../../lib/utils";
import type {
  ChatMessage,
  ChatPart,
  RunSnapshot,
  StreamStatus,
  TimelineEvent,
} from "../../types/api";

function ActivityLog({
  events,
  stream,
  malformedCount,
  status,
}: {
  events: TimelineEvent[];
  stream: StreamStatus;
  malformedCount: number;
  status: string;
}) {
  const [follow, setFollow] = useState(true);
  const logRef = useRef<HTMLDivElement | null>(null);
  const live = stream.state === "live";
  // A terminal run never opens a stream; its events are the archived log. Calling
  // that "idle" would imply a stream is still expected to arrive.
  const archived =
    status === "completed" ||
    status === "failed" ||
    status === "cancelled" ||
    status === "canceled";

  useEffect(() => {
    if (!follow) return;
    const node = logRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [events.length, follow]);

  return (
    <div className="mt-3 overflow-hidden rounded-sm border border-graphite-700 bg-graphite-950">
      <div className="flex flex-wrap items-center gap-2 border-b border-graphite-700 bg-graphite-925 px-3 py-2">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-xs border px-1.5 py-0.5 text-[10px] font-medium",
            live
              ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
              : stream.state === "unavailable"
                ? "border-rust-400/30 bg-rust-500/10 text-rust-200"
                : "border-graphite-600 bg-graphite-800 text-ivory-400",
          )}
        >
          {stream.state === "unavailable" ? (
            <WifiOff className="h-3 w-3" />
          ) : (
            <Radio className={cn("h-3 w-3", live && "animate-pulse-soft")} />
          )}
          {live
            ? "Streaming backend events"
            : stream.state === "connecting"
              ? "Connecting to event stream"
              : stream.state === "reconnecting"
                ? "Reconnecting"
                : stream.state === "unavailable"
                  ? "Event stream unavailable"
                  : stream.state === "done"
                    ? "Event stream complete"
                    : archived
                      ? "Event log archived"
                      : "Event stream idle"}
        </span>
        <span className="mono text-[10px] text-ivory-600">
          {events.length} event{events.length === 1 ? "" : "s"}
        </span>
        {malformedCount > 0 ? (
          <span className="text-[10px] text-rust-300">{malformedCount} malformed</span>
        ) : null}
        {stream.detail ? (
          <span className="text-[10px] text-ivory-600">{stream.detail}</span>
        ) : null}
      </div>

      {events.length === 0 ? (
        <div className="flex items-start gap-2.5 px-3.5 py-4 text-xs leading-relaxed text-ivory-500">
          {status === "queued" || status === "running" ? (
            <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-brass-300" />
          ) : (
            <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ivory-600" />
          )}
          <span>
            {status === "queued"
              ? "The backend has queued this investigation. No graph node has emitted an event yet."
              : status === "running"
                ? "The backend has accepted the run and is executing the graph. Waiting for the first emitted event."
                : "The backend did not return an archived event log for this run."}
          </span>
        </div>
      ) : (
        <div
          ref={logRef}
          onScroll={() => {
            const node = logRef.current;
            if (!node) return;
            const distance = node.scrollHeight - node.scrollTop - node.clientHeight;
            if (distance < 40 && !follow) setFollow(true);
            if (distance >= 40 && follow) setFollow(false);
          }}
          className="max-h-[26rem] space-y-1.5 overflow-y-auto scroll-area p-2"
        >
          {events.map((event, index) => (
            <EventCard
              key={`${event.seq ?? "e"}-${event.ts}-${event.node}-${index}`}
              spec={resolveCard(event)}
              density="compact"
            />
          ))}
        </div>
      )}

      {!follow && events.length > 0 ? (
        <button
          type="button"
          onClick={() => {
            setFollow(true);
            const node = logRef.current;
            if (node) node.scrollTop = node.scrollHeight;
          }}
          className="w-full border-t border-graphite-700 bg-graphite-925 px-3 py-1.5 text-left text-[10px] text-brass-200 transition-colors hover:text-brass-100"
        >
          New events are paused while you review earlier activity. Jump to latest.
        </button>
      ) : null}
    </div>
  );
}

function VerificationInline({ runId, report }: { runId: string; report: NonNullable<RunSnapshot["final_report"]> }) {
  const verification = isVerification(report.verification) ? report.verification : null;
  if (!verification) {
    return (
      <div className="rounded-sm border border-graphite-700 bg-graphite-925 p-3">
        <div className="label-caps">Verification</div>
        <p className="mt-1 text-[11px] text-ivory-600">No verification result was recorded.</p>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "rounded-sm border p-3",
        verification.status === "PASS"
          ? "border-sage-500/25 bg-sage-500/[0.04]"
          : verification.status === "REJECT"
            ? "border-rust-400/25 bg-rust-500/[0.04]"
            : "border-brass-500/25 bg-brass-500/[0.04]",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <VerdictBadge verdict={verification.status} />
        <span className="text-[10px] text-ivory-600">
          {verification.gates.length} gate{verification.gates.length === 1 ? "" : "s"} recorded
        </span>
        {verification.blocked_by_fixture ? (
          <Badge tone="brass" dot>
            Fixture-blocked
          </Badge>
        ) : null}
        <Button asChild size="xs" variant="ghost" className="ml-auto">
          <Link to={`/verification/${encodeURIComponent(runId)}`}>
            Details
            <ArrowUpRight className="h-3 w-3" />
          </Link>
        </Button>
      </div>
      <p className="mt-1.5 line-clamp-3 text-[11px] leading-relaxed text-ivory-400">
        {verification.reason || "No verification reason was recorded."}
      </p>
      {verification.failed_gates.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-1">
          {verification.failed_gates.map((gate) => (
            <span
              key={gate}
              className="mono rounded-xs border border-rust-400/25 bg-rust-500/[0.06] px-1.5 py-0.5 text-[9px] text-rust-200"
            >
              {gate}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ReportResult({ runId, report }: { runId: string; report: NonNullable<RunSnapshot["final_report"]> }) {
  const verification = isVerification(report.verification) ? report.verification : null;
  const patch = report.patch;

  return (
    <div className="mt-4 overflow-hidden rounded-sm border border-graphite-600/80 bg-graphite-925">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-graphite-700 px-3.5 py-3">
        <div className="flex items-start gap-2.5">
          <span className="mt-0.5 flex h-7 w-7 items-center justify-center rounded-xs border border-sage-500/25 bg-sage-500/10 text-sage-200">
            <Sparkles className="h-3.5 w-3.5" />
          </span>
          <div>
            <div className="text-xs font-semibold text-ivory-100">Investigation complete</div>
            <div className="mt-0.5 text-[10px] text-ivory-600">
              Report written {formatDateTime(report.generated_at)}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {verification ? <VerdictBadge verdict={verification.status} /> : null}
          <ModeBadge mode={report.run_mode} />
        </div>
      </div>

      <div className="space-y-3 px-3.5 py-3">
        <div>
          <div className="label-caps mb-1">Agreed diagnosis</div>
          <p className="text-[12px] leading-relaxed text-ivory-200">
            {report.diagnosis.agreed_diagnosis ??
              report.diagnosis.rationale ??
              "The report does not contain an agreed diagnosis."}
          </p>
        </div>

        <div className="grid gap-2 sm:grid-cols-3">
          <div className="rounded-xs border border-graphite-700 bg-graphite-950 px-2.5 py-2">
            <div className="text-[9px] uppercase tracking-[0.1em] text-ivory-600">Evidence</div>
            <div className="mono mt-0.5 text-sm text-ivory-100">
              {formatNumber(report.evidence.length)}
            </div>
          </div>
          <div className="rounded-xs border border-graphite-700 bg-graphite-950 px-2.5 py-2">
            <div className="text-[9px] uppercase tracking-[0.1em] text-ivory-600">Hypotheses</div>
            <div className="mono mt-0.5 text-sm text-ivory-100">
              {formatNumber(report.hypotheses.length)}
            </div>
          </div>
          <div className="rounded-xs border border-graphite-700 bg-graphite-950 px-2.5 py-2">
            <div className="text-[9px] uppercase tracking-[0.1em] text-ivory-600">Elapsed</div>
            <div className="mono mt-0.5 text-sm text-ivory-100">
              {formatDuration(report.metrics.metrics.elapsed_s)}
            </div>
          </div>
        </div>

        <VerificationInline runId={runId} report={report} />

        <div className="rounded-sm border border-graphite-700 bg-graphite-925 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <GitPullRequest className="h-3.5 w-3.5 text-ivory-500" />
            <span className="text-[11px] font-medium text-ivory-200">Patch</span>
            {patch.promoted ? (
              <Badge tone="sage" dot>
                Promoted
              </Badge>
            ) : patch.proposed ? (
              <Badge tone="brass">
                {humanize(patch.lifecycle_state ?? patch.approval ?? "proposed")}
              </Badge>
            ) : (
              <Badge tone="neutral">Not proposed</Badge>
            )}
            {patch.proposed ? (
              <Button asChild size="xs" variant="ghost" className="ml-auto">
                <Link to={`/patches/${encodeURIComponent(runId)}`}>
                  Review
                  <ArrowUpRight className="h-3 w-3" />
                </Link>
              </Button>
            ) : null}
          </div>
          {patch.changed_existing_files.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-1">
              {patch.changed_existing_files.map((file) => (
                <span
                  key={file}
                  className="mono inline-flex items-center gap-1 rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[9px] text-ivory-500"
                >
                  <FileCode2 className="h-2.5 w-2.5" />
                  {file}
                </span>
              ))}
            </div>
          ) : (
            <p className="mt-1.5 text-[11px] leading-relaxed text-ivory-600">
              The evidence did not justify a source change.
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-graphite-700 pt-3">
          <Button asChild size="sm" variant="secondary">
            <Link to={`/investigations/${encodeURIComponent(runId)}`}>
              Open technical workspace
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
          {patch.proposed ? (
            <Button asChild size="sm" variant="outline">
              <Link to={`/patches/${encodeURIComponent(runId)}`}>Patch & approval</Link>
            </Button>
          ) : null}
          <Button asChild size="sm" variant="ghost">
            <Link to={`/verification/${encodeURIComponent(runId)}`}>Verification detail</Link>
          </Button>
        </div>
      </div>
    </div>
  );
}

export interface ChatConversationProps {
  runId: string;
  prompt: string | null;
  snapshot: RunSnapshot | null;
  events: TimelineEvent[];
  stream: StreamStatus;
  loading: boolean;
  error: string | null;
  malformedCount: number;
  decisionNotice: {
    approved: boolean;
    approver: string;
    comment: string;
  } | null;
  demo: boolean;
  chatMessages?: ChatMessage[];
  chatStreaming?: ChatPart[] | null;
  chatSending?: boolean;
  chatError?: string | null;
  /** The run's artifact collection; its revisions keep the view pinned to the bottom. */
  artifacts?: ArtifactCollection;
  /** Sends a chat turn. The composer renders only when this is provided. */
  onSend?: (message: string) => void;
  /** Aborts the in-flight chat turn (Req 10.5). */
  onAbort?: () => void;
  onOpenForm?: (prompt?: string) => void;
  composerDisabled?: boolean;
  onReload: () => void;
  onApprove: () => void;
  onReject: () => void;
}

/** Stream status phases announced to assistive technology (Req 19.3). */
export type TurnPhase = "idle" | "started" | "stopped" | "failed" | "finished";

export const STREAM_STATUS_TEXT: Record<TurnPhase, string> = {
  idle: "",
  started: "Assistant response started.",
  stopped: "Assistant response stopped.",
  failed: "Assistant response failed.",
  finished: "Assistant response finished.",
};

/** Polite live region announcing stream status changes (Req 19.3). */
export function StreamStatusLive({ phase }: { phase: TurnPhase }) {
  return (
    <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">
      {STREAM_STATUS_TEXT[phase]}
    </div>
  );
}

interface TurnState {
  runId: string | null;
  phase: TurnPhase;
  /** Parts received before the turn ended; kept when the turn is stopped or fails. */
  parts: ChatPart[];
  /** Message ids present when the turn started. */
  priorIds: ReadonlySet<string>;
  priorCount: number;
}

const IDLE_TURN: TurnState = {
  runId: null,
  phase: "idle",
  parts: [],
  priorIds: new Set(),
  priorCount: 0,
};

/**
 * Track the lifecycle of the latest chat turn: started, then stopped (the user
 * aborted), failed (an error was reported) or finished.
 */
function useTurnOutcome({
  runId,
  messages,
  streaming,
  sending,
  error,
}: {
  runId: string;
  messages: ChatMessage[];
  streaming: ChatPart[] | null;
  sending: boolean;
  error: string | null;
}) {
  const [turn, setTurn] = useState<TurnState>(IDLE_TURN);
  const abortRequested = useRef(false);
  const partsRef = useRef<ChatPart[]>([]);
  const messagesRef = useRef(messages);
  messagesRef.current = messages;
  const errorRef = useRef(error);
  errorRef.current = error;
  const runIdRef = useRef(runId);
  runIdRef.current = runId;

  const active = sending || streaming !== null;
  // Starts false so a view mounted mid-turn still reports the turn as started.
  const wasActive = useRef(false);

  useEffect(() => {
    if (streaming && streaming.length > 0) partsRef.current = streaming;
  }, [streaming]);

  useEffect(() => {
    if (active && !wasActive.current) {
      abortRequested.current = false;
      partsRef.current = streaming ?? [];
      const current = messagesRef.current;
      setTurn({
        runId: runIdRef.current,
        phase: "started",
        parts: [],
        priorIds: new Set(current.map((m) => m.id).filter((id): id is string => Boolean(id))),
        priorCount: current.length,
      });
    } else if (!active && wasActive.current) {
      const phase: TurnPhase = abortRequested.current
        ? "stopped"
        : errorRef.current
          ? "failed"
          : "finished";
      const parts = partsRef.current;
      setTurn((prev) =>
        prev.runId === runIdRef.current ? { ...prev, phase, parts } : prev,
      );
    }
    wasActive.current = active;
  }, [active]);

  // An error reported after the turn settled still marks it failed.
  useEffect(() => {
    if (!error) return;
    setTurn((prev) =>
      prev.runId === runIdRef.current && prev.phase === "finished"
        ? { ...prev, phase: "failed" }
        : prev,
    );
  }, [error]);

  const markAbort = useCallback(() => {
    abortRequested.current = true;
  }, []);

  const current = turn.runId === runId ? turn : IDLE_TURN;
  return { turn: current, markAbort };
}

/**
 * Apply the latest turn's stopped / failed state to the transcript (Req 10.9).
 *
 * When the backend persisted the partial assistant message it is marked in
 * place; otherwise the parts received before the turn ended are kept as a
 * local assistant message so nothing already shown disappears.
 */
export function withTurnOutcome(
  messages: ChatMessage[],
  turn: Pick<TurnState, "phase" | "parts" | "priorIds" | "priorCount">,
): ChatMessage[] {
  if (turn.phase !== "stopped" && turn.phase !== "failed") return messages;
  const status: ChatMessage["status"] = turn.phase === "stopped" ? "stopped" : "error";
  const index = messages.length - 1;
  const last = messages[index];
  const isNewAssistant =
    last !== undefined &&
    last.role === "assistant" &&
    (last.id ? !turn.priorIds.has(last.id) : index >= turn.priorCount);
  if (isNewAssistant) {
    if (last.status === "stopped" || last.status === "error") return messages;
    return [...messages.slice(0, index), { ...last, status }];
  }
  if (turn.parts.length === 0) return messages;
  return [
    ...messages,
    { id: `local-${status}-turn`, role: "assistant", parts: turn.parts, status },
  ];
}

export function ChatConversation({
  runId,
  prompt,
  snapshot,
  events,
  stream,
  loading,
  error,
  malformedCount,
  decisionNotice,
  demo,
  chatMessages = [],
  chatStreaming = null,
  chatSending = false,
  chatError = null,
  artifacts,
  onSend,
  onAbort,
  onOpenForm,
  composerDisabled = false,
  onReload,
  onApprove,
  onReject,
}: ChatConversationProps) {
  const { turn, markAbort } = useTurnOutcome({
    runId,
    messages: chatMessages,
    streaming: chatStreaming,
    sending: chatSending,
    error: chatError,
  });
  const displayMessages = useMemo(
    () => withTurnOutcome(chatMessages, turn),
    [chatMessages, turn],
  );
  const artifactKey = useMemo(
    () =>
      artifacts
        ? Object.entries(artifacts)
            .map(([id, entry]) =>
              entry.kind === "valid" ? `${id}:${entry.envelope.revision}` : `${id}:invalid`,
            )
            .join(",")
        : "",
    [artifacts],
  );
  const handleAbort = useCallback(() => {
    markAbort();
    onAbort?.();
  }, [markAbort, onAbort]);

  const report = snapshot?.final_report ?? null;
  const verification = report && isVerification(report.verification) ? report.verification : null;
  const rawApprovalRequest = snapshot?.approval_request ?? null;
  // Plan approval interrupts are handled by PlanView; a missing `kind` is a
  // patch approval (backward compatibility).
  const isPlanApproval = rawApprovalRequest?.kind === "plan_approval";
  const approvalRequest = isPlanApproval ? null : rawApprovalRequest;
  const reducedMotion = usePrefersReducedMotion();
  const terminalWithoutReport =
    snapshot?.status === "failed" ||
    snapshot?.status === "cancelled" ||
    snapshot?.status === "canceled" ||
    snapshot?.status === "budget_exhausted";

  const elapsed = useMemo(() => {
    if (!snapshot?.created_at || !snapshot.finished_at) return null;
    const start = new Date(snapshot.created_at).getTime();
    const end = new Date(snapshot.finished_at).getTime();
    if (Number.isNaN(start) || Number.isNaN(end)) return null;
    return Math.max(0, (end - start) / 1000);
  }, [snapshot]);

  const header = (
    <>
      <div className="flex justify-end">
        <div className="max-w-[88%] rounded-md rounded-br-xs border border-brass-500/25 bg-brass-500/[0.07] px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="label-caps text-brass-200/80">Incident request</span>
            <span className="mono ml-auto text-[9px] text-ivory-600">{runId}</span>
          </div>
          <p className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-ivory-100">
            {prompt?.trim() || "Incident text is not available in this record."}
          </p>
        </div>
      </div>

      <div className="flex gap-3">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-brass-500/30 bg-brass-500/10 text-brass-200">
          <Activity className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-ivory-100">WarpTrace</span>
            {snapshot ? <RunStatusBadge status={snapshot.status} /> : null}
            {snapshot ? <ModeBadge mode={snapshot.run_mode} /> : null}
            {verification ? <VerdictBadge verdict={verification.status} /> : null}
            <span className="ml-auto text-[10px] text-ivory-600">
              {snapshot?.created_at ? timeAgo(snapshot.created_at) : "Loading record"}
            </span>
            <Button asChild size="xs" variant="ghost">
              <Link to={`/investigations/${encodeURIComponent(runId)}`}>
                Open investigation
                <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            </Button>
          </div>

          {error && !snapshot ? (
            <div className="mt-3">
              <Callout
                tone="danger"
                title="Could not load this investigation"
                actions={
                  <Button size="xs" variant="outline" onClick={onReload}>
                    <RefreshCw className="h-3 w-3" />
                    Retry
                  </Button>
                }
              >
                {error}
              </Callout>
            </div>
          ) : loading && !snapshot ? (
            <div className="mt-3 rounded-sm border border-graphite-700 bg-graphite-925 p-4">
              <SkeletonRows rows={4} />
            </div>
          ) : !snapshot ? (
            <p className="mt-3 text-xs leading-relaxed text-ivory-500">
              The backend did not return this investigation record.
            </p>
          ) : (
            <>
              {snapshot.error ? (
                <div className="mt-3">
                  <Callout tone="danger" title="Run failed">
                    {snapshot.error}
                  </Callout>
                </div>
              ) : null}

              <ActivityLog
                events={events}
                stream={stream}
                malformedCount={malformedCount}
                status={snapshot.status}
              />

              {decisionNotice ? (
                <div className="mt-3">
                  <ApprovalDecisionNotice
                    approved={decisionNotice.approved}
                    approver={decisionNotice.approver}
                    comment={decisionNotice.comment}
                    demo={demo}
                  />
                </div>
              ) : null}

              {snapshot.status === "cancelled" || snapshot.status === "canceled" ? (
                <div className="mt-3">
                  <Callout tone="info" title="Run cancelled">
                    The run was cancelled before completion.
                  </Callout>
                </div>
              ) : snapshot.status === "budget_exhausted" ? (
                <div className="mt-3">
                  <Callout tone="warning" title="Budget exhausted">
                    The run stopped because it reached a configured budget limit.
                  </Callout>
                </div>
              ) : null}

              {isPlanApproval ? (
                <div className="mt-3 rounded-sm border border-brass-500/30 bg-graphite-925 p-3">
                  <PlanView
                    snapshot={snapshot}
                    onApproved={(next) => applyRunSnapshot(runId, next)}
                  />
                </div>
              ) : approvalRequest ? (
                <div className="mt-3">
                  <ApprovalRequestCard
                    runId={runId}
                    request={approvalRequest}
                    onApprove={onApprove}
                    onReject={onReject}
                  />
                </div>
              ) : snapshot.status === "awaiting_approval" ? (
                <div className="mt-3">
                  <Callout tone="warning" title="Waiting at the human gate">
                    The run is paused awaiting approval, but the backend did not include an
                    approval request in the latest snapshot.
                  </Callout>
                </div>
              ) : null}

              {report ? (
                <ReportResult runId={runId} report={report} />
              ) : snapshot.status === "completed" ? (
                <div className="mt-3">
                  <Callout tone="warning" title="Completed without a report">
                    The backend marked this run complete but did not return a final report.
                  </Callout>
                </div>
              ) : terminalWithoutReport ? null : (
                <div className="mt-3 flex items-center gap-2 text-[11px] text-ivory-600">
                  <Loader2
                    className={cn("h-3.5 w-3.5 text-brass-300", !reducedMotion && "animate-spin")}
                  />
                  {isPlanApproval
                    ? "The investigation is waiting for plan approval."
                    : snapshot.status === "awaiting_approval"
                    ? "The investigation is paused at the approval gate."
                    : "The backend is still executing this investigation."}
                  {elapsed !== null ? <span>Elapsed {formatDuration(elapsed)}.</span> : null}
                </div>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-graphite-700 pt-2 text-[9px] uppercase tracking-[0.1em] text-ivory-600">
                <span>Started {formatDateTime(snapshot.created_at)}</span>
                {snapshot.finished_at ? <span>Finished {formatDateTime(snapshot.finished_at)}</span> : null}
                {snapshot.persisted ? <span>Persisted record</span> : <span>Active session</span>}
              </div>
            </>
          )}
        </div>
      </div>

    </>
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <ChatMessages
        messages={displayMessages}
        streamingParts={chatStreaming}
        sending={chatSending}
        live={stream.state === "live"}
        contentKey={artifactKey}
        header={header}
        footer={
          chatError ? (
            <Callout tone="danger" title="Chat request failed">
              {chatError}
            </Callout>
          ) : null
        }
      />
      <StreamStatusLive phase={turn.phase} />
      {onSend ? (
        <div className="relative shrink-0">
          <ChatComposer
            onSubmit={onSend}
            onOpenForm={onOpenForm}
            disabled={composerDisabled}
            sending={chatSending}
            streaming={chatStreaming !== null}
            onAbort={onAbort ? handleAbort : undefined}
            runId={runId}
            status={snapshot?.status}
          />
        </div>
      ) : null}
    </div>
  );
}

export function ChatConversationEmpty({
  runId,
  error,
  loading,
}: {
  runId: string;
  error: string | null;
  loading: boolean;
}) {
  return (
    <div className="flex min-h-full items-center justify-center px-6 py-16">
      <div className="max-w-md text-center">
        <span className="mx-auto flex h-11 w-11 items-center justify-center rounded-full border border-graphite-700 bg-graphite-900 text-ivory-500">
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : error ? (
            <XCircle className="h-4 w-4 text-rust-300" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-sage-300" />
          )}
        </span>
        <h2 className="mt-4 text-sm font-medium text-ivory-200">
          {loading ? "Loading conversation" : error ? "Conversation unavailable" : "Conversation ready"}
        </h2>
        <p className="mt-1.5 text-xs leading-relaxed text-ivory-500">
          {loading
            ? `Fetching ${runId} from the backend.`
            : error
              ? error
              : "The investigation record is available."}
        </p>
      </div>
    </div>
  );
}
