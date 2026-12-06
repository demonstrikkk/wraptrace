import { ChevronRight, ExternalLink, FileText, ScrollText } from "lucide-react";
import type { LogGroup, LogIntelligence } from "../../types/report";
import { useDataMode } from "../../data/DataModeProvider";
import {
  cn,
  formatCompact,
  formatNumber,
  stringifyValue,
  type Tone,
} from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { Callout } from "../ui/Callout";
import { DefinitionList } from "../ui/DefinitionList";
import { EmptyState } from "../ui/Panel";

function levelTone(level: string): Tone {
  switch (level.toUpperCase()) {
    case "ERROR":
    case "CRITICAL":
    case "FATAL":
      return "rust";
    case "WARNING":
    case "WARN":
      return "brass";
    case "INFO":
      return "steel";
    default:
      return "neutral";
  }
}

function GroupRow({ group }: { group: LogGroup }) {
  return (
    <li className="bg-graphite-925">
      <details className="group">
        <summary className="flex cursor-pointer list-none items-start gap-2.5 px-3 py-2.5 hover:bg-graphite-850">
          <ChevronRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ivory-600 transition-transform group-open:rotate-90" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone={levelTone(group.level)}>{group.level}</Badge>
              <span className="mono text-[10px] text-ivory-600">{group.group_id}</span>
              <span className="text-[10px] text-ivory-500">{formatNumber(group.count)} lines</span>
              {group.novel ? <Badge tone="brass">Novel</Badge> : null}
              {group.recurring ? <Badge tone="steel">Recurring</Badge> : null}
            </div>
            <p className="mono mt-1 line-clamp-2 break-all text-[11px] leading-relaxed text-ivory-300">
              {group.template}
            </p>
          </div>
        </summary>
        <div className="space-y-3 border-t border-graphite-700 px-3 py-3 pl-9">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <div className="label-caps mb-1">Files</div>
              <p className="mono break-all text-[11px] text-ivory-400">
                {group.files.length > 0 ? group.files.join(", ") : "—"}
              </p>
            </div>
            <div>
              <div className="label-caps mb-1">Lines</div>
              <p className="mono break-all text-[11px] text-ivory-400">
                {group.line_numbers.length > 0 ? group.line_numbers.join(", ") : "—"}
              </p>
            </div>
          </div>
          {group.sample.length > 0 ? (
            <div>
              <div className="label-caps mb-1">Samples</div>
              <pre className="max-h-40 overflow-auto scroll-area rounded-xs border border-graphite-700 bg-graphite-950 p-2 font-mono text-[11px] leading-relaxed text-ivory-300">
                {group.sample.join("\n")}
              </pre>
            </div>
          ) : null}
          {group.extraction ? (
            <div>
              <div className="label-caps mb-1">Extraction</div>
              <pre className="max-h-44 overflow-auto scroll-area rounded-xs border border-graphite-700 bg-graphite-950 p-2 font-mono text-[11px] leading-relaxed text-ivory-300">
                {stringifyValue(group.extraction)}
              </pre>
            </div>
          ) : null}
        </div>
      </details>
    </li>
  );
}

