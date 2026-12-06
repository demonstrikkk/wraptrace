/**
 * Deterministic, pure renderers for typed evidence items (Req 17.9, 17.10).
 *
 * Every renderer is a pure function of its input: the same EvidenceItem always
 * produces the same markup. Object keys are sorted so output does not depend
 * on insertion order. No renderer shows raw JSON as its primary view; nested
 * values are flattened into labeled "key: value" text.
 */
import type { ReactNode } from "react";
import type { EvidenceItem, GateResult } from "../../../types/report";
import { cn, humanize } from "../../../lib/utils";

export type EvidenceRenderer = (item: EvidenceItem) => ReactNode;

type Dict = Record<string, unknown>;

function isDict(value: unknown): value is Dict {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function sortedEntries(value: Dict | null | undefined): [string, unknown][] {
  if (!value) return [];
  return Object.entries(value).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
}

function pick(detail: Dict, keys: readonly string[]): unknown {
  for (const key of keys) {
    if (detail[key] !== undefined && detail[key] !== null && detail[key] !== "") return detail[key];
  }
  return undefined;
}

/** Human-readable scalar formatting; nested values are flattened, never JSON-dumped. */
export function formatValue(value: unknown, depth = 0): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return String(value);
    if (Number.isInteger(value)) return value.toLocaleString("en-US");
    return Number(value.toPrecision(4)).toString();
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return "none";
    if (depth > 1) return `${value.length} items`;
    const shown = value.slice(0, 6).map((entry) => formatValue(entry, depth + 1));
    return value.length > 6 ? `${shown.join(", ")} (+${value.length - 6} more)` : shown.join(", ");
  }
  if (isDict(value)) {
    const entries = sortedEntries(value);
    if (entries.length === 0) return "empty";
    if (depth > 1) return `${entries.length} fields`;
    return entries
      .slice(0, 6)
      .map(([key, entry]) => `${humanize(key)}: ${formatValue(entry, depth + 1)}`)
      .join("; ");
  }
  return String(value);
}

function toNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "" && Number.isFinite(Number(value))) {
    return Number(value);
  }
  return null;
}

// ---------------------------------------------------------------------------
// Shared building blocks
// ---------------------------------------------------------------------------

