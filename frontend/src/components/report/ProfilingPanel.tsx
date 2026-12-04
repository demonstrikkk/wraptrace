import { ExternalLink, Gauge, RefreshCw } from "lucide-react";
import { formatDateTime, formatNumber, humanize } from "../../lib/utils";
import type {
  ProfileComparison,
  ProfileMetricComparison,
  RunProfile,
  RunProfilesResponse,
} from "../../types/profiles";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { DefinitionList } from "../ui/DefinitionList";
import { EmptyState } from "../ui/Panel";
import { SkeletonRows } from "../ui/Skeleton";

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function metricValue(value: number | null): string {
  return value === null ? "—" : formatNumber(value, 2);
}

function metricChange(metric: ProfileMetricComparison): string {
  const ratio = metric.improvement_pct ?? metric.change_pct;
  if (typeof ratio === "number" && Number.isFinite(ratio)) {
    const pct = ratio * 100;
    return `${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%`;
  }
  const percent = metric.delta_pct;
  if (typeof percent !== "number" || !Number.isFinite(percent)) return "—";
  return `${percent >= 0 ? "+" : ""}${percent.toFixed(1)}%`;
}

function metricImprovement(metric: ProfileMetricComparison): string {
  const before = metric.before ?? metric.current ?? null;
  const after = metric.after ?? metric.patched ?? null;
  if (before === null || after === null) return "No comparison";
  const improved = metric.improved;
  if (improved === true) return "Improved";
  if (improved === false) return "Regressed";
  return after === before ? "Unchanged" : "Changed";
}

function toneForStatus(status: string) {
  if (status === "ok") return "sage" as const;
  if (status === "unavailable" || status === "disabled") return "brass" as const;
  return "neutral" as const;
}

function ProfileMetrics({
  metrics,
}: {
  metrics: Record<string, unknown>;
}) {
  const entries = Object.entries(metrics).filter(([, value]) => value !== null && value !== undefined);
  if (entries.length === 0) {
    return <p className="text-[11px] text-ivory-600">No metrics recorded in this profile.</p>;
  }
  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {entries.map(([key, value]) => (
        <div
          key={key}
          className="rounded-sm border border-graphite-700/70 bg-graphite-950/40 px-2.5 py-2"
        >
          <div className="label-caps">{humanize(key)}</div>
          <div className="mono mt-1 text-sm text-ivory-100">
            {typeof value === "number" ? formatNumber(value, 2) : String(value)}
          </div>
        </div>
      ))}
    </div>
  );
}

