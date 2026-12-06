import type {
  ArtifactAction,
  ArtifactEnvelope,
  ArtifactProvenance,
  ArtifactStatus,
  ChatMessage,
} from "../types/api";

const STATUSES: ReadonlySet<ArtifactStatus> = new Set([
  "pending",
  "streaming",
  "complete",
  "failed",
]);

const PROVENANCES: ReadonlySet<ArtifactProvenance> = new Set([
  "live",
  "fixture",
  "mixed",
  "unknown",
]);

export const TERMINAL_STATUSES: ReadonlySet<ArtifactStatus> = new Set([
  "complete",
  "failed",
]);

const ACTION_ENDPOINT_RE = /^\/api\/(runs|patches)\/[A-Za-z0-9_-]+\/approval$/;

export type ValidationResult =
  | { ok: true; envelope: ArtifactEnvelope }
  | { ok: false; errors: string[]; raw: unknown };

export type ArtifactEntry =
  | { kind: "valid"; envelope: ArtifactEnvelope }
  | { kind: "invalid"; id: string; raw: unknown; errors: string[] };

export type ArtifactCollection = Readonly<Record<string, ArtifactEntry>>;

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown, maxLength?: number): value is string {
  if (typeof value !== "string" || value.length === 0) return false;
  if (typeof maxLength === "number" && value.length > maxLength) return false;
  return true;
}

function isPositiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

function isNonNegativeIntegerArray(value: unknown): value is number[] {
  if (!Array.isArray(value)) return false;
  return value.every(
    (item) => typeof item === "number" && Number.isInteger(item) && item >= 0,
  );
}

function isValidAction(value: unknown): value is ArtifactAction {
  if (!isPlainObject(value)) return false;
  const { id, label, method, endpoint } = value as Record<string, unknown>;
  if (!isNonEmptyString(id)) return false;
  if (!isNonEmptyString(label)) return false;
  if (method !== "POST") return false;
  if (typeof endpoint !== "string" || !ACTION_ENDPOINT_RE.test(endpoint)) return false;
  return true;
}

/**
 * Validates an unknown value against the Artifact_Envelope schema, collecting
 * every error (never throws, never short-circuits except for the root
 * "not an object" case). On success returns a NEW object containing exactly
 * the envelope fields (unknown/extra keys are stripped).
 *
 * Validates: Requirements 6.1
 */
export function validateArtifact(value: unknown): ValidationResult {
  if (!isPlainObject(value)) {
    return { ok: false, errors: ["envelope: not an object"], raw: value };
  }

  const errors: string[] = [];
  const v = value as Record<string, unknown>;

  const id = v.id;
  if (!isNonEmptyString(id, 256)) {
    errors.push("id: required non-empty string");
  }

  const type = v.type;
  if (!isNonEmptyString(type)) {
    errors.push("type: required non-empty string");
  }

  const schemaVersion = v.schema_version;
  if (!isPositiveInteger(schemaVersion)) {
    errors.push("schema_version: positive integer");
  }

  const runId = v.run_id;
  if (!isNonEmptyString(runId)) {
    errors.push("run_id: required non-empty string");
  }

  const status = v.status;
  if (typeof status !== "string" || !STATUSES.has(status as ArtifactStatus)) {
    errors.push("status: invalid");
  }

  const provenance = v.provenance;
  if (
    typeof provenance !== "string" ||
    !PROVENANCES.has(provenance as ArtifactProvenance)
  ) {
    errors.push("provenance: invalid");
  }

  const relatedEventIds = v.related_event_ids;
  if (!isNonNegativeIntegerArray(relatedEventIds)) {
    errors.push("related_event_ids: integer array");
  }

  const payload = v.payload;
  if (!isPlainObject(payload)) {
    errors.push("payload: object");
  }

  const actions = v.actions;
  if (!Array.isArray(actions) || !actions.every(isValidAction)) {
    errors.push("actions[i]: invalid");
  }

  const revision = v.revision;
  if (!isPositiveInteger(revision)) {
    errors.push("revision: positive integer");
  }

  const ownerCallId = v.owner_call_id;
  if (
    ownerCallId !== undefined &&
    ownerCallId !== null &&
    typeof ownerCallId !== "string"
  ) {
    errors.push("owner_call_id: string or null");
  }

  if (errors.length > 0) {
    return { ok: false, errors, raw: value };
  }

  const envelope: ArtifactEnvelope = {
    id: id as string,
    type: type as string,
    schema_version: schemaVersion as number,
    run_id: runId as string,
    status: status as ArtifactStatus,
    provenance: provenance as ArtifactProvenance,
    related_event_ids: relatedEventIds as number[],
    payload: payload as Record<string, unknown>,
    actions: actions as ArtifactAction[],
    revision: revision as number,
    ...(ownerCallId !== undefined ? { owner_call_id: ownerCallId as string | null } : {}),
  };

  return { ok: true, envelope };
}

