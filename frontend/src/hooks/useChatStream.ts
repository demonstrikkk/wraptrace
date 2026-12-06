import { useCallback, useEffect, useRef, useState } from "react";
import { useDataMode } from "../data/DataModeProvider";
import { appendRunChat, setRunChat } from "../data/RunStore";
import { describeApiError } from "./useAsync";
import type { ChatPart } from "../types/api";

type ToolPart = Extract<ChatPart, { type: "tool" }>;

let localSeq = 0;

function nextLocalId(prefix: string): string {
  localSeq += 1;
  return `local_${prefix}_${localSeq}`;
}

function appendText(parts: ChatPart[], delta: string): ChatPart[] {
  if (!delta) return parts;
  const last = parts[parts.length - 1];
  if (last && last.type === "text") {
    return [...parts.slice(0, -1), { type: "text", text: last.text + delta }];
  }
  return [...parts, { type: "text", text: delta }];
}

function upsertTool(
  parts: ChatPart[],
  callId: string,
  factory: (existing: ToolPart | undefined) => ToolPart,
): ChatPart[] {
  const index = parts.findIndex((part) => part.type === "tool" && part.callId === callId);
  if (index === -1) return [...parts, factory(undefined)];
  const existing = parts[index] as ToolPart;
  const next = [...parts];
  next[index] = factory(existing);
  return next;
}

export interface UseChatStreamResult {
  /** Parts of the assistant turn currently being produced, or null when idle. */
  streaming: ChatPart[] | null;
  sending: boolean;
  error: string | null;
  send: (message: string) => Promise<void>;
  stop: () => void;
  /** Clears a failed turn without discarding the persisted transcript. */
  dismissError: () => void;
}

export interface ChatStreamOptions {
  /** Fired after a turn is persisted, with the canonical transcript. */
  onTurnComplete?: (payload: import("../types/api").ChatStreamDone) => void;
}

/**
 * Drive one streaming chat turn.
 *
 * The hook owns only the *in-flight* message. Completed turns are written back
 * to `RunStore`, so the transcript on screen and the transcript on disk are the
 * same object after the turn ends. Delta frames are appended as they arrive —
 * nothing here replays a finished response character by character.
 */
export function useChatStream(
  runId: string | undefined,
  options: ChatStreamOptions = {},
): UseChatStreamResult {
  const { client } = useDataMode();
  const [streaming, setStreaming] = useState<ChatPart[] | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const mountedRef = useRef(true);
  const completeRef = useRef(options.onTurnComplete);
  completeRef.current = options.onTurnComplete;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      controllerRef.current?.abort();
      controllerRef.current = null;
    };
  }, []);

  // Switching runs must not carry the previous run's in-flight turn.
  useEffect(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setStreaming(null);
    setSending(false);
    setError(null);
  }, [runId]);

  const stop = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
  }, []);

  const send = useCallback(
    async (message: string) => {
      if (!runId || sending) return;
      const text = message.trim();
      if (!text) return;

      setError(null);
      setSending(true);
      setStreaming([]);

      appendRunChat(runId, {
        id: nextLocalId("user"),
        role: "user",
        parts: [{ type: "text", text }],
        ts: new Date().toISOString(),
      });

      const controller = new AbortController();
      controllerRef.current = controller;
      let finished = false;

      try {
        await client.streamChat(
          runId,
          text,
          {
            onStart: () => setStreaming([]),
            onTextDelta: (delta) =>
              setStreaming((current) => appendText(current ?? [], delta)),
            onToolStart: ({ call_id, name, label }) =>
              setStreaming((current) => {
                const parts = current ?? [];
                if (parts.some((part) => part.type === "tool" && part.callId === call_id)) {
                  return parts;
                }
                return [
                  ...parts,
                  {
                    type: "tool",
                    callId: call_id,
                    name,
                    label,
                    state: "input-streaming",
                    progress: [],
                  },
                ];
              }),
            onToolProgress: (progress) =>
              setStreaming((current) => {
                const parts = current ?? [];
                for (let index = parts.length - 1; index >= 0; index -= 1) {
                  const part = parts[index];
                  if (part?.type !== "tool" || part.state !== "input-streaming") continue;
                  const existing = part.progress ?? [];
                  const seen = existing.some(
                    (item) =>
                      item.node === progress.node &&
                      item.ts === progress.ts &&
                      item.child_run_id === progress.child_run_id,
                  );
                  if (seen) return parts;
                  const next = [...parts];
                  next[index] = {
                    ...part,
                    progress: [...existing, progress].slice(-24),
                  };
                  return next;
                }
                // Progress with no matching call still gets a home: a synthetic
                // tool part keeps the stages visible instead of dropping them.
                return [
                  ...parts,
                  {
                    type: "tool",
                    callId: nextLocalId("pipeline"),
                    name: "run_live_diagnosis_and_optimization",
                    label: "Live diagnosis and optimisation",
                    state: "input-streaming",
                    progress: [progress],
                  },
                ];
              }),
            onToolResult: ({ call_id, ok, summary, spawned_run_id }) =>
              setStreaming((current) =>
                upsertTool(current ?? [], call_id, (existing) => ({
                  type: "tool",
                  callId: call_id,
                  name: existing?.name ?? "tool",
                  label: existing?.label,
                  state: ok ? "output-available" : "error",
                  summary,
                  spawnedRunId: spawned_run_id ?? undefined,
                  progress: existing?.progress,
                })),
              ),
            onDone: (payload) => {
              finished = true;
              if (payload.messages.length > 0) {
                setRunChat(runId, payload.messages);
              } else {
                // Persistence failed server-side. Keep the turn visible rather
                // than silently discarding it, marked with the transport mode.
                appendRunChat(runId, {
                  id: payload.message_id,
                  role: "assistant",
                  parts: payload.parts,
                  mode: payload.mode,
                  spawned_run_id: payload.spawned_run_id,
                  ts: new Date().toISOString(),
                });
              }
              if (mountedRef.current) {
                setStreaming(null);
                setSending(false);
              }
              completeRef.current?.(payload);
            },
            onError: (payload) => {
              if (mountedRef.current) setError(payload.message);
            },
          },
          controller.signal,
        );

        if (!finished) {
          // The stream ended without a message.done frame. The backend persists
          // the partial turn, so read it back rather than inventing an ending.
          const messages = await client.getChat(runId, controller.signal);
          setRunChat(runId, messages);
        }
      } catch (cause) {
        // The turn never completed. Read back whatever the backend persisted so
        // the transcript on screen matches the transcript on disk; the
        // optimistic user message is dropped if it was never written.
        void client
          .getChat(runId)
          .then((messages) => setRunChat(runId, messages))
          .catch(() => undefined);
        if (!controller.signal.aborted && mountedRef.current) {
          setError(describeApiError(cause));
        }
      } finally {
        if (controllerRef.current === controller) controllerRef.current = null;
        if (mountedRef.current) {
          setSending(false);
          setStreaming(null);
        }
      }
    },
    [client, runId, sending],
  );

  const dismissError = useCallback(() => setError(null), []);

  return { streaming, sending, error, send, stop, dismissError };
}
