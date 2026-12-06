import { useCallback, useState } from "react";
import { useDataMode } from "../data/DataModeProvider";
import type {
  MemoryCreatePayload,
  MemoryEntry,
  MemorySearchParams,
  MemorySearchResponse,
  MemoryUpdatePayload,
  RunMemoryRecord,
} from "../types/api";
import { describeApiError, useAsync, type AsyncResult } from "./useAsync";

export interface UseMemoryResult extends AsyncResult<MemorySearchResponse> {
  /** True while a create, update or delete call is in flight. */
  saving: boolean;
  /** Message from the last failed create/update/delete (includes any valid range). */
  actionError: string | null;
  clearActionError: () => void;
  create: (payload: MemoryCreatePayload) => Promise<MemoryEntry | null>;
  update: (entryId: string, changes: MemoryUpdatePayload) => Promise<MemoryEntry | null>;
  remove: (entryId: string) => Promise<boolean>;
}

/**
 * Memory search plus mutations. The search re-runs when any param changes and
 * after every successful mutation; a failed mutation leaves the list as it was
 * and reports the server's message in `actionError`.
 */
export function useMemory(params: MemorySearchParams = {}): UseMemoryResult {
  const { client } = useDataMode();
  const { q = "", project_id = null, category = null, scoped = false, limit } = params;
  const search = useAsync(
    (signal) => client.searchMemory({ q, project_id, category, scoped, limit }, signal),
    [client, q, project_id, category, scoped, limit],
  );
  const { reload } = search;
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const run = useCallback(
    async <T>(action: () => Promise<T>): Promise<T | null> => {
      setSaving(true);
      setActionError(null);
      try {
        const result = await action();
        reload();
        return result;
      } catch (cause) {
        setActionError(describeApiError(cause));
        return null;
      } finally {
        setSaving(false);
      }
    },
    [reload],
  );

  const create = useCallback(
    (payload: MemoryCreatePayload) => run(() => client.createMemory(payload)),
    [client, run],
  );
  const update = useCallback(
    (entryId: string, changes: MemoryUpdatePayload) =>
      run(() => client.updateMemory(entryId, changes)),
    [client, run],
  );
  const remove = useCallback(
    async (entryId: string) => (await run(() => client.deleteMemory(entryId))) !== null,
    [client, run],
  );
  const clearActionError = useCallback(() => setActionError(null), []);

  return { ...search, saving, actionError, clearActionError, create, update, remove };
}

/** Retrieved, included and written memory for one run. */
export function useRunMemory(runId: string | undefined): AsyncResult<RunMemoryRecord> {
  const { client } = useDataMode();
  return useAsync(
    (signal) => client.getRunMemory(runId ?? "", signal),
    [client, runId],
    Boolean(runId),
  );
}
