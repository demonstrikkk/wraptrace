import { Badge } from "./Badge";
import {
  consensusTone,
  humanize,
  hypothesisTone,
  modeTone,
  runStatusTone,
  severityTone,
  verdictTone,
} from "../../lib/utils";

const RUN_LABELS: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  awaiting_approval: "Awaiting approval",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  canceled: "Cancelled",
  budget_exhausted: "Budget exhausted",
};

export function RunStatusBadge({ status, className }: { status: string; className?: string }) {
  return (
    <Badge tone={runStatusTone(status)} dot className={className}>
      {RUN_LABELS[status] ?? humanize(status)}
    </Badge>
  );
}

export function VerdictBadge({
  verdict,
  className,
}: {
  verdict: string | null | undefined;
  className?: string;
}) {
  if (!verdict) {
    return (
      <Badge tone="neutral" className={className}>
        Not verified
      </Badge>
    );
  }
  return (
    <Badge tone={verdictTone(verdict)} dot className={className}>
      {verdict}
    </Badge>
  );
}

export function ModeBadge({ mode, className }: { mode: string | null; className?: string }) {
  if (!mode) return null;
  return (
    <Badge tone={modeTone(mode)} mono className={className} title={`Execution layer: ${mode}`}>
      {mode}
    </Badge>
  );
}

export function ConsensusBadge({
  status,
  className,
}: {
  status: string | null | undefined;
  className?: string;
}) {
  if (!status) {
    return (
      <Badge tone="neutral" className={className}>
        No consensus
      </Badge>
    );
  }
  return (
    <Badge tone={consensusTone(status)} className={className}>
      {humanize(status)}
    </Badge>
  );
}

export function SeverityBadge({
  severity,
  className,
}: {
  severity: string | null | undefined;
  className?: string;
}) {
  if (!severity) return null;
  return (
    <Badge tone={severityTone(severity)} className={className}>
      {severity}
    </Badge>
  );
}

export function HypothesisStatusBadge({
  status,
  className,
}: {
  status: string;
  className?: string;
}) {
  return (
    <Badge tone={hypothesisTone(status)} className={className}>
      {humanize(status)}
    </Badge>
  );
}
