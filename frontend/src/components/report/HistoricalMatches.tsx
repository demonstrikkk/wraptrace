import { History, Link2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import type { HistoricalMatch, MetricDelta } from "../../types/report";
import { cn, formatNumber, humanize } from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { CollapsibleText } from "../ui/CollapsibleText";
import { EmptyState } from "../ui/Panel";

function deltaTone(direction: string): "sage" | "rust" | "neutral" {
  if (direction === "worse") return "rust";
  if (direction === "better") return "sage";
  return "neutral";
}

function formatMetric(value: number | null): string {
  if (value === null) return "—";
  if (Math.abs(value) >= 1000) return formatNumber(value, 0);
  return formatNumber(value, 3);
}

export function HistoricalMatches({
  matches: rawMatches,
  className,
}: {
  matches: readonly HistoricalMatch[] | null | undefined;
  className?: string;
}) {
  const matches = (Array.isArray(rawMatches) ? rawMatches : []).filter(
    (match): match is HistoricalMatch => Boolean(match),
  );
  const [selectedId, setSelectedId] = useState(matches[0]?.incident_id ?? "");
  const selected = matches.find((match) => match.incident_id === selectedId) ?? matches[0];

  if (matches.length === 0) {
    return (
      <EmptyState
        icon={<History className="h-5 w-5" />}
        title="No historical matches"
        description="The retrieval layer did not return comparable incidents for this investigation."
      />
    );
  }

  const metricEntries = Object.entries(selected?.metric_comparison?.metrics ?? {}).filter(
    (entry): entry is [string, MetricDelta] => Boolean(entry[1]),
  );

  return (
    <div className={cn("grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]", className)}>
      <ul className="divide-y divide-graphite-700 rounded-sm border border-graphite-700">
        {matches.map((match, index) => {
          const active = match.incident_id === selectedId;
          const score = match.rerank_score ?? match.score ?? match.similarity;
          return (
            <li key={match.incident_id}>
              <button
                type="button"
                onClick={() => setSelectedId(match.incident_id)}
                className={cn(
                  "flex w-full items-start gap-3 px-3 py-3 text-left transition-colors",
                  active ? "bg-brass-500/[0.07]" : "hover:bg-graphite-850",
                )}
              >
                <span className="mono mt-0.5 w-5 shrink-0 text-[10px] text-ivory-600">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="mono text-[10px] text-ivory-500">{match.incident_id}</span>
                    {match.fix_verified ? (
                      <Badge tone="sage" dot>
                        Verified fix
                      </Badge>
                    ) : (
                      <Badge tone="neutral">Unverified fix</Badge>
                    )}
                    {match.source ? <Badge tone="steel">{match.source}</Badge> : null}
                  </div>
                  <p className="mt-1 line-clamp-2 break-words text-xs font-medium leading-snug text-ivory-200">
                    {match.title}
                  </p>
                  <p className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-ivory-500">
                    {match.summary}
                  </p>
                </div>
                <span className="mono shrink-0 text-[10px] text-ivory-500">
                  {typeof score === "number" ? score.toFixed(2) : "—"}
                </span>
              </button>
            </li>
          );
        })}
      </ul>

      {selected ? (
        <div className="rounded-sm border border-graphite-700 bg-graphite-925 p-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="mono text-[11px] text-ivory-500">{selected.incident_id}</span>
            {selected.fix_verified ? (
              <Badge tone="sage" dot>
                Fix verified
              </Badge>
            ) : (
              <Badge tone="neutral">Fix not verified</Badge>
            )}
            {typeof selected.score === "number" ? (
              <Badge tone="steel" mono>
                score {selected.score.toFixed(2)}
              </Badge>
            ) : null}
            {typeof selected.similarity === "number" ? (
              <Badge tone="steel" mono>
                similarity {selected.similarity.toFixed(2)}
              </Badge>
            ) : null}
          </div>
          <h3 className="mt-2 line-clamp-3 break-words text-sm font-semibold text-ivory-100">
            {selected.title}
          </h3>
          <div className="mt-1.5">
            <CollapsibleText
              key={`summary-${selected.incident_id}`}
              text={selected.summary ?? ""}
              maxChars={360}
              maxLines={4}
              className="text-xs leading-relaxed text-ivory-400"
            />
          </div>

          <div className="mt-3 space-y-3">
            <div>
              <div className="label-caps mb-1">Root cause</div>
              <CollapsibleText
                key={`root-${selected.incident_id}`}
                text={selected.root_cause || "—"}
                maxChars={360}
                maxLines={4}
                className="text-xs leading-relaxed text-ivory-300"
              />
            </div>
            <div>
              <div className="label-caps mb-1 flex items-center gap-1.5">
                <ShieldCheck className="h-3 w-3" />
                Applied fix
              </div>
              <CollapsibleText
                key={`fix-${selected.incident_id}`}
                text={selected.fix || "—"}
                maxChars={360}
                maxLines={4}
                className="text-xs leading-relaxed text-ivory-300"
              />
            </div>
          </div>

          {(selected.tags?.length ?? 0) > 0 ? (
            <div className="mt-3 flex flex-wrap gap-1">
              {(selected.tags ?? []).map((tag) => (
                <span
                  key={tag}
                  className="rounded-xs border border-graphite-700 bg-graphite-900 px-1.5 py-0.5 text-[10px] text-ivory-500"
                >
                  {tag}
                </span>
              ))}
            </div>
          ) : null}

          {metricEntries.length > 0 ? (
            <div className="mt-4">
              <div className="label-caps mb-2">Metric comparison</div>
              <div className="overflow-x-auto rounded-xs border border-graphite-700">
                <table className="w-full min-w-[22rem] border-collapse text-left text-[11px]">
                  <thead>
                    <tr className="border-b border-graphite-700 text-[10px] uppercase tracking-[0.08em] text-ivory-600">
                      <th className="px-2 py-1.5 font-medium">Metric</th>
                      <th className="px-2 py-1.5 font-medium">Current</th>
                      <th className="px-2 py-1.5 font-medium">Historical</th>
                      <th className="px-2 py-1.5 font-medium">Δ</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-graphite-700">
                    {metricEntries.map(([name, delta]) => (
                      <tr key={name}>
                        <td className="px-2 py-1.5 text-ivory-400">{humanize(name)}</td>
                        <td className="mono px-2 py-1.5 text-ivory-200">
                          {formatMetric(delta.current)}
                        </td>
                        <td className="mono px-2 py-1.5 text-ivory-400">
                          {formatMetric(delta.historical)}
                        </td>
                        <td className="px-2 py-1.5">
                          <Badge tone={deltaTone(delta.direction)} mono>
                            {delta.delta_pct !== null
                              ? `${delta.delta_pct > 0 ? "+" : ""}${delta.delta_pct.toFixed(1)}%`
                              : delta.direction}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {selected.structural_overlap ? (
            <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-ivory-500">
              <span className="inline-flex items-center gap-1">
                <Link2 className="h-3 w-3" />
                structural overlap
              </span>
              {selected.structural_overlap.jaccard !== undefined ? (
                <span className="mono">jaccard {selected.structural_overlap.jaccard.toFixed(2)}</span>
              ) : null}
              {selected.structural_overlap.containment !== undefined ? (
                <span className="mono">
                  containment {selected.structural_overlap.containment.toFixed(2)}
                </span>
              ) : null}
              {selected.structural_overlap.shared !== undefined ? (
                <span className="mono">{selected.structural_overlap.shared} shared</span>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
