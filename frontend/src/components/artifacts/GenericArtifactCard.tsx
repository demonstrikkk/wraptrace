import type { ArtifactEntry } from "../../genui/artifacts";
import { ArtifactFrame } from "./ArtifactFrame";
import { na } from "./format";

/**
 * Fallback card for Unknown_Artifacts (no registered renderer for the
 * type/schema_version) and for invalid artifact entries. Never renders raw
 * HTML — the payload/raw value is always shown as formatted JSON text.
 *
 * Validates: Requirements 11.5, 3.6
 */
export function GenericArtifactCard({ entry }: { entry: ArtifactEntry }) {
  if (entry.kind === "invalid") {
    return (
      <ArtifactFrame title="Unrecognised artifact" status="failed" provenance="unknown">
        <div className="space-y-2 text-xs text-ivory-400">
          <div>
            <span className="label-caps mr-2">Validation errors</span>
            <ul className="mt-1 list-inside list-disc space-y-0.5 text-rust-200">
              {entry.errors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          </div>
          <div>
            <span className="label-caps">Raw value</span>
            <pre className="mono mt-1 max-h-64 overflow-auto rounded-xs border border-graphite-700 bg-graphite-950 p-2 text-[10px] text-ivory-500">
              {JSON.stringify(entry.raw, null, 2)}
            </pre>
          </div>
        </div>
      </ArtifactFrame>
    );
  }

  const { envelope } = entry;
  return (
    <ArtifactFrame
      title={`${na(envelope.type)} artifact`}
      status={envelope.status}
      provenance={envelope.provenance}
    >
      <div className="space-y-2 text-xs text-ivory-400">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
          <dt className="text-ivory-600">Type</dt>
          <dd className="mono text-ivory-300">{na(envelope.type)}</dd>
          <dt className="text-ivory-600">Schema version</dt>
          <dd className="mono text-ivory-300">{na(envelope.schema_version)}</dd>
          <dt className="text-ivory-600">Status</dt>
          <dd className="mono text-ivory-300">{na(envelope.status)}</dd>
        </dl>
        <div>
          <span className="label-caps">Payload</span>
          <pre className="mono mt-1 max-h-64 overflow-auto rounded-xs border border-graphite-700 bg-graphite-950 p-2 text-[10px] text-ivory-500">
            {JSON.stringify(envelope.payload, null, 2)}
          </pre>
        </div>
      </div>
    </ArtifactFrame>
  );
}
