/**
 * EvidenceView: typed evidence grouped by kind with deterministic per-kind
 * renderers, verification gates, hypotheses, filters and an interactive
 * detail panel (Req 17.9, 17.10).
 */
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ExternalLink, X } from "lucide-react";
import type { RunSnapshot } from "../../../types/api";
import type { EvidenceItem, GateResult } from "../../../types/report";
import { useDataMode } from "../../../data/DataModeProvider";
import { cn, evidenceTone, evidenceWeightLabel, humanize } from "../../../lib/utils";
import { Badge } from "../../ui/Badge";
import { ModeBadge } from "../../ui/StatusBadge";
import {
  GateRow,
  KeyValueTable,
  groupByKind,
  renderEvidence,
  sortedEntries,
} from "./evidenceRenderers";
import "./EvidenceView.css";

export type ModeFilter = "all" | "live" | "fixture";

export interface EvidenceViewProps {
  snapshot: RunSnapshot;
}

function evidenceOf(snapshot: RunSnapshot): EvidenceItem[] {
  const items = snapshot.final_report?.evidence;
  return Array.isArray(items) ? items.filter((item): item is EvidenceItem => Boolean(item)) : [];
}

function gatesOf(snapshot: RunSnapshot): GateResult[] {
  const verification = snapshot.final_report?.verification;
  if (!verification || !("gates" in verification) || !Array.isArray(verification.gates)) return [];
  return [...verification.gates].sort((a, b) => (a.gate < b.gate ? -1 : a.gate > b.gate ? 1 : 0));
}

function WeightBadge({ weight }: { weight: number }) {
  return (
    <Badge tone={evidenceTone(weight)} mono title={`Weight ${weight}: ${evidenceWeightLabel(weight)}`}>
      W{weight}
    </Badge>
  );
}

function TrustBadge({ trusted }: { trusted: boolean }) {
  return trusted ? (
    <Badge tone="sage">Trusted</Badge>
  ) : (
    <Badge tone="rust">Untrusted</Badge>
  );
}

function DetailPanel({
  item,
  runId,
  onClose,
}: {
  item: EvidenceItem;
  runId: string;
  onClose: () => void;
}) {
  const { client, isLive } = useDataMode();
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, [item.evidence_id]);
  const href = item.artifact_path
    ? isLive
      ? client.artifactUrl(runId, item.artifact_path)
      : null
    : null;
  const headingId = `ev-detail-${item.evidence_id}`;
  return (
    <section
      ref={ref}
      tabIndex={-1}
      aria-labelledby={headingId}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
      className="ev-panel rounded-sm border border-graphite-700 bg-graphite-900 p-3.5 outline-none focus-visible:ring-1 focus-visible:ring-brass-400/60"
    >
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h4 id={headingId} className="mono break-all text-xs text-ivory-100">
            {item.evidence_id}
          </h4>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge tone="neutral">{humanize(item.kind)}</Badge>
            <WeightBadge weight={item.weight} />
            <span className="text-[10px] text-ivory-500">{evidenceWeightLabel(item.weight)}</span>
            <ModeBadge mode={item.source_mode} />
            <TrustBadge trusted={item.trusted} />
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close evidence detail"
          className="rounded-xs p-1 text-ivory-500 hover:text-ivory-200"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      {item.summary ? (
        <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-relaxed text-ivory-300">
          {item.summary}
        </p>
      ) : null}
      <div className="mt-3">{renderEvidence(item)}</div>
      <div className="mt-3 border-t border-graphite-700 pt-2.5">
        <KeyValueTable
          caption="Provenance"
          rows={[
            ["key", item.key],
            ["source", item.source],
            ["source_mode", item.source_mode],
            ["trusted", item.trusted],
            ["artifact_path", item.artifact_path],
          ]}
        />
      </div>
      {sortedEntries(item.detail).length > 0 ? (
        <div className="mt-3 border-t border-graphite-700 pt-2.5">
          <KeyValueTable caption="All detail fields" rows={sortedEntries(item.detail)} />
        </div>
      ) : null}
      {item.artifact_path ? (
        <div className="mt-3">
          {href ? (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-2xs font-medium text-brass-200 hover:text-brass-100"
            >
              <ExternalLink className="h-3 w-3" />
              Open artifact
            </a>
          ) : (
            <span className="mono text-[11px] text-ivory-500">
              Artifact: {item.artifact_path} (available in live mode)
            </span>
          )}
        </div>
      ) : null}
    </section>
  );
}

