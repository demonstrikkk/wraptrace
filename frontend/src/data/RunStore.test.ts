import { describe, expect, it, vi } from "vitest";
import type { WarpTraceClient } from "../api/client";
import type { ChatMessage, RunSnapshot, TimelineEvent } from "../types/api";

function snapshot(runId: string, status: string): RunSnapshot {
  return { run_id: runId, status } as unknown as RunSnapshot;
}

function timeline(seq: number, message = `event ${seq}`): TimelineEvent {
  return {
    ts: `2026-12-06T00:00:0${seq}+00:00`,
    run_id: "WT-1",
    node: "run_experiment",
    message,
    seq,
  };
}

interface FakeClient {
  client: WarpTraceClient;
  getRun: ReturnType<typeof vi.fn>;
  getArchivedEvents: ReturnType<typeof vi.fn>;
  getChat: ReturnType<typeof vi.fn>;
  subscribeRunEvents: ReturnType<typeof vi.fn>;
  unsubscribe: ReturnType<typeof vi.fn>;
}

function fakeClient(overrides: Partial<Record<string, unknown>> = {}): FakeClient {
  const unsubscribe = vi.fn();
  const client = {
    kind: "live",
    getRun: vi.fn(async (runId: string) => snapshot(runId, "running")),
    getArchivedEvents: vi.fn(async (): Promise<TimelineEvent[]> => []),
    getChat: vi.fn(async (): Promise<ChatMessage[]> => []),
    subscribeRunEvents: vi.fn(() => unsubscribe),
    ...overrides,
  } as unknown as WarpTraceClient;
  return {
    client,
    getRun: client.getRun as unknown as ReturnType<typeof vi.fn>,
    getArchivedEvents: client.getArchivedEvents as unknown as ReturnType<typeof vi.fn>,
    getChat: client.getChat as unknown as ReturnType<typeof vi.fn>,
    subscribeRunEvents: client.subscribeRunEvents as unknown as ReturnType<typeof vi.fn>,
    unsubscribe,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

async function freshStore() {
  vi.resetModules();
  return import("./RunStore");
}

describe("mergeRunEvents", () => {
  it("orders by seq and lets a newer copy of a seq win", async () => {
    const { mergeRunEvents } = await freshStore();
    const merged = mergeRunEvents(
      [timeline(2), timeline(1, "old")],
      [timeline(1, "new"), timeline(3)],
    );
    expect(merged.map((event) => event.seq)).toEqual([1, 2, 3]);
    expect(merged[0]?.message).toBe("new");
  });

  it("dedupes events without a seq by key, then by content", async () => {
    const { mergeRunEvents } = await freshStore();
    const first: TimelineEvent = {
      ts: "t1",
      run_id: "WT-1",
      node: "verify",
      message: "first",
      key: "verdict",
    };
    const second: TimelineEvent = {
      ts: "t2",
      run_id: "WT-1",
      node: "verify",
      message: "second",
      key: "verdict",
    };
    const plain: TimelineEvent = { ts: "t3", run_id: "WT-1", node: "tool", message: "same" };

    const merged = mergeRunEvents([first, plain], [second, { ...plain }]);
    expect(merged).toHaveLength(2);
    expect(merged.find((event) => event.key === "verdict")?.message).toBe("second");
  });
});

describe("RunStore acquisition", () => {
  it("fetches once and opens one stream for two subscribers", async () => {
    const { acquireRun } = await freshStore();
    const fake = fakeClient();

    const releaseA = acquireRun("WT-1", fake.client);
    const releaseB = acquireRun("WT-1", fake.client);
    await flush();

    expect(fake.getRun).toHaveBeenCalledTimes(1);
    expect(fake.subscribeRunEvents).toHaveBeenCalledTimes(1);

    releaseA();
    await flush();
    expect(fake.unsubscribe).not.toHaveBeenCalled();

    releaseB();
    await flush();
    expect(fake.unsubscribe).toHaveBeenCalledTimes(1);
  });

  it("ignores a repeated release from the same subscriber", async () => {
    const { acquireRun } = await freshStore();
    const fake = fakeClient();
    const releaseA = acquireRun("WT-1", fake.client);
    const releaseB = acquireRun("WT-1", fake.client);
    await flush();

    releaseA();
    releaseA();
    releaseA();
    expect(fake.unsubscribe).not.toHaveBeenCalled();
    releaseB();
  });

  it("aborts an in-flight load when the last subscriber leaves", async () => {
    const { acquireRun } = await freshStore();
    const pending = deferred<RunSnapshot>();
    const fake = fakeClient({ getRun: vi.fn(() => pending.promise) });

    const release = acquireRun("WT-1", fake.client);
    const signal = fake.getRun.mock.calls[0]?.[1] as AbortSignal | undefined;
    expect(signal?.aborted).toBe(false);

    release();
    expect(signal?.aborted).toBe(true);
    pending.resolve(snapshot("WT-1", "running"));
    await flush();
  });

  it("re-acquires cleanly after a StrictMode-style release and remount", async () => {
    const { acquireRun, getRunEntry } = await freshStore();
    const pending = deferred<RunSnapshot>();
    const getRun = vi
      .fn()
      .mockImplementationOnce(() => pending.promise)
      .mockImplementation(async (runId: string) => snapshot(runId, "completed"));
    const fake = fakeClient({ getRun });

    // StrictMode: mount -> cleanup -> mount, all before the first response.
    const firstRelease = acquireRun("WT-1", fake.client);
    firstRelease();
    const secondRelease = acquireRun("WT-1", fake.client);
    pending.reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
    await flush();

    expect(getRun).toHaveBeenCalledTimes(2);
    expect(getRunEntry("WT-1").snapshot?.status).toBe("completed");
    expect(getRunEntry("WT-1").loading).toBe(false);
    secondRelease();
  });

  it("starts a fresh fetch after a load was abandoned", async () => {
    const { acquireRun, getRunEntry } = await freshStore();
    const pending = deferred<RunSnapshot>();
    const getRun = vi
      .fn()
      .mockImplementationOnce(() => pending.promise)
      .mockImplementation(async (runId: string) => snapshot(runId, "completed"));
    const fake = fakeClient({ getRun });

    const first = acquireRun("WT-1", fake.client);
    first();
    pending.reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
    await flush();

    // An abandoned load leaves nothing usable behind.
    expect(getRunEntry("WT-1").snapshot).toBeNull();
    expect(getRunEntry("WT-1").loading).toBe(false);

    const second = acquireRun("WT-1", fake.client);
    await flush();
    expect(getRun).toHaveBeenCalledTimes(2);
    expect(getRunEntry("WT-1").snapshot?.status).toBe("completed");
    second();
  });

  it("stops streaming when the run reaches a terminal status", async () => {
    const { acquireRun, applyRunSnapshot } = await freshStore();
    const fake = fakeClient({
      getRun: vi.fn(async (runId: string) => snapshot(runId, "completed")),
    });

    const release = acquireRun("WT-1", fake.client);
    await flush();
    // A finished run has nothing to subscribe to.
    expect(fake.subscribeRunEvents).not.toHaveBeenCalled();

    applyRunSnapshot("WT-1", snapshot("WT-1", "running"));
    expect(fake.subscribeRunEvents).toHaveBeenCalledTimes(1);

    applyRunSnapshot("WT-1", snapshot("WT-1", "completed"));
    expect(fake.unsubscribe).toHaveBeenCalledTimes(1);
    release();
  });

  it("does not let a superseded load overwrite fresher data", async () => {
    const { acquireRun, getRunEntry } = await freshStore();
    const slow = deferred<RunSnapshot>();
    const first = fakeClient({ getRun: vi.fn(() => slow.promise) });
    const second = fakeClient({
      getRun: vi.fn(async (runId: string) => snapshot(runId, "completed")),
    });

    const releaseFirst = acquireRun("WT-1", first.client);
    // Acquiring with a different transport (live <-> demo) invalidates the cache.
    acquireRun("WT-1", second.client);
    await flush();
    expect(getRunEntry("WT-1").snapshot?.status).toBe("completed");

    slow.resolve(snapshot("WT-1", "running"));
    await flush();
    expect(getRunEntry("WT-1").snapshot?.status).toBe("completed");

    releaseFirst();
  });
});

describe("RunStore cache", () => {
  it("keeps the transcript in the shared entry", async () => {
    const { getRunEntry, setRunChat, appendRunChat } = await freshStore();
    const first: ChatMessage = { id: "m1", role: "user", content: "hello" };
    const second: ChatMessage = { id: "m2", role: "assistant", content: "hi" };
    setRunChat("WT-1", [first]);
    appendRunChat("WT-1", second);
    expect(getRunEntry("WT-1").chat).toEqual([first, second]);
  });

  it("returns an empty entry for an unknown run", async () => {
    const { getRunEntry } = await freshStore();
    const entry = getRunEntry("missing");
    expect(entry.runId).toBe("");
    expect(entry.chat).toEqual([]);
    expect(entry.snapshot).toBeNull();
  });

  it("merges archived events with the live log without duplicates", async () => {
    const { acquireRun, getRunEntry, mergeRunEvents } = await freshStore();
    const fake = fakeClient({
      getArchivedEvents: vi.fn(async () => [timeline(2), timeline(1)]),
    });
    const release = acquireRun("WT-1", fake.client);
    await flush();

    expect(getRunEntry("WT-1").events.map((event) => event.seq)).toEqual([1, 2]);
    const merged = mergeRunEvents(getRunEntry("WT-1").events, [timeline(2)]);
    expect(merged).toHaveLength(2);
    release();
  });

  it("counts malformed stream frames", async () => {
    const { acquireRun, getRunEntry } = await freshStore();
    let onMalformed: (() => void) | undefined;
    const fake = fakeClient({
      subscribeRunEvents: vi.fn((_runId: string, handlers: { onMalformed?: () => void }) => {
        onMalformed = handlers.onMalformed;
        return vi.fn();
      }),
    });
    const release = acquireRun("WT-1", fake.client);
    await flush();

    onMalformed?.();
    onMalformed?.();
    expect(getRunEntry("WT-1").malformedCount).toBe(2);
    release();
  });
});
