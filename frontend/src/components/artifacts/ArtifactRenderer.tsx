import { useCallback, useEffect, useSyncExternalStore } from "react";
import { useDataMode } from "../../data/DataModeProvider";
import { getRunEntry, loadRunArtifacts, subscribeRun } from "../../data/RunStore";
import { isInterrupted } from "../../genui/artifacts";
import { resolveArtifactCard } from "../../genui/artifactRegistry";
import { selectArtifact } from "../../state/inspectorStore";
import { GenericArtifactCard } from "./GenericArtifactCard";

/**
 * Resolves an Artifact_Part (`runId` + `artifactId`) to its rendered card.
 *
 * Reads from the shared RunStore (one SSE connection, one artifact
 * collection per run). When the artifact is missing and the run's
 * artifacts have not been loaded from the archive yet, triggers one
 * `loadRunArtifacts` call and shows a small placeholder meanwhile.
 *
 * Validates: Requirements 9.4, 12.1, 12.2, 12.5, 11.4
 */
export function ArtifactRenderer({
  runId,
  artifactId,
}: {
  runId: string;
  artifactId: string;
}) {
  const { client } = useDataMode();

  const subscribe = useCallback((listener: () => void) => subscribeRun(runId, listener), [runId]);
  const getSnapshot = useCallback(() => getRunEntry(runId), [runId]);
  const entry = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  const artifact = entry.artifacts[artifactId];

  useEffect(() => {
    if (artifact || entry.artifactsLoaded) return;
    void loadRunArtifacts(runId, client);
  }, [artifact, entry.artifactsLoaded, runId, client]);

  if (!artifact) {
    if (!entry.artifactsLoaded) {
      return (
        <div className="my-1.5 rounded-sm border border-graphite-700 bg-graphite-900 px-3 py-2 text-[11px] text-ivory-500">
          Loading artifact…
        </div>
      );
    }
    return (
      <div className="my-1.5 rounded-sm border border-graphite-700 bg-graphite-900 px-3 py-2 text-[11px] text-ivory-500">
        Artifact not available
      </div>
    );
  }

  // Selecting the header shows this artifact in the Context_Inspector (§3.4).
  const onSelect = () => selectArtifact({ runId, id: artifactId });

  if (artifact.kind === "invalid") {
    return <GenericArtifactCard entry={artifact} />;
  }

  const Card = resolveArtifactCard(artifact.envelope.type, artifact.envelope.schema_version);
  const interrupted = isInterrupted(artifact.envelope, null);

  if (!Card) {
    return <GenericArtifactCard entry={artifact} />;
  }

  return <Card envelope={artifact.envelope} onSelect={onSelect} interrupted={interrupted} />;
}
