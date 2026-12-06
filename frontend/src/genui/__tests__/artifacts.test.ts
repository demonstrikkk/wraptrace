import { describe, expect, it } from "vitest";
import type { ArtifactEntry } from "../artifacts";
import { isInterrupted, reduceArtifact, toEntry } from "../artifacts";
import type { ChatMessage } from "../../types/api";

function validEnvelopeInput(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: "artifact-1",
    type: "finding",
    schema_version: 1,
    run_id: "WT-001",
    status: "complete",
    provenance: "live",
    related_event_ids: [1, 2],
    payload: { foo: "bar" },
    actions: [],
    revision: 1,
    ...overrides,
  };
}

describe("toEntry", () => {
  it("returns kind 'invalid' with the original id when the envelope is invalid but has a usable id", () => {
    const raw = validEnvelopeInput({ status: "not-a-real-status" });
    const entry = toEntry(raw);
    expect(entry).not.toBeNull();
    expect(entry?.kind).toBe("invalid");
    if (entry?.kind === "invalid") {
      expect(entry.id).toBe("artifact-1");
      expect(entry.errors.length).toBeGreaterThan(0);
    }
  });

  it("returns kind 'invalid' with a synthesized 'invalid:' id when id is missing", () => {
    const raw = validEnvelopeInput();
    delete (raw as Record<string, unknown>).id;
    const entry = toEntry(raw);
    expect(entry?.kind).toBe("invalid");
    if (entry?.kind === "invalid") {
      expect(entry.id.startsWith("invalid:")).toBe(true);
    }
  });

  it("returns kind 'invalid' with a synthesized 'invalid:' id when id is not a string", () => {
    const raw = validEnvelopeInput({ id: 12345 });
    const entry = toEntry(raw);
    expect(entry?.kind).toBe("invalid");
    if (entry?.kind === "invalid") {
      expect(entry.id.startsWith("invalid:")).toBe(true);
    }
  });

  it("returns kind 'valid' for a well-formed envelope", () => {
    const raw = validEnvelopeInput();
    const entry = toEntry(raw);
    expect(entry?.kind).toBe("valid");
  });
});

describe("reduceArtifact duplicate delivery", () => {
  it("returns the same collection reference when an equal-content duplicate entry is reduced again", () => {
    const entryA = toEntry(validEnvelopeInput({ revision: 1 })) as ArtifactEntry;
    const coll0 = {};
    const coll1 = reduceArtifact(coll0, entryA);
    expect(coll1).not.toBe(coll0);

    const coll2 = reduceArtifact(coll1, entryA);
    expect(coll2).toBe(coll1);
  });

  it("returns the same collection reference for a different-object entry with identical content and revision", () => {
    const entryA = toEntry(validEnvelopeInput({ revision: 1 })) as ArtifactEntry;
    const entryB = toEntry(validEnvelopeInput({ revision: 1 })) as ArtifactEntry;

    const coll1 = reduceArtifact({}, entryA);
    const coll2 = reduceArtifact(coll1, entryB);
    expect(coll2).toBe(coll1);
  });
});

describe("isInterrupted", () => {
  function message(status?: ChatMessage["status"]): ChatMessage {
    return { role: "assistant", status };
  }

  it.each(["pending", "streaming"] as const)(
    "is true when envelope status is '%s' and message status is 'stopped'",
    (envStatus) => {
      const envelope = { ...validEnvelopeInput({ status: envStatus }) } as never;
      expect(isInterrupted(envelope, message("stopped"))).toBe(true);
    },
  );

  it.each(["pending", "streaming"] as const)(
    "is true when envelope status is '%s' and message status is 'error'",
    (envStatus) => {
      const envelope = { ...validEnvelopeInput({ status: envStatus }) } as never;
      expect(isInterrupted(envelope, message("error"))).toBe(true);
    },
  );

  it.each(["complete", "failed"] as const)(
    "is false when envelope status is '%s' regardless of message status",
    (envStatus) => {
      const envelope = { ...validEnvelopeInput({ status: envStatus }) } as never;
      expect(isInterrupted(envelope, message("stopped"))).toBe(false);
      expect(isInterrupted(envelope, message("error"))).toBe(false);
      expect(isInterrupted(envelope, message("complete"))).toBe(false);
      expect(isInterrupted(envelope, message(undefined))).toBe(false);
      expect(isInterrupted(envelope, null)).toBe(false);
    },
  );

  it.each(["pending", "streaming"] as const)(
    "is false when envelope status is '%s' and message status is undefined or complete",
    (envStatus) => {
      const envelope = { ...validEnvelopeInput({ status: envStatus }) } as never;
      expect(isInterrupted(envelope, message(undefined))).toBe(false);
      expect(isInterrupted(envelope, message("complete"))).toBe(false);
      expect(isInterrupted(envelope, null)).toBe(false);
      expect(isInterrupted(envelope, undefined)).toBe(false);
    },
  );
});
