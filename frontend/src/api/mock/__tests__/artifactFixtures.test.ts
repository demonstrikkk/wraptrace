import { describe, expect, it } from "vitest";
import { fixtureArtifacts } from "../artifactFixtures";
import { validateArtifact } from "../../../genui/artifacts";
import { KNOWN_ARTIFACT_TYPES } from "../../../types/api";

describe("fixtureArtifacts", () => {
  const sequences = fixtureArtifacts("WT-001");

  it("covers every known artifact type with pending→streaming→complete", () => {
    expect(sequences.map((seq) => seq[0]?.type).sort()).toEqual([...KNOWN_ARTIFACT_TYPES].sort());
    for (const seq of sequences) {
      expect(seq.map((e) => e.status)).toEqual(["pending", "streaming", "complete"]);
      expect(seq.map((e) => e.revision)).toEqual([1, 2, 3]);
    }
  });

  it("every fixture passes the envelope validator with fixture provenance", () => {
    for (const env of sequences.flat()) {
      const result = validateArtifact(env);
      expect(result.ok, JSON.stringify(result)).toBe(true);
      expect(env.provenance).toBe("fixture");
    }
  });
});