export function EvidenceView({ snapshot }: EvidenceViewProps) {
  const evidence = useMemo(() => evidenceOf(snapshot), [snapshot]);
  const gates = useMemo(() => gatesOf(snapshot), [snapshot]);
  const hypotheses = useMemo(
    () =>
      (Array.isArray(snapshot.hypotheses) ? snapshot.hypotheses : [])
        .filter(Boolean)
        .slice()
        .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)),
    [snapshot],
  );
  const kinds = useMemo(
    () => [...new Set([...evidence.map((item) => item.kind), ...(gates.length ? ["verification"] : [])])].sort(),
    [evidence, gates],
  );

  const [kindFilter, setKindFilter] = useState<string>("all");
  const [modeFilter, setModeFilter] = useState<ModeFilter>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const filtered = useMemo(
    () =>
      evidence.filter(
        (item) =>
          (kindFilter === "all" || item.kind === kindFilter) &&
          (modeFilter === "all" || item.source_mode === modeFilter),
      ),
    [evidence, kindFilter, modeFilter],
  );
  const groups = useMemo(() => groupByKind(filtered), [filtered]);
  const visibleGates = gates.filter(
    (gate) =>
      (kindFilter === "all" || kindFilter === "verification") &&
      (modeFilter === "all" || gate.source_mode === modeFilter),
  );
  const selected = filtered.find((item) => item.evidence_id === selectedId) ?? null;

  function focusItem(id: string) {
    const node = listRef.current?.querySelector<HTMLButtonElement>(
      `[data-evidence-id="${CSS.escape(id)}"]`,
    );
    node?.focus();
  }

  function closeDetail() {
    const id = selectedId;
    setSelectedId(null);
    if (id) requestAnimationFrame(() => focusItem(id));
  }

  function onListKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const buttons = Array.from(
      listRef.current?.querySelectorAll<HTMLButtonElement>("[data-evidence-id]") ?? [],
    );
    if (buttons.length === 0) return;
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    let next = -1;
    if (event.key === "ArrowDown") next = index < 0 ? 0 : Math.min(buttons.length - 1, index + 1);
    else if (event.key === "ArrowUp") next = index < 0 ? 0 : Math.max(0, index - 1);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = buttons.length - 1;
    else if (event.key === "Escape" && selectedId) {
      event.preventDefault();
      closeDetail();
      return;
    }
    if (next >= 0) {
      event.preventDefault();
      buttons[next]?.focus();
    }
  }

  const empty = evidence.length === 0 && gates.length === 0 && hypotheses.length === 0;
  if (empty) {
    return (
      <p className="rounded-sm border border-graphite-700 bg-graphite-925 px-3 py-4 text-xs text-ivory-500">
        No evidence, verification gates or hypotheses recorded for this run yet.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3" role="group" aria-label="Evidence filters">
        <label className="flex items-center gap-1.5 text-2xs text-ivory-500">
          Kind
          <select
            value={kindFilter}
            onChange={(event) => setKindFilter(event.target.value)}
            className="rounded-xs border border-graphite-700 bg-graphite-900 px-1.5 py-0.5 text-2xs text-ivory-200"
          >
            <option value="all">All kinds</option>
            {kinds.map((kind) => (
              <option key={kind} value={kind}>
                {humanize(kind)}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-center gap-1" role="radiogroup" aria-label="Source mode">
          {(["all", "live", "fixture"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={modeFilter === mode}
              onClick={() => setModeFilter(mode)}
              className={cn(
                "rounded-xs border px-1.5 py-0.5 text-2xs uppercase tracking-[0.08em]",
                modeFilter === mode
                  ? "border-brass-400/50 text-brass-100"
                  : "border-graphite-700 text-ivory-500 hover:text-ivory-300",
              )}
            >
              {mode}
            </button>
          ))}
        </div>
        <span className="mono ml-auto text-2xs text-ivory-600">
          {filtered.length}/{evidence.length} items
        </span>
      </div>

      {visibleGates.length > 0 ? (
        <section aria-label="Verification gates" className="space-y-1.5">
          <h3 className="label-caps">Verification gates</h3>
          {visibleGates.map((gate) => (
            <GateRow key={`${gate.gate}-${gate.source_mode}`} gate={gate} />
          ))}
        </section>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div ref={listRef} onKeyDown={onListKeyDown} className="space-y-3">
          {groups.length === 0 ? (
            <p className="text-xs text-ivory-500">No evidence matches the current filters.</p>
          ) : (
            groups.map(([kind, items]) => (
              <section key={kind} aria-label={`${humanize(kind)} evidence`}>
                <h3 className="label-caps mb-1.5">
                  {humanize(kind)} <span className="mono text-ivory-600">({items.length})</span>
                </h3>
                <ul className="space-y-1.5">
                  {items.map((item) => {
                    const active = item.evidence_id === selectedId;
                    return (
                      <li
                        key={item.evidence_id}
                        className={cn(
                          "ev-item rounded-sm border bg-graphite-925",
                          active ? "border-brass-400/50" : "border-graphite-700",
                        )}
                      >
                        <button
                          type="button"
                          data-evidence-id={item.evidence_id}
                          aria-pressed={active}
                          onClick={() => setSelectedId(active ? null : item.evidence_id)}
                          className="w-full rounded-sm px-3 pt-2 text-left hover:bg-graphite-850 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brass-400/60"
                        >
                          <div className="flex flex-wrap items-center gap-1.5">
                            <WeightBadge weight={item.weight} />
                            <ModeBadge mode={item.source_mode} />
                            <TrustBadge trusted={item.trusted} />
                            <span className="mono text-[10px] text-ivory-600">
                              {item.evidence_id}
                            </span>
                          </div>
                          {item.summary ? (
                            <p className="mt-1 line-clamp-2 break-words text-xs text-ivory-300">
                              {item.summary}
                            </p>
                          ) : null}
                        </button>
                        <div className="px-3 pb-2 pt-1.5">{renderEvidence(item)}</div>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))
          )}
        </div>
        <div aria-live="polite">
          {selected ? (
            <DetailPanel item={selected} runId={snapshot.run_id} onClose={closeDetail} />
          ) : (
            <p className="rounded-sm border border-dashed border-graphite-700 px-3 py-4 text-xs text-ivory-600">
              Select an evidence item to see its full detail. Use the arrow keys to move through the
              list.
            </p>
          )}
        </div>
      </div>

      {hypotheses.length > 0 ? (
        <section aria-label="Hypotheses" className="space-y-1.5">
          <h3 className="label-caps">Hypotheses</h3>
          <ul className="space-y-1.5">
            {hypotheses.map((hypothesis) => (
              <li
                key={hypothesis.id}
                className="rounded-sm border border-graphite-700 bg-graphite-925 px-3 py-2"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge
                    tone={
                      hypothesis.status === "confirmed"
                        ? "sage"
                        : hypothesis.status === "failed"
                          ? "rust"
                          : hypothesis.status === "unresolved"
                            ? "brass"
                            : "neutral"
                    }
                  >
                    {humanize(String(hypothesis.status))}
                  </Badge>
                  <span className="mono text-[10px] text-ivory-600">{hypothesis.id}</span>
                  {hypothesis.verdict ? (
                    <span className="mono text-[10px] text-ivory-500">
                      verdict {hypothesis.verdict}
                    </span>
                  ) : null}
                </div>
                <p className="mt-1 break-words text-xs text-ivory-300">{hypothesis.content}</p>
                {hypothesis.evidence_refs?.length ? (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {hypothesis.evidence_refs.map((ref) => (
                      <button
                        key={ref}
                        type="button"
                        onClick={() => {
                          if (evidence.some((item) => item.evidence_id === ref)) {
                            setKindFilter("all");
                            setModeFilter("all");
                            setSelectedId(ref);
                          }
                        }}
                        className="mono rounded-xs border border-graphite-700 px-1 py-0.5 text-[10px] text-ivory-400 hover:text-ivory-200"
                      >
                        {ref}
                      </button>
                    ))}
                  </div>
                ) : null}
                {sortedEntries(hypothesis.conditions).length > 0 ? (
                  <div className="mt-1.5">
                    <KeyValueTable rows={sortedEntries(hypothesis.conditions)} />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

export default EvidenceView;
