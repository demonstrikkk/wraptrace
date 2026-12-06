import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { liveClient } from "../api/client";
import { DataModeProvider } from "../data/DataModeProvider";
import { getRunEntry, setRunChat } from "../data/RunStore";
import type { ChatMessage, ChatPart, ChatStreamDone, HealthResponse } from "../types/api";
import { useChatStream, type UseChatStreamResult } from "./useChatStream";

const health: HealthResponse = {
  ok: true,
  version: "test",
  modes: { run_mode: "fixture", sie: "fixture", llm: "fixture", tools: "fixture" },
  repository_root: "",
  fixture_root: "",
  approval_required: false,
};

function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

function Harness({
  runId,
  api,
}: {
  runId: string;
  api: { current: UseChatStreamResult | null };
}) {
  const chat = useChatStream(runId);
  api.current = chat;
  return (
    <div>
      <span data-testid="sending">{String(chat.sending)}</span>
      <span data-testid="stream">
        {chat.streaming ? JSON.stringify(chat.streaming) : "null"}
      </span>
      <span data-testid="error">{chat.error ?? ""}</span>
    </div>
  );
}

function setup(runId: string) {
  const api: { current: UseChatStreamResult | null } = { current: null };
  const view = render(
    <DataModeProvider>
      <Harness runId={runId} api={api} />
    </DataModeProvider>,
  );
  return { api, view };
}

function streamedPartsOf(): ChatPart[] {
  const raw = screen.getByTestId("stream").textContent ?? "null";
  return raw === "null" ? [] : (JSON.parse(raw) as ChatPart[]);
}

beforeEach(() => {
  vi.spyOn(liveClient, "getHealth").mockResolvedValue(health);
});

