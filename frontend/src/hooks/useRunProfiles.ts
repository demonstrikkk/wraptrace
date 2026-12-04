import { useDataMode } from "../data/DataModeProvider";
import type { RunProfilesResponse } from "../types/profiles";
import { useAsync, type AsyncResult } from "./useAsync";

export function useRunProfiles(
  runId: string | undefined,
): AsyncResult<RunProfilesResponse> {
  const { client } = useDataMode();
  return useAsync(
    (signal) => client.getRunProfiles(runId ?? "", signal),
    [client, runId],
    Boolean(runId),
  );
}