export function KeyValueTable({
  rows,
  caption,
}: {
  rows: readonly [string, unknown][];
  caption?: string;
}) {
  if (rows.length === 0) {
    return <p className="text-[11px] text-ivory-600">No fields recorded</p>;
  }
  return (
    <table className="w-full table-fixed border-collapse text-[11px]">
      {caption ? <caption className="label-caps mb-1 text-left">{caption}</caption> : null}
      <tbody>
        {rows.map(([key, value]) => (
          <tr key={key} className="border-t border-graphite-700 first:border-t-0">
            <th
              scope="row"
              className="w-2/5 truncate py-1 pr-3 text-left font-normal uppercase tracking-[0.06em] text-ivory-600"
              title={key}
            >
              {humanize(key)}
            </th>
            <td className="mono break-words py-1 text-ivory-300">{formatValue(value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export interface MetricDelta {
  name: string;
  baseline: number | null;
  candidate: number | null;
  delta: number | null;
  value: unknown;
}

/**
 * Pair metrics into baseline/candidate deltas. Recognises `{baseline, candidate}`
 * objects and `baseline_<x>` / `candidate_<x>` key pairs; other keys pass through.
 */
export function metricDeltas(metrics: Dict | null | undefined): MetricDelta[] {
  const out: MetricDelta[] = [];
  const consumed = new Set<string>();
  const entries = sortedEntries(metrics);
  const source = metrics ?? {};
  for (const [key, value] of entries) {
    if (consumed.has(key)) continue;
    if (isDict(value) && ("baseline" in value || "candidate" in value)) {
      const baseline = toNumber(value.baseline);
      const candidate = toNumber(value.candidate);
      const delta =
        toNumber(value.delta) ??
        (baseline !== null && candidate !== null ? candidate - baseline : null);
      out.push({ name: key, baseline, candidate, delta, value });
      continue;
    }
    const match = /^(baseline|candidate)_(.+)$/.exec(key);
    if (match) {
      const rest = match[2] ?? "";
      const baseKey = `baseline_${rest}`;
      const candKey = `candidate_${rest}`;
      if (baseKey in source && candKey in source) {
        consumed.add(baseKey);
        consumed.add(candKey);
        const baseline = toNumber(source[baseKey]);
        const candidate = toNumber(source[candKey]);
        out.push({
          name: rest,
          baseline,
          candidate,
          delta: baseline !== null && candidate !== null ? candidate - baseline : null,
          value: null,
        });
        continue;
      }
    }
    out.push({ name: key, baseline: null, candidate: null, delta: null, value });
  }
  return out;
}

function formatDelta(delta: number): string {
  const text = formatValue(Math.abs(delta));
  if (delta > 0) return `+${text}`;
  if (delta < 0) return `−${text}`;
  return "±0";
}

export function GateRow({ gate }: { gate: GateResult }) {
  const deltas = metricDeltas(gate.metrics);
  return (
    <div
      className={cn(
        "rounded-sm border bg-graphite-925 px-3 py-2",
        gate.passed ? "border-sage-500/25" : "border-rust-400/30",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={cn(
            "mono rounded-xs border px-1.5 py-0.5 text-[10px] font-semibold",
            gate.passed
              ? "border-sage-500/30 text-sage-200"
              : "border-rust-400/30 text-rust-200",
          )}
        >
          {gate.passed ? "PASS" : "FAIL"}
        </span>
        <span className="text-xs font-semibold uppercase tracking-[0.08em] text-ivory-100">
          {gate.gate}
        </span>
        <span className="mono text-[10px] text-ivory-500">
          {gate.source_mode === "live" ? "live" : "fixture"}
        </span>
        {gate.mandatory ? <span className="text-[10px] text-ivory-500">mandatory</span> : null}
      </div>
      {gate.detail ? <p className="mt-1 text-[11px] text-ivory-400">{gate.detail}</p> : null}
      {deltas.length > 0 ? (
        <table className="mt-1.5 w-full border-collapse text-[11px]">
          <thead>
            <tr className="text-left text-[10px] uppercase tracking-[0.06em] text-ivory-600">
              <th className="py-0.5 pr-2 font-normal">Metric</th>
              <th className="py-0.5 pr-2 font-normal">Baseline</th>
              <th className="py-0.5 pr-2 font-normal">Candidate</th>
              <th className="py-0.5 font-normal">Delta</th>
            </tr>
          </thead>
          <tbody>
            {deltas.map((row) => (
              <tr key={row.name} className="border-t border-graphite-700">
                <td className="py-0.5 pr-2 text-ivory-400">{humanize(row.name)}</td>
                {row.baseline === null && row.candidate === null ? (
                  <td className="mono py-0.5 text-ivory-300" colSpan={3}>
                    {formatValue(row.value)}
                  </td>
                ) : (
                  <>
                    <td className="mono py-0.5 pr-2 text-ivory-300">{formatValue(row.baseline)}</td>
                    <td className="mono py-0.5 pr-2 text-ivory-300">{formatValue(row.candidate)}</td>
                    <td
                      className={cn(
                        "mono py-0.5",
                        row.delta === null
                          ? "text-ivory-500"
                          : row.delta < 0
                            ? "text-sage-200"
                            : row.delta > 0
                              ? "text-rust-200"
                              : "text-ivory-400",
                      )}
                    >
                      {row.delta === null ? "—" : formatDelta(row.delta)}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Per-kind renderers
// ---------------------------------------------------------------------------

function detailOf(item: EvidenceItem): Dict {
  return isDict(item.detail) ? item.detail : {};
}

/** Fallback for unknown kinds: labeled key/value summary, never raw JSON. */
export const renderKeyValue: EvidenceRenderer = (item) => {
  const rows: [string, unknown][] = [["key", item.key], ["source", item.source]];
  return (
    <div className="space-y-1.5">
      <p className="text-[10px] uppercase tracking-[0.08em] text-ivory-600">
        {humanize(item.kind)} evidence
      </p>
      <KeyValueTable rows={[...rows, ...sortedEntries(detailOf(item))]} />
    </div>
  );
};

const renderVerification: EvidenceRenderer = (item) => {
  const detail = detailOf(item);
  const passed = pick(detail, ["passed", "pass", "ok"]);
  const gate: GateResult = {
    gate: String(pick(detail, ["gate", "name"]) ?? item.key),
    passed: passed === true || passed === "true" || passed === "passed",
    mandatory: detail.mandatory === true,
    detail: typeof detail.detail === "string" ? detail.detail : "",
    artifact_path: item.artifact_path,
    source_mode: item.source_mode,
    metrics: isDict(detail.metrics)
      ? detail.metrics
      : Object.fromEntries(
          sortedEntries(detail).filter(
            ([key]) => !["gate", "name", "passed", "pass", "ok", "mandatory", "detail"].includes(key),
          ),
        ),
  };
  return <GateRow gate={gate} />;
};

const renderMetricTable: EvidenceRenderer = (item) => {
  const detail = detailOf(item);
  const metrics = isDict(detail.metrics) ? detail.metrics : detail;
  const rows = sortedEntries(metrics);
  const numeric = rows.filter(([, value]) => toNumber(value) !== null);
  const other = rows.filter(([, value]) => toNumber(value) === null);
  return (
    <div className="space-y-2">
      <KeyValueTable rows={numeric.length > 0 ? numeric : rows} caption="Metrics" />
      {numeric.length > 0 && other.length > 0 ? (
        <KeyValueTable rows={other} caption="Context" />
      ) : null}
    </div>
  );
};

export interface DiffStats {
  files: string[];
  added: number;
  removed: number;
}

export function diffStats(diff: string): DiffStats {
  const files: string[] = [];
  let added = 0;
  let removed = 0;
  for (const line of diff.split(/\r?\n/)) {
    if (line.startsWith("+++ ")) {
      const path = line.slice(4).replace(/^b\//, "").trim();
      if (path && path !== "/dev/null" && !files.includes(path)) files.push(path);
    } else if (line.startsWith("+") && !line.startsWith("+++")) added += 1;
    else if (line.startsWith("-") && !line.startsWith("---")) removed += 1;
  }
  return { files, added, removed };
}

function asStringList(value: unknown): string[] {
  if (Array.isArray(value)) return value.map((entry) => formatValue(entry));
  if (typeof value === "string" && value) return [value];
  return [];
}

const renderSource: EvidenceRenderer = (item) => {
  const detail = detailOf(item);
  const diff = typeof detail.diff === "string" ? detail.diff : "";
  const stats = diff ? diffStats(diff) : null;
  const declared = asStringList(pick(detail, ["files", "file", "path", "paths"]));
  const files = [...new Set([...declared, ...(stats?.files ?? [])])];
  const lines = pick(detail, ["lines", "line", "line_range"]);
  return (
    <div className="space-y-1.5 text-[11px]">
      {files.length > 0 ? (
        <ul className="space-y-0.5">
          {files.map((file) => (
            <li key={file} className="mono break-all text-ivory-300">
              {file}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mono break-all text-ivory-300">{item.source}</p>
      )}
      {lines !== undefined ? <p className="text-ivory-500">Lines: {formatValue(lines)}</p> : null}
      {stats ? (
        <p className="mono">
          <span className="text-sage-200">+{stats.added}</span>{" "}
          <span className="text-rust-200">−{stats.removed}</span>{" "}
          <span className="text-ivory-500">
            across {stats.files.length} file{stats.files.length === 1 ? "" : "s"}
          </span>
        </p>
      ) : null}
    </div>
  );
};

interface HistoryMatch {
  id: string;
  label: string;
  score: number | null;
}

function historyMatches(detail: Dict): HistoryMatch[] {
  const raw = pick(detail, ["matches", "results", "similar", "neighbors"]);
  if (!Array.isArray(raw)) return [];
  return raw.map((entry, index) => {
    if (!isDict(entry)) return { id: String(index), label: formatValue(entry), score: null };
    const id = String(pick(entry, ["id", "incident_id", "run_id", "memory_id"]) ?? index);
    const label = formatValue(pick(entry, ["title", "summary", "root_cause", "content"]) ?? id);
    const score = toNumber(pick(entry, ["score", "similarity", "relevance"]));
    return { id, label, score };
  });
}

const renderHistory: EvidenceRenderer = (item) => {
  const matches = historyMatches(detailOf(item));
  if (matches.length === 0) return renderKeyValue(item);
  return (
    <ol className="space-y-1 text-[11px]">
      {matches.map((match, index) => (
        <li key={`${match.id}-${index}`} className="flex items-baseline gap-2">
          <span className="mono w-12 shrink-0 text-right text-brass-200">
            {match.score === null ? "—" : match.score.toFixed(2)}
          </span>
          <span className="mono shrink-0 text-ivory-500">{match.id}</span>
          <span className="min-w-0 break-words text-ivory-300">{match.label}</span>
        </li>
      ))}
    </ol>
  );
};

export function groupLogLines(detail: Dict): [string, string[]][] {
  const groups = pick(detail, ["groups", "clusters", "signatures"]);
  if (isDict(groups)) {
    return sortedEntries(groups).map(([name, lines]) => [name, asStringList(lines)]);
  }
  if (Array.isArray(groups)) {
    return groups.map((entry, index) => {
      if (isDict(entry)) {
        const name = String(pick(entry, ["name", "signature", "pattern", "category"]) ?? index);
        return [name, asStringList(pick(entry, ["lines", "examples", "samples"]) ?? entry.count)];
      }
      return [String(index), asStringList(entry)];
    });
  }
  const lines = asStringList(pick(detail, ["lines", "excerpt", "matches"]));
  const bySeverity = new Map<string, string[]>();
  for (const line of lines) {
    const severity = /\b(ERROR|FATAL|CRITICAL)\b/i.test(line)
      ? "error"
      : /\bWARN(ING)?\b/i.test(line)
        ? "warning"
        : "info";
    bySeverity.set(severity, [...(bySeverity.get(severity) ?? []), line]);
  }
  return ["error", "warning", "info"]
    .filter((key) => bySeverity.has(key))
    .map((key) => [key, bySeverity.get(key) ?? []]);
}

const renderLog: EvidenceRenderer = (item) => {
  const groups = groupLogLines(detailOf(item));
  if (groups.length === 0) return renderKeyValue(item);
  return (
    <div className="space-y-2 text-[11px]">
      {groups.map(([name, lines]) => (
        <div key={name}>
          <div className="label-caps mb-0.5">
            {humanize(name)} <span className="mono text-ivory-600">({lines.length})</span>
          </div>
          <ul className="mono space-y-0.5 text-ivory-300">
            {lines.slice(0, 8).map((line, index) => (
              <li key={index} className="break-all">
                {line}
              </li>
            ))}
            {lines.length > 8 ? <li className="text-ivory-600">+{lines.length - 8} more</li> : null}
          </ul>
        </div>
      ))}
    </div>
  );
};

const renderTool: EvidenceRenderer = (item) => {
  const detail = detailOf(item);
  const name = formatValue(pick(detail, ["tool", "name", "tool_name"]) ?? item.key);
  const status = formatValue(pick(detail, ["status", "returncode", "exit_code", "ok"]) ?? "unknown");
  const rest = sortedEntries(detail).filter(
    ([key]) => !["tool", "name", "tool_name", "status"].includes(key),
  );
  return (
    <div className="space-y-1.5 text-[11px]">
      <p>
        <span className="mono text-ivory-100">{name}</span>{" "}
        <span className="text-ivory-500">status</span>{" "}
        <span className="mono text-ivory-300">{status}</span>
      </p>
      {rest.length > 0 ? <KeyValueTable rows={rest} /> : null}
    </div>
  );
};

const renderToolforge: EvidenceRenderer = (item) => {
  const detail = detailOf(item);
  const expression = pick(detail, ["expression", "expr", "formula", "code"]);
  const value = pick(detail, ["value", "result", "output"]);
  if (expression === undefined && value === undefined) return renderKeyValue(item);
  return (
    <p className="mono break-all text-[11px]">
      <span className="text-ivory-300">{formatValue(expression)}</span>
      <span className="px-1.5 text-ivory-600">=</span>
      <span className="text-brass-200">{formatValue(value)}</span>
    </p>
  );
};

const renderOpinion: EvidenceRenderer = (item) => {
  const detail = detailOf(item);
  const agent = pick(detail, ["agent_id", "agent", "specialist"]);
  const claim = pick(detail, ["claim", "position", "finding", "diagnosis"]);
  if (agent === undefined && claim === undefined) return renderKeyValue(item);
  const confidence = toNumber(detail.confidence);
  return (
    <p className="text-[11px] text-ivory-300">
      <span className="mono text-ivory-100">{formatValue(agent)}</span>
      {confidence !== null ? (
        <span className="mono pl-1.5 text-ivory-500">({Math.round(confidence * 100)}%)</span>
      ) : null}
      <span className="block pt-0.5">{formatValue(claim)}</span>
    </p>
  );
};

/** Registry: one deterministic renderer per evidence kind. */
export const EVIDENCE_RENDERERS: Readonly<Record<string, EvidenceRenderer>> = {
  verification: renderVerification,
  gpu: renderMetricTable,
  training: renderMetricTable,
  source: renderSource,
  history: renderHistory,
  log: renderLog,
  tool: renderTool,
  toolforge: renderToolforge,
  specialist: renderOpinion,
  debate: renderOpinion,
};

export function rendererFor(kind: string): EvidenceRenderer {
  return EVIDENCE_RENDERERS[kind] ?? renderKeyValue;
}

export function renderEvidence(item: EvidenceItem): ReactNode {
  return rendererFor(item.kind)(item);
}

/** Stable sort by kind, then evidence_id. */
export function sortEvidence(items: readonly EvidenceItem[]): EvidenceItem[] {
  return items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => {
      if (a.item.kind !== b.item.kind) return a.item.kind < b.item.kind ? -1 : 1;
      if (a.item.evidence_id !== b.item.evidence_id) {
        return a.item.evidence_id < b.item.evidence_id ? -1 : 1;
      }
      return a.index - b.index;
    })
    .map(({ item }) => item);
}

export function groupByKind(items: readonly EvidenceItem[]): [string, EvidenceItem[]][] {
  const groups = new Map<string, EvidenceItem[]>();
  for (const item of sortEvidence(items)) {
    groups.set(item.kind, [...(groups.get(item.kind) ?? []), item]);
  }
  return [...groups.entries()];
}

export { sortedEntries };
