import { ArrowUpRight, ListChecks, MessageSquare, RefreshCw, Timer } from "lucide-react";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useDataMode } from "../data/DataModeProvider";
import { useRuns } from "../hooks/useRuns";
import type { RunSummary } from "../types/api";
import { formatDateTime, humanize, timeAgo } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { CollapsibleText } from "../components/ui/CollapsibleText";
import { CommandPage } from "../components/ui/CommandKit";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { Skeleton } from "../components/ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../components/ui/StatusBadge";

const RECENT_LIMIT = 10;

/** Known statuses in display order; any other status the backend returns follows alphabetically. */
const STATUS_ORDER = [
  "running",
  "queued",
  "awaiting_approval",
  "completed",
  "failed",
  "cancelled",
  "canceled",
];

/**
 * Last update time of a run summary. The summary has no `updated_at`; use the
 * newest timestamp the backend actually returned (finished > generated > created).
 */
function lastUpdated(run: RunSummary): string | null {
  const record = run as RunSummary & { updated_at?: string | null };
  return record.updated_at ?? run.finished_at ?? run.generated_at ?? run.created_at ?? null;
}

function sortKey(run: RunSummary): number {
  const value = lastUpdated(run);
  const time = value ? Date.parse(value) : Number.NaN;
  return Number.isNaN(time) ? Number.NEGATIVE_INFINITY : time;
}

function statusRank(status: string): number {
  const index = STATUS_ORDER.indexOf(status);
  return index === -1 ? STATUS_ORDER.length : index;
}

export function OverviewPage() {
  const { isDemo } = useDataMode();
  const runs = useRuns(100);
  const list = useMemo(() => runs.data ?? [], [runs.data]);
  const initialLoading = runs.loading && !runs.data;

  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const run of list) {
      const status = run.status || "unknown";
      map.set(status, (map.get(status) ?? 0) + 1);
    }
    return [...map.entries()].sort(
      ([a], [b]) => statusRank(a) - statusRank(b) || a.localeCompare(b),
    );
  }, [list]);

  const recent = useMemo(
    () => [...list].sort((a, b) => sortKey(b) - sortKey(a)).slice(0, RECENT_LIMIT),
    [list],
  );

  return (
    <CommandPage className="space-y-6">
      <PageHeader
        eyebrow="Overview"
        title="Runs"
        description="Run counts by status and the most recently updated runs. Open a run to continue its conversation."
        actions={
          <>
            <Button size="sm" variant="secondary" onClick={runs.reload} loading={runs.loading}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button asChild size="sm" variant="primary">
              <Link to="/chat">
                <MessageSquare className="h-3.5 w-3.5" />
                New conversation
              </Link>
            </Button>
          </>
        }
        meta={
          <Badge tone={isDemo ? "brass" : "sage"} dot>
            {isDemo ? "Demo dataset" : "Live API"}
          </Badge>
        }
      />

      {runs.error ? (
        <ErrorState
          title="Could not load runs"
          message={runs.error}
          onRetry={runs.reload}
        />
      ) : (
        <>
          <Panel>
            <PanelHeader
              title="Runs by status"
              description={
                initialLoading
                  ? undefined
                  : `${list.length} run${list.length === 1 ? "" : "s"} returned by the ${isDemo ? "demo client" : "API"}.`
              }
              icon={<ListChecks className="h-4 w-4" />}
            />
            {initialLoading ? (
              <div className="flex flex-wrap gap-2 p-4" aria-busy="true" aria-label="Loading run counts">
                {Array.from({ length: 4 }).map((_, index) => (
                  <Skeleton key={index} className="h-14 w-32" />
                ))}
              </div>
            ) : counts.length === 0 ? (
              <EmptyState
                title="No runs yet"
                description="Start a conversation to create the first run."
                className="py-8"
              />
            ) : (
              <ul className="flex flex-wrap gap-2 p-4">
                {counts.map(([status, count]) => (
                  <li
                    key={status}
                    className="min-w-[8rem] rounded-sm border border-graphite-700 bg-graphite-950 px-3 py-2"
                  >
                    <RunStatusBadge status={status} />
                    <div className="mono mt-1.5 text-lg text-ivory-100">{count}</div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel>
            <PanelHeader
              title="Recently updated"
              description={`Up to ${RECENT_LIMIT} runs, newest update first.`}
              icon={<Timer className="h-4 w-4" />}
              actions={
                <Button asChild size="xs" variant="ghost">
                  <Link to="/investigations">View all</Link>
                </Button>
              }
            />
            {initialLoading ? (
              <div className="divide-y divide-graphite-700" aria-busy="true" aria-label="Loading runs">
                {Array.from({ length: 5 }).map((_, index) => (
                  <div key={index} className="flex items-center gap-4 px-4 py-3.5">
                    <Skeleton className="h-3.5 w-28" />
                    <Skeleton className="h-3.5 w-20" />
                    <Skeleton className="ml-auto h-3.5 w-16" />
                  </div>
                ))}
              </div>
            ) : recent.length === 0 ? (
              <EmptyState
                title="No runs to show"
                description="Runs appear here once the backend records them."
                className="py-8"
              />
            ) : (
              <ul className="divide-y divide-graphite-700">
                {recent.map((run) => (
                  <RecentRunRow key={run.run_id} run={run} />
                ))}
              </ul>
            )}
          </Panel>
        </>
      )}
    </CommandPage>
  );
}

function RecentRunRow({ run }: { run: RunSummary }) {
  const updated = lastUpdated(run);
  const incident = run.incident_text?.trim();
  const href = `/chat/${encodeURIComponent(run.run_id)}`;

  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:gap-4">
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Link
            to={href}
            className="mono max-w-full truncate text-xs text-ivory-100 hover:text-brass-200"
            title={run.run_id}
          >
            {run.run_id}
          </Link>
          <RunStatusBadge status={run.status || "unknown"} />
          {run.verdict ? <VerdictBadge verdict={run.verdict} /> : null}
          <ModeBadge mode={run.run_mode ?? null} />
          {run.incident_type ? (
            <Badge tone="neutral">{humanize(run.incident_type)}</Badge>
          ) : null}
        </div>
        {incident ? (
          <CollapsibleText text={incident} maxChars={180} className="mt-1.5 text-[11px] leading-relaxed text-ivory-500" />
        ) : null}
      </div>
      <div className="flex shrink-0 items-center gap-3">
        {updated ? (
          <time
            dateTime={updated}
            title={formatDateTime(updated)}
            className="text-[11px] text-ivory-500"
          >
            {timeAgo(updated)}
          </time>
        ) : (
          <span className="text-[11px] text-ivory-600">not available</span>
        )}
        <Button asChild size="xs" variant="outline">
          <Link to={href} aria-label={`Open conversation for run ${run.run_id}`}>
            Open
            <ArrowUpRight className="h-3 w-3" />
          </Link>
        </Button>
      </div>
    </li>
  );
}
