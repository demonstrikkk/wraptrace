import type { TimelineEvent } from "../types/api";
import {
  consensusTone,
  evidenceTone,
  evidenceWeightLabel,
  humanize,
  safeNumber,
  safeString,
  type Tone,
  verdictTone,
} from "../lib/utils";

/**
 * Deterministic GenUI registry.
 *
 * The interface decides what a node *means* using the event's own payload —
 * never a model call, never string sniffing of prose. That keeps every card
 * auditable: given the event, the same card always renders.
 *
 * The registry is intentionally total. `resolveCard` accepts any event,
 * including node types this build has never seen, and always returns a spec.
 * `kind: "unknown"` is a first-class outcome rendered by the fallback card,
 * not an error path.
 */

export type CardIcon =
  | "experiment"
  | "evidence"
  | "consensus"
  | "verification"
  | "report"
  | "patch"
  | "approval"
  | "diagnostics"
  | "debate"
  | "tool"
  | "error"
  | "generic";

export type Provenance = "live" | "fixture" | "mixed" | "unknown";

export interface CardMetric {
  label: string;
  value: string;
  tone?: Tone;
}

export interface CardBadge {
  label: string;
  tone: Tone;
}

export interface CardSpec {
  kind: string;
  icon: CardIcon;
  node: string;
  title: string;
  subtitle?: string;
  body?: string;
  tone: Tone;
  badges: CardBadge[];
  metrics: CardMetric[];
  details: Array<{ label: string; value: string }>;
  provenance: Provenance;
  artifact?: string;
  files?: string[];
  raw: TimelineEvent;
}

const KNOWN_NODES = new Set([
  "intake",
  "preprocess_logs",
  "extract_incident",
  "classify_incident",
  "route_incident",
  "retrieve_history",
  "reproduce_incident",
  "gpu_diagnostics",
  "training_diagnostics",
  "source_inspection",
  "analyze_logs",
  "debate_entry",
  "aggregate_opinions",
  "increment_round",
  "cross_agent_critique",
  "specialist_response",
  "gpu_specialist",
  "ml_specialist",
  "code_specialist",
  "consensus_round",
  "run_experiment",
  "debate_exit",
  "tool",
  "tool_execution",
  "recommend",
  "human_review",
  "patch_proposal",
  "approval_gate",
  "apply_patch",
  "verify",
  "retry_prepare",
  "retry_router",
  "final_report",
  "promote_patch",
  "error",
]);

/** Numeric payload fields that read as a measurement rather than an id. */
const MEASUREMENT_FIELDS: Record<string, { label: string; unit?: string }> = {
  samples_per_second: { label: "Throughput", unit: " samples/s" },
  throughput: { label: "Throughput" },
  latency_ms: { label: "Latency", unit: " ms" },
  elapsed_s: { label: "Elapsed" },
  duration_s: { label: "Duration" },
  gpu_utilization: { label: "GPU utilisation", unit: "%" },
  memory_used_mb: { label: "Memory", unit: " MB" },
  support_weight: { label: "Support weight" },
  confidence: { label: "Confidence" },
  similarity: { label: "Similarity" },
  round: { label: "Round" },
  sequence: { label: "Sequence" },
};

function formatMeasurement(key: string, value: number): string {
  const spec = MEASUREMENT_FIELDS[key];
  const rendered = new Intl.NumberFormat("en-US", {
    // Keep the recorded precision of a measurement (8820.19), without padding
    // integers or naturally short values with fake trailing zeros.
    maximumFractionDigits: 2,
    minimumFractionDigits: 0,
  }).format(value);
  return `${rendered}${spec?.unit ?? ""}`;
}

function provenanceFor(event: TimelineEvent): Provenance {
  const source = safeString(event.source_mode);
  if (source === "live" || source === "fixture") return source;
  if (event.blocked_by_fixture === true) return "fixture";
  const mode = safeString(event.mode ?? event.run_mode);
  if (mode === "live" || mode === "fixture" || mode === "mixed") return mode;
  return "unknown";
}

