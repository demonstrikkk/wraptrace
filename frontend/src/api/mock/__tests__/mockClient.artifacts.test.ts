import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cancelMockTimers,
  mockApprovalDecisionArtifact,
  mockArtifactReplay,
  mockClient,
} from "../mockClient";
import { validateArtifact } from "../../../genui/artifacts";
import type { ArtifactEnvelope, TimelineEvent } from "../../../types/api";

describe("mock client artifact replay", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    cancelMockTimers();
    vi.useRealTimers();
  });

  it("orders replay by revision and rejects unsafe run ids", () => {
    const replay = mockArtifactReplay("WT-RUN_1");
    expect(replay).toHaveLength(21);
    expect(replay.slice(0, 7).every((e) => e.revision === 1)).toBe(true);
    expect(replay.slice(14).every((e) => e.revision === 3 && e.status === "complete")).toBe(true);
    expect(mockArtifactReplay("bad id/..")).toEqual([]);
  });

  it("decision artifact is a valid complete revision 4 without actions", () => {
    const decided = mockApprovalDecisionArtifact("WT-002", false, "op");
    expect(decided).not.toBeNull();
    expect(validateArtifact(decided).ok).toBe(true);
    expect(decided).toMatchObject({ type: "approval", status: "complete", revision: 4, actions: [] });
    expect(decided?.payload.decision).toBe("rejected");
  });

  it("archived events for a bundled approval run include artifact events", async () => {
    const pending = mockClient.getArchivedEvents("WT-002");
    await vi.runAllTimersAsync();
    const archived = await pending;
    const artifacts = archived.filter((e) => e.node === "artifact");
    expect(artifacts).toHaveLength(21);
    for (const event of artifacts) expect(validateArtifact(event.artifact).ok).toBe(true);
  });

  it("streamChat interleaves text deltas and artifact frames before done", async () => {
    const order: string[] = [];
    const frames: ArtifactEnvelope[] = [];
    const run = mockClient.streamChat("WT-004", "status?", {
      onStart: () => order.push("start"),
      onTextDelta: () => order.push("text"),
      onArtifact: ({ artifact, call_id }) => {
        expect(call_id).toBeNull();
        frames.push(artifact as ArtifactEnvelope);
        order.push("artifact");
      },
      onDone: (done) => {
        order.push("done");
        expect(done.parts.filter((p) => p.type === "artifact")).toHaveLength(7);
      },
    });
    await vi.runAllTimersAsync();
    await run;
    expect(order[0]).toBe("start");
    expect(order.at(-1)).toBe("done");
    expect(order.indexOf("artifact")).toBeLessThan(order.lastIndexOf("text"));
    expect(frames.map((f) => f.revision)).toEqual(mockArtifactReplay("WT-004").map((e) => e.revision));
  });

  it("decideApproval pushes the approval revision 4 event", async () => {
    const seen: TimelineEvent[] = [];
    const unsubscribe = mockClient.subscribeRunEvents("WT-002", { onEvent: (e) => seen.push(e) });
    const pending = mockClient.decideApproval("WT-002", {
      approved: true,
      approver: "op",
      comment: "",
    });
    await vi.advanceTimersByTimeAsync(200);
    const snapshot = await pending;
    expect(snapshot.run_id).toBe("WT-002");
    const decided = seen.find((e) => e.node === "artifact");
    expect(decided?.artifact).toMatchObject({ type: "approval", revision: 4, status: "complete" });
    unsubscribe();
  });
});