function ComparisonView({ comparison }: { comparison: ProfileComparison }) {
  const metrics = Object.entries(comparison.metrics ?? {});
  return (
    <div className="space-y-3">
      {comparison.speedup_x !== null && comparison.speedup_x !== undefined ? (
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="steel" mono>
            {comparison.speedup_x.toFixed(2)}x throughput
          </Badge>
          {comparison.correctness ? (
            <Badge tone="neutral" mono>
              correctness {String(comparison.correctness.current)} →{" "}
              {String(comparison.correctness.patched)}
            </Badge>
          ) : null}
          {comparison.sources ? (
            <span className="text-2xs text-ivory-600">
              {comparison.sources.current} → {comparison.sources.patched}
            </span>
          ) : null}
        </div>
      ) : null}

      {comparison.highlights && comparison.highlights.length > 0 ? (
        <ul className="space-y-1.5 rounded-sm border border-brass-500/20 bg-brass-500/[0.04] p-3">
          {comparison.highlights.map((highlight, index) => (
            <li key={index} className="flex gap-2 text-[11px] leading-relaxed text-ivory-300">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-brass-400/70" />
              <span>{highlight}</span>
            </li>
          ))}
        </ul>
      ) : null}

      {metrics.length > 0 ? (
        <div className="overflow-x-auto rounded-sm border border-graphite-700/70">
          <table className="w-full min-w-[34rem] text-left text-[11px]">
            <thead className="bg-graphite-925/80 text-2xs uppercase tracking-[0.1em] text-ivory-600">
              <tr>
                <th className="px-3 py-2 font-medium">Metric</th>
                <th className="px-3 py-2 font-medium">Current</th>
                <th className="px-3 py-2 font-medium">Patched</th>
                <th className="px-3 py-2 font-medium">Change</th>
                <th className="px-3 py-2 font-medium">Direction</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-graphite-700/50 text-ivory-300">
              {metrics.map(([key, metric]) => (
                <tr key={key}>
                  <td className="px-3 py-2">{humanize(key)}</td>
                  <td className="mono px-3 py-2">
                    {metricValue(asNumber(metric.before ?? metric.current))}
                  </td>
                  <td className="mono px-3 py-2">
                    {metricValue(asNumber(metric.after ?? metric.patched))}
                  </td>
                  <td className="mono px-3 py-2">{metricChange(metric)}</td>
                  <td className="px-3 py-2">{metricImprovement(metric)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {comparison.nsys || comparison.ncu ? (
        <div className="grid gap-2 sm:grid-cols-2">
          {comparison.nsys ? (
            <div className="rounded-sm border border-graphite-700/70 px-3 py-2">
              <div className="label-caps mb-1">Nsight Systems</div>
              <p className="text-[11px] text-ivory-400">
                {comparison.nsys.before_status ?? "unavailable"} →{" "}
                {comparison.nsys.after_status ?? "unavailable"}
              </p>
            </div>
          ) : null}
          {comparison.ncu ? (
            <div className="rounded-sm border border-graphite-700/70 px-3 py-2">
              <div className="label-caps mb-1">Nsight Compute</div>
              <p className="text-[11px] text-ivory-400">
                {comparison.ncu.before_status ?? "unavailable"} →{" "}
                {comparison.ncu.after_status ?? "unavailable"}
              </p>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function ProfileCard({
  profile,
  artifactHref,
}: {
  profile: RunProfile;
  artifactHref: (path: string) => string | null;
}) {
  const nsysHref = profile.nsys_artifact_path
    ? artifactHref(profile.nsys_artifact_path)
    : null;
  const ncuHref = profile.ncu_artifact_path
    ? artifactHref(profile.ncu_artifact_path)
    : null;
  return (
    <div className="rounded-sm border border-graphite-700/70 bg-graphite-925/40 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={profile.phase === "patched" ? "sage" : "steel"} mono>
          {profile.phase}
        </Badge>
        <Badge tone={profile.source_mode === "live" ? "sage" : "brass"}>
          {profile.source_mode}
        </Badge>
        <span className="mono text-[10px] text-ivory-600">{profile.profile_id}</span>
        <span className="ml-auto text-2xs text-ivory-600">
          {formatDateTime(profile.created_at)}
        </span>
      </div>
      <div className="mt-2">
        <DefinitionList
          columns={2}
          items={[
            { term: "Target SHA", value: profile.target_sha ?? "—", mono: true },
            { term: "Command", value: profile.command ?? "—", mono: true },
            { term: "nsys", value: profile.nsys_status, mono: true },
            { term: "ncu", value: profile.ncu_status, mono: true },
          ]}
        />
      </div>
      <div className="mt-3">
        <div className="label-caps mb-1.5">Metrics</div>
        <ProfileMetrics metrics={profile.metrics} />
      </div>
      {nsysHref || ncuHref ? (
        <div className="mt-2 flex flex-wrap gap-3">
          {nsysHref ? (
            <a
              href={nsysHref}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[10px] text-brass-200 hover:text-brass-100"
            >
              nsys artifact <ExternalLink className="h-2.5 w-2.5" />
            </a>
          ) : null}
          {ncuHref ? (
            <a
              href={ncuHref}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[10px] text-brass-200 hover:text-brass-100"
            >
              ncu artifact <ExternalLink className="h-2.5 w-2.5" />
            </a>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function ProfilingPanel({
  data,
  loading,
  error,
  onReload,
  artifactHref,
}: {
  data: RunProfilesResponse | null;
  loading: boolean;
  error: string | null;
  onReload: () => void;
  artifactHref: (path: string) => string | null;
}) {
  if (loading && !data) {
    return (
      <div className="rounded-sm border border-graphite-700/70 p-3">
        <SkeletonRows rows={5} />
      </div>
    );
  }

  if (error) {
    return (
      <Callout tone="danger" title="Profiling unavailable">
        <div className="flex flex-wrap items-center gap-2">
          <span>{error}</span>
          <Button size="xs" variant="outline" onClick={onReload}>
            <RefreshCw className="h-3 w-3" />
            Retry
          </Button>
        </div>
      </Callout>
    );
  }

  if (!data) {
    return (
      <EmptyState
        icon={<Gauge className="h-5 w-5" />}
        title="No profiling data"
        description="The backend did not return a profiling record for this run."
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={toneForStatus(data.status)} dot>
          {humanize(data.status)}
        </Badge>
        <Badge tone={data.enabled ? "sage" : "neutral"} mono>
          profiling {data.enabled ? "enabled" : "disabled"}
        </Badge>
        <span className="text-2xs text-ivory-600">
          {data.profiles.length} profile{data.profiles.length === 1 ? "" : "s"}
        </span>
        <Button className="ml-auto" size="xs" variant="ghost" onClick={onReload}>
          <RefreshCw className="h-3 w-3" />
          Refresh
        </Button>
      </div>

      {data.reason ? (
        <Callout tone={data.status === "unavailable" ? "danger" : "warning"}>
          {data.reason}
        </Callout>
      ) : null}

      {data.comparison_record ? (
        <div className="flex flex-wrap items-center gap-2 rounded-sm border border-graphite-700/70 bg-graphite-925/40 px-3 py-2">
          <span className="label-caps">Comparison record</span>
          {data.comparison_record.verdict ? (
            <Badge tone="neutral" mono>
              {data.comparison_record.verdict}
            </Badge>
          ) : null}
          <Badge tone={data.comparison_record.approved ? "sage" : "neutral"}>
            {data.comparison_record.approved ? "Approved" : "Not approved"}
          </Badge>
          <Badge tone={data.comparison_record.promoted_to_repo ? "sage" : "neutral"}>
            {data.comparison_record.promoted_to_repo ? "Promoted" : "Not promoted"}
          </Badge>
          {data.comparison_record.approver ? (
            <span className="text-[11px] text-ivory-500">
              by {data.comparison_record.approver}
            </span>
          ) : null}
        </div>
      ) : null}

      {data.comparison ? (
        <div>
          <div className="label-caps mb-2">Current vs patched</div>
          <ComparisonView comparison={data.comparison} />
        </div>
      ) : null}

      {data.profiles.length > 0 ? (
        <div className="space-y-2">
          <div className="label-caps">Recorded profiles</div>
          {data.profiles.map((profile) => (
            <ProfileCard
              key={`${profile.profile_id}-${profile.phase}`}
              profile={profile}
              artifactHref={artifactHref}
            />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={<Gauge className="h-5 w-5" />}
          title={data.status === "disabled" ? "Profiling is disabled" : "No profiles recorded"}
          description={
            data.status === "disabled"
              ? "Enable ENABLE_NSIGHT_PROFILING and run with the live tool layer to collect profiler evidence."
              : "This run has no current or patched profile in the profile database yet."
          }
          action={
            <Button size="xs" variant="outline" onClick={onReload}>
              <RefreshCw className="h-3 w-3" />
              Refresh
            </Button>
          }
        />
      )}
    </div>
  );
}
