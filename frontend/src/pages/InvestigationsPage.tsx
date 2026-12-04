import {
  Activity,
  CheckCircle2,
  ClipboardCheck,
  Plus,
  Radar,
  RefreshCw,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useRuns } from "../hooks/useRuns";
import { RUN_STATUS_FILTERS } from "../lib/constants";
import { humanize } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { ComposeInvestigationDialog } from "../components/investigations/ComposeInvestigationDialog";
import { RunTable } from "../components/runs/RunTable";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { Input } from "../components/ui/Field";
import { Panel } from "../components/ui/Panel";
import { SkeletonTable } from "../components/ui/Skeleton";
import { Tabs } from "../components/ui/Tabs";

type StatusFilter = (typeof RUN_STATUS_FILTERS)[number];

export function InvestigationsPage() {
  const runs = useRuns(100);
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const [status, setStatus] = useState<StatusFilter>("all");
  const [query, setQuery] = useState("");

  const composeOpen = searchParams.get("compose") === "1";

  function setCompose(open: boolean) {
    const next = new URLSearchParams(searchParams);
    if (open) next.set("compose", "1");
    else next.delete("compose");
    setSearchParams(next, { replace: true });
  }

  const sorted = useMemo(() => {
    return [...(runs.data ?? [])].sort((a, b) =>
      (b.generated_at ?? "").localeCompare(a.generated_at ?? ""),
    );
  }, [runs.data]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return sorted.filter((run) => {
      if (status !== "all" && run.status !== status) return false;
      if (!needle) return true;
      return (
        run.run_id.toLowerCase().includes(needle) ||
        (run.verdict ?? "").toLowerCase().includes(needle) ||
        (run.run_mode ?? "").toLowerCase().includes(needle)
      );
    });
  }, [sorted, status, query]);

  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const run of sorted) map.set(run.status, (map.get(run.status) ?? 0) + 1);
    return map;
  }, [sorted]);

  const activeCount = sorted.filter((run) =>
    ["running", "queued", "awaiting_approval"].includes(run.status),
  ).length;
  const completedCount = counts.get("completed") ?? 0;
  const awaitingCount = counts.get("awaiting_approval") ?? 0;
  const failedCount = counts.get("failed") ?? 0;

  const tabs = RUN_STATUS_FILTERS.map((value) => ({
    value,
    label: value === "all" ? "All" : humanize(value),
    count: value === "all" ? sorted.length : (counts.get(value) ?? 0),
  }));

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        eyebrow="Investigations"
        title="Investigation queue"
        description="Every run keeps its incident text, specialist hypotheses, evidence ledger, patch decision and verification verdict. Open a record to attach to its event stream."
        actions={
          <>
            <Button size="sm" variant="secondary" onClick={runs.reload} loading={runs.loading}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button size="sm" variant="primary" onClick={() => setCompose(true)}>
              <Plus className="h-3.5 w-3.5" />
              New investigation
            </Button>
          </>
        }
        meta={
          <Badge tone="neutral" className="mono">
            {filtered.length} shown / {sorted.length} total
          </Badge>
        }
      />

      <Reveal delay={0.04} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <CommandStat
          label="Visible records"
          value={runs.loading && !runs.data ? "—" : sorted.length}
          detail="last 100 runs"
          icon={<Radar className="h-4 w-4" />}
          tone="steel"
          meter={completedCount}
          meterMax={Math.max(1, sorted.length)}
        />
        <CommandStat
          label="In flight"
          value={runs.loading && !runs.data ? "—" : activeCount}
          detail="queued · running · gate"
          icon={<Activity className="h-4 w-4" />}
          tone="brass"
          meter={activeCount}
          meterMax={Math.max(1, sorted.length)}
        />
        <CommandStat
          label="Completed"
          value={runs.loading && !runs.data ? "—" : completedCount}
          detail="finished runs"
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="sage"
          meter={completedCount}
          meterMax={Math.max(1, sorted.length)}
        />
        <CommandStat
          label="Operator gate"
          value={runs.loading && !runs.data ? "—" : awaitingCount}
          detail={`${failedCount} failed`}
          icon={<ClipboardCheck className="h-4 w-4" />}
          tone={awaitingCount > 0 ? "brass" : "neutral"}
          meter={awaitingCount}
          meterMax={Math.max(1, sorted.length)}
        />
      </Reveal>

      {runs.error ? (
        <ErrorState message={runs.error} onRetry={runs.reload} />
      ) : (
        <Reveal delay={0.07}>
        <Panel>
          <div className="flex flex-col gap-3 border-b border-graphite-700/60 p-3 lg:flex-row lg:items-center">
            <Tabs
              items={tabs}
              value={status}
              onChange={setStatus}
              ariaLabel="Filter investigations by status"
              className="border-0 bg-transparent p-0"
            />
            <div className="relative ml-auto w-full lg:w-72">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ivory-600" />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Filter by run, verdict or mode"
                className="h-8 pl-8 pr-8 text-xs"
                aria-label="Filter investigations"
              />
              {query ? (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-xs p-0.5 text-ivory-600 hover:text-ivory-200"
                  aria-label="Clear filter"
                >
                  <X className="h-3 w-3" />
                </button>
              ) : null}
            </div>
          </div>

          {runs.loading && !runs.data ? (
            <SkeletonTable rows={7} />
          ) : (
            <RunTable
              runs={filtered}
              basePath="/investigations"
              emptyTitle={query || status !== "all" ? "No matching investigations" : "No investigations yet"}
              emptyDescription={
                query || status !== "all"
                  ? "Adjust the status filter or clear the search to see more records."
                  : "Submit an incident to start the first investigation."
              }
            />
          )}

          <div className="flex flex-wrap items-center gap-2 border-t border-graphite-700/60 px-4 py-2.5 text-2xs text-ivory-600">
            <SlidersHorizontal className="h-3 w-3" />
            <span>Filtering is client-side over the most recent 100 run summaries.</span>
            <span className="ml-auto mono">{runs.data ? `${runs.data.length} records` : ""}</span>
          </div>
        </Panel>
        </Reveal>
      )}

      <ComposeInvestigationDialog
        open={composeOpen}
        onOpenChange={setCompose}
        onCreated={(snapshot) => {
          setCompose(false);
          navigate(`/investigations/${encodeURIComponent(snapshot.run_id)}`);
        }}
      />
    </CommandPage>
  );
}
