import { Brain, FlaskConical, Lightbulb, Sparkles } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { useMemory, useRunMemory } from "../../../hooks/useMemory";
import { humanize } from "../../../lib/utils";
import type { Tone } from "../../../lib/utils";
import type { HypothesisRecord, MemoryEntry, RunSnapshot } from "../../../types/api";
import { Badge } from "../../ui/Badge";
import { Callout } from "../../ui/Callout";
import { EmptyState, Panel, PanelHeader } from "../../ui/Panel";
import "./MemoryRunPanel.css";

const INFLUENCE_TONE: Record<string, Tone> = {
  plan: "brass",
  specialist_selection: "steel",
  avoided_experiment: "sage",
  none: "neutral",
};

const HYPOTHESIS_TONE: Record<string, Tone> = {
  proposed: "steel",
  confirmed: "sage",
  failed: "rust",
  unresolved: "brass",
};

const VERIFICATION_TONE: Record<string, Tone> = {
  verified: "sage",
  failed: "rust",
  observed: "steel",
  user_approved: "brass",
};

interface InfluenceRow {
  memoryId: string;
  influence: string;
  target: string | null;
}

function text(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(text).filter(Boolean) : [];
}

function sortedEntries(record: Record<string, unknown> | null | undefined): [string, unknown][] {
  return Object.entries(record ?? {}).sort(([a], [b]) => a.localeCompare(b));
}

