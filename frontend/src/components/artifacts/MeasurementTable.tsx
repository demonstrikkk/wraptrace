import type { Measurement } from "../../types/api";
import { ProvenanceBadge } from "./ArtifactFrame";

/**
 * Simple table rendering of measurements: name, value, unit-or-"unit
 * unknown", provenance badge per row.
 *
 * Validates: Requirements 14.1, 14.2, 14.4
 */
export function MeasurementTable({ measurements }: { measurements: Measurement[] }) {
  return (
    <table className="w-full text-xs text-ivory-400">
      <thead>
        <tr className="border-b border-graphite-700 text-left text-[10px] uppercase tracking-[0.08em] text-ivory-600">
          <th className="py-1 pr-2 font-medium">Name</th>
          <th className="py-1 pr-2 font-medium">Value</th>
          <th className="py-1 pr-2 font-medium">Unit</th>
          <th className="py-1 font-medium">Provenance</th>
        </tr>
      </thead>
      <tbody>
        {measurements.map((measurement, index) => (
          <tr key={`${measurement.name}-${index}`} className="border-b border-graphite-800/60 last:border-b-0">
            <td className="py-1 pr-2 text-ivory-300">{measurement.name}</td>
            <td className="mono py-1 pr-2 text-ivory-200">{measurement.value}</td>
            <td className="py-1 pr-2 text-ivory-500">{measurement.unit ?? "unit unknown"}</td>
            <td className="py-1">
              <ProvenanceBadge provenance={measurement.provenance ?? "unknown"} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
