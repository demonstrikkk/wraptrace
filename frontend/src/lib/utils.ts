import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  }).format(value);
}

export function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${value.toFixed(digits)}%`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "—";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return `${minutes}m ${rest}s`;
}

export function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value: string | null | undefined): string {
  const date = parseDate(value);
  if (!date) return "—";
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

export function formatDate(value: string | null | undefined): string {
  const date = parseDate(value);
  if (!date) return "—";
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  }).format(date);
}

export function formatTime(value: string | null | undefined): string {
  const date = parseDate(value);
  if (!date) return "—";
  return new Intl.DateTimeFormat("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

export function timeAgo(value: string | null | undefined): string {
  const date = parseDate(value);
  if (!date) return "—";
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const abs = Math.abs(seconds);
  const formatter = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });
  if (abs < 60) return formatter.format(seconds, "second");
  if (abs < 3600) return formatter.format(Math.round(seconds / 60), "minute");
  if (abs < 86400) return formatter.format(Math.round(seconds / 3600), "hour");
  if (abs < 86400 * 30) return formatter.format(Math.round(seconds / 86400), "day");
  if (abs < 86400 * 365) {
    return formatter.format(Math.round(seconds / (86400 * 30)), "month");
  }
  return formatter.format(Math.round(seconds / (86400 * 365)), "year");
}

export function truncateMiddle(value: string, head = 8, tail = 4): string {
  if (value.length <= head + tail + 1) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

export function humanize(value: string | null | undefined): string {
  if (!value) return "Unknown";
  return value
    .replace(/[_-]+/g, " ")
    .toLowerCase()
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function pluralize(count: number, singular: string, plural?: string): string {
  return count === 1 ? singular : (plural ?? `${singular}s`);
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function safeNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function safeString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

export function percentOf(value: number | null, total: number | null): number | null {
  if (value === null || total === null || total === 0) return null;
  return (value / total) * 100;
}

export function classNamesForTone(
  tone: "neutral" | "brass" | "sage" | "rust" | "steel",
): string {
  switch (tone) {
    case "brass":
      return "border-brass-500/35 bg-brass-500/10 text-brass-200";
    case "sage":
      return "border-sage-500/35 bg-sage-500/10 text-sage-200";
    case "rust":
      return "border-rust-400/35 bg-rust-500/10 text-rust-200";
    case "steel":
      return "border-steel-400/30 bg-steel-400/10 text-steel-100";
    default:
      return "border-graphite-600 bg-graphite-800 text-ivory-300";
  }
}

export type Tone = "neutral" | "brass" | "sage" | "rust" | "steel";

export function runStatusTone(status: string | null | undefined): Tone {
  switch ((status ?? "").toLowerCase()) {
    case "completed":
    case "passed":
      return "sage";
    case "awaiting_approval":
    case "budget_exhausted":
      return "brass";
    case "running":
      return "steel";
    case "failed":
    case "rejected":
      return "rust";
    default:
      return "neutral";
  }
}

export function verdictTone(verdict: string | null | undefined): Tone {
  switch (verdict) {
    case "PASS":
      return "sage";
    case "REJECT":
      return "rust";
    case "INCONCLUSIVE":
      return "brass";
    default:
      return "neutral";
  }
}

export function consensusTone(status: string | null | undefined): Tone {
  switch (status) {
    case "CONSENSUS":
      return "sage";
    case "QUALIFIED_CONSENSUS":
      return "brass";
    case "UNRESOLVED":
      return "rust";
    default:
      return "neutral";
  }
}

export function hypothesisTone(status: string | null | undefined): Tone {
  switch (status) {
    case "SUPPORTED":
      return "sage";
    case "CONTRADICTED":
      return "rust";
    case "UNRESOLVED":
      return "brass";
    default:
      return "steel";
  }
}

export function evidenceWeightLabel(weight: number): string {
  switch (weight) {
    case 3:
      return "Measurement";
    case 2:
      return "Repository";
    case 1:
      return "Extraction";
    case 0:
      return "Assertion";
    default:
      return "Evidence";
  }
}

export function evidenceTone(weight: number): Tone {
  if (weight >= 3) return "sage";
  if (weight === 2) return "steel";
  if (weight === 1) return "brass";
  return "rust";
}

export function modeTone(mode: string | null | undefined): Tone {
  switch (mode) {
    case "live":
      return "sage";
    case "fixture":
      return "brass";
    case "mixed":
      return "steel";
    default:
      return "neutral";
  }
}

export function severityTone(severity: string | null | undefined): Tone {
  switch (severity) {
    case "CRITICAL":
    case "HIGH":
      return "rust";
    case "MEDIUM":
      return "brass";
    case "LOW":
      return "sage";
    default:
      return "neutral";
  }
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function stringifyValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
