import { useCallback } from "react";
import type { RunSnapshot } from "../types/api";
import { useDataMode } from "../data/DataModeProvider";
import { useAsync } from "./useAsync";

export function useRuns(limit = 100) {
  const { client } = useDataMode();
  return useAsync(
    (signal) => client.listRuns(limit, signal),
    [client, limit],
  );
}

export interface RunInventory {
  snapshots: RunSnapshot[];
  loading: boolean;
  error: string | null;
  reload: () => void;
}

export function useRunInventory(limit = 24): RunInventory {
  const { client } = useDataMode();
  const runs = useRuns(limit);

  const snapshots = useAsync<RunSnapshot[]>(
    async (signal) => {
      const ids = (runs.data ?? []).slice(0, limit).map((run) => run.run_id);
      if (ids.length === 0) return [];
      const settled = await Promise.allSettled(
        ids.map((runId) => client.getRun(runId, signal)),
      );
      return settled
        .filter((result): result is PromiseFulfilledResult<RunSnapshot> => result.status === "fulfilled")
        .map((result) => result.value);
    },
    [client, runs.data, limit],
    Boolean(runs.data),
  );

  const reload = useCallback(() => {
    runs.reload();
    snapshots.reload();
  }, [runs, snapshots]);

  return {
    snapshots: snapshots.data ?? [],
    loading: runs.loading || snapshots.loading,
    error: runs.error ?? snapshots.error,
    reload,
  };
}
