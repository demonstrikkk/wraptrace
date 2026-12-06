import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { TimelineEvent } from "../../types/api";
import { resolveCard } from "../../genui/registry";
import { EventCard } from "./EventCard";

function event(overrides: Record<string, unknown> = {}): TimelineEvent {
  return {
    ts: "2026-12-06T05:00:00+00:00",
    run_id: "WT-001",
    node: "run_experiment",
    message: "benchmark_config_override -> ok",
    ...overrides,
  };
}

describe("EventCard", () => {
  it("renders a measurement with its recorded precision", () => {
    render(
      <EventCard
        spec={resolveCard(
          event({ samples_per_second: 8820.19, overrides: { num_workers: 4 } }),
        )}
      />,
    );
    expect(screen.getByText("Benchmark executed")).toBeInTheDocument();
    expect(screen.getByText("8,820.19 samples/s")).toBeInTheDocument();
    expect(screen.getByText("Num Workers")).toBeInTheDocument();
  });

  it("carries a provenance badge for fixture data", () => {
    render(
      <EventCard
        spec={resolveCard(event({ source_mode: "fixture", samples_per_second: 8820 }))}
      />,
    );
    expect(screen.getByText("fixture data")).toBeInTheDocument();
  });

  it("shows the unmapped fallback for an unknown node", () => {
    render(
      <EventCard
        spec={resolveCard(
          event({
            node: "quantum_probe",
            message: "telemetry from a node this build has never seen",
            confidence: 0.87,
          }),
        )}
      />,
    );
    expect(screen.getByText("Quantum Probe")).toBeInTheDocument();
    expect(screen.getByText("unmapped")).toBeInTheDocument();
    expect(screen.getByText(/Unrecognised node/)).toBeInTheDocument();
    expect(screen.getByText("0.87")).toBeInTheDocument();
  });

  it("does not claim provenance when the payload is silent", () => {
    render(<EventCard spec={resolveCard(event())} />);
    expect(screen.queryByText(/data$/)).toBeNull();
  });

  it("renders a verification badge and tone without inventing a verdict", () => {
    render(
      <EventCard
        spec={resolveCard(
          event({ node: "verify", status: "INCONCLUSIVE", blocked_by_fixture: true }),
        )}
      />,
    );
    expect(screen.getByText("INCONCLUSIVE")).toBeInTheDocument();
    expect(screen.getByText("fixture-blocked")).toBeInTheDocument();
  });
});
