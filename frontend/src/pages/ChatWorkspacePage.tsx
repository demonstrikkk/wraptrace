import {
  ArrowUpRight,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ChatConversation } from "../components/chat/ChatConversation";
import { ComposeInvestigationDialog } from "../components/investigations/ComposeInvestigationDialog";
import { ApprovalDialog } from "../components/report/ApprovalDialog";
import { CancelRunButton } from "../components/investigation/adaptive/CancelRunButton";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { RetroAiChat } from "../components/ui/retro-ai-chat";
import { useDataMode } from "../data/DataModeProvider";
import { useChatStream } from "../hooks/useChatStream";
import { useRun } from "../hooks/useRun";
import { useRuns } from "../hooks/useRuns";
import { cn } from "../lib/utils";
import type { CreateRunPayload, RunSnapshot } from "../types/api";

interface ChatLocationState {
  incidentText?: string;
}

export function ChatWorkspacePage() {
  const { runId } = useParams<{ runId?: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const { health, isDemo, isLive, probing } = useDataMode();
  const runs = useRuns(24);
  const run = useRun(runId);
  const [composeOpen, setComposeOpen] = useState(false);
  const [seedText, setSeedText] = useState("");
  const [approvalMode, setApprovalMode] = useState<"approve" | "reject" | null>(null);
  const [decisionNotice, setDecisionNotice] = useState<{
    approved: boolean;
    approver: string;
    comment: string;
  } | null>(null);

  const chatStream = useChatStream(runId, {
    onTurnComplete: (payload) => {
      runs.reload();
      if (payload.spawned_run_id && payload.spawned_run_id !== runId) {
        navigate(`/chat/${encodeURIComponent(payload.spawned_run_id)}`);
      }
    },
  });

  const snapshot = run.snapshot;
  const summary = useMemo(
    () => (runs.data ?? []).find((item) => item.run_id === runId) ?? null,
    [runs.data, runId],
  );
  const navigationPrompt = (location.state as ChatLocationState | null)?.incidentText ?? null;
  const prompt =
    summary?.incident_text ??
    snapshot?.final_report?.incident.text ??
    navigationPrompt ??
    null;

  useEffect(() => {
    setApprovalMode(null);
    setDecisionNotice(null);
  }, [runId]);

  function handleSendChat(message: string) {
    void chatStream.send(message);
  }

  function openForm(text?: string) {
    setSeedText(text ?? "");
    setComposeOpen(true);
  }

  function handleCreated(next: RunSnapshot, payload: CreateRunPayload) {
    setComposeOpen(false);
    setSeedText("");
    runs.reload();
    navigate(`/chat/${encodeURIComponent(next.run_id)}`, {
      replace: true,
      state: { incidentText: payload.text } satisfies ChatLocationState,
    });
  }

  function handleDecision(next: RunSnapshot) {
    run.applySnapshot(next);
    const decision = next.approval_decision;
    setDecisionNotice({
      approved: decision?.approved ?? approvalMode === "approve",
      approver: decision?.approver ?? "operator",
      comment: decision?.comment ?? "",
    });
    setApprovalMode(null);
    runs.reload();
  }

  const modeLabel = probing
    ? "Probing API"
    : isLive
      ? "Live API"
      : isDemo
        ? "Demo fixtures"
        : "Local console";
  const approvalLabel = health?.approval_required
    ? "Approval gate enforced"
    : "Approval gate reported disabled";

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] flex-col overflow-hidden">
      <div className="flex h-12 shrink-0 items-center gap-3 border-b border-graphite-700 bg-graphite-950 px-3 sm:px-5">
        <div className="flex min-w-0 items-center gap-2 text-xs text-ivory-500">
          <MessageSquare className="h-3.5 w-3.5 shrink-0 text-brass-300" />
          <span className="hidden sm:inline">Conversation</span>
          <span className="hidden text-ivory-600 sm:inline">/</span>
          <span className="mono truncate text-ivory-300">
            {runId ?? "New investigation"}
          </span>
          {snapshot ? (
            <Badge tone="neutral" className="ml-1 hidden text-[9px] md:inline-flex">
              {snapshot.status.replace(/_/g, " ")}
            </Badge>
          ) : null}
        </div>

        <div className="ml-auto flex items-center gap-2">
          <span
            className={cn(
              "hidden items-center gap-1.5 rounded-xs border px-2 py-1 text-[9px] font-medium uppercase tracking-[0.08em] sm:inline-flex",
              isLive
                ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
                : isDemo
                  ? "border-brass-500/30 bg-brass-500/10 text-brass-200"
                  : "border-graphite-600 bg-graphite-800 text-ivory-400",
            )}
          >
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                isLive ? "bg-sage-300" : isDemo ? "bg-brass-300" : "bg-steel-400",
                probing && "animate-pulse-soft",
              )}
            />
            {modeLabel}
          </span>
          {runId ? (
            <>
              <CancelRunButton runId={runId} status={snapshot?.status} size="xs" />
              <Button
                size="icon-sm"
                variant="ghost"
                onClick={run.reload}
                loading={run.loading}
                aria-label="Refresh investigation"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </Button>
            </>
          ) : null}
        </div>
      </div>

      <div className="relative flex min-h-0 flex-1 flex-col">

        {runId ? (
          <>
            <ChatConversation
              runId={runId}
              prompt={prompt}
              snapshot={snapshot}
              events={run.events}
              stream={run.stream}
              loading={run.loading}
              error={run.error}
              malformedCount={run.malformedCount}
              decisionNotice={decisionNotice}
              demo={isDemo}
              chatMessages={run.chat}
              chatStreaming={chatStream.streaming}
              chatSending={chatStream.sending}
              chatError={chatStream.error}
              artifacts={run.artifacts}
              onSend={handleSendChat}
              onAbort={chatStream.stop}
              onOpenForm={(text) => openForm(text)}
              composerDisabled={probing}
              onReload={run.reload}
              onApprove={() => setApprovalMode("approve")}
              onReject={() => setApprovalMode("reject")}
            />
          </>
        ) : (
          <div className="relative min-h-0 flex-1 overflow-y-auto scroll-area">
            <div className="mx-auto flex min-h-full w-full max-w-[1060px] flex-col justify-center px-4 py-8 sm:px-8 lg:py-12">
                <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="mono text-[10px] uppercase tracking-[0.18em] text-brass-300/80">
                      Conversation workspace
                    </div>
                    <p className="mt-1 text-xs text-ivory-500">
                      Start with a real incident. The backend remains the source of every event and
                      decision.
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone="neutral" dot>
                      {isDemo ? "Demo mode" : isLive ? "Live API" : "Connecting"}
                    </Badge>
                  </div>
                </div>

                <RetroAiChat
                  onSubmit={(text) => openForm(text)}
                  onOpenForm={(text) => openForm(text)}
                  disabled={probing}
                  modeLabel={modeLabel}
                  approvalLabel={approvalLabel}
                />

                <div className="mx-auto mt-5 flex w-full max-w-[920px] flex-wrap items-center justify-center gap-x-5 gap-y-2 text-[10px] text-ivory-600">
                  <span className="inline-flex items-center gap-1.5">
                    <ShieldCheck className="h-3 w-3 text-sage-300" />
                    Evidence ledger, not generated prose
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Sparkles className="h-3 w-3 text-brass-300" />
                    Human approval before promotion
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <ArrowUpRight className="h-3 w-3 text-steel-300" />
                    Isolated patch worktree
                  </span>
                </div>

                {runs.data && runs.data.length > 0 ? (
                  <div className="mx-auto mt-8 w-full max-w-[920px] border-t border-graphite-700 pt-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="label-caps">Latest investigation</span>
                      <Button asChild size="xs" variant="ghost">
                        <Link to={`/chat/${encodeURIComponent(runs.data[0]!.run_id)}`}>
                          Resume
                          <ArrowUpRight className="h-3 w-3" />
                        </Link>
                      </Button>
                    </div>
                    <Link
                      to={`/chat/${encodeURIComponent(runs.data[0]!.run_id)}`}
                      className="focus-ring mt-2 flex items-center gap-3 rounded-sm border border-graphite-700 bg-graphite-925 px-3 py-2.5 transition-colors hover:border-brass-500/25 hover:bg-graphite-900"
                    >
                      <span className="mono text-[10px] text-ivory-500">
                        {runs.data[0]!.run_id}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-xs text-ivory-300">
                        {runs.data[0]!.incident_text?.trim() || "Open the investigation record"}
                      </span>
                      <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-ivory-600" />
                    </Link>
                  </div>
                ) : null}
            </div>
          </div>
        )}
      </div>

      <ComposeInvestigationDialog
        open={composeOpen}
        onOpenChange={setComposeOpen}
        onCreated={handleCreated}
        seedText={seedText}
      />

      {approvalMode && runId && snapshot?.approval_request?.kind !== "plan_approval" ? (
        <ApprovalDialog
          runId={runId}
          open={Boolean(approvalMode)}
          mode={approvalMode}
          changeCount={snapshot?.approval_request?.changed_existing_files.length ?? 0}
          promotable={snapshot?.approval_request?.promotable}
          onOpenChange={(open) => {
            if (!open) setApprovalMode(null);
          }}
          onDecided={handleDecision}
        />
      ) : null}
    </div>
  );
}
