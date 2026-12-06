import { describe, expect, it } from "vitest";
import type { TimelineEvent } from "../types/api";
import { provenanceLabel, resolveCard, toolStateTone } from "./registry";

function event(overrides: Record<string, unknown> = {}): TimelineEvent {
  return {
    ts: "2026-12-06T00:00:00+00:00",
    run_id: "WT-001",
    node: "run_experiment",
    message: "ok",
    ...overrides,
  };
}

describe("resolveCard", () => {
  it("maps a known node to a typed card", () => {
    const spec = resolveCard(event({ samples_per_second: 8820.19 }));
    expect(spec.kind).toBe("experiment");
    expect(spec.title).toBe("Benchmark executed");
    expect(spec.metrics).toContainEqual({
      label: "Throughput",
      value: "8,820.19 samples/s",
    });
    expect(spec.badges.map((badge) => badge.label)).toContain("measured");
  });

  it("keeps recorded precision instead of rounding to one decimal", () => {
    const spec = resolveCard(event({ samples_per_second: 8820.19 }));
    const throughput = spec.metrics.find((metric) => metric.label === "Throughput");
    expect(throughput?.value).toBe("8,820.19 samples/s");
  });

  it("does not pad an integer measurement with fake decimals", () => {
    const spec = resolveCard(event({ samples_per_second: 8820 }));
    const throughput = spec.metrics.find((metric) => metric.label === "Throughput");
    expect(throughput?.value).toBe("8,820 samples/s");
  });

  it("renders an unknown node as a readable, inspectable card", () => {
    const raw = event({
      node: "quantum_probe",
      message: "telemetry from a node this build has never seen",
      confidence: 0.87,
    });
    const spec = resolveCard(raw);
    expect(spec.kind).toBe("unknown");
    expect(spec.title).toBe("Quantum Probe");
    expect(spec.subtitle).toMatch(/unrecognised node/i);
    expect(spec.badges).toContainEqual({ label: "unmapped", tone: "neutral" });
    expect(spec.metrics).toContainEqual({ label: "Confidence", value: "0.87" });
    expect(spec.raw).toBe(raw);
  });

  it("is total: a payload with no node still returns a card", () => {
    const spec = resolveCard(event({ node: "", message: "" }));
    expect(spec.kind).toBe("unknown");
    expect(spec.title).toBe("Backend event");
  });

  it("is total: a payload with non-string fields does not throw", () => {
    expect(() =>
      resolveCard(
        event({ node: 42, message: null, samples_per_second: "fast", overrides: "nope" }),
      ),
    ).not.toThrow();
  });

  it("is deterministic for the same payload", () => {
    const raw = event({ node: "verify", status: "INCONCLUSIVE", blocked_by_fixture: true });
    expect(resolveCard(raw)).toEqual(resolveCard(raw));
  });

  it("flags a fixture verdict as fixture-blocked", () => {
    const spec = resolveCard(
      event({ node: "verify", status: "INCONCLUSIVE", blocked_by_fixture: true }),
    );
    expect(spec.kind).toBe("verification");
    expect(spec.provenance).toBe("fixture");
    expect(spec.badges.map((badge) => badge.label)).toEqual(
      expect.arrayContaining(["INCONCLUSIVE", "fixture-blocked"]),
    );
  });

  it("maps an error node to the error card", () => {
    const spec = resolveCard(event({ node: "error" }));
    expect(spec.kind).toBe("error");
    expect(spec.tone).toBe("rust");
  });

  it("falls back to unknown for a node missing from the set but not the switch", () => {
    const spec = resolveCard(event({ node: "not_a_real_stage" }));
    expect(spec.kind).toBe("unknown");
  });
});

describe("provenance", () => {
  it("reads source_mode first", () => {
    expect(resolveCard(event({ source_mode: "fixture" })).provenance).toBe("fixture");
    expect(resolveCard(event({ source_mode: "live" })).provenance).toBe("live");
  });

  it("treats a fixture-blocked event as fixture data", () => {
    expect(resolveCard(event({ node: "verify", blocked_by_fixture: true })).provenance).toBe(
      "fixture",
    );
  });

  it("accepts mixed mode", () => {
    expect(resolveCard(event({ mode: "mixed" })).provenance).toBe("mixed");
  });

  it("reports unknown when the payload says nothing", () => {
    expect(resolveCard(event()).provenance).toBe("unknown");
    expect(provenanceLabel("unknown")).toBe("unknown");
  });
});

describe("toolStateTone", () => {
  it("separates running, complete and failed", () => {
    expect(toolStateTone("input-streaming")).toBe("steel");
    expect(toolStateTone("output-available")).toBe("sage");
    expect(toolStateTone("error")).toBe("rust");
  });
});