function Conditions({ conditions }: { conditions: Record<string, unknown> | null | undefined }) {
  const rows = sortedEntries(conditions);
  if (rows.length === 0) return null;
  return (
    <dl className="memory-run-panel__conditions" aria-label="Conditions">
      {rows.map(([key, value]) => (
        <div key={key} className="flex gap-1.5 text-[11px]">
          <dt className="text-ivory-600">{humanize(key)}:</dt>
          <dd className="mono text-ivory-400">{text(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Provenance({ entry }: { entry: MemoryEntry | undefined }) {
  if (!entry) return null;
  const runIds = stringList(entry.provenance?.run_ids);
  const evidence = stringList(entry.provenance?.evidence_refs);
  const source = text(entry.provenance?.source);
  if (!runIds.length && !evidence.length && !source) return null;
  return (
    <p className="mt-1 text-[10px] text-ivory-600">
      {source ? <span>source {source}</span> : null}
      {runIds.length ? <span className="mono"> · runs {runIds.join(", ")}</span> : null}
      {evidence.length ? <span className="mono"> · evidence {evidence.join(", ")}</span> : null}
    </p>
  );
}

function MemoryLine({
  memoryId,
  entry,
  children,
}: {
  memoryId: string;
  entry: MemoryEntry | undefined;
  children?: ReactNode;
}) {
  return (
    <li className="memory-run-panel__item rounded-sm border border-graphite-700 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="mono text-[10px] text-ivory-500">{memoryId}</span>
        {entry ? <Badge tone="neutral">{humanize(entry.category)}</Badge> : null}
        {entry ? (
          <Badge tone={VERIFICATION_TONE[entry.verification_status] ?? "neutral"} dot>
            {humanize(entry.verification_status)}
          </Badge>
        ) : null}
        {children}
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-ivory-200">
        {entry ? entry.content : "Entry content not available (it may have been deleted)."}
      </p>
      {entry ? <Conditions conditions={entry.conditions} /> : null}
      <Provenance entry={entry} />
    </li>
  );
}

function HypothesisLine({ hypothesis }: { hypothesis: HypothesisRecord }) {
  const status = String(hypothesis.status);
  return (
    <li className="memory-run-panel__item rounded-sm border border-graphite-700 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={HYPOTHESIS_TONE[status] ?? "neutral"} dot>
          {humanize(status)}
        </Badge>
        <span className="mono text-[10px] text-ivory-500">{hypothesis.id}</span>
        {hypothesis.verdict ? (
          <span className="ml-auto text-[10px] text-ivory-500">verdict {hypothesis.verdict}</span>
        ) : null}
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-ivory-200">{hypothesis.content}</p>
      <Conditions conditions={hypothesis.conditions} />
      {hypothesis.evidence_refs?.length ? (
        <p className="mono mt-1 text-[10px] text-ivory-600">
          evidence {hypothesis.evidence_refs.join(", ")}
        </p>
      ) : null}
    </li>
  );
}

/** Memory retrieved, influence, newly learned entries and the hypotheses ledger for one run. */
export function MemoryRunPanel({ snapshot }: { snapshot: RunSnapshot }) {
  const runMemory = useRunMemory(snapshot.run_id);
  const record = runMemory.data;
  const influence = record?.memory_influence ?? snapshot.memory_influence ?? null;
  const projectId = record?.active_project ?? snapshot.active_project ?? null;
  const library = useMemory({ project_id: projectId, limit: 500 });

  const byId = useMemo(() => {
    const map = new Map<string, MemoryEntry>();
    for (const entry of library.data?.entries ?? []) if (entry.id) map.set(entry.id, entry);
    return map;
  }, [library.data]);

  const influenceRows = useMemo<InfluenceRow[]>(() => {
    const rows = new Map<string, InfluenceRow>();
    for (const raw of influence?.entries ?? []) {
      const memoryId = text(raw.memory_id ?? raw.id);
      if (!memoryId) continue;
      rows.set(memoryId, {
        memoryId,
        influence: text(raw.influence) || "none",
        target: raw.target ? text(raw.target) : null,
      });
    }
    const retrieved = [
      ...(record?.memory_retrieved_ids ?? []),
      ...(snapshot.memory_retrieved_ids ?? []),
      ...(influence?.retrieved_ids ?? []),
    ];
    for (const memoryId of retrieved) {
      if (!rows.has(memoryId)) rows.set(memoryId, { memoryId, influence: "none", target: null });
    }
    return [...rows.values()];
  }, [influence, record, snapshot.memory_retrieved_ids]);

  const writtenIds = useMemo(
    () =>
      Array.from(
        new Set([
          ...(record?.memory_written_ids ?? []),
          ...(snapshot.memory_written_ids ?? []),
          ...(influence?.written_ids ?? []),
        ]),
      ),
    [influence, record, snapshot.memory_written_ids],
  );

  const hypotheses = snapshot.hypotheses ?? [];

  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader
          title="Memory used by this run"
          description="Entries retrieved for this investigation and how each one changed the run."
          icon={<Brain className="h-4 w-4" />}
          actions={<Badge tone="neutral">{influenceRows.length}</Badge>}
        />
        <div className="space-y-3 p-4">
          {influence?.notice ? <Callout tone="warning">{influence.notice}</Callout> : null}
          {runMemory.error ? <Callout tone="danger">{runMemory.error}</Callout> : null}
          {influenceRows.length === 0 ? (
            <EmptyState
              icon={<Brain className="h-5 w-5" />}
              title="No memory retrieved"
              description="No stored memory matched this investigation."
            />
          ) : (
            <ul className="space-y-2" aria-label="Retrieved memory">
              {influenceRows.map((row) => (
                <MemoryLine key={row.memoryId} memoryId={row.memoryId} entry={byId.get(row.memoryId)}>
                  <span className="ml-auto flex items-center gap-1.5">
                    <Badge tone={INFLUENCE_TONE[row.influence] ?? "neutral"}>
                      {row.influence === "none" ? "No influence" : humanize(row.influence)}
                    </Badge>
                    {row.target ? (
                      <span className="mono text-[10px] text-ivory-500">→ {row.target}</span>
                    ) : null}
                  </span>
                </MemoryLine>
              ))}
            </ul>
          )}
        </div>
      </Panel>

      <Panel>
        <PanelHeader
          title="Newly learned"
          description="Memory entries written by this run."
          icon={<Sparkles className="h-4 w-4" />}
          actions={<Badge tone="neutral">{writtenIds.length}</Badge>}
        />
        <div className="p-4">
          {writtenIds.length === 0 ? (
            <EmptyState
              icon={<Lightbulb className="h-5 w-5" />}
              title="Nothing learned yet"
              description="Entries appear here when the run records a fix, a failed experiment or a project fact."
            />
          ) : (
            <ul className="space-y-2" aria-label="Newly learned memory">
              {writtenIds.map((memoryId) => (
                <MemoryLine key={memoryId} memoryId={memoryId} entry={byId.get(memoryId)} />
              ))}
            </ul>
          )}
        </div>
      </Panel>

      <Panel>
        <PanelHeader
          title="Hypotheses ledger"
          description="Every hypothesis raised in this run with its current status."
          icon={<FlaskConical className="h-4 w-4" />}
          actions={<Badge tone="neutral">{hypotheses.length}</Badge>}
        />
        <div className="p-4">
          {hypotheses.length === 0 ? (
            <EmptyState
              icon={<FlaskConical className="h-5 w-5" />}
              title="No hypotheses recorded"
              description="Hypotheses appear as specialists propose and test them."
            />
          ) : (
            <ul className="space-y-2" aria-label="Hypotheses">
              {hypotheses.map((hypothesis) => (
                <HypothesisLine key={hypothesis.id} hypothesis={hypothesis} />
              ))}
            </ul>
          )}
        </div>
      </Panel>
    </div>
  );
}
