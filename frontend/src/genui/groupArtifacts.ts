import { KNOWN_ARTIFACT_TYPES } from "../types/api";
import type { ArtifactCollection, ArtifactEntry } from "./artifacts";

export interface ArtifactGroup {
  /** Artifact_Type, or `"invalid"` for entries that failed validation. */
  type: string;
  invalid: boolean;
  entries: ArtifactEntry[];
}

function entryId(entry: ArtifactEntry): string {
  return entry.kind === "valid" ? entry.envelope.id : entry.id;
}

/**
 * Groups a run's artifacts by type for the Investigation_Workspace (§4.2):
 * known types in `KNOWN_ARTIFACT_TYPES` order, then unknown types
 * alphabetically, then invalid entries last. Entries inside a group are
 * ordered by id so the result is deterministic. Empty groups are omitted.
 *
 * Validates: Requirements 16.3
 */
export function groupArtifacts(collection: ArtifactCollection): ArtifactGroup[] {
  const byType = new Map<string, ArtifactEntry[]>();
  const invalid: ArtifactEntry[] = [];

  for (const entry of Object.values(collection)) {
    if (entry.kind === "invalid") {
      invalid.push(entry);
      continue;
    }
    const list = byType.get(entry.envelope.type);
    if (list) list.push(entry);
    else byType.set(entry.envelope.type, [entry]);
  }

  const known: readonly string[] = KNOWN_ARTIFACT_TYPES;
  const unknownTypes = [...byType.keys()].filter((type) => !known.includes(type)).sort();
  const orderedTypes = [...known.filter((type) => byType.has(type)), ...unknownTypes];

  const byId = (a: ArtifactEntry, b: ArtifactEntry) => {
    const ia = entryId(a);
    const ib = entryId(b);
    return ia < ib ? -1 : ia > ib ? 1 : 0;
  };

  const groups: ArtifactGroup[] = orderedTypes.map((type) => ({
    type,
    invalid: false,
    entries: [...(byType.get(type) ?? [])].sort(byId),
  }));
  if (invalid.length > 0) {
    groups.push({ type: "invalid", invalid: true, entries: [...invalid].sort(byId) });
  }
  return groups;
}

export function artifactEntryId(entry: ArtifactEntry): string {
  return entryId(entry);
}
