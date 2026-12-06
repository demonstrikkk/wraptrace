import type { ArtifactEnvelope } from "../../types/api";
import { ArtifactFrame } from "./ArtifactFrame";
import { Badge } from "../ui/Badge";
import { na } from "./format";

interface CheckItem {
  name?: string;
  result?: string;
  detail?: string;
}

const RESULT_TONE: Record<string, "neutral" | "brass" | "sage" | "rust" | "steel"> = {
  passed: "sage",
  failed: "rust",
  skipped: "neutral",
};

/**
 * Renders a `verification_summary` Artifact: a counts row (computed from
 * `checks` when `counts` is missing) and a checks list.
 *
 * Validates: Requirements 13.2, 20.4
 */
export function VerificationSummaryCard({
  envelope,
  onSelect,
  interrupted = false,
}: {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}) {
  const payload = envelope.payload;
  const checks: CheckItem[] = Array.isArray(payload.checks) ? (payload.checks as CheckItem[]) : [];
  const rawCounts =
    payload.counts && typeof payload.counts === "object" && !Array.isArray(payload.counts)
      ? (payload.counts as Record<string, unknown>)
      : undefined;

  const counts = rawCounts
    ? {
        passed: typeof rawCounts.passed === "number" ? rawCounts.passed : 0,
        failed: typeof rawCounts.failed === "number" ? rawCounts.failed : 0,
        skipped: typeof rawCounts.skipped === "number" ? rawCounts.skipped : 0,
      }
    : checks.reduce(
        (acc, check) => {
          if (check.result === "passed") acc.passed += 1;
          else if (check.result === "failed") acc.failed += 1;
          else if (check.result === "skipped") acc.skipped += 1;
          return acc;
        },
        { passed: 0, failed: 0, skipped: 0 },
      );

  return (
    <ArtifactFrame
      title={`Verification attempt ${na(payload.attempt)}`}
      status={envelope.status}
      interrupted={interrupted}
      provenance={envelope.provenance}
      onSelect={onSelect}
    >
      <div className="space-y-2 text-xs text-ivory-400">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="sage">{counts.passed} passed</Badge>
          <Badge tone="rust">{counts.failed} failed</Badge>
          <Badge tone="neutral">{counts.skipped} skipped</Badge>
        </div>
        {checks.length > 0 ? (
          <ul className="space-y-1">
            {checks.map((check, index) => (
              <li
                key={`${check.name ?? "check"}-${index}`}
                className="flex items-center justify-between gap-2 rounded-xs border border-graphite-700 bg-graphite-950 px-2 py-1"
              >
                <span className="truncate text-[11px] text-ivory-300">{na(check.name)}</span>
                <Badge tone={RESULT_TONE[check.result ?? ""] ?? "neutral"}>{na(check.result)}</Badge>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[11px] text-ivory-500">not available</p>
        )}
      </div>
    </ArtifactFrame>
  );
}