/**
 * JSON.stringify with recursively sorted object keys, used for the
 * reducer's deterministic tie-break.
 */
export function canonical(value: unknown): string {
  return JSON.stringify(sortKeysDeep(value));
}

function sortKeysDeep(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map(sortKeysDeep);
  }
  if (isPlainObject(value)) {
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(value).sort()) {
      sorted[key] = sortKeysDeep(value[key]);
    }
    return sorted;
  }
  return value;
}

/** Simple FNV-1a hash, returned as a hex string. */
function fnv1a(input: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < input.length; i++) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16);
}

function stableHash(input: string): string {
  return fnv1a(input);
}

/**
 * Validates and wraps a value as an ArtifactEntry. Returns null only when
 * the value is invalid AND has no usable id to key it by (synthesized id
 * is always usable, so this effectively never returns null in practice,
 * but the signature allows it per the design contract).
 *
 * Validates: Requirements 6.2
 */
export function toEntry(value: unknown): ArtifactEntry | null {
  const result = validateArtifact(value);
  if (result.ok) {
    return { kind: "valid", envelope: result.envelope };
  }

  const raw = result.raw;
  let id: string | undefined;
  if (isPlainObject(raw) && isNonEmptyString(raw.id)) {
    id = raw.id;
  } else {
    id = `invalid:${stableHash(JSON.stringify(raw))}`;
  }

  return { kind: "invalid", id, raw, errors: result.errors };
}

function winner(a: ArtifactEnvelope, b: ArtifactEnvelope): ArtifactEnvelope {
  const aTerminal = TERMINAL_STATUSES.has(a.status);
  const bTerminal = TERMINAL_STATUSES.has(b.status);

  if (aTerminal && !bTerminal) return a;
  if (bTerminal && !aTerminal) return b;

  if (a.revision !== b.revision) {
    return a.revision > b.revision ? a : b;
  }

  return canonical(a) <= canonical(b) ? a : b;
}

/**
 * Pure reducer: merges a single incoming ArtifactEntry into the collection.
 * Equal content/equal revision duplicate delivery returns the SAME
 * collection reference so React does not re-render unnecessarily.
 *
 * Validates: Requirements 6.3, 6.4, 6.5, 6.6, 6.7, 6.8
 */
export function reduceArtifact(
  coll: ArtifactCollection,
  incoming: ArtifactEntry,
): ArtifactCollection {
  const id = incoming.kind === "valid" ? incoming.envelope.id : incoming.id;
  const cur = coll[id];

  if (cur === undefined) {
    return { ...coll, [id]: incoming };
  }

  if (cur.kind === "valid" && incoming.kind === "invalid") {
    // Never downgrade a valid entry with an invalid one.
    return coll;
  }

  if (cur.kind === "invalid" && incoming.kind === "valid") {
    return { ...coll, [id]: incoming };
  }

  if (cur.kind === "invalid" && incoming.kind === "invalid") {
    const curKey = canonical(cur.errors) + canonical(cur.raw);
    const incKey = canonical(incoming.errors) + canonical(incoming.raw);
    if (curKey === incKey) {
      return coll;
    }
    return curKey <= incKey ? coll : { ...coll, [id]: incoming };
  }

  // Both valid.
  const a = (cur as { kind: "valid"; envelope: ArtifactEnvelope }).envelope;
  const b = (incoming as { kind: "valid"; envelope: ArtifactEnvelope }).envelope;
  const win = winner(a, b);
  if (win === a) {
    return coll;
  }
  return { ...coll, [id]: incoming };
}

/**
 * Folds reduceArtifact over a list of entries.
 *
 * Validates: Requirements 6.7, 6.8
 */
export function reduceAll(
  coll: ArtifactCollection,
  entries: ArtifactEntry[],
): ArtifactCollection {
  let result = coll;
  for (const entry of entries) {
    result = reduceArtifact(result, entry);
  }
  return result;
}

/**
 * True when the envelope is still open (pending/streaming) but the owning
 * message has stopped or errored, meaning no further updates will arrive.
 * Display-only: the stored envelope is never modified.
 *
 * Validates: Requirements 12.5
 */
export function isInterrupted(
  env: ArtifactEnvelope,
  message: ChatMessage | null | undefined,
): boolean {
  const open = env.status === "pending" || env.status === "streaming";
  if (!open) return false;
  const status = message?.status;
  return status === "stopped" || status === "error";
}