function collectMetrics(event: TimelineEvent): CardMetric[] {
  const metrics: CardMetric[] = [];
  for (const [key, spec] of Object.entries(MEASUREMENT_FIELDS)) {
    const value = safeNumber(event[key]);
    if (value !== null) {
      metrics.push({ label: spec.label, value: formatMeasurement(key, value) });
    }
  }
  return metrics;
}

function collectDetails(event: TimelineEvent): Array<{ label: string; value: string }> {
  const details: Array<{ label: string; value: string }> = [];
  if (event.overrides && typeof event.overrides === "object" && !Array.isArray(event.overrides)) {
    for (const [key, value] of Object.entries(event.overrides as Record<string, unknown>)) {
      details.push({ label: humanize(key), value: String(value) });
    }
  }
  if (typeof event.mode === "string" && event.node === "apply_patch") {
    details.push({ label: "Apply mode", value: event.mode });
  }
  if (typeof event.mode === "string" && event.node === "patch_proposal") {
    details.push({ label: "Proposal mode", value: event.mode });
  }
  if (typeof event.next_action === "string") {
    details.push({ label: "Next action", value: humanize(event.next_action) });
  }
  if (typeof event.consensus === "string") {
    details.push({ label: "Consensus", value: humanize(event.consensus) });
  }
  if (typeof event.decision === "string") {
    details.push({ label: "Decision", value: humanize(event.decision) });
  }
  if (typeof event.agent === "string") {
    details.push({ label: "Agent", value: humanize(event.agent) });
  }
  return details;
}

function baseSpec(event: TimelineEvent, partial: Partial<CardSpec>): CardSpec {
  const node = safeString(event.node) || "unknown";
  return {
    kind: partial.kind ?? (KNOWN_NODES.has(node) ? node : "unknown"),
    icon: partial.icon ?? "generic",
    node,
    title: partial.title ?? humanize(node),
    subtitle: partial.subtitle,
    body: partial.body ?? (safeString(event.message) || undefined),
    tone: partial.tone ?? "neutral",
    badges: partial.badges ?? [],
    metrics: partial.metrics ?? collectMetrics(event),
    details: partial.details ?? collectDetails(event),
    provenance: partial.provenance ?? provenanceFor(event),
    artifact: partial.artifact ?? (safeString(event.artifact) || undefined),
    files: partial.files ?? (Array.isArray(event.files) ? event.files.map(String) : undefined),
    raw: event,
  };
}

