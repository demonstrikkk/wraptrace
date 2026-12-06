import type { KeyboardEvent, ReactNode } from "react";
import type { ArtifactStatus } from "../../types/api";
import { Badge } from "../ui/Badge";
import { cn } from "../../lib/utils";
import { provenanceLabel, provenanceTone, type Provenance } from "../../genui/registry";

/**
 * Status badge for an Artifact. Text + colour per Req 20.5. "Interrupted"
 * (computed by the caller via `isInterrupted`) takes precedence over the
 * raw pending/streaming label.
 *
 * Validates: Requirements 12.3, 12.4, 12.7, 20.5
 */
export function StatusBadge({
  status,
  interrupted = false,
}: {
  status: ArtifactStatus;
  interrupted?: boolean;
}) {
  // Colour mapping per design §5.2: pending/streaming = brass,
  // complete = sage, failed/interrupted = rust. The text label is always shown.
  if (interrupted) {
    return <Badge tone="rust">Interrupted</Badge>;
  }
  switch (status) {
    case "complete":
      return <Badge tone="sage">Complete</Badge>;
    case "failed":
      return <Badge tone="rust">Failed</Badge>;
    case "pending":
    case "streaming":
    default:
      return <Badge tone="brass">In progress</Badge>;
  }
}

// Design §5.2: mixed = graphite-300, unknown = graphite-400 (live = sage and
// fixture = brass come from the shared tone).
const PROVENANCE_CLASSES: Partial<Record<Provenance, string>> = {
  mixed: "border-graphite-600 bg-graphite-800 text-graphite-300",
  unknown: "border-graphite-600 bg-graphite-800 text-graphite-400",
};

/**
 * Provenance badge, reusing the existing tone/label vocabulary so artifact
 * cards look consistent with the rest of the GenUI surface.
 *
 * Validates: Requirements 11.3
 */
export function ProvenanceBadge({ provenance }: { provenance: Provenance }) {
  return (
    <Badge tone={provenanceTone(provenance)} className={PROVENANCE_CLASSES[provenance]}>
      {provenanceLabel(provenance)}
    </Badge>
  );
}

function statusAnnouncement(status: ArtifactStatus, interrupted: boolean): string {
  if (interrupted) return "Status: interrupted";
  switch (status) {
    case "complete":
      return "Status: complete";
    case "failed":
      return "Status: failed";
    default:
      return "Status: in progress";
  }
}

/**
 * Shared single-border card shell for every artifact card. Never nest one
 * ArtifactFrame inside another (Req 20.4).
 *
 * The header is keyboard- and pointer-activatable (Req 11.4): Enter, Space
 * or a click triggers `onSelect`, typically used to show the artifact's
 * related events in the Context_Inspector.
 *
 * Validates: Requirements 11.3, 11.4, 12.3, 12.4, 12.7, 20.4, 20.5
 */
export function ArtifactFrame({
  icon,
  title,
  status,
  interrupted = false,
  provenance,
  onSelect,
  children,
  className,
}: {
  icon?: ReactNode;
  title: ReactNode;
  status: ArtifactStatus;
  interrupted?: boolean;
  provenance: Provenance;
  onSelect?: () => void;
  children?: ReactNode;
  className?: string;
}) {
  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!onSelect) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onSelect();
    }
  };

  return (
    <div
      className={cn(
        "my-1.5 overflow-hidden rounded-sm border border-graphite-700 bg-graphite-900 transition-colors",
        className,
      )}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={onSelect}
        onKeyDown={handleKeyDown}
        className={cn(
          "focus-ring flex flex-wrap items-center gap-2 border-b border-graphite-700 bg-graphite-925 px-3 py-2",
          onSelect && "cursor-pointer",
        )}
      >
        {icon ? <span aria-hidden="true">{icon}</span> : null}
        <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ivory-100">{title}</span>
        <StatusBadge status={status} interrupted={interrupted} />
        <ProvenanceBadge provenance={provenance} />
        <span className="sr-only" aria-live="polite">
          {statusAnnouncement(status, interrupted)}
        </span>
      </div>
      {/* Reserve body height while incomplete so the card does not jump when content lands (design §5.1). */}
      <div
        className={cn(
          "px-3 py-2.5",
          (status === "pending" || status === "streaming") && !interrupted && "min-h-[3.5rem]",
        )}
      >
        {children}
      </div>
    </div>
  );
}
