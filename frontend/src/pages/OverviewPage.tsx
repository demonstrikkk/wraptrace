import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  ClipboardCheck,
  Database,
  FlaskConical,
  GitPullRequest,
  Plus,
  RefreshCw,
  ShieldCheck,
  Timer,
  TriangleAlert,
} from "lucide-react";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useDataMode } from "../data/DataModeProvider";
import { useRun } from "../hooks/useRun";
import { useRuns } from "../hooks/useRuns";
import {
  formatDateTime,
  formatDuration,
  formatNumber,
  humanize,
  timeAgo,
} from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { RunTable } from "../components/runs/RunTable";
import { WorkflowRail } from "../components/investigation/WorkflowRail";
import { InvestigationTimeline } from "../components/investigation/InvestigationTimeline";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, MeterRow, Reveal, SpotlightCard } from "../components/ui/CommandKit";
import { DefinitionList } from "../components/ui/DefinitionList";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { Skeleton, SkeletonRows } from "../components/ui/Skeleton";
import {
  ConsensusBadge,
  ModeBadge,
  SeverityBadge,
  VerdictBadge,
} from "../components/ui/StatusBadge";

export function OverviewPage() {
  const { isDemo, health } = useDataMode();
  const runs = useRuns(100);

  const sorted = useMemo(() => {
    return [...(runs.data ?? [])].sort((a, b) =>
      (b.generated_at ?? "").localeCompare(a.generated_at ?? ""),
    );
  }, [runs.data]);

  const awaiting = sorted.filter((run) => run.status === "awaiting_approval");
  const active = sorted.filter(
    (run) => run.status === "running" || run.status === "queued" || run.status === "awaiting_approval",
  );
  const completed = sorted.filter((run) => run.status === "completed");
  const passes = sorted.filter((run) => run.verdict === "PASS");
  const uncertain = sorted.filter(
    (run) => run.verdict === "INCONCLUSIVE" || run.verdict === "REJECT",
  );
  const latestCompleted = completed[0];

  const latest = useRun(latestCompleted?.run_id);
  const report = latest.snapshot?.final_report ?? null;

  const evidenceByWeight = useMemo(() => {
    const counts = new Map<number, number>();
    for (const item of report?.evidence ?? []) {
      counts.set(item.weight, (counts.get(item.weight) ?? 0) + 1);
    }
    return [3, 2, 1, 0].map((weight) => ({ weight, count: counts.get(weight) ?? 0 }));
  }, [report]);

  const maxEvidenceWeight = Math.max(1, ...evidenceByWeight.map((item) => item.count));
  const hasError = Boolean(runs.error);

  return (
    <CommandPage className="space-y-6">
      <PageHeader
        eyebrow="Operations overview"
        title="Incident intelligence at a glance"
        description="Trace throughput, GPU and validation incidents through a bounded multi-agent investigation. Every verdict is tied to an evidence ledger; patches are applied only in an isolated copy and promoted only after verification and explicit operator approval."
        actions={
          <>
            <Button size="sm" variant="secondary" onClick={runs.reload} loading={runs.loading}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button asChild size="sm" variant="primary">
              <Link to="/investigations?compose=1">
                <Plus className="h-3.5 w-3.5" />
                New investigation
              </Link>
            </Button>
          </>
        }
        meta={
          <>
            <Badge tone={isDemo ? "brass" : "sage"} dot>
              {isDemo ? "Demo dataset" : "Live API"}
            </Badge>
            {health ? <ModeBadge mode={health.modes.run_mode} /> : null}
            <span className="text-2xs text-ivory-600">
              {sorted.length} investigations in the visible window
            </span>
          </>
        }
      />

      {hasError ? (
        <ErrorState message={runs.error ?? "Unknown error"} onRetry={runs.reload} />
      ) : null}

      <Reveal delay={0.03}>
        <SpotlightCard className="panel command-scan overflow-hidden">
          <div className="relative flex flex-col gap-4 p-4 lg:flex-row lg:items-center">
            <div className="flex items-center gap-3">
              <span className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-sm border border-brass-500/30 bg-brass-500/[0.08] text-brass-200">
                <Activity className="h-4 w-4" />
                <span className="absolute -right-0.5 -top-0.5 h-1.5 w-1.5 animate-pulse-soft rounded-full bg-sage-300" />
              </span>
              <div>
                <div className="label-caps">Command status</div>
                <div className="mt-0.5 text-sm font-medium text-ivory-100">
                  {active.length > 0
                    ? `${active.length} investigation${active.length === 1 ? "" : "s"} in flight`
                    : "No active investigations"}
                </div>
                <div className="mt-0.5 text-[11px] text-ivory-600">
                  {awaiting.length > 0
                    ? `${awaiting.length} waiting at the human gate`
                    : "Human gate clear"}
                </div>
              </div>
            </div>
            <div className="grid flex-1 grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                ["In flight", active.length],
                ["Awaiting", awaiting.length],
                ["Verified", passes.length],
                ["Review", uncertain.length],
              ].map(([label, value]) => (
                <div
                  key={label}
                  className="rounded-sm border border-graphite-700/60 bg-graphite-950/40 px-2.5 py-2"
                >
                  <div className="text-[9px] uppercase tracking-[0.12em] text-ivory-600">
                    {label}
                  </div>
                  <div className="mono mt-1 text-lg text-ivory-100">{value}</div>
                </div>
              ))}
            </div>
            <Button asChild size="sm" variant="outline" className="shrink-0">
              <Link to="/chat">
                Open conversation
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        </SpotlightCard>
      </Reveal>

      <Reveal delay={0.06} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <CommandStat
          label="Investigations"
          value={runs.loading && !runs.data ? "—" : formatNumber(sorted.length)}
          detail="in window"
          icon={<FlaskConical className="h-4 w-4" />}
          tone="steel"
          meter={completed.length}
          meterMax={Math.max(1, sorted.length)}
        />
        <CommandStat
          label="Awaiting approval"
          value={runs.loading && !runs.data ? "—" : formatNumber(awaiting.length)}
          detail={awaiting.length === 1 ? "operator gate" : "operator gates"}
          icon={<ClipboardCheck className="h-4 w-4" />}
          tone={awaiting.length > 0 ? "brass" : "neutral"}
          meter={awaiting.length}
          meterMax={Math.max(1, sorted.length)}
        />
        <CommandStat
          label="Verified fixes"
          value={runs.loading && !runs.data ? "—" : formatNumber(passes.length)}
          detail="PASS verdicts"
          icon={<ShieldCheck className="h-4 w-4" />}
          tone={passes.length > 0 ? "sage" : "neutral"}
          meter={passes.length}
          meterMax={Math.max(1, sorted.length)}
        />
        <CommandStat
          label="Needs review"
          value={runs.loading && !runs.data ? "—" : formatNumber(uncertain.length)}
          detail="rejected or inconclusive"
          icon={<TriangleAlert className="h-4 w-4" />}
          tone={uncertain.length > 0 ? "rust" : "neutral"}
          meter={uncertain.length}
          meterMax={Math.max(1, sorted.length)}
        />
      </Reveal>

      <Reveal delay={0.09} className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Panel>
            <PanelHeader
              title="Latest completed investigation"
              eyebrow={report ? latest.snapshot?.run_id : "No report yet"}
              description="The most recent report produced by the backend, including its diagnosis and verification verdict."
              icon={<FlaskConical className="h-4 w-4" />}
              actions={
                latestCompleted ? (
                  <Button asChild size="sm" variant="outline">
                    <Link to={`/investigations/${encodeURIComponent(latestCompleted.run_id)}`}>
                      Open workspace
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                  </Button>
                ) : null
              }
            />
            {latest.loading ? (
              <div className="space-y-4 p-4">
                <Skeleton className="h-3 w-2/3" />
                <SkeletonRows rows={3} />
              </div>
            ) : latest.error ? (
              <div className="p-4">
                <Callout tone="danger">{latest.error}</Callout>
              </div>
            ) : !report ? (
              <EmptyState
                icon={<Database className="h-5 w-5" />}
                title="No completed report"
                description="Start an investigation to populate the report workspace. Active runs appear below with a live event stream."
                action={
                  <Button asChild size="sm" variant="secondary">
                    <Link to="/investigations?compose=1">Start an investigation</Link>
                  </Button>
                }
              />
            ) : (
              <div className="space-y-4 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <VerdictBadge verdict={(report.verification as { status?: string }).status} />
                  <ModeBadge mode={report.run_mode} />
                  <ConsensusBadge status={report.diagnosis.consensus_status} />
                  <SeverityBadge severity={report.incident.severity} />
                  <Badge tone="neutral">{humanize(report.incident.type ?? "unclassified")}</Badge>
                  <span className="ml-auto text-2xs text-ivory-600" title={formatDateTime(report.generated_at)}>
                    {timeAgo(report.generated_at)}
                  </span>
                </div>

                <p className="max-w-3xl text-sm leading-relaxed text-ivory-200">
                  {report.diagnosis.agreed_diagnosis ??
                    report.diagnosis.rationale ??
                    "The report does not contain an agreed diagnosis."}
                </p>

                <div className="grid gap-3 lg:grid-cols-3">
                  <div className="rounded-sm border border-graphite-700/60 bg-graphite-925/50 p-3">
                    <div className="label-caps">Verification</div>
                    <div className="mt-1.5 flex items-baseline gap-2">
                      <VerdictBadge verdict={(report.verification as { status?: string }).status} />
                      <span className="text-[11px] text-ivory-600">
                        {Array.isArray((report.verification as { gates?: unknown[] }).gates)
                          ? `${(report.verification as { gates: unknown[] }).gates.length} gates`
                          : "not run"}
                      </span>
                    </div>
                    <p className="mt-2 line-clamp-3 text-[11px] leading-relaxed text-ivory-500">
                      {(report.verification as { reason?: string }).reason ?? "No verification reason recorded."}
                    </p>
                  </div>
                  <div className="rounded-sm border border-graphite-700/60 bg-graphite-925/50 p-3">
                    <div className="label-caps">Evidence ledger</div>
                    <div className="mt-1.5 mono text-lg text-ivory-100">
                      {report.evidence.length}
                      <span className="ml-1 text-[11px] font-normal text-ivory-600">items</span>
                    </div>
                    <div className="mt-2 space-y-2">
                      {evidenceByWeight.map(({ weight, count }) => (
                        <MeterRow
                          key={weight}
                          label={<span className="mono text-[10px] text-ivory-600">W{weight}</span>}
                          value={count}
                          max={maxEvidenceWeight}
                          tone="brass"
                          detail={count}
                        />
                      ))}
                    </div>
                  </div>
                  <div className="rounded-sm border border-graphite-700/60 bg-graphite-925/50 p-3">
                    <div className="label-caps">Patch state</div>
                    <div className="mt-1.5 flex items-center gap-2">
                      <GitPullRequest className="h-4 w-4 text-ivory-500" />
                      <span className="text-xs text-ivory-200">
                        {report.patch.proposed
                          ? report.patch.promoted
                            ? "Promoted to repository"
                            : humanize(
                                report.patch.lifecycle_state ??
                                  report.patch.approval ??
                                  "proposed",
                              )
                          : "No patch proposed"}
                      </span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1">
                      {report.patch.changed_existing_files.slice(0, 4).map((file) => (
                        <span
                          key={file}
                          className="mono rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[10px] text-ivory-500"
                        >
                          {file}
                        </span>
                      ))}
                      {report.patch.changed_existing_files.length === 0 ? (
                        <span className="text-[11px] text-ivory-600">
                          The evidence did not justify a source change.
                        </span>
                      ) : null}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 border-t border-graphite-700/60 pt-3">
                  <Button asChild size="sm" variant="secondary">
                    <Link to={`/investigations/${encodeURIComponent(report.run_id)}`}>
                      Open workspace
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </Button>
                  {report.patch.proposed ? (
                    <Button asChild size="sm" variant="outline">
                      <Link to={`/patches/${encodeURIComponent(report.run_id)}`}>
                        Review patch
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </Link>
                    </Button>
                  ) : null}
                  <Button asChild size="sm" variant="ghost">
                    <Link to={`/verification/${encodeURIComponent(report.run_id)}`}>
                      Verification detail
                    </Link>
                  </Button>
                  <span className="ml-auto mono text-[11px] text-ivory-600">
                    {report.metrics.metrics.elapsed_s
                      ? `elapsed ${formatDuration(report.metrics.metrics.elapsed_s)}`
                      : ""}
                  </span>
                </div>
              </div>
            )}
          </Panel>

          <Panel>
            <PanelHeader
              title="Recent investigations"
              description="Newest records first. Open a row for the full workspace, evidence ledger and live stream."
              icon={<Timer className="h-4 w-4" />}
              actions={
                <Button asChild size="xs" variant="ghost">
                  <Link to="/investigations">
                    View all
                    <ArrowRight className="h-3 w-3" />
                  </Link>
                </Button>
              }
            />
            {runs.loading && !runs.data ? (
              <div className="p-4">
                <SkeletonRows rows={5} />
              </div>
            ) : (
              <RunTable
                runs={sorted.slice(0, 6)}
                basePath="/investigations"
                compact
                emptyDescription="No investigations have been recorded yet."
              />
            )}
          </Panel>
        </div>

        <div className="space-y-4">
          <Panel>
            <PanelHeader
              title="Active queue"
              eyebrow={`${active.length} active`}
              description="Runs that are queued, running or waiting on the human approval gate."
              icon={<ClipboardCheck className="h-4 w-4" />}
            />
            {active.length === 0 ? (
              <EmptyState
                title="Nothing in flight"
                description="There are no queued, running or awaiting-approval investigations."
                className="py-8"
              />
            ) : (
              <ul className="divide-y divide-graphite-700/50">
                {active.slice(0, 6).map((run) => (
                  <li key={run.run_id}>
                    <Link
                      to={`/investigations/${encodeURIComponent(run.run_id)}`}
                      className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-graphite-850/50"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="mono truncate text-xs text-ivory-200">{run.run_id}</div>
                        <div className="mt-1 flex items-center gap-2">
                          <ModeBadge mode={run.run_mode} />
                          <span className="text-[10px] text-ivory-600">
                            {timeAgo(run.generated_at)}
                          </span>
                        </div>
                      </div>
                      <ArrowUpRight className="h-3.5 w-3.5 text-ivory-600" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel>
            <PanelHeader
              title="Pipeline activity"
              eyebrow={latest.snapshot?.run_id ?? "No run selected"}
              description="Stage completion is derived from real emitted graph nodes, not simulated progress."
              icon={<FlaskConical className="h-4 w-4" />}
            />
            <div className="p-4">
              <WorkflowRail
                events={latest.events}
                status={latest.snapshot?.status ?? "completed"}
              />
            </div>
          </Panel>

          <Panel>
            <PanelHeader
              title="System posture"
              description="Connection state, execution layers and safety guards reported by the API."
              icon={<ShieldCheck className="h-4 w-4" />}
            />
            <div className="space-y-4 p-4">
              {health ? (
                <DefinitionList
                  columns={2}
                  items={[
                    { term: "Run mode", value: humanize(health.modes.run_mode), mono: true },
                    { term: "Approval", value: health.approval_required ? "Required" : "Not required" },
                    { term: "SIE", value: humanize(health.modes.sie), mono: true },
                    { term: "LLM", value: humanize(health.modes.llm), mono: true },
                    { term: "Tools", value: humanize(health.modes.tools), mono: true },
                    { term: "Version", value: health.version, mono: true },
                  ]}
                />
              ) : (
                <SkeletonRows rows={3} />
              )}
              {health ? (
                <div className="space-y-1 border-t border-graphite-700/60 pt-3">
                  <div className="label-caps">Repository root</div>
                  <p className="mono break-all text-[11px] text-ivory-400">{health.repository_root}</p>
                  <div className="label-caps pt-2">Fixture root</div>
                  <p className="mono break-all text-[11px] text-ivory-400">{health.fixture_root}</p>
                </div>
              ) : null}
              {isDemo ? (
                <Callout tone="warning">
                  Demo mode is active. These records are generated by the real backend from bundled
                  fixtures, not live measurements.
                </Callout>
              ) : null}
            </div>
          </Panel>
        </div>
      </Reveal>

      {latest.snapshot && latest.events.length > 0 ? (
        <Reveal delay={0.12}>
        <Panel className="overflow-hidden">
          <PanelHeader
            title="Latest event stream"
            eyebrow={latest.snapshot.run_id}
            description="Backend-emitted investigation events. The workspace keeps this stream attached while a run is active."
            icon={<Timer className="h-4 w-4" />}
            actions={
              <Button asChild size="xs" variant="ghost">
                <Link to={`/investigations/${encodeURIComponent(latest.snapshot.run_id)}`}>
                  Open live workspace
                  <ArrowRight className="h-3 w-3" />
                </Link>
              </Button>
            }
          />
          <div className="h-72">
            <InvestigationTimeline
              runId={latest.snapshot.run_id}
              events={latest.events}
              stream={latest.stream}
              className="h-full"
            />
          </div>
        </Panel>
        </Reveal>
      ) : null}
    </CommandPage>
  );
}
