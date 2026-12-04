import {
  Database,
  GitPullRequest,
  History,
  LayoutDashboard,
  MessageSquare,
  Plus,
  PlugZap,
  Radar,
  RefreshCw,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useDataMode } from "../../data/DataModeProvider";
import { NAV_ITEMS } from "../../lib/constants";
import { cn, timeAgo } from "../../lib/utils";
import type { RunSummary } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Wordmark } from "../layout/Wordmark";

const NAV_ICONS: Record<string, ReactNode> = {
  "/chat": <MessageSquare className="h-4 w-4" />,
  "/overview": <LayoutDashboard className="h-4 w-4" />,
  "/investigations": <Radar className="h-4 w-4" />,
  "/history": <History className="h-4 w-4" />,
  "/patches": <GitPullRequest className="h-4 w-4" />,
  "/verification": <ShieldCheck className="h-4 w-4" />,
  "/tools": <Wrench className="h-4 w-4" />,
};

function statusDot(status: string): string {
  switch (status.toLowerCase()) {
    case "completed":
      return "bg-sage-300";
    case "awaiting_approval":
      return "bg-brass-300";
    case "running":
      return "bg-steel-300";
    case "failed":
      return "bg-rust-300";
    default:
      return "bg-ivory-600";
  }
}

export interface ChatSidebarProps {
  runs: RunSummary[] | null;
  runsLoading: boolean;
  runsError: string | null;
  activeRunId?: string;
  onNewInvestigation: () => void;
  onReloadRuns: () => void;
  onNavigate?: () => void;
}

export function ChatSidebar({
  runs,
  runsLoading,
  runsError,
  activeRunId,
  onNewInvestigation,
  onReloadRuns,
  onNavigate,
}: ChatSidebarProps) {
  const { mode, health, isLive, isDemo, probing, probeError, retryLive } = useDataMode();
  const { pathname } = useLocation();
  const recent = (runs ?? []).slice(0, 12);

  return (
    <div className="flex h-full min-h-0 flex-col bg-graphite-950/95">
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-graphite-700/60 px-4">
        <Wordmark />
      </div>

      <div className="shrink-0 px-3 py-3">
        <Button
          variant="primary"
          size="sm"
          className="w-full"
          onClick={() => {
            onNewInvestigation();
            onNavigate?.();
          }}
        >
          <Plus className="h-3.5 w-3.5" />
          New investigation
        </Button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2.5 pb-3" aria-label="Primary">
        <div className="label-caps px-2.5 pb-2">Workspace</div>
        <ul className="space-y-0.5">
          {NAV_ITEMS.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={"end" in item ? item.end : false}
                onClick={onNavigate}
                className={({ isActive }) => {
                  const active =
                    item.to === "/chat"
                      ? pathname === "/" || pathname.startsWith("/chat")
                      : isActive;
                  return cn(
                    "group flex items-center gap-2.5 rounded-sm px-2.5 py-2 text-xs font-medium transition-colors",
                    active
                      ? "border border-brass-500/25 bg-brass-500/10 text-brass-100"
                      : "border border-transparent text-ivory-400 hover:bg-graphite-850 hover:text-ivory-100",
                  );
                }}
              >
                <span className="text-ivory-500 transition-colors group-hover:text-current">
                  {NAV_ICONS[item.to]}
                </span>
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>

        <div className="mt-6 flex items-center justify-between px-2.5 pb-2">
          <span className="label-caps">Recent investigations</span>
          <button
            type="button"
            onClick={onReloadRuns}
            className="rounded-xs p-1 text-ivory-600 transition-colors hover:bg-graphite-800 hover:text-ivory-200"
            aria-label="Refresh recent investigations"
          >
            <RefreshCw className={cn("h-3 w-3", runsLoading && "animate-spin")} />
          </button>
        </div>

        {runsError ? (
          <p className="mx-2.5 rounded-xs border border-rust-400/20 bg-rust-500/[0.06] px-2 py-2 text-[10px] leading-snug text-rust-200">
            {runsError}
          </p>
        ) : recent.length === 0 ? (
          <p className="mx-2.5 rounded-xs border border-graphite-700/60 bg-graphite-925/50 px-2.5 py-2.5 text-[10px] leading-snug text-ivory-600">
            {runsLoading
              ? "Loading investigation records from the backend..."
              : "No investigations yet. Start one from the console."}
          </p>
        ) : (
          <ul className="space-y-0.5">
            {recent.map((run) => {
              const active = run.run_id === activeRunId;
              return (
                <li key={run.run_id}>
                  <NavLink
                    to={`/chat/${encodeURIComponent(run.run_id)}`}
                    onClick={onNavigate}
                    className={cn(
                      "block rounded-sm border px-2.5 py-2 transition-colors",
                      active
                        ? "border-brass-500/25 bg-brass-500/[0.07]"
                        : "border-transparent hover:bg-graphite-850/80",
                    )}
                  >
                    <div className="flex items-center gap-1.5">
                      <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", statusDot(run.status))} />
                      <span
                        className={cn(
                          "mono truncate text-[10px]",
                          active ? "text-brass-100" : "text-ivory-500",
                        )}
                      >
                        {run.run_id}
                      </span>
                      <span className="ml-auto shrink-0 text-[9px] text-ivory-700">
                        {timeAgo(run.finished_at ?? run.generated_at ?? run.created_at)}
                      </span>
                    </div>
                    <div
                      className={cn(
                        "mt-1 line-clamp-2 text-[11px] leading-snug",
                        active ? "text-ivory-200" : "text-ivory-400",
                      )}
                    >
                      {run.incident_text?.trim() || "Incident text is not available in this record."}
                    </div>
                  </NavLink>
                </li>
              );
            })}
          </ul>
        )}
      </nav>

      <div className="shrink-0 border-t border-graphite-700/60 p-3">
        <div className="rounded-sm border border-graphite-700/70 bg-graphite-925/60 p-3">
          <div className="flex items-center justify-between">
            <span className="label-caps">Data source</span>
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                isLive ? "bg-sage-300" : isDemo ? "bg-brass-300" : "bg-steel-400",
              )}
            />
          </div>
          <div className="mt-2 flex items-center gap-1.5">
            <Database className="h-3.5 w-3.5 text-ivory-500" />
            <span className="text-xs font-medium text-ivory-200">
              {mode === "probing" ? "Probing API" : isLive ? "Live API" : "Demo fixtures"}
            </span>
            {health ? (
              <Badge tone="neutral" className="ml-auto text-[9px]">
                v{health.version}
              </Badge>
            ) : null}
          </div>
          {probeError && isDemo ? (
            <p className="mt-1.5 line-clamp-2 text-[10px] leading-snug text-brass-200/60">
              {probeError}
            </p>
          ) : null}
          <Button
            variant="outline"
            size="xs"
            className="mt-2.5 w-full"
            loading={probing}
            onClick={() => void retryLive()}
          >
            <PlugZap className="h-3 w-3" />
            {isLive ? "Re-check connection" : "Connect to live API"}
          </Button>
        </div>
        <div className="mt-2 flex items-center justify-between px-0.5 text-[9px] text-ivory-600">
          <span>Local-first operator console</span>
          <span className="mono uppercase">{isDemo ? "demo" : "api"}</span>
        </div>
      </div>
    </div>
  );
}
