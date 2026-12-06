import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  Command,
  Database,
  GitPullRequest,
  History,
  LayoutDashboard,
  Menu,
  MessageSquare,
  PlugZap,
  Plus,
  Radar,
  ShieldCheck,
  Wrench,
  X,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { NAV_ITEMS } from "../../lib/constants";
import { cn } from "../../lib/utils";
import { useDataMode } from "../../data/DataModeProvider";
import { Button } from "../ui/Button";
import { Badge } from "../ui/Badge";
import { ModeBadge } from "../ui/StatusBadge";
import { DataModeBanner } from "./DataModeBanner";
import { Wordmark } from "./Wordmark";

const NAV_ICONS: Record<string, ReactNode> = {
  "/chat": <MessageSquare className="h-4 w-4" />,
  "/overview": <LayoutDashboard className="h-4 w-4" />,
  "/investigations": <Radar className="h-4 w-4" />,
  "/history": <History className="h-4 w-4" />,
  "/patches": <GitPullRequest className="h-4 w-4" />,
  "/verification": <ShieldCheck className="h-4 w-4" />,
  "/tools": <Wrench className="h-4 w-4" />,
};

function sectionLabel(pathname: string): string {
  if (pathname.startsWith("/investigations")) return "Investigations";
  if (pathname.startsWith("/history")) return "Historical intelligence";
  if (pathname.startsWith("/patches")) return "Patch & approval";
  if (pathname.startsWith("/verification")) return "Verification";
  if (pathname.startsWith("/tools")) return "Tool registry";
  if (pathname.startsWith("/overview")) return "Overview";
  return "Incident command";
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { isDemo, isLive, health, probing, retryLive, probeError, mode } = useDataMode();

  return (
    <div className="relative flex h-full flex-col overflow-hidden bg-graphite-950/95">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-44 bg-[radial-gradient(280px_140px_at_20%_0%,rgba(197,154,63,0.09),transparent_72%)]"
      />

      <div className="relative flex h-14 shrink-0 items-center justify-between border-b border-graphite-700/60 px-4">
        <Wordmark />
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-[0.1em]",
            isLive
              ? "border-sage-500/25 bg-sage-500/[0.07] text-sage-200"
              : isDemo
                ? "border-brass-500/25 bg-brass-500/[0.07] text-brass-200"
                : "border-graphite-600 bg-graphite-800 text-ivory-500",
          )}
        >
          <span
            className={cn(
              "h-1 w-1 rounded-full",
              isLive ? "bg-sage-300" : isDemo ? "bg-brass-300" : "bg-steel-400",
              probing && "animate-pulse-soft",
            )}
          />
          {probing ? "probe" : isLive ? "live" : isDemo ? "demo" : "idle"}
        </span>
      </div>

      <nav className="relative flex-1 overflow-y-auto px-2.5 py-4 scroll-area" aria-label="Primary">
        <div className="flex items-center justify-between px-2.5 pb-2">
          <span className="label-caps">Workspace</span>
          <span className="mono text-[9px] uppercase tracking-[0.16em] text-ivory-600">cmd</span>
        </div>
        <ul className="space-y-0.5">
          {NAV_ITEMS.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={"end" in item ? item.end : false}
                onClick={onNavigate}
                className={({ isActive }) =>
                  cn(
                    "group relative flex items-center gap-2.5 rounded-sm border px-2.5 py-2 text-xs font-medium transition-colors",
                    isActive
                      ? "border-brass-500/25 bg-brass-500/[0.09] text-brass-100"
                      : "border-transparent text-ivory-400 hover:border-graphite-700/70 hover:bg-graphite-850/80 hover:text-ivory-100",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      className={cn(
                        "absolute left-0 top-1/2 h-4 w-px -translate-y-1/2 rounded-full transition-colors",
                        isActive ? "bg-brass-300" : "bg-transparent",
                      )}
                    />
                    <span
                      className={cn(
                        "flex h-6 w-6 shrink-0 items-center justify-center rounded-xs border transition-colors",
                        isActive
                          ? "border-brass-500/25 bg-brass-500/10 text-brass-200"
                          : "border-transparent text-ivory-500 group-hover:border-graphite-600 group-hover:bg-graphite-900 group-hover:text-ivory-200",
                      )}
                    >
                      {NAV_ICONS[item.to]}
                    </span>
                    {item.label}
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>

        <div className="mt-6 rounded-sm border border-graphite-700/70 bg-graphite-925/60 p-3">
          <div className="flex items-center justify-between">
            <span className="label-caps">Data source</span>
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                isLive ? "bg-sage-400" : isDemo ? "bg-brass-300" : "bg-steel-400",
              )}
            />
          </div>
          <div className="mt-2 flex items-center gap-1.5">
            <Database className="h-3.5 w-3.5 text-ivory-500" />
            <span className="text-xs font-medium text-ivory-200">
              {mode === "probing" ? "Probing API" : isLive ? "Live API" : "Demo fixtures"}
            </span>
          </div>
          {health ? (
            <>
              <div className="mono mt-1 truncate text-[11px] text-ivory-600">
                v{health.version}
              </div>
              <div className="mt-2 grid grid-cols-2 gap-1">
                {(
                  [
                    ["run", health.modes.run_mode],
                    ["sie", health.modes.sie],
                    ["llm", health.modes.llm],
                    ["tools", health.modes.tools],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label} className="flex items-center gap-1">
                    <span className="w-8 text-[10px] text-ivory-600">{label}</span>
                    <ModeBadge mode={value} />
                  </div>
                ))}
              </div>
              <div className="mt-2 text-[11px] text-ivory-600">
                {health.approval_required ? "Approval gate enforced" : "Approval gate disabled"}
              </div>
            </>
          ) : null}
          {probeError && isDemo ? (
            <p className="mt-2 line-clamp-2 text-[11px] leading-snug text-brass-200/60">
              {probeError}
            </p>
          ) : null}
          <Button
            variant="outline"
            size="xs"
            className="mt-3 w-full"
            loading={probing}
            onClick={() => void retryLive()}
          >
            <PlugZap className="h-3 w-3" />
            {isLive ? "Re-check connection" : "Connect to live API"}
          </Button>
        </div>

        <div className="mt-3 rounded-sm border border-graphite-700/60 bg-graphite-950/40 p-3">
          <div className="label-caps">Safety interlocks</div>
          <ul className="mt-2 space-y-1.5 text-[10px] leading-snug text-ivory-500">
            <li className="flex items-center gap-1.5">
              <ShieldCheck className="h-3 w-3 text-sage-300" />
              Evidence ledger attached
            </li>
            <li className="flex items-center gap-1.5">
              <Command className="h-3 w-3 text-brass-300" />
              Human approval gate
              {health ? (
                <span
                  className={cn(
                    "ml-auto text-[9px] uppercase tracking-[0.08em]",
                    health.approval_required ? "text-sage-300" : "text-ivory-600",
                  )}
                >
                  {health.approval_required ? "enforced" : "not enforced"}
                </span>
              ) : null}
            </li>
            <li className="flex items-center gap-1.5">
              <GitPullRequest className="h-3 w-3 text-steel-300" />
              Isolated worktree only
            </li>
          </ul>
        </div>
      </nav>

      <div className="relative border-t border-graphite-700/60 px-4 py-3">
        <div className="flex items-center justify-between text-[11px] text-ivory-600">
          <span>Local-first operator console</span>
          <Badge tone="neutral" className="text-[10px]">
            {isDemo ? "demo" : "api"}
          </Badge>
        </div>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const reduceMotion = useReducedMotion();
  const { isDemo, isLive, probing } = useDataMode();

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-graphite-700/60 bg-graphite-950/85 backdrop-blur-sm lg:block">
        <SidebarContent />
      </aside>

      <AnimatePresence>
        {mobileOpen ? (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-40 lg:hidden"
          >
            <motion.button
              type="button"
              aria-label="Close navigation"
              className="absolute inset-0 bg-graphite-950/80 backdrop-blur-sm"
              onClick={() => setMobileOpen(false)}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
            />
            <motion.aside
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}
              className="absolute inset-y-0 left-0 w-72 max-w-[85vw] border-r border-graphite-700 bg-graphite-950"
            >
              <button
                type="button"
                className="absolute right-3 top-3.5 z-10 flex h-7 w-7 items-center justify-center rounded-xs text-ivory-500 hover:bg-graphite-800 hover:text-ivory-100"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation"
              >
                <X className="h-4 w-4" />
              </button>
              <SidebarContent onNavigate={() => setMobileOpen(false)} />
            </motion.aside>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-graphite-700/60 bg-graphite-950/80 px-4 backdrop-blur-md sm:px-6">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
          >
            <Menu className="h-4 w-4" />
          </Button>
          <div className="hidden min-w-0 items-center gap-2 text-xs text-ivory-500 sm:flex">
            <Link
              to="/landing"
              className="mono text-ivory-300 transition-colors hover:text-brass-200"
              aria-label="WarpTrace landing page"
            >
              WarpTrace
            </Link>
            <span className="text-ivory-600">/</span>
            <span className="truncate text-ivory-200">{sectionLabel(location.pathname)}</span>
            <span className="hidden items-center gap-1.5 rounded-xs border border-graphite-700/70 bg-graphite-925/60 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-ivory-600 md:inline-flex">
              <Activity className="h-2.5 w-2.5 text-brass-300" />
              Operator console
            </span>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-xs border px-2 py-1 text-2xs font-medium",
                isLive
                  ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
                  : isDemo
                    ? "border-brass-500/30 bg-brass-500/10 text-brass-200"
                    : "border-graphite-600 bg-graphite-800 text-ivory-400",
              )}
              title={isDemo ? "No live API connection" : "Connected to the live API"}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  isLive ? "bg-sage-400" : isDemo ? "bg-brass-300" : "bg-steel-400",
                  probing && "animate-pulse-soft",
                )}
              />
              {probing ? "Probing" : isLive ? "Live API" : "Demo data"}
            </span>
            <Button asChild size="sm" variant="primary" className="hidden sm:inline-flex">
              <Link to="/investigations?compose=1">
                <Plus className="h-3.5 w-3.5" />
                New investigation
              </Link>
            </Button>
          </div>
        </header>

        <DataModeBanner />

        <AnimatePresence mode="wait" initial={false}>
          <motion.main
            key={location.pathname}
            initial={reduceMotion ? false : { opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduceMotion ? undefined : { opacity: 0, y: -6 }}
            transition={{ duration: 0.24, ease: [0.16, 1, 0.3, 1] }}
            className="mx-auto w-full max-w-[1500px] px-4 py-6 sm:px-6 lg:py-8"
          >
            {children}
          </motion.main>
        </AnimatePresence>
      </div>
    </div>
  );
}
