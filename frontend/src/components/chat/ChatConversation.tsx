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
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { isVerification } from "../report/VerificationGates";
import { ApprovalDecisionNotice, ApprovalRequestCard } from "../report/ApprovalRequestCard";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { SkeletonRows } from "../ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../ui/StatusBadge";
import { stageForNode } from "../../lib/constants";
import {
  cn,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatTime,
  humanize,
  timeAgo,
} from "../../lib/utils";
import type { ChatMessage, RunSnapshot, StreamStatus, TimelineEvent } from "../../types/api";

function eventTone(node: string): "neutral" | "brass" | "sage" | "steel" | "rust" {
  if (node === "error") return "rust";
  if (node === "approval_gate") return "brass";
  if (node === "verify" || node === "final_report" || node === "promote_patch") return "sage";
  if (node.includes("specialist") || node.includes("consensus") || node.includes("debate")) {
    return "steel";
  }
  return "neutral";
}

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

  useEffect(() => {
    if (!follow) return;
    const node = logRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [events.length, follow]);

  return (
    <div className="mt-3 overflow-hidden rounded-sm border border-graphite-700/70 bg-graphite-950/55">
      <div className="flex flex-wrap items-center gap-2 border-b border-graphite-700/60 bg-graphite-925/55 px-3 py-2">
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
                : stream.state === "done"
                  ? "Event stream complete"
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
          className="max-h-[22rem] overflow-y-auto scroll-area"
        >
          <ul className="divide-y divide-graphite-700/40">
            {events.map((event, index) => {
              const stage = stageForNode(event.node);
              return (
                <li
                  key={`${event.seq ?? "e"}-${event.ts}-${event.node}-${index}`}
                  className="flex gap-3 px-3 py-2.5"
                >
                  <div className="flex w-14 shrink-0 flex-col items-end gap-0.5 pt-0.5">
                    <span className="mono text-[9px] text-ivory-600">{formatTime(event.ts)}</span>
                    {typeof event.seq === "number" ? (
                      <span className="mono text-[9px] text-ivory-700">#{event.seq}</span>
                    ) : null}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone={eventTone(event.node)} mono className="text-[9px]">
                        {event.node}
                      </Badge>
                      {stage ? (
                        <span className="text-[9px] uppercase tracking-[0.08em] text-ivory-700">
                          {stage.label}
                        </span>
                      ) : null}
                      {event.tool ? <Badge tone="steel">{String(event.tool)}</Badge> : null}
                    </div>
                    <p
                      className={cn(
                        "mt-1 whitespace-pre-wrap break-words text-[11px] leading-relaxed",
                        event.node === "error" ? "text-rust-100" : "text-ivory-300",
                      )}
                    >
                      {event.message}
                    </p>
                    {Array.isArray(event.files) && event.files.length > 0 ? (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {event.files.slice(0, 6).map((file) => (
                          <span
                            key={String(file)}
                            className="mono rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[9px] text-ivory-500"
                          >
                            {String(file)}
                          </span>
                        ))}
                      </div>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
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
          className="w-full border-t border-graphite-700/60 bg-graphite-925/70 px-3 py-1.5 text-left text-[10px] text-brass-200 transition-colors hover:text-brass-100"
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
      <div className="rounded-sm border border-graphite-700/70 bg-graphite-925/50 p-3">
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
    <div className="mt-4 overflow-hidden rounded-sm border border-graphite-600/80 bg-graphite-925/60">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-graphite-700/60 px-3.5 py-3">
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
          <div className="rounded-xs border border-graphite-700/60 bg-graphite-950/35 px-2.5 py-2">
            <div className="text-[9px] uppercase tracking-[0.1em] text-ivory-600">Evidence</div>
            <div className="mono mt-0.5 text-sm text-ivory-100">
              {formatNumber(report.evidence.length)}
            </div>
          </div>
          <div className="rounded-xs border border-graphite-700/60 bg-graphite-950/35 px-2.5 py-2">
            <div className="text-[9px] uppercase tracking-[0.1em] text-ivory-600">Hypotheses</div>
            <div className="mono mt-0.5 text-sm text-ivory-100">
              {formatNumber(report.hypotheses.length)}
            </div>
          </div>
          <div className="rounded-xs border border-graphite-700/60 bg-graphite-950/35 px-2.5 py-2">
            <div className="text-[9px] uppercase tracking-[0.1em] text-ivory-600">Elapsed</div>
            <div className="mono mt-0.5 text-sm text-ivory-100">
              {formatDuration(report.metrics.metrics.elapsed_s)}
            </div>
          </div>
        </div>

        <VerificationInline runId={runId} report={report} />

        <div className="rounded-sm border border-graphite-700/70 bg-graphite-925/50 p-3">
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

        <div className="flex flex-wrap items-center gap-2 border-t border-graphite-700/60 pt-3">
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
  chatSending?: boolean;
  chatError?: string | null;
  onReload: () => void;
  onApprove: () => void;
  onReject: () => void;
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
  chatSending = false,
  chatError = null,
  onReload,
  onApprove,
  onReject,
}: ChatConversationProps) {
  const report = snapshot?.final_report ?? null;
  const verification = report && isVerification(report.verification) ? report.verification : null;
  const approvalRequest = snapshot?.approval_request ?? null;

  const elapsed = useMemo(() => {
    if (!snapshot?.created_at || !snapshot.finished_at) return null;
    const start = new Date(snapshot.created_at).getTime();
    const end = new Date(snapshot.finished_at).getTime();
    if (Number.isNaN(start) || Number.isNaN(end)) return null;
    return Math.max(0, (end - start) / 1000);
  }, [snapshot]);

  return (
    <div className="mx-auto w-full max-w-[880px] space-y-6 px-4 py-6 sm:px-6 lg:py-8">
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
            <div className="mt-3 rounded-sm border border-graphite-700/70 bg-graphite-925/50 p-4">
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

              {approvalRequest ? (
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
              ) : snapshot.status === "failed" ? null : (
                <div className="mt-3 flex items-center gap-2 text-[11px] text-ivory-600">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-brass-300" />
                  {snapshot.status === "awaiting_approval"
                    ? "The investigation is paused at the approval gate."
                    : "The backend is still executing this investigation."}
                  {elapsed !== null ? <span>Elapsed {formatDuration(elapsed)}.</span> : null}
                </div>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-graphite-700/50 pt-2 text-[9px] uppercase tracking-[0.1em] text-ivory-700">
                <span>Started {formatDateTime(snapshot.created_at)}</span>
                {snapshot.finished_at ? <span>Finished {formatDateTime(snapshot.finished_at)}</span> : null}
                {snapshot.persisted ? <span>Persisted record</span> : <span>Active session</span>}
              </div>
            </>
          )}
        </div>
      </div>

      {chatMessages.map((msg, index) => {
        const isUser = msg.role === "user";
        if (isUser) {
          return (
            <div key={`${msg.ts ?? "u"}-${index}`} className="flex justify-end">
              <div className="max-w-[86%] rounded-md rounded-br-xs border border-brass-500/25 bg-brass-500/[0.08] px-4 py-2.5">
                <div className="flex items-center gap-2">
                  <span className="label-caps text-brass-200/80">You</span>
                  {msg.ts ? (
                    <span className="mono ml-auto text-[9px] text-ivory-600">{formatTime(msg.ts)}</span>
                  ) : null}
                </div>
                <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed text-ivory-100">
                  {msg.content}
                </p>
              </div>
            </div>
          );
        }
        return (
          <div key={`${msg.ts ?? "a"}-${index}`} className="flex gap-3">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-steel-500/30 bg-steel-500/10 text-steel-200">
              <Sparkles className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1 rounded-md rounded-tl-xs border border-graphite-700/80 bg-graphite-900/75 px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-ivory-100">WarpTrace agent</span>
                {msg.mode ? (
                  <Badge tone={msg.mode === "live" ? "sage" : "brass"} className="text-[9px]">
                    {msg.mode}
                  </Badge>
                ) : null}
                {msg.spawned_run_id ? (
                  <Link
                    to={`/chat/${encodeURIComponent(msg.spawned_run_id)}`}
                    className="mono inline-flex items-center gap-1 rounded-xs border border-brass-500/35 bg-brass-500/10 px-2 py-0.5 text-[10px] text-brass-200 hover:bg-brass-500/20"
                  >
                    Run {msg.spawned_run_id}
                    <ArrowUpRight className="h-3 w-3" />
                  </Link>
                ) : null}
                {msg.ts ? (
                  <span className="mono ml-auto text-[9px] text-ivory-600">{formatTime(msg.ts)}</span>
                ) : null}
              </div>
              <div className="mt-2 whitespace-pre-wrap break-words text-xs leading-relaxed text-ivory-200">
                {msg.content}
              </div>
            </div>
          </div>
        );
      })}

      {chatSending ? (
        <div className="flex gap-3">
          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-brass-500/30 bg-brass-500/10 text-brass-200">
            <Loader2 className="h-4 w-4 animate-spin" />
          </span>
          <div className="min-w-0 flex-1 rounded-md rounded-tl-xs border border-graphite-700/80 bg-graphite-900/60 px-4 py-3 text-xs text-ivory-400">
            Running agent reasoning / isolated CUDA verification... This may take up to a few minutes if executing a full live pass.
          </div>
        </div>
      ) : null}

      {chatError ? (
        <Callout tone="danger" title="Chat request failed">
          {chatError}
        </Callout>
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