export function resolveCard(event: TimelineEvent): CardSpec {
  const node = safeString(event.node);

  if (node === "error") {
    return baseSpec(event, {
      kind: "error",
      icon: "error",
      title: "Node failed",
      tone: "rust",
      metrics: [],
      details: [],
    });
  }

  switch (node) {
    case "run_experiment": {
      const throughput = safeNumber(event.samples_per_second);
      return baseSpec(event, {
        kind: "experiment",
        icon: "experiment",
        title: "Benchmark executed",
        subtitle: throughput !== null ? "Measured on the isolated copy" : undefined,
        tone: "steel",
        badges: throughput !== null ? [{ label: "measured", tone: "steel" }] : [],
      });
    }

    case "evidence": {
      const weight = safeNumber(event.weight) ?? 0;
      const key = safeString(event.key);
      return baseSpec(event, {
        kind: "evidence",
        icon: "evidence",
        title: key || "Evidence recorded",
        subtitle: evidenceWeightLabel(weight),
        tone: evidenceTone(weight),
        badges: [
          { label: `weight ${weight}`, tone: evidenceTone(weight) },
          ...(event.trusted === false ? [{ label: "untrusted", tone: "rust" as Tone }] : []),
        ],
        metrics: [],
        details: [],
      });
    }

    case "consensus_round": {
      const status = safeString(event.status);
      return baseSpec(event, {
        kind: "consensus",
        icon: "consensus",
        title: status ? humanize(status) : "Consensus updated",
        tone: consensusTone(status),
        badges: [{ label: humanize(status || "consensus"), tone: consensusTone(status) }],
      });
    }

    case "aggregate_opinions": {
      const supported = safeNumber(event.supported);
      return baseSpec(event, {
        kind: "consensus",
        icon: "consensus",
        title: "Opinions aggregated",
        tone: "steel",
        badges:
          supported !== null ? [{ label: `${supported} supported`, tone: "sage" }] : [],
        metrics: [],
      });
    }

    case "verify": {
      const status = safeString(event.status);
      return baseSpec(event, {
        kind: "verification",
        icon: "verification",
        title: "Verification verdict",
        tone: verdictTone(status),
        badges: [
          { label: status || "unknown", tone: verdictTone(status) },
          ...(event.blocked_by_fixture === true
            ? [{ label: "fixture-blocked", tone: "brass" as Tone }]
            : []),
        ],
        metrics: [],
      });
    }

    case "final_report":
      return baseSpec(event, {
        kind: "report",
        icon: "report",
        title: "Report written",
        tone: "sage",
        badges: safeString(event.status)
          ? [{ label: humanize(safeString(event.status)), tone: verdictTone(safeString(event.status).toUpperCase()) }]
          : [],
        metrics: [],
      });

    case "patch_proposal":
    case "apply_patch":
      return baseSpec(event, {
        kind: "patch",
        icon: "patch",
        title: node === "apply_patch" ? "Patch applied to worktree" : "Patch proposed",
        tone: "brass",
        metrics: [],
      });

    case "approval_gate":
      return baseSpec(event, {
        kind: "approval",
        icon: "approval",
        title: "Human gate",
        tone: "brass",
        metrics: [],
      });

    case "recommend":
      return baseSpec(event, {
        kind: "recommendation",
        icon: "consensus",
        title: "Repair decision",
        tone: "brass",
        metrics: [],
      });

    case "debate_entry":
    case "debate_exit":
    case "increment_round":
    case "cross_agent_critique":
    case "specialist_response":
    case "gpu_specialist":
    case "ml_specialist":
    case "code_specialist":
      return baseSpec(event, {
        kind: "debate",
        icon: "debate",
        title: humanize(node),
        tone: "steel",
        metrics: [],
      });

    case "gpu_diagnostics":
    case "training_diagnostics":
    case "source_inspection":
    case "analyze_logs":
    case "reproduce_incident":
    case "retrieve_history":
    case "preprocess_logs":
      return baseSpec(event, {
        kind: "diagnostics",
        icon: "diagnostics",
        title: humanize(node),
        tone: "neutral",
      });

    case "tool":
    case "tool_execution":
      return baseSpec(event, {
        kind: "tool",
        icon: "tool",
        title: safeString(event.tool) || "Tool call",
        tone: "neutral",
        metrics: [],
        badges: safeString(event.status)
          ? [{ label: safeString(event.status), tone: "neutral" }]
          : [],
      });

    case "intake":
    case "extract_incident":
    case "classify_incident":
    case "route_incident":
      return baseSpec(event, { kind: "intake", icon: "generic", tone: "neutral" });

    default:
      break;
  }

  // Unknown node: still structured, still readable.
  return baseSpec(event, {
    kind: "unknown",
    icon: "generic",
    title: node ? humanize(node) : "Backend event",
    subtitle: "Unrecognised node — showing the raw payload",
    tone: "neutral",
    badges: [{ label: "unmapped", tone: "neutral" }],
    metrics: collectMetrics(event),
  });
}

/** Tool parts use the same tone vocabulary as event cards. */
export function toolStateTone(state: string): Tone {
  if (state === "error") return "rust";
  if (state === "output-available") return "sage";
  return "steel";
}

export function provenanceTone(provenance: Provenance): Tone {
  if (provenance === "fixture") return "brass";
  if (provenance === "mixed") return "steel";
  if (provenance === "live") return "sage";
  return "neutral";
}

export function provenanceLabel(provenance: Provenance): string {
  if (provenance === "fixture") return "fixture";
  if (provenance === "mixed") return "mixed";
  if (provenance === "live") return "live";
  return "unknown";
}