describe("useChatStream", () => {
  it("appends deltas as they arrive and settles the turn from the persisted transcript", async () => {
    const runId = "WT-STREAM-1";
    setRunChat(runId, []);

    const user: ChatMessage = {
      id: "m1",
      role: "user",
      parts: [{ type: "text", text: "Why did throughput drop?" }],
    };
    const assistant: ChatMessage = {
      id: "m2",
      role: "assistant",
      parts: [
        { type: "text", text: "Throughput fell." },
        { type: "tool", callId: "t1", name: "run_live", state: "output-available" },
      ],
    };
    const done: ChatStreamDone = {
      message_id: "m2",
      parts: assistant.parts ?? [],
      mode: "live",
      spawned_run_id: "WT-777",
      messages: [user, assistant],
    };

    const gate = deferred();
    vi.spyOn(liveClient, "streamChat").mockImplementation(async (_run, _msg, handlers) => {
      handlers.onStart?.({ message_id: "m2", run_id: runId, mode: "live" });
      handlers.onTextDelta?.("Throughput ");
      handlers.onTextDelta?.("fell.");
      handlers.onToolStart?.({ call_id: "t1", name: "run_live", label: "Live diagnosis" });
      handlers.onToolProgress?.({
        child_run_id: "WT-777",
        node: "run_experiment",
        label: "Experiment executed",
        message: "benchmark_config_override -> ok",
        ts: "2026-12-06T05:01:00+00:00",
        seq: 0,
        payload: {},
      });
      await gate.promise;
      handlers.onToolResult?.({
        call_id: "t1",
        ok: true,
        summary: "worktree path measured",
        spawned_run_id: "WT-777",
      });
      handlers.onDone?.(done);
    });

    const { api } = setup(runId);
    let pending: Promise<void> | undefined;
    await act(async () => {
      pending = api.current?.send("Why did throughput drop?");
    });
    await act(async () => {
      await flush();
    });

    // Mid-turn: the reply is still being produced.
    expect(screen.getByTestId("sending")).toHaveTextContent("true");
    const mid = streamedPartsOf();
    expect(mid[0]).toEqual({ type: "text", text: "Throughput fell." });
    expect(mid[1]).toMatchObject({
      type: "tool",
      callId: "t1",
      state: "input-streaming",
    });
    expect(
      (mid[1] as Extract<ChatPart, { type: "tool" }>).progress,
    ).toHaveLength(1);
    // The optimistic user turn is already in the shared record.
    expect(getRunEntry(runId).chat.at(-1)).toMatchObject({
      role: "user",
      parts: [{ type: "text", text: "Why did throughput drop?" }],
    });

    await act(async () => {
      gate.resolve();
      await pending;
    });

    // After the turn the shared record is the server's transcript, not the
    // client's reconstruction.
    expect(getRunEntry(runId).chat).toEqual([user, assistant]);
    expect(screen.getByTestId("sending")).toHaveTextContent("false");
    expect(screen.getByTestId("stream")).toHaveTextContent("null");
    expect(screen.getByTestId("error")).toHaveTextContent("");
  });

  it("reads the transcript back when the stream ends without a done frame", async () => {
    const runId = "WT-STREAM-2";
    const disk: ChatMessage[] = [
      { id: "u1", role: "user", content: "hello" },
      { id: "a1", role: "assistant", parts: [{ type: "text", text: "partial" }] },
    ];
    setRunChat(runId, []);
    vi.spyOn(liveClient, "streamChat").mockImplementation(async (_run, _msg, handlers) => {
      handlers.onTextDelta?.("partial");
    });
    vi.spyOn(liveClient, "getChat").mockResolvedValue(disk);

    const { api } = setup(runId);
    await act(async () => {
      await api.current?.send("hello");
    });

    expect(getRunEntry(runId).chat).toEqual(disk);
    expect(screen.getByTestId("stream")).toHaveTextContent("null");
  });

  it("keeps the persisted transcript authoritative after stop()", async () => {
    const runId = "WT-STREAM-3";
    const disk: ChatMessage[] = [{ id: "u1", role: "user", content: "hello" }];
    setRunChat(runId, []);
    vi.spyOn(liveClient, "streamChat").mockImplementation(
      async (_run, _msg, handlers, signal) => {
        handlers.onTextDelta?.("half an answer");
        await new Promise<void>((_resolve, reject) => {
          const fail = () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
          if (signal?.aborted) fail();
          else signal?.addEventListener("abort", fail, { once: true });
        });
      },
    );
    vi.spyOn(liveClient, "getChat").mockResolvedValue(disk);

    const { api } = setup(runId);
    let pending: Promise<void> | undefined;
    await act(async () => {
      pending = api.current?.send("hello");
    });
    await act(async () => {
      await flush();
    });
    expect(streamedPartsOf()[0]).toEqual({ type: "text", text: "half an answer" });

    await act(async () => {
      api.current?.stop();
      await pending;
      await flush();
    });

    expect(getRunEntry(runId).chat).toEqual(disk);
    expect(screen.getByTestId("stream")).toHaveTextContent("null");
    // An abort the user asked for is not an error.
    expect(screen.getByTestId("error")).toHaveTextContent("");
  });

  it("surfaces a transport failure and re-reads the transcript", async () => {
    const runId = "WT-STREAM-4";
    const disk: ChatMessage[] = [{ id: "u1", role: "user", content: "hello" }];
    setRunChat(runId, []);
    vi.spyOn(liveClient, "streamChat").mockRejectedValue(new Error("network down"));
    vi.spyOn(liveClient, "getChat").mockResolvedValue(disk);

    const { api } = setup(runId);
    await act(async () => {
      await api.current?.send("hello");
    });

    expect(screen.getByTestId("error")).toHaveTextContent("network down");
    expect(getRunEntry(runId).chat).toEqual(disk);
  });

  it("does not send an empty message", async () => {
    const runId = "WT-STREAM-5";
    setRunChat(runId, []);
    const stream = vi.spyOn(liveClient, "streamChat");

    const { api } = setup(runId);
    await act(async () => {
      await api.current?.send("   ");
    });

    expect(stream).not.toHaveBeenCalled();
    expect(getRunEntry(runId).chat).toEqual([]);
  });

  it("drops the in-flight turn when the run changes", async () => {
    const runId = "WT-STREAM-6";
    setRunChat(runId, []);
    const gate = deferred();
    vi.spyOn(liveClient, "streamChat").mockImplementation(async (_run, _msg, handlers, signal) => {
      handlers.onTextDelta?.("belongs to the old run");
      await gate.promise;
      if (signal?.aborted) throw Object.assign(new Error("aborted"), { name: "AbortError" });
    });
    vi.spyOn(liveClient, "getChat").mockResolvedValue([]);

    const api: { current: UseChatStreamResult | null } = { current: null };
    const view = render(
      <DataModeProvider>
        <Harness runId={runId} api={api} />
      </DataModeProvider>,
    );
    await act(async () => {
      void api.current?.send("hello");
    });
    await act(async () => {
      await flush();
    });
    expect(streamedPartsOf()).not.toEqual([]);

    view.rerender(
      <DataModeProvider>
        <Harness runId="WT-STREAM-7" api={api} />
      </DataModeProvider>,
    );
    expect(screen.getByTestId("stream")).toHaveTextContent("null");
    expect(screen.getByTestId("sending")).toHaveTextContent("false");

    gate.resolve();
    await act(async () => {
      await flush();
    });
  });
});
