import { ChevronRight, ExternalLink, FileSearch } from "lucide-react";
import type { EvidenceItem } from "../../types/report";
import { useDataMode } from "../../data/DataModeProvider";
import {
  cn,
  evidenceTone,
  evidenceWeightLabel,
  humanize,
  stringifyValue,
} from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/Panel";
import { ModeBadge } from "../ui/StatusBadge";

export function EvidenceList({
  runId,
  items,
  className,
  compact = false,
}: {
  runId: string;
  items: readonly EvidenceItem[] | null | undefined;
  className?: string;
  compact?: boolean;
}) {
  const { client, isLive } = useDataMode();
  const sorted = (Array.isArray(items) ? items : [])
    .filter((item): item is EvidenceItem => Boolean(item))
    .sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0));
  const measurements = sorted.filter((item) => (item.weight ?? 0) >= 3).length;

  if (sorted.length === 0) {
    return (
      <EmptyState
        icon={<FileSearch className="h-5 w-5" />}
        title="No evidence recorded"
        description="The report did not include an evidence ledger for this investigation."
      />
    );
  }

  return (
    <div className={className}>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-2xs text-ivory-600">
        <span className="mono">{sorted.length} items</span>
        <span className="text-ivory-600">·</span>
        <span>{measurements} measurement-weighted</span>
        <span className="text-ivory-600">·</span>
        <span>Weights: 3 measurement, 2 repository, 1 extraction, 0 assertion</span>
      </div>
      <ul className="divide-y divide-graphite-700 rounded-sm border border-graphite-700">
        {sorted.map((item) => {
          const href =
            isLive && item.artifact_path ? client.artifactUrl(runId, item.artifact_path) : null;
          const detailEntries = Object.entries(item.detail ?? {}).slice(0, 8);
          return (
            <li key={item.evidence_id} className="bg-graphite-925">
              <details className="group">
                <summary className="flex cursor-pointer list-none items-start gap-3 px-3 py-2.5 transition-colors hover:bg-graphite-850">
                  <ChevronRight className="mt-1 h-3.5 w-3.5 shrink-0 text-ivory-600 transition-transform group-open:rotate-90" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone={evidenceTone(item.weight)} mono>
                        W{item.weight} · {evidenceWeightLabel(item.weight)}
                      </Badge>
                      <span className="mono text-[10px] text-ivory-600">{item.evidence_id}</span>
                      <span className="text-[10px] text-ivory-500">{humanize(item.kind)}</span>
                      <ModeBadge mode={item.source_mode} />
                      {!item.trusted ? <Badge tone="rust">Untrusted</Badge> : null}
                    </div>
                    <p
                      className="mt-1 line-clamp-3 break-words text-xs leading-relaxed text-ivory-300"
                      title={item.summary ?? undefined}
                    >
                      {item.summary}
                    </p>
                  </div>
                  {href ? (
                    <a
                      href={href}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(event) => event.stopPropagation()}
                      className="mt-0.5 inline-flex shrink-0 items-center gap-1 text-[10px] text-brass-200 hover:text-brass-100"
                    >
                      artifact <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  ) : null}
                </summary>
                {!compact ? (
                  <div className="border-t border-graphite-700 px-3 py-2.5 pl-9">
                    {item.summary && item.summary.length > 200 ? (
                      <p className="scroll-area mb-3 max-h-48 overflow-y-auto whitespace-pre-wrap break-words pr-2 text-xs leading-relaxed text-ivory-300">
                        {item.summary}
                      </p>
                    ) : null}
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <div className="label-caps mb-1">Source</div>
                        <p className="mono line-clamp-3 break-all text-[11px] text-ivory-400" title={item.source ?? undefined}>
                          {item.source}
                        </p>
                      </div>
                      <div>
                        <div className="label-caps mb-1">Key</div>
                        <p className="mono line-clamp-3 break-all text-[11px] text-ivory-400" title={item.key ?? undefined}>
                          {item.key}
                        </p>
                      </div>
                    </div>
                    {detailEntries.length > 0 ? (
                      <div className="mt-3">
                        <div className="label-caps mb-1">Detail</div>
                        <dl className="grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
                          {detailEntries.map(([key, value]) => (
                            <div key={key} className="min-w-0">
                              <dt className="text-[10px] uppercase tracking-[0.08em] text-ivory-600">
                                {key.replace(/_/g, " ")}
                              </dt>
                              <dd className={cn("mono mt-0.5 break-all text-[11px] text-ivory-300")}>
                                {stringifyValue(value).replace(/\n/g, " ").slice(0, 240)}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
