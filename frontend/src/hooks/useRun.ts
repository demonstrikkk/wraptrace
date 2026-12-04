import {
  useCallback,
  useEffect,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import type { RunSnapshot, StreamStatus, TimelineEvent } from "../types/api";
import { useDataMode } from "../data/DataModeProvider";
import { describeApiError } from "./useAsync";

const TERMINAL_STATUSES = new Set(["completed", "failed", "cancelled", "canceled"]);

function eventKey(event: TimelineEvent): string {
  if (typeof event.seq === "number") return `seq:${event.seq}`;
  if (event.key) return `key:${event.key}`;
  return `${event.ts}|${event.node}|${event.message}`;
}

function sortEvents(events: TimelineEvent[]): TimelineEvent[] {
  return [...events].sort((a, b) => {
    if (typeof a.seq === "number" && typeof b.seq === "number") return a.seq - b.seq;
    if (typeof a.seq === "number") return -1;
    if (typeof b.seq === "number") return 1;
    return (a.ts || "").localeCompare(b.ts || "");
  });
}

export function mergeEvents(
  current: TimelineEvent[],
  incoming: TimelineEvent[],
): TimelineEvent[] {
  const map = new Map<string, TimelineEvent>();
  for (const event of current) map.set(eventKey(event), event);
  for (const event of incoming) map.set(eventKey(event), event);
  return sortEvents([...map.values()]);
}

export interface UseRunResult {
  snapshot: RunSnapshot | null;
  events: TimelineEvent[];
  loading: boolean;
  error: string | null;
  stream: StreamStatus;
  malformedCount: number;
  reload: () => void;
  setSnapshot: Dispatch<SetStateAction<RunSnapshot | null>>;
  applySnapshot: (snapshot: RunSnapshot) => void;
}

export function useRun(runId: string | undefined): UseRunResult {
  const { client } = useDataMode();
  const [snapshot, setSnapshot] = useState<RunSnapshot | null>(null);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [loading, setLoading] = useState(Boolean(runId));
  const [error, setError] = useState<string | null>(null);
  const [stream, setStream] = useState<StreamStatus>({ state: "idle" });
  const [malformedCount, setMalformedCount] = useState(0);
  const [version, setVersion] = useState(0);

  const reload = useCallback(() => setVersion((value) => value + 1), []);
  const applySnapshot = useCallback((next: RunSnapshot) => setSnapshot(next), []);

  useEffect(() => {
    if (!runId) {
      setLoading(false);
      return;
    }
    let active = true;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setSnapshot(null);
    setEvents([]);
    setStream({ state: "idle" });
    setMalformedCount(0);

    Promise.allSettled([
      client.getRun(runId, controller.signal),
      client.getArchivedEvents(runId, controller.signal),
    ]).then(([runResult, eventsResult]) => {
      if (!active) return;
      if (runResult.status === "fulfilled") {
        setSnapshot(runResult.value);
      } else if (!controller.signal.aborted) {
        setError(describeApiError(runResult.reason));
      }
      if (eventsResult.status === "fulfilled" && eventsResult.value.length > 0) {
        setEvents((current) => mergeEvents(current, eventsResult.value));
      }
      setLoading(false);
    });

    return () => {
      active = false;
      controller.abort();
    };
  }, [client, runId, version]);

  const status = snapshot?.status;
  const shouldStream = Boolean(runId && snapshot && !TERMINAL_STATUSES.has(status ?? ""));

  useEffect(() => {
    if (!runId || !shouldStream) return;
    const unsubscribe = client.subscribeRunEvents(runId, {
      onSnapshot: (next) => setSnapshot(next),
      onEvent: (event) => setEvents((current) => mergeEvents(current, [event])),
      onStatus: setStream,
      onMalformed: () => setMalformedCount((count) => count + 1),
    });
    return unsubscribe;
  }, [client, runId, shouldStream]);

  return {
    snapshot,
    events,
    loading,
    error,
    stream,
    malformedCount,
    reload,
    setSnapshot,
    applySnapshot,
  };
}
