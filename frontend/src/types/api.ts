export type LayerMode = "live" | "fixture";
export type RunMode = "live" | "fixture" | "mixed";
export type Verdict = "PASS" | "REJECT" | "INCONCLUSIVE";
export type RunStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed"
  | "cancelled"
  | "budget_exhausted";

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

export type ApprovalRequestKind = "plan_approval" | "patch_approval";

export interface ApprovalRequest {
  run_id: string;
  /** Absent on runs that predate plan approval; treat as `patch_approval`. */
  kind?: ApprovalRequestKind | string;
  /** Proposed plan carried by a `plan_approval` request. */
  plan?: Plan | null;
  run_type?: RunType | string | null;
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
  plan?: Plan | null;
  plan_revisions?: PlanRevision[];
  run_type?: RunType | string | null;
  agents?: AgentLifecycle[];
  agent_aggregate?: AgentAggregate | null;
  hypotheses?: HypothesisRecord[];
  memory_influence?: MemoryInfluence | null;
  memory_retrieved_ids?: string[];
  memory_included_ids?: string[];
  memory_written_ids?: string[];
  active_project?: string | null;
}

// ---------------------------------------------------------------------------
// Adaptive intelligence: plan, agents, hypotheses, memory, settings.
// ---------------------------------------------------------------------------

export type RunType = "simple" | "complex";

export interface PlanStep {
  id: string;
  description: string;
  assigned_agent: string;
  capability: string;
}

export interface Plan {
  steps: PlanStep[];
  requires_patch: boolean;
  requires_verification: boolean;
  specialist_count: number;
}

export interface PlanRevision {
  previous_plan: Plan;
  reason: string;
  revised_at: string;
}

export type AgentStatus = "running" | "completed" | "failed" | "timed_out" | "cancelled" | string;

export interface AgentLifecycle {
  agent_id: string;
  agent_name: string;
  spawned_reason: string;
  spawned_by: string;
  objective: string;
  tools: string[];
  depth: number;
  discoveries: string[];
  usefulness: string | null;
  end_reason: string | null;
  status: AgentStatus;
  [field: string]: unknown;
}

/** Aggregated finding as emitted by `aggregate_results` (raw Agent_Results carry plain strings). */
export interface AgentFinding {
  finding: string;
  agent_name?: string;
  agent_id?: string | null;
  evidence_refs?: string[];
}

export interface AgentResult {
  agent_name: string;
  agent_id?: string | null;
  depth?: number;
  status: string;
  findings: (string | AgentFinding)[];
  evidence_refs: string[];
  memory_candidates?: Record<string, unknown>[];
  capability_gap?: string | null;
  [field: string]: unknown;
}

export interface AgentAggregate {
  results: AgentResult[];
  invalid_results: Record<string, unknown>[];
  failed_agents: Record<string, unknown>[];
  conflicts: Record<string, unknown>[];
}

export type HypothesisStatus = "proposed" | "confirmed" | "failed" | "unresolved";

export interface HypothesisRecord {
  id: string;
  content: string;
  run_id: string;
  status: HypothesisStatus | string;
  evidence_refs: string[];
  conditions: Record<string, unknown>;
  verdict: string | null;
  [field: string]: unknown;
}

export interface MemoryInfluence {
  run_id?: string;
  project_id?: string | null;
  notice?: string | null;
  entries: Record<string, unknown>[];
  retrieved_ids: string[];
  written_ids: string[];
  [field: string]: unknown;
}

export type MemoryCategory = "user" | "project" | "engineering" | "investigation_history";
export type MemoryVerificationStatus = "user_approved" | "observed" | "verified" | "failed";

export interface MemoryEntry {
  id: string | null;
  category: MemoryCategory;
  content: string;
  verification_status: MemoryVerificationStatus;
  project_id: string | null;
  conditions: Record<string, unknown>;
  provenance: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
  last_used_at: string | null;
}

export interface MemorySearchParams {
  q?: string;
  project_id?: string | null;
  category?: MemoryCategory | null;
  scoped?: boolean;
  limit?: number;
}

export interface MemorySearchResponse {
  query: string;
  entries: MemoryEntry[];
  scores: number[];
  total: number;
}

export interface MemoryCreatePayload {
  category: MemoryCategory;
  content: string;
  verification_status?: MemoryVerificationStatus;
  project_id?: string | null;
  conditions?: Record<string, unknown>;
  provenance?: Record<string, unknown>;
}

export type MemoryUpdatePayload = Partial<MemoryCreatePayload>;

export interface MemoryProject {
  id: string;
  name: string;
  root: string | null;
  created_at: string | null;
  last_seen_at: string | null;
}

export interface MemoryProjectsResponse {
  projects: MemoryProject[];
  active_project: string | null;
}

export interface RunMemoryRecord {
  run_id: string;
  active_project: string | null;
  memory_influence: MemoryInfluence | null;
  memory_retrieved_ids: string[];
  memory_written_ids: string[];
  memory_included_ids: string[];
}

export interface PlanApprovalPayload {
  approved: boolean;
  approver?: string;
  comment?: string;
  edited_plan?: Plan | null;
  edits?: unknown[];
}

export interface RunSettings {
  verification_seed_count: number;
  parallel_cap: number;
  budget_llm_calls: number;
  budget_estimated_tokens: number;
  budget_tool_calls: number;
  budget_elapsed_s: number;
  budget_sub_agents: number;
  plan_approval_required: boolean;
}

export interface RunSettingsResponse {
  settings: RunSettings;
  ranges: Record<keyof RunSettings, Record<string, unknown>>;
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