export function LogIntelligencePanel({
  runId,
  data,
}: {
  runId: string;
  data?: LogIntelligence | null;
}) {
  const { client, isLive } = useDataMode();

  if (!data || !data.provided) {
    return (
      <EmptyState
        icon={<ScrollText className="h-5 w-5" />}
        title="No log evidence attached"
        description="This investigation did not receive a log file or log directory. Log grouping, novelty detection and template extraction were skipped."
      />
    );
  }

  const stats = data.group_statistics ?? ({} as LogIntelligence["group_statistics"]);
  const files = data.files ?? [];
  const groups = data.groups ?? [];
  const novelGroups = data.novel_groups ?? [];
  const recurringGroups = data.recurring_groups ?? [];
  const burstMetadata = data.burst_metadata ?? ({} as LogIntelligence["burst_metadata"]);
  const errors = data.errors ?? [];

  return (
    <div className="space-y-4">
      <DefinitionList
        columns={3}
        items={[
          { term: "Files", value: formatNumber(files.length) },
          { term: "Lines", value: formatNumber(stats.line_count ?? files.reduce((sum, file) => sum + (file.line_count ?? 0), 0)) },
          { term: "Template groups", value: formatNumber(stats.group_count ?? groups.length) },
          { term: "Unique templates", value: formatNumber(stats.unique_templates) },
          { term: "Novel groups", value: formatNumber(stats.novel_group_count ?? novelGroups.length) },
          { term: "Recurring groups", value: formatNumber(stats.recurring_group_count ?? recurringGroups.length) },
          {
            term: "Historical index",
            value: stats.historical_index_available ? "Available" : "Unavailable",
          },
          {
            term: "Historical matches",
            value: formatNumber(stats.historical_incidents_with_matching_templates),
          },
          {
            term: "Bursts",
            value: formatNumber(burstMetadata.burst_count),
          },
        ]}
      />

      {files.length > 0 ? (
        <div className="overflow-x-auto rounded-sm border border-graphite-700">
          <table className="w-full min-w-[34rem] border-collapse text-left">
            <thead>
              <tr className="border-b border-graphite-700 text-2xs uppercase tracking-[0.1em] text-ivory-600">
                <th className="px-3 py-2 font-medium">File</th>
                <th className="px-3 py-2 font-medium">Lines</th>
                <th className="px-3 py-2 font-medium">Size</th>
                <th className="px-3 py-2 font-medium">Redactions</th>
                <th className="px-3 py-2 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y divide-graphite-700">
              {files.map((file) => {
                const href =
                  isLive && file.artifact_path
                    ? client.artifactUrl(runId, file.artifact_path)
                    : null;
                return (
                  <tr key={file.path} className="text-xs">
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <FileText className="h-3.5 w-3.5 text-ivory-600" />
                        <span className="mono break-all text-ivory-300">{file.path}</span>
                        {file.truncated ? <Badge tone="brass">truncated</Badge> : null}
                      </div>
                      {file.error ? <p className="mt-1 text-[11px] text-rust-300">{file.error}</p> : null}
                    </td>
                    <td className="mono px-3 py-2 text-ivory-400">{formatNumber(file.line_count)}</td>
                    <td className="mono px-3 py-2 text-ivory-400">
                      {file.size_bytes ? `${formatCompact(file.size_bytes)} B` : "—"}
                    </td>
                    <td className="mono px-3 py-2 text-ivory-400">
                      {formatNumber(file.redactions)}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {href ? (
                        <a
                          href={href}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-[10px] text-brass-200 hover:text-brass-100"
                        >
                          open <ExternalLink className="h-2.5 w-2.5" />
                        </a>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      {novelGroups.length > 0 ? (
        <div>
          <div className="mb-1.5 flex items-center gap-2">
            <span className="label-caps">Novel groups</span>
            <Badge tone="brass">{novelGroups.length}</Badge>
          </div>
          <ul className="divide-y divide-graphite-700 rounded-sm border border-brass-500/25 bg-brass-500/[0.03]">
            {novelGroups.slice(0, 6).map((group) => (
              <GroupRow key={group.group_id} group={group} />
            ))}
          </ul>
        </div>
      ) : null}

      <div>
        <div className="mb-1.5 flex items-center gap-2">
          <span className="label-caps">Template groups</span>
          <Badge tone="neutral">{groups.length}</Badge>
        </div>
        <ul className="divide-y divide-graphite-700 rounded-sm border border-graphite-700">
          {groups.slice(0, 14).map((group) => (
            <GroupRow key={group.group_id} group={group} />
          ))}
        </ul>
        {groups.length === 0 ? (
          <p className="text-xs text-ivory-600">No template groups were produced.</p>
        ) : null}
      </div>

      {errors.length > 0 ? (
        <Callout tone="danger" title="Log pipeline errors">
          <ul className="space-y-1">
            {errors.map((error, index) => (
              <li key={index} className={cn("mono text-[11px]")}>
                {error.node ? `${error.node}: ` : ""}
                {error.error ?? stringifyValue(error)}
              </li>
            ))}
          </ul>
        </Callout>
      ) : null}
    </div>
  );
}
