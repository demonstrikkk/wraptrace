export type LayerMode = "live" | "fixture";
export type RunMode = "live" | "fixture" | "mixed";
export type Verdict = "PASS" | "REJECT" | "INCONCLUSIVE";
export type RunStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed";

export interface LayerModes {
  run_mode: RunMode;
  sie: LayerMode;
  llm: LayerMode;
  tools: LayerMode;
}

export interface HealthResponse {
  ok: boolean;
  version: string;
  modes: LayerModes;
  repository_root: string;
  fixture_root: string;
  approval_required: boolean;
  orchestrators?: OrchestratorInfo[];
  features?: Record<string, boolean>;
  demo?: boolean;
}

export interface OrchestratorInfo {
  id: string;
  name: string;
  description: string;
  kind: "workflow" | "subgraph" | string;
  entrypoint: boolean;
  capabilities: string[];
}

export type PatchLifecycleState =
  | "CANDIDATE_CREATED"
  | "APPLIED_TO_COPY"
  | "APPLICATION_FAILED"
  | "VERIFYING"
  | "VERIFICATION_PASSED"
  | "VERIFICATION_FAILED"
  | "VERIFICATION_INCONCLUSIVE"
  | "AWAITING_APPROVAL"
  | "APPROVED"
  | "REJECTED"
  | "PROMOTING"
  | "PROMOTED"
  | "PROMOTION_FAILED";

export interface PatchLifecycleHistoryEntry {
  from: string | null;
  to: string;
  at: string;
  details?: Record<string, unknown>;
}

export interface PatchLifecycleRecord {
  run_id: string;
  state: PatchLifecycleState | string;
  candidate_id: string | null;
  candidate_sha256: string | null;
  verification_status: string | null;
  approval_status: string | null;
  promotion_status: string | null;
  details: Record<string, unknown>;
  history: PatchLifecycleHistoryEntry[];
  created_at: string;
  updated_at: string;
}

export interface RunSummary {
  run_id: string;
  status: string;
  report_status?: string | null;
  orchestrator?: string | null;
  run_mode: RunMode | null;
  verdict: Verdict | string | null;
  verification_status?: Verdict | string | null;
  patch_proposed?: boolean;
  patch_applied?: boolean;
  patch_promoted?: boolean;
  approval?: string | null;
  lifecycle_state?: PatchLifecycleState | string | null;
  promotion_status?: string | null;
  files?: string[];
  incident_type?: string | null;
  incident_text?: string | null;
  severity?: string | null;
  generated_at: string | null;
  created_at?: string | null;
  finished_at?: string | null;
  persisted?: boolean;
  parent_run_id: string | null;
}

export interface RunsResponse {
  runs: RunSummary[];
}

export interface DemoIncident {
  incident_id?: string;
  title?: string;
  text: string;
  repo_root?: string;
  existing_script_paths?: string[];
  base_sha?: string | null;
  target_sha?: string | null;
  training_command?: string | null;
  log_path?: string | null;
  log_dir?: string | null;
}

export interface CreateRunPayload {
  incident_id?: string;
  tools_mode?: LayerMode;
  text: string;
  repo_root?: string;
  existing_script_paths?: string[];
  base_sha?: string | null;
  target_sha?: string | null;
  training_command?: string | null;
  log_path?: string | null;
  log_dir?: string | null;
}

export interface ApprovalDecision {
  approved: boolean;
  approver: string;
  comment: string;
}

export interface ApprovalVerificationSummary {
  status: Verdict | string | null;
  reason?: string | null;
  gates?: import("./report").GateResult[];
  blocked_by_fixture?: boolean | null;
}

export interface ApprovalRequest {
  run_id: string;
  diff: string;
  changed_existing_files: string[];
  rationale: string;
  consensus?: string | null;
  candidate_sha256?: string | null;
  worktree?: string | null;
  verification?: ApprovalVerificationSummary | null;
  comparison?: import("./profiles").ProfileComparison | null;
  promotable?: boolean;
  decision?: ApprovalDecision;
}

export type ArtifactStatus = "pending" | "streaming" | "complete" | "failed";
export type ArtifactProvenance = "live" | "fixture" | "mixed" | "unknown";
export const KNOWN_ARTIFACT_TYPES = [
  "finding", "execution", "code_diff", "verification_summary",
  "approval", "gpu_telemetry", "benchmark",
] as const;
export type KnownArtifactType = (typeof KNOWN_ARTIFACT_TYPES)[number];

export interface ArtifactAction { id: string; label: string; method: "POST"; endpoint: string }

