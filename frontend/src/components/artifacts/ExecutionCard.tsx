import type { ArtifactEnvelope } from "../../types/api";
import { ArtifactFrame } from "./ArtifactFrame";
import { na } from "./format";

/**
 * Renders an `execution` Artifact: command, status, start time, duration
 * (only when complete), exit code when present, and a collapsible output
 * excerpt.
 *
 * Validates: Requirements 11.2, 11.3, 12.6
 */
export function ExecutionCard({
  envelope,
  onSelect,
  interrupted = false,
}: {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}) {
  const payload = envelope.payload;
  const command = typeof payload.command === "string" ? payload.command : undefined;
  const tool = typeof payload.tool === "string" ? payload.tool : undefined;
  const startedAt = typeof payload.started_at === "string" ? payload.started_at : undefined;
  const elapsedS = typeof payload.elapsed_s === "number" ? payload.elapsed_s : undefined;
  const exitCode = typeof payload.exit_code === "number" ? payload.exit_code : undefined;
  const outputExcerpt = typeof payload.output_excerpt === "string" ? payload.output_excerpt : undefined;

  return (
    <ArtifactFrame
      title={<span className="mono">{na(command ?? tool)}</span>}
      status={envelope.status}
      interrupted={interrupted}
      provenance={envelope.provenance}
      onSelect={onSelect}
    >
      <div className="space-y-2 text-xs text-ivory-400">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
          <dt className="text-ivory-600">Started</dt>
          <dd className="mono text-ivory-300">{na(startedAt)}</dd>
          {envelope.status === "complete" ? (
            <>
              <dt className="text-ivory-600">Duration</dt>
              <dd className="mono text-ivory-300">
                {elapsedS !== undefined ? `${elapsedS}s` : "not available"}
              </dd>
            </>
          ) : null}
          {exitCode !== undefined ? (
            <>
              <dt className="text-ivory-600">Exit code</dt>
              <dd className="mono text-ivory-300">{exitCode}</dd>
            </>
          ) : null}
        </dl>
        {outputExcerpt ? (
          <details className="rounded-xs border border-graphite-700 bg-graphite-950">
            <summary className="cursor-pointer px-2 py-1 text-[11px] text-ivory-300">Output</summary>
            <pre className="mono max-h-64 overflow-auto px-2 py-1.5 text-[10px] text-ivory-500">
              {outputExcerpt}
            </pre>
          </details>
        ) : null}
      </div>
    </ArtifactFrame>
  );
}
