import {
  ArrowUpRight,
  Menu,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ChatComposer } from "../components/chat/ChatComposer";
import { ChatConversation } from "../components/chat/ChatConversation";
import { ChatSidebar } from "../components/chat/ChatSidebar";
import { ComposeInvestigationDialog } from "../components/investigations/ComposeInvestigationDialog";
import { ApprovalDialog } from "../components/report/ApprovalDialog";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { RetroAiChat } from "../components/ui/retro-ai-chat";
import { useDataMode } from "../data/DataModeProvider";
import { describeApiError } from "../hooks/useAsync";
import { useRun } from "../hooks/useRun";
import { useRuns } from "../hooks/useRuns";
import { cn } from "../lib/utils";
import type { ChatMessage, CreateRunPayload, RunSnapshot } from "../types/api";

interface ChatLocationState {
  incidentText?: string;
}

export function ChatWorkspacePage() {
  const { runId } = useParams<{ runId?: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const { client, health, isDemo, isLive, probing } = useDataMode();
  const runs = useRuns(24);
  const run = useRun(runId);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [composeOpen, setComposeOpen] = useState(false);
  const [seedText, setSeedText] = useState("");
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatSending, setChatSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [approvalMode, setApprovalMode] = useState<"approve" | "reject" | null>(null);
  const [decisionNotice, setDecisionNotice] = useState<{
    approved: boolean;
    approver: string;
    comment: string;
  } | null>(null);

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
    setMobileOpen(false);
    setApprovalMode(null);
    setDecisionNotice(null);
    setChatError(null);
  }, [runId]);

  useEffect(() => {
    if (!runId) {
      setChatMessages([]);
      return;
    }
    let active = true;
    const controller = new AbortController();
    client
      .getChat(runId, controller.signal)
      .then((messages) => {
        if (active) setChatMessages(messages);
      })
      .catch(() => {
        // Ignore transient 404 before run artifacts or mock entries settle.
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [client, runId, snapshot?.status]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el && (chatMessages.length > 0 || chatSending)) {
      el.scrollTop = el.scrollHeight;
    }
  }, [chatMessages.length, chatSending]);

  async function handleSendChat(message: string) {
    if (!runId || chatSending) return;
    setChatError(null);
    setChatSending(true);
    setChatMessages((current) => [
      ...current,
      { role: "user", content: message, ts: new Date().toISOString() },
    ]);
    try {
      const response = await client.sendChat(runId, message);
      setChatMessages(response.messages ?? []);
      runs.reload();
      if (response.spawned_run_id && response.spawned_run_id !== runId) {
        navigate(`/chat/${encodeURIComponent(response.spawned_run_id)}`);
      }
    } catch (cause) {
      setChatError(describeApiError(cause));
    } finally {
      setChatSending(false);
    }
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
    <div className="flex h-[100dvh] overflow-hidden bg-graphite-950">
      <aside className="hidden w-[17.5rem] shrink-0 border-r border-graphite-700/60 lg:block">
        <ChatSidebar
          runs={runs.data}
          runsLoading={runs.loading}
          runsError={runs.error}
          activeRunId={runId}
          onNewInvestigation={() => openForm()}
          onReloadRuns={runs.reload}
        />
      </aside>

      <AnimatePresence>
        {mobileOpen ? (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-40 lg:hidden"
          >
            <button
              type="button"
              aria-label="Close navigation"
              className="absolute inset-0 bg-graphite-950/80 backdrop-blur-sm"
              onClick={() => setMobileOpen(false)}
            />
            <motion.aside
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}
              className="absolute inset-y-0 left-0 w-[18rem] max-w-[88vw] border-r border-graphite-700 bg-graphite-950"
            >
              <button
                type="button"
                className="absolute right-3 top-3.5 z-10 flex h-7 w-7 items-center justify-center rounded-xs text-ivory-500 hover:bg-graphite-800 hover:text-ivory-100"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation"
              >
                <X className="h-4 w-4" />
              </button>
              <ChatSidebar
                runs={runs.data}
                runsLoading={runs.loading}
                runsError={runs.error}
                activeRunId={runId}
                onNewInvestigation={() => openForm()}
                onReloadRuns={runs.reload}
                onNavigate={() => setMobileOpen(false)}
              />
            </motion.aside>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-graphite-700/60 bg-graphite-950/80 px-3 backdrop-blur-md sm:px-5">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
          >
            <Menu className="h-4 w-4" />
          </Button>
          <div className="flex min-w-0 items-center gap-2 text-xs text-ivory-500">
            <MessageSquare className="h-3.5 w-3.5 shrink-0 text-brass-300" />
            <span className="hidden sm:inline">Conversation</span>
            <span className="hidden text-ivory-700 sm:inline">/</span>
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
                <Button
                  size="icon-sm"
                  variant="ghost"
                  onClick={run.reload}
                  loading={run.loading}
                  aria-label="Refresh investigation"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </Button>
                <Button asChild size="xs" variant="outline" className="hidden sm:inline-flex">
                  <Link to={`/investigations/${encodeURIComponent(runId)}`}>
                    Technical workspace
                    <ArrowUpRight className="h-3 w-3" />
                  </Link>
                </Button>
              </>
            ) : null}
          </div>
        </header>

        <div className="relative flex min-h-0 flex-1 flex-col">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(900px_440px_at_50%_-15%,rgba(197,154,63,0.055),transparent_62%)]"
          />

          {runId ? (
            <>
              <div ref={scrollRef} className="relative min-h-0 flex-1 overflow-y-auto scroll-area">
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
                  chatMessages={chatMessages}
                  chatSending={chatSending}
                  chatError={chatError}
                  onReload={run.reload}
                  onApprove={() => setApprovalMode("approve")}
                  onReject={() => setApprovalMode("reject")}
                />
              </div>
              <div className="relative shrink-0">
                <ChatComposer
                  onSubmit={(text) => void handleSendChat(text)}
                  onOpenForm={(text) => openForm(text)}
                  disabled={probing}
                  sending={chatSending}
                />
              </div>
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
                  <div className="mx-auto mt-8 w-full max-w-[920px] border-t border-graphite-700/50 pt-4">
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
                      className="mt-2 flex items-center gap-3 rounded-sm border border-graphite-700/70 bg-graphite-925/50 px-3 py-2.5 transition-colors hover:border-brass-500/25 hover:bg-graphite-900/70"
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
      </div>

      <ComposeInvestigationDialog
        open={composeOpen}
        onOpenChange={setComposeOpen}
        onCreated={handleCreated}
        seedText={seedText}
      />

      {approvalMode && runId ? (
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
