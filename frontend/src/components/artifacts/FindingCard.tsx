import type { ArtifactEnvelope } from "../../types/api";
import { ArtifactFrame } from "./ArtifactFrame";
import { Badge } from "../ui/Badge";
import { na } from "./format";

const SEVERITY_TONE: Record<string, "neutral" | "brass" | "sage" | "rust" | "steel"> = {
  info: "steel",
  low: "sage",
  medium: "brass",
  high: "rust",
  critical: "rust",
};

/**
 * Renders a `finding` Artifact: title, severity, summary, evidence
 * references, affected files, risks.
 *
 * Validates: Requirements 11.1, 11.3, 12.6
 */
export function FindingCard({
  envelope,
  onSelect,
  interrupted = false,
}: {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}) {
  const payload = envelope.payload;
  const title = typeof payload.title === "string" ? payload.title : undefined;
  const severity = typeof payload.severity === "string" ? payload.severity : undefined;
  const summary = typeof payload.summary === "string" ? payload.summary : undefined;
  const evidenceIds = Array.isArray(payload.evidence_ids) ? payload.evidence_ids : [];
  const affectedFiles = Array.isArray(payload.affected_files) ? payload.affected_files : [];
  const risks = Array.isArray(payload.risks) ? payload.risks : [];

  return (
    <ArtifactFrame
      title={na(title)}
      status={envelope.status}
      interrupted={interrupted}
      provenance={envelope.provenance}
      onSelect={onSelect}
    >
      <div className="space-y-2 text-xs text-ivory-400">
        {severity ? (
          <Badge tone={SEVERITY_TONE[severity] ?? "neutral"} mono={false}>
            {severity}
          </Badge>
        ) : null}
        <p className="leading-relaxed text-ivory-300">{na(summary)}</p>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
          <dt className="text-ivory-600">Evidence</dt>
          <dd className="mono text-ivory-300">
            {evidenceIds.length > 0
              ? `${evidenceIds.length} evidence item${evidenceIds.length === 1 ? "" : "s"}`
              : "not available"}
          </dd>
        </dl>
        {affectedFiles.length > 0 ? (
          <div>
            <span className="label-caps">Affected files</span>
            <ul className="mt-1 space-y-0.5">
              {affectedFiles.map((file) => (
                <li key={String(file)} className="mono truncate text-[11px] text-ivory-300">
                  {String(file)}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {risks.length > 0 ? (
          <div>
            <span className="label-caps">Risks</span>
            <ul className="mt-1 list-inside list-disc space-y-0.5">
              {risks.map((risk) => (
                <li key={String(risk)} className="text-[11px] text-ivory-300">
                  {String(risk)}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </ArtifactFrame>
  );
}
