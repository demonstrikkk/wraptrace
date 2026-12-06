import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  Brain,
  Command,
  Database,
  GitPullRequest,
  History,
  LayoutDashboard,
  Menu,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  PlugZap,
  Plus,
  Radar,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useParams } from "react-router-dom";
import { NAV_GROUPS } from "../../lib/constants";
import { cn } from "../../lib/utils";
import { useDataMode } from "../../data/DataModeProvider";
import { useInspector } from "../../state/inspectorStore";
import { ContextInspector } from "../inspector/ContextInspector";
import { Button } from "../ui/Button";
import { Badge } from "../ui/Badge";
import { ModeBadge } from "../ui/StatusBadge";
import { DataModeBanner } from "./DataModeBanner";
import { Drawer, DrawerContent } from "./Drawer";
import { RunNavList } from "./RunNavList";
import { SkipLink } from "./SkipLink";
import { Wordmark } from "./Wordmark";

const NAV_ICONS: Record<string, ReactNode> = {
  "/chat": <MessageSquare className="h-4 w-4" />,
  "/overview": <LayoutDashboard className="h-4 w-4" />,
  "/investigations": <Radar className="h-4 w-4" />,
  "/history": <History className="h-4 w-4" />,
  "/memory": <Brain className="h-4 w-4" />,
  "/patches": <GitPullRequest className="h-4 w-4" />,
  "/verification": <ShieldCheck className="h-4 w-4" />,
  "/tools": <Wrench className="h-4 w-4" />,
};

function sectionLabel(pathname: string): string {
  if (pathname.startsWith("/investigations")) return "Investigations";
  if (pathname.startsWith("/history")) return "Historical intelligence";
  if (pathname.startsWith("/memory")) return "Memory";
  if (pathname.startsWith("/patches")) return "Patch & approval";
  if (pathname.startsWith("/verification")) return "Verification";
  if (pathname.startsWith("/tools")) return "Tool registry";
  if (pathname.startsWith("/overview")) return "Overview";
  return "Incident command";
}

