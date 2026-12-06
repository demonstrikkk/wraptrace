import { describe, expect, it } from "vitest";
import { normaliseHealth } from "./client";

describe("normaliseHealth", () => {
  it("fills a conservative default for an empty body", () => {
    const health = normaliseHealth({});
    expect(health.ok).toBe(false);
    expect(health.version).toBe("unknown");
    expect(health.modes).toEqual({
      run_mode: "fixture",
      sie: "fixture",
      llm: "fixture",
      tools: "fixture",
    });
    expect(health.orchestrators).toEqual([]);
    expect(health.approval_required).toBe(false);
  });

  it("passes a complete payload through unchanged", () => {
    const health = normaliseHealth({
      ok: true,
      version: "1.4.2",
      modes: { run_mode: "mixed", sie: "live", llm: "fixture", tools: "live" },
      repository_root: "/repo",
      fixture_root: "/fixtures",
      approval_required: true,
      orchestrators: [{ id: "a", name: "A", kind: "workflow", entrypoint: true, capabilities: [] }],
      features: { chat_streaming: true },
    });
    expect(health.ok).toBe(true);
    expect(health.version).toBe("1.4.2");
    expect(health.modes).toEqual({
      run_mode: "mixed",
      sie: "live",
      llm: "fixture",
      tools: "live",
    });
    expect(health.approval_required).toBe(true);
    expect(health.orchestrators).toHaveLength(1);
    expect(health.features).toEqual({ chat_streaming: true });
  });

  it("survives a backend that omits modes entirely", () => {
    const health = normaliseHealth({ ok: true, version: "0.9" });
    expect(health.ok).toBe(true);
    expect(health.modes.run_mode).toBe("fixture");
  });

  it("survives a partially populated modes object", () => {
    const health = normaliseHealth({ modes: { run_mode: "live" } });
    expect(health.modes.run_mode).toBe("live");
    expect(health.modes.sie).toBe("fixture");
    expect(health.modes.llm).toBe("fixture");
    expect(health.modes.tools).toBe("fixture");
  });

  it("never trusts a look-alike value", () => {
    const health = normaliseHealth({
      modes: { run_mode: "production", sie: "LIVE", llm: 1, tools: null },
    });
    expect(health.modes.run_mode).toBe("fixture");
    expect(health.modes.sie).toBe("fixture");
    expect(health.modes.llm).toBe("fixture");
    expect(health.modes.tools).toBe("fixture");
  });

  it("survives wrong field types without throwing", () => {
    expect(() =>
      normaliseHealth({
        version: 5,
        modes: "nope",
        orchestrators: "nope",
        features: ["nope"],
        repository_root: null,
      }),
    ).not.toThrow();
  });

  it("survives a null or primitive body", () => {
    expect(normaliseHealth(null).modes.tools).toBe("fixture");
    expect(normaliseHealth("bad gateway").version).toBe("unknown");
  });
});