export interface ArtifactEnvelope {
  id: string;
  type: string;                 // KnownArtifactType or unknown string
  schema_version: number;       // positive integer
  run_id: string;
  status: ArtifactStatus;
  provenance: ArtifactProvenance;
  related_event_ids: number[];
  payload: Record<string, unknown>;
  actions: ArtifactAction[];
  revision: number;             // positive integer
  owner_call_id?: string | null;
}

export interface Measurement {
  name: string;
  value: number;
  unit?: string | null;
  provenance?: ArtifactProvenance;
}

export type ChatTextPart = { type: "text"; text: string };

export type ChatToolPart = {
  type: "tool";
  callId: string;
  name: string;
  label?: string;
  state: "input-streaming" | "output-available" | "error";
  output?: unknown;
  summary?: string;
  spawnedRunId?: string;
  progress?: import("./api").ChatProgressEvent[];
  ok?: boolean;
  error?: string;
  progressSeqs?: number[];
};

export type ChatPart =
  | ChatTextPart
  | ChatToolPart
  | { type: "artifact"; artifactId: string; artifactType: string; runId: string }
  | { type: "opaque"; originalType: string; data: unknown };

export interface ChatMessage {
  id?: string;
  role: "user" | "assistant" | string;
  /** Structured content. Absent on legacy/demo messages, which use `content`. */
  parts?: ChatPart[];
  /** Derived from text parts on read; kept for legacy and mock payloads. */
  content?: string;
  ts?: string;
  mode?: LayerMode | string;
  spawned_run_id?: string | null;
  status?: "streaming" | "complete" | "stopped" | "error";
}

export interface ChatProgressEvent {
  child_run_id: string;
  node: string;
  label: string;
  message?: string;
  ts?: string | null;
  seq: number;
  payload: Record<string, unknown>;
}

export interface ChatStreamHandlers {
  onStart?: (payload: { message_id: string; run_id: string; mode: string }) => void;
  onTextDelta?: (text: string) => void;
  onToolStart?: (payload: { call_id: string; name: string; label: string }) => void;
  onToolProgress?: (payload: ChatProgressEvent) => void;
  onToolResult?: (payload: {
    call_id: string;
    ok: boolean;
    summary: string;
    spawned_run_id?: string | null;
    error?: string;
  }) => void;
  onArtifact?: (frame: { artifact: unknown; call_id: string | null }) => void;
  onDone?: (payload: ChatStreamDone) => void;
  onError?: (payload: { message: string; retryable: boolean }) => void;
}

export interface ChatStreamDone {
  message_id: string;
  parts: ChatPart[];
  mode: LayerMode | string;
  spawned_run_id: string | null;
  messages: ChatMessage[];
  failed?: boolean;
  usage?: Record<string, unknown>;
}

export interface ChatHistoryResponse {
  run_id: string;
  messages: ChatMessage[];
}

export interface ChatReplyResponse {
  run_id: string;
  reply: string;
  mode: LayerMode | string;
  messages: ChatMessage[];
  spawned_run_id?: string | null;
}

export interface PickPathResponse {
  path: string | null;
  cancelled: boolean;
  reason?: string;
}

export interface BudgetSnapshot {
  limits: Record<string, number>;
  used: Record<string, number>;
  remaining: Record<string, number | null>;
}

export interface MetricsSnapshot {
  counters: Record<string, number>;
  values: Record<string, unknown>;
  elapsed_s?: number;
}

export interface RunSnapshot {
  run_id: string;
  status: string;
  report_status?: string | null;
  orchestrator?: string | null;
  run_mode: RunMode | null;
  layer_modes: LayerModes | null;
  tools_mode?: LayerMode | null;
  created_at: string | null;
  finished_at: string | null;
  error: string | null;
  approval_request: ApprovalRequest | null;
  approval_decision: ApprovalDecision | null;
  final_report: import("./report").Report | null;
  verification_status?: Verdict | string | null;
  lifecycle?: PatchLifecycleRecord | null;
  patch_lifecycle_state?: PatchLifecycleState | string | null;
  promotion_status?: string | null;
  budgets?: BudgetSnapshot | null;
  metrics?: MetricsSnapshot | null;
  persisted?: boolean;
  parent_run_id: string | null;
}

export interface HistoricalCorpusIncident {
  incident_id: string;
  title: string;
  summary: string;
  root_cause: string;
  fix: string;
  fix_verified: boolean;
  tags: string[];
  metrics: Record<string, number>;
  source?: string;
}

export interface TimelineEvent {
  ts: string;
  run_id: string;
  node: string;
  message: string;
  seq?: number;
  key?: string;
  weight?: number;
  tool?: string;
  status?: string;
  artifact?: unknown;
  files?: string[];
  [field: string]: unknown;
}

export interface StreamStatus {
  state: "idle" | "connecting" | "live" | "done" | "reconnecting" | "unavailable";
  detail?: string;
}
