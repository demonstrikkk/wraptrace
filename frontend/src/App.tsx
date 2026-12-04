import { lazy, Suspense, useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { SkeletonRows } from "./components/ui/Skeleton";
import { Spinner } from "./components/ui/Spinner";
import { useDataMode } from "./data/DataModeProvider";

const LandingPage = lazy(() =>
  import("./pages/LandingPage").then((module) => ({ default: module.LandingPage })),
);
const ChatWorkspacePage = lazy(() =>
  import("./pages/ChatWorkspacePage").then((module) => ({
    default: module.ChatWorkspacePage,
  })),
);
const OverviewPage = lazy(() =>
  import("./pages/OverviewPage").then((module) => ({ default: module.OverviewPage })),
);
const InvestigationsPage = lazy(() =>
  import("./pages/InvestigationsPage").then((module) => ({ default: module.InvestigationsPage })),
);
const InvestigationWorkspacePage = lazy(() =>
  import("./pages/InvestigationWorkspacePage").then((module) => ({
    default: module.InvestigationWorkspacePage,
  })),
);
const HistoricalIntelligencePage = lazy(() =>
  import("./pages/HistoricalIntelligencePage").then((module) => ({
    default: module.HistoricalIntelligencePage,
  })),
);
const PatchesPage = lazy(() =>
  import("./pages/PatchesPage").then((module) => ({ default: module.PatchesPage })),
);
const PatchDetailPage = lazy(() =>
  import("./pages/PatchDetailPage").then((module) => ({ default: module.PatchDetailPage })),
);
const VerificationPage = lazy(() =>
  import("./pages/VerificationPage").then((module) => ({ default: module.VerificationPage })),
);
const VerificationDetailPage = lazy(() =>
  import("./pages/VerificationDetailPage").then((module) => ({
    default: module.VerificationDetailPage,
  })),
);
const ToolsPage = lazy(() =>
  import("./pages/ToolsPage").then((module) => ({ default: module.ToolsPage })),
);
const NotFoundPage = lazy(() =>
  import("./pages/NotFoundPage").then((module) => ({ default: module.NotFoundPage })),
);

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [pathname]);
  return null;
}

function ProbingSplash() {
  return (
    <div className="flex min-h-[68vh] items-center justify-center">
      <div className="max-w-sm text-center">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full border border-graphite-700 bg-graphite-900">
          <Spinner className="h-4 w-4 border-brass-500/30 border-t-brass-400" />
        </div>
        <h1 className="mt-5 text-lg font-medium text-ivory-50">Connecting to WarpTrace</h1>
        <p className="mt-2 text-sm leading-relaxed text-ivory-500">
          Checking the live API before loading any investigation data.
        </p>
        <p className="mono mt-4 rounded-xs border border-graphite-800 bg-graphite-950 px-3 py-2 text-[11px] text-ivory-600">
          GET /api/health · 4s timeout
        </p>
      </div>
    </div>
  );
}

function RouteFallback() {
  return (
    <div className="panel p-6">
      <div className="mono text-[11px] uppercase tracking-[0.16em] text-ivory-600">
        Loading workspace
      </div>
      <SkeletonRows rows={7} className="mt-5" />
    </div>
  );
}

function LandingFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-graphite-950">
      <Spinner className="h-5 w-5 border-brass-500/30 border-t-brass-400" />
    </div>
  );
}

export default function App() {
  const { mode } = useDataMode();
  const { pathname } = useLocation();
  const isChat = pathname === "/" || pathname === "/chat" || pathname.startsWith("/chat/");

  if (pathname === "/landing") {
    return (
      <>
        <ScrollToTop />
        <Suspense fallback={<LandingFallback />}>
          <LandingPage />
        </Suspense>
      </>
    );
  }

  if (isChat) {
    return (
      <>
        <ScrollToTop />
        <Suspense fallback={<LandingFallback />}>
          <Routes>
            <Route path="/" element={<ChatWorkspacePage />} />
            <Route path="/chat" element={<ChatWorkspacePage />} />
            <Route path="/chat/:runId" element={<ChatWorkspacePage />} />
          </Routes>
        </Suspense>
      </>
    );
  }

  return (
    <AppShell>
      {mode === "probing" ? (
        <ProbingSplash />
      ) : (
        <Suspense fallback={<RouteFallback />}>
          <ScrollToTop />
          <Routes>
            <Route path="/overview" element={<OverviewPage />} />
            <Route path="/investigations" element={<InvestigationsPage />} />
            <Route path="/investigations/:runId" element={<InvestigationWorkspacePage />} />
            <Route path="/history" element={<HistoricalIntelligencePage />} />
            <Route path="/patches" element={<PatchesPage />} />
            <Route path="/patches/:runId" element={<PatchDetailPage />} />
            <Route path="/verification" element={<VerificationPage />} />
            <Route path="/verification/:runId" element={<VerificationDetailPage />} />
            <Route path="/tools" element={<ToolsPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </Suspense>
      )}
    </AppShell>
  );
}
