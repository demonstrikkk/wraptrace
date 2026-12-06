import {
  useCallback,
  useEffect,
  useSyncExternalStore,
  type Dispatch,
  type SetStateAction,
} from "react";
import type {
  ChatMessage,
  RunSnapshot,
  StreamStatus,
  TimelineEvent,
} from "../types/api";
import type { ArtifactCollection } from "../genui/artifacts";
import { useDataMode } from "../data/DataModeProvider";
import {
  acquireRun,
  applyRunSnapshot,
  getRunEntry,
  mergeRunEvents,
  reloadRun,
  subscribeRun,
} from "../data/RunStore";

export const mergeEvents = mergeRunEvents;

export interface UseRunResult {
  snapshot: RunSnapshot | null;
  events: TimelineEvent[];
  chat: ChatMessage[];
  /** The run's artifact collection from the shared RunStore entry. */
  artifacts: ArtifactCollection;
  artifactsLoaded: boolean;
  loading: boolean;
  error: string | null;
  stream: StreamStatus;
  malformedCount: number;
  reload: () => void;
  setSnapshot: Dispatch<SetStateAction<RunSnapshot | null>>;
  applySnapshot: (snapshot: RunSnapshot) => void;
}

/**
 * Subscribe a component to the shared run record.
 *
 * The hook is a view over `RunStore`, not an owner of state: two pages showing
 * the same run now read the same snapshot, the same event log and the same
 * transcript, and only one SSE connection exists per run.
 */
export function useRun(runId: string | undefined): UseRunResult {
  const { client } = useDataMode();

  const subscribe = useCallback(
    (listener: () => void) => (runId ? subscribeRun(runId, listener) : () => {}),
    [runId],
  );
  const snapshotOf = useCallback(() => getRunEntry(runId), [runId]);
  const entry = useSyncExternalStore(subscribe, snapshotOf, snapshotOf);

  useEffect(() => {
    if (!runId) return;
    return acquireRun(runId, client);
  }, [runId, client]);

  const reload = useCallback(() => {
    if (runId) reloadRun(runId, client);
  }, [runId, client]);

  const applySnapshot = useCallback(
    (next: RunSnapshot) => {
      if (runId) applyRunSnapshot(runId, next);
    },
    [runId],
  );

  const setSnapshot = useCallback<Dispatch<SetStateAction<RunSnapshot | null>>>(
    (value) => {
      if (!runId) return;
      const current = getRunEntry(runId).snapshot;
      const next = typeof value === "function" ? value(current) : value;
      if (next) applyRunSnapshot(runId, next);
    },
    [runId],
  );

  return {
    snapshot: entry.snapshot,
    events: entry.events,
    chat: entry.chat,
    artifacts: entry.artifacts,
    artifactsLoaded: entry.artifactsLoaded,
    loading: entry.loading || (Boolean(runId) && entry.snapshot === null && entry.error === null),
    error: entry.error,
    stream: entry.stream,
    malformedCount: entry.malformedCount,
    reload,
    setSnapshot,
    applySnapshot,
  };
}
