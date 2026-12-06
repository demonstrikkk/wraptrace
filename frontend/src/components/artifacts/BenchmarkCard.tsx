import type { ArtifactEnvelope, Measurement } from "../../types/api";
import { ArtifactFrame } from "./ArtifactFrame";
import { MeasurementTable } from "./MeasurementTable";
import { na } from "./format";

function isMeasurementArray(value: unknown): value is Measurement[] {
  return (
    Array.isArray(value) &&
    value.every((item) => item && typeof item === "object" && typeof (item as Measurement).name === "string")
  );
}

/**
 * Renders a `benchmark` Artifact. Shows no table at all when there are no
 * measurements (Req 14.3) — never an empty table or placeholder chart.
 *
 * Validates: Requirements 14.1, 14.2, 14.3
 */
export function BenchmarkCard({
  envelope,
  onSelect,
  interrupted = false,
}: {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}) {
  const measurements = isMeasurementArray(envelope.payload.measurements)
    ? envelope.payload.measurements
    : [];

  return (
    <ArtifactFrame
      title={`Benchmark · experiment ${na(envelope.payload.experiment)}`}
      status={envelope.status}
      interrupted={interrupted}
      provenance={envelope.provenance}
      onSelect={onSelect}
    >
      {measurements.length > 0 ? (
        <MeasurementTable measurements={measurements} />
      ) : (
        <p className="text-[11px] text-ivory-500">No measurements recorded</p>
      )}
    </ArtifactFrame>
  );
}