function SidebarContent({ onNavigate, inDrawer = false }: { onNavigate?: () => void; inDrawer?: boolean }) {
  const { isDemo, isLive, health, probing, retryLive, probeError, mode } = useDataMode();
  const params = useParams<{ runId?: string }>();

  return (
    <div className="relative flex h-full flex-col overflow-hidden bg-graphite-950">

      <div
        className={cn(
          "relative flex h-14 shrink-0 items-center justify-between border-b border-graphite-700 px-4",
          inDrawer && "pr-12",
        )}
      >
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
        {NAV_GROUPS.map((group, groupIndex) => (
          <div key={group.label} className={groupIndex > 0 ? "mt-6" : undefined}>
            <div className="flex items-center justify-between px-2.5 pb-2">
              <span className="label-caps">{group.label}</span>
              {groupIndex === 0 ? (
                <span className="mono text-[9px] uppercase tracking-[0.16em] text-ivory-600">cmd</span>
              ) : null}
            </div>
            <ul className="space-y-0.5">
              {group.items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={"end" in item ? item.end : false}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        "focus-ring group relative flex items-center gap-2.5 rounded-sm border px-2.5 py-2 text-xs font-medium transition-colors",
                        isActive
                          ? "border-brass-500/25 bg-brass-500/[0.09] text-brass-100"
                          : "border-transparent text-ivory-400 hover:border-graphite-700 hover:bg-graphite-850 hover:text-ivory-100",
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
          </div>
        ))}

        <div className="mt-6">
          <RunNavList activeRunId={params.runId} onNavigate={onNavigate} />
        </div>

        <div className="mt-6 rounded-sm border border-graphite-700 bg-graphite-925 p-3">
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

        <div className="mt-3 rounded-sm border border-graphite-700 bg-graphite-950 p-3">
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

      <div className="relative border-t border-graphite-700 px-4 py-3">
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

const LG_QUERY = "(min-width: 1024px)";

/**
 * Shell-level header (distinct from the per-page `PageHeader`): nav drawer
 * button below `lg`, section title, data-mode status and the inspector toggle.
 */
function ShellHeader({
  inspectorOpen,
  onOpenNav,
  onOpenInspectorDrawer,
  onToggleInspector,
}: {
  inspectorOpen: boolean;
  onOpenNav: () => void;
  onOpenInspectorDrawer: () => void;
  onToggleInspector: () => void;
}) {
  const location = useLocation();
  const { isDemo, isLive, probing } = useDataMode();

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-graphite-700 bg-graphite-950 px-4 sm:px-6">
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        onClick={onOpenNav}
        aria-label="Open navigation"
        aria-haspopup="dialog"
      >
        <Menu className="h-4 w-4" />
      </Button>
      <div className="flex min-w-0 items-center gap-2 text-xs text-ivory-500">
        <Link
          to="/landing"
          className="focus-ring mono hidden text-ivory-300 transition-colors hover:text-brass-200 sm:inline"
          aria-label="WarpTrace landing page"
        >
          WarpTrace
        </Link>
        <span className="hidden text-ivory-600 sm:inline">/</span>
        <span className="truncate text-ivory-200">{sectionLabel(location.pathname)}</span>
        <span className="hidden items-center gap-1.5 rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-ivory-600 md:inline-flex">
          <Activity className="h-2.5 w-2.5 text-brass-300" />
          Operator console
        </span>
      </div>
      <div className="ml-auto flex items-center gap-2">
        {/* Persistent data-mode label (Req 21.3): text, not colour-only; never hidden at any breakpoint. */}
        <span
          role="status"
          data-testid="data-mode-label"
          data-mode={isDemo ? "demo" : isLive ? "live" : "probing"}
          className={cn(
            "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xs border px-2 py-1 text-2xs font-medium",
            isLive
              ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
              : isDemo
                ? "border-brass-500/30 bg-brass-500/10 text-brass-200"
                : "border-graphite-600 bg-graphite-800 text-ivory-400",
          )}
          title={
            isDemo
              ? "Demo data: fixture results, no live API connection"
              : isLive
                ? "Connected to the live API"
                : "Checking the live API"
          }
        >
          <span
            aria-hidden="true"
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              isLive ? "bg-sage-400" : isDemo ? "bg-brass-300" : "bg-steel-400",
              probing && "animate-pulse-soft",
            )}
          />
          {isDemo ? "Demo data" : isLive ? "Live API" : "Probing"}
        </span>
        <Button asChild size="sm" variant="primary" className="hidden sm:inline-flex">
          <Link to="/investigations?compose=1">
            <Plus className="h-3.5 w-3.5" />
            New investigation
          </Link>
        </Button>
        {/* Inspector drawer below lg. */}
        <Button
          variant="ghost"
          size="icon"
          className="lg:hidden"
          onClick={onOpenInspectorDrawer}
          aria-label="Open context inspector"
          aria-haspopup="dialog"
        >
          <PanelRightOpen className="h-4 w-4" />
        </Button>
        {/* Docked inspector toggle at lg+. */}
        <Button
          variant="ghost"
          size="icon"
          className="hidden lg:inline-flex"
          onClick={onToggleInspector}
          aria-label={inspectorOpen ? "Collapse context inspector" : "Expand context inspector"}
          aria-expanded={inspectorOpen}
          aria-controls="context-inspector"
        >
          {inspectorOpen ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
        </Button>
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [navOpen, setNavOpen] = useState(false);
  const [inspectorDrawerOpen, setInspectorDrawerOpen] = useState(false);
  // Docked (lg+) expanded state lives in the inspector store, persisted per browser.
  const { open: inspectorOpen, toggle: toggleInspector, selectedArtifact } = useInspector();
  const location = useLocation();
  const reduceMotion = useReducedMotion();

  // Selecting an artifact on a narrow viewport opens the inspector drawer (§3.4).
  const selectionKey = selectedArtifact ? `${selectedArtifact.runId}/${selectedArtifact.id}` : null;
  useEffect(() => {
    if (!selectionKey || typeof window === "undefined" || !window.matchMedia) return;
    if (!window.matchMedia(LG_QUERY).matches) setInspectorDrawerOpen(true);
  }, [selectionKey]);

  useEffect(() => {
    setNavOpen(false);
    setInspectorDrawerOpen(false);
  }, [location.pathname]);

  // Drawers only exist below lg; close them if the viewport widens.
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mql = window.matchMedia(LG_QUERY);
    const onChange = () => {
      if (mql.matches) {
        setNavOpen(false);
        setInspectorDrawerOpen(false);
      }
    };
    mql.addEventListener?.("change", onChange);
    return () => mql.removeEventListener?.("change", onChange);
  }, []);

  return (
    <div className="min-h-screen">
      <SkipLink targetId="main" />

      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 border-r border-graphite-700 bg-graphite-950 lg:block">
        <SidebarContent />
      </aside>

      {inspectorOpen ? (
        <aside
          id="context-inspector"
          aria-label="Context inspector"
          className="fixed inset-y-0 right-0 z-30 hidden w-[300px] border-l border-graphite-700 bg-graphite-950 lg:block"
        >
          <ContextInspector />
        </aside>
      ) : null}

      <div className={cn("min-w-0 lg:pl-60", inspectorOpen && "lg:pr-[300px]")}>
        <ShellHeader
          inspectorOpen={inspectorOpen}
          onOpenNav={() => setNavOpen(true)}
          onOpenInspectorDrawer={() => setInspectorDrawerOpen(true)}
          onToggleInspector={toggleInspector}
        />

        {/* Drawers below lg. Radix returns focus to the opening button on close. */}
        <Drawer open={navOpen} onOpenChange={setNavOpen}>
          <DrawerContent side="left" title="Navigation" closeLabel="Close navigation">
            <SidebarContent inDrawer onNavigate={() => setNavOpen(false)} />
          </DrawerContent>
        </Drawer>
        <Drawer open={inspectorDrawerOpen} onOpenChange={setInspectorDrawerOpen}>
          <DrawerContent side="right" title="Context inspector" closeLabel="Close context inspector">
            <ContextInspector inDrawer />
          </DrawerContent>
        </Drawer>

        <DataModeBanner />

        <AnimatePresence mode="wait" initial={false}>
          <motion.main
            key={location.pathname}
            id="main"
            tabIndex={-1}
            initial={reduceMotion ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduceMotion ? undefined : { opacity: 0, y: -4 }}
            transition={reduceMotion ? { duration: 0 } : { duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            className="mx-auto w-full max-w-[1500px] px-4 py-6 focus:outline-none sm:px-6 lg:py-8"
          >
            {children}
          </motion.main>
        </AnimatePresence>
      </div>
    </div>
  );
}
