import {
  BookOpen,
  Database,
  History,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useDataMode } from "../data/DataModeProvider";
import { useAsync } from "../hooks/useAsync";
import { useRun } from "../hooks/useRun";
import { useRuns } from "../hooks/useRuns";
import { humanize, timeAgo } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { HistoricalMatches } from "../components/report/HistoricalMatches";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { Input, Select } from "../components/ui/Field";
import { SkeletonRows } from "../components/ui/Skeleton";
import { ModeBadge, RunStatusBadge } from "../components/ui/StatusBadge";

export function HistoricalIntelligencePage() {
  const { isDemo, client } = useDataMode();
  const runs = useRuns(100);
  const corpus = useAsync((signal) => client.getHistoryIncidents(signal), [client]);
  const historyIncidents = corpus.data ?? [];
  const [selectedId, setSelectedId] = useState("");
  const [corpusQuery, setCorpusQuery] = useState("");

  const sorted = useMemo(() => {
    return [...(runs.data ?? [])].sort((a, b) =>
      (b.generated_at ?? "").localeCompare(a.generated_at ?? ""),
    );
  }, [runs.data]);

  useEffect(() => {
    if (sorted.length === 0) return;
    if (selectedId && sorted.some((run) => run.run_id === selectedId)) return;
    const preferred = sorted.find((run) => run.status === "completed") ?? sorted[0];
    if (preferred) setSelectedId(preferred.run_id);
  }, [sorted, selectedId]);

  const run = useRun(selectedId || undefined);
  const report = run.snapshot?.final_report ?? null;
  const historical = report?.historical_intelligence ?? null;

  const filteredCorpus = useMemo(() => {
    const needle = corpusQuery.trim().toLowerCase();
    if (!needle) return historyIncidents;
    return historyIncidents.filter((incident) => {
      const haystack = [
        incident.incident_id,
        incident.title,
        incident.summary,
        incident.root_cause,
        incident.fix,
        ...incident.tags,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [corpusQuery, historyIncidents]);

  const verifiedFixes = historical?.verified_fixes ?? [];
  const matches = historical?.matches ?? [];

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        eyebrow="Historical intelligence"
        title="Learn from prior incidents, without pretending"
        description="WarpTrace retrieves structurally similar incidents and verified fixes. Retrieval scores are shown as recorded; a historical fix is only called verified when its own evidence chain says so."
        actions={
          <Button size="sm" variant="secondary" onClick={runs.reload} loading={runs.loading}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        }
        meta={
          <>
            <Badge tone={isDemo ? "brass" : "sage"} dot>
              {isDemo ? "Bundled corpus" : "Live report data"}
            </Badge>
            {historical ? (
              <span className="text-2xs text-ivory-600">
                {matches.length} matches · {verifiedFixes.length} verified fixes
              </span>
            ) : null}
          </>
        }
      />

      {runs.error ? <ErrorState message={runs.error} onRetry={runs.reload} /> : null}

      <Panel>
        <div className="flex flex-col gap-3 border-b border-graphite-700/60 p-3 sm:flex-row sm:items-center">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-ivory-500" />
            <span className="label-caps">Investigation</span>
          </div>
          <Select
            value={selectedId}
            onChange={(event) => setSelectedId(event.target.value)}
            className="h-8 max-w-md text-xs"
            aria-label="Select investigation"
          >
            {sorted.length === 0 ? <option value="">No investigations</option> : null}
            {sorted.map((entry) => (
              <option key={entry.run_id} value={entry.run_id}>
                {entry.run_id} · {humanize(entry.status)}
                {entry.verdict ? ` · ${entry.verdict}` : ""}
              </option>
            ))}
          </Select>
          {run.snapshot ? (
            <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
              <RunStatusBadge status={run.snapshot.status} />
              <ModeBadge mode={run.snapshot.run_mode} />
              <span className="text-2xs text-ivory-600">
                {timeAgo(run.snapshot.finished_at ?? run.snapshot.created_at)}
              </span>
              <Button asChild size="xs" variant="ghost">
                <Link to={`/investigations/${encodeURIComponent(run.snapshot.run_id)}`}>
                  Open workspace
                </Link>
              </Button>
            </div>
          ) : null}
        </div>

        {run.loading && !run.snapshot ? (
          <div className="p-4">
            <SkeletonRows rows={8} />
          </div>
        ) : run.error ? (
          <div className="p-4">
            <Callout tone="danger">{run.error}</Callout>
          </div>
        ) : !run.snapshot ? (
          <EmptyState
            icon={<History className="h-5 w-5" />}
            title="Choose an investigation"
            description="Select a run with a report to inspect the historical incidents retrieved for it."
          />
        ) : !report ? (
          <EmptyState
            icon={<History className="h-5 w-5" />}
            title="No report available for this run"
            description="Historical retrieval is written into the final report. This run has not produced one yet."
            action={
              <Button asChild size="sm" variant="secondary">
                <Link to={`/investigations/${encodeURIComponent(run.snapshot.run_id)}`}>
                  Open the workspace
                </Link>
              </Button>
            }
          />
        ) : !historical ? (
          <EmptyState
            title="Historical intelligence not provided"
            description="The report does not include a historical intelligence section."
          />
        ) : (
          <div className="space-y-5 p-4">
            <Reveal delay={0.04} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <CommandStat
                label="Retrieved matches"
                value={matches.length}
                detail="semantic recall"
                icon={<Search className="h-4 w-4" />}
                tone="steel"
                meter={matches.length}
                meterMax={Math.max(1, matches.length, historical.structural.length)}
              />
              <CommandStat
                label="Verified fixes"
                value={verifiedFixes.length}
                detail="passed verification"
                icon={<ShieldCheck className="h-4 w-4" />}
                tone="sage"
                meter={verifiedFixes.length}
                meterMax={Math.max(1, matches.length)}
              />
              <CommandStat
                label="Structural matches"
                value={historical.structural.length}
                detail="graph proximity"
                icon={<History className="h-4 w-4" />}
                tone="brass"
                meter={historical.structural.length}
                meterMax={Math.max(1, matches.length, historical.structural.length)}
              />
              <CommandStat
                label="Writeback"
                value={historical.writeback ? "Recorded" : "Not recorded"}
                detail="memory ledger"
                icon={<Database className="h-4 w-4" />}
                tone={historical.writeback ? "sage" : "neutral"}
              />
            </Reveal>

            <div>
              <div className="mb-2 flex items-center gap-2">
                <span className="label-caps">Cross-incident matches</span>
                <Badge tone="neutral">{matches.length}</Badge>
              </div>
              <HistoricalMatches matches={matches} />
            </div>

            {verifiedFixes.length > 0 ? (
              <div>
                <div className="mb-2 flex items-center gap-2">
                  <ShieldCheck className="h-3.5 w-3.5 text-sage-300" />
                  <span className="label-caps">Previously verified fixes</span>
                  <Badge tone="sage">{verifiedFixes.length}</Badge>
                </div>
                <div className="grid gap-2 md:grid-cols-2">
                  {verifiedFixes.map((fix) => (
                    <div
                      key={fix.incident_id}
                      className="rounded-sm border border-sage-500/20 bg-sage-500/[0.04] p-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={fix.fix_verified ? "sage" : "neutral"} dot>
                          {fix.fix_verified ? "Verified" : "Unverified"}
                        </Badge>
                        <span className="mono text-[10px] text-ivory-500">{fix.incident_id}</span>
                        {typeof fix.score === "number" ? (
                          <span className="mono ml-auto text-[10px] text-ivory-500">
                            score {fix.score.toFixed(2)}
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-1.5 text-xs font-medium text-ivory-200">
                        {fix.title ?? fix.incident_id}
                      </p>
                      {fix.fix ? (
                        <p className="mt-1 text-[11px] leading-relaxed text-ivory-500">
                          {fix.fix}
                        </p>
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {matches.length === 0 ? (
              <Callout tone="info" title="No prior incidents cleared retrieval">
                The historical layer returned no matches for this incident. The report continues with
                the current evidence only; it does not invent a precedent.
              </Callout>
            ) : null}
          </div>
        )}
      </Panel>

      {historyIncidents.length > 0 ? (
        <Panel>
          <PanelHeader
            title="Historical incident corpus"
            description="The incident corpus returned by the history API. It is the checked-in fixture corpus shipped with this deployment, not a live database of every run."
            icon={<Database className="h-4 w-4" />}
            actions={
              <div className="relative w-56">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ivory-600" />
                <Input
                  value={corpusQuery}
                  onChange={(event) => setCorpusQuery(event.target.value)}
                  placeholder="Search corpus"
                  className="h-8 pl-8 text-xs"
                  aria-label="Search incident corpus"
                />
              </div>
            }
          />
          {filteredCorpus.length === 0 ? (
            <EmptyState
              icon={<BookOpen className="h-5 w-5" />}
              title="No corpus entries match"
              description="Try a different term such as a metric, tag or incident title."
            />
          ) : (
            <div className="divide-y divide-graphite-700/50">
              {filteredCorpus.map((incident) => (
                <div key={incident.incident_id} className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="mono text-[10px] text-ivory-500">
                      {incident.incident_id}
                    </span>
                    <span className="text-xs font-medium text-ivory-200">{incident.title}</span>
                    <Badge tone={incident.fix_verified ? "sage" : "neutral"} dot>
                      {incident.fix_verified ? "Fix verified" : "Fix unverified"}
                    </Badge>
                    <div className="ml-auto flex flex-wrap gap-1">
                      {incident.tags.slice(0, 4).map((tag) => (
                        <span
                          key={tag}
                          className="rounded-xs border border-graphite-700 px-1.5 py-0.5 text-[10px] text-ivory-500"
                        >
                          {tag}
                        </span>
                      ))}
                    </div>
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-ivory-500">
                    {incident.summary}
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-ivory-600">
                    <span className="text-ivory-500">Fix:</span> {incident.fix}
                  </p>
                </div>
              ))}
            </div>
          )}
        </Panel>
      ) : null}
    </CommandPage>
  );
}
