import type { LayerModes, RunMode, Verdict } from "./api";

export interface IncidentInfo {
  text: string;
  repository: string | null;
  base_sha: string | null;
  target_sha: string | null;
  type: string | null;
  severity: string | null;
  confidence: number | null;
}

export interface Diagnosis {
  consensus_status: string | null;
  root_cause_hypothesis_id: string | null;
  agreed_diagnosis: string | null;
  rationale: string | null;
  dissent: string[];
  missing_evidence: string[];
  next_action: string | null;
}

export type HypothesisStatus =
  | "PROPOSED"
  | "SUPPORTED"
  | "CONTRADICTED"
  | "UNRESOLVED";

export interface Hypothesis {
  hypothesis_id: string;
  agent_id: string;
  claim: string;
  confidence: number;
  supporting_observations: string[];
  contradicting_observations: string[];
  supporting_evidence_ids: string[];
  contradicting_evidence_ids: string[];
  proposed_experiments: string[];
  status: HypothesisStatus | string;
}

export interface Experiment {
  status?: string;
  overrides?: Record<string, unknown>;
  metrics?: Record<string, unknown> | null;
  artifact_path?: string | null;
  [field: string]: unknown;
}

export interface LogFileRecord {
  path: string;
  source?: string;
  run_id?: string | null;
  size_bytes?: number;
  line_count?: number;
  sha256?: string;
  truncated?: boolean;
  redactions?: number;
  artifact_path?: string | null;
  error?: string | null;
}

export interface LogGroup {
  group_id: string;
  template_hash: string;
  template: string;
  level: string;
  count: number;
  files: string[];
  line_numbers: number[];
  burst_ids: string[];
  first_ts: string | null;
  last_ts: string | null;
  sample: string[];
  novel: boolean;
  recurring: boolean;
  historical_matches: string[];
  extraction: Record<string, unknown> | null;
}

export interface GroupStatistics {
  provided?: boolean;
  group_count?: number;
  line_count?: number;
  unique_templates?: number;
  novel_group_count?: number;
  recurring_group_count?: number;
  novel_lines?: number;
  recurring_lines?: number;
  historical_index_available?: boolean;
  historical_incidents_with_matching_templates?: number;
  levels?: Record<string, number>;
  top_groups?: Array<{ group_id: string; count: number; template: string }>;
  files?: string[];
  [field: string]: unknown;
}

export interface BurstMetadata {
  burst_count?: number;
  line_count?: number;
  provided?: boolean;
  files?: unknown[];
  [field: string]: unknown;
}

export interface LogIntelligence {
  provided: boolean;
  files: LogFileRecord[];
  burst_metadata: BurstMetadata;
  group_statistics: GroupStatistics;
  groups: LogGroup[];
  novel_groups: LogGroup[];
  recurring_groups: LogGroup[];
  extractions: Array<Record<string, unknown>>;
  historical_log_groups: Array<Record<string, unknown>>;
  artifacts: Record<string, unknown>;
  artifact: string | null;
  errors: Array<{ node?: string; error?: string }>;
}

export interface HistoricalMatch {
  incident_id: string;
  title: string;
  summary: string;
  root_cause: string;
  fix: string;
  fix_verified: boolean;
  tags: string[];
  metrics: Record<string, number | null>;
  similarity?: number;
  score?: number;
  rerank_score?: number;
  structural_overlap?: {
    jaccard?: number;
    containment?: number;
    shared?: number;
  };
  metric_comparison?: MetricComparison;
  log_group_matches?: unknown[];
  log_groups?: Array<{
    group_id: string;
    template_hash: string;
    template: string;
    level: string;
    count: number;
  }>;
  rank_components?: Record<string, number>;
  source?: string;
  [field: string]: unknown;
}

export interface MetricDelta {
  current: number | null;
  historical: number | null;
  delta: number | null;
  delta_pct: number | null;
  direction: "worse" | "better" | "same" | string;
}

export interface MetricComparison {
  metrics?: Record<string, MetricDelta>;
  regressions?: string[];
  improvements?: string[];
  shared_metrics?: string[];
}

export interface VerifiedFix {
  incident_id: string;
  title?: string | null;
  fix?: string | null;
  fix_verified?: boolean;
  score?: number | null;
  metric_comparison?: MetricComparison | Record<string, unknown>;
}

export interface HistoricalIntelligence {
  matches: HistoricalMatch[];
  structural: Array<Record<string, unknown>>;
  metric_comparison: Record<string, MetricComparison> | MetricComparison;
  verified_fixes: VerifiedFix[];
  retrieval_scores: Record<string, unknown>;
  writeback: Record<string, unknown> | null;
}

export interface GateResult {
  gate: string;
  passed: boolean;
  mandatory: boolean;
  detail: string;
  artifact_path: string | null;
  source_mode: "live" | "fixture";
  metrics: Record<string, unknown>;
}

export interface VerificationResult {
  status: Verdict | string;
  gates: GateResult[];
  reason: string;
  blocked_by_fixture: boolean;
  failure_category: string | null;
  failed_gates: string[];
  failure_evidence_ids: string[];
  artifact_path?: string;
}

export interface PatchAttempt {
  mode: string;
  returncode: number;
  stderr: string;
}

export interface PatchValidation {
  status?: string;
  reason?: string;
  files?: string[];
  mode?: string;
  repair_attempt?: number;
  attempts?: PatchAttempt[];
  checks?: string[];
}

export interface PromotionResult {
  status?: string;
  reason?: string;
  files?: string[];
  mode?: string;
  repo_root?: string;
  backup_manifest?: string;
  file_sha256?: Record<string, string>;
  validation?: PatchValidation;
  rollback?: {
    status?: string;
    reason?: string;
    restored?: string[];
    errors?: string[];
  };
  at?: string;
  [field: string]: unknown;
}

export interface PatchInfo {
  proposed: boolean;
  changed_existing_files: string[];
  rationale: string | null;
  diff: string;
  candidate_sha256?: string | null;
  applied: boolean;
  worktree: string | null;
  diff_artifact: string | null;
  approval: string | null;
  lifecycle_state?: string | null;
  promoted?: boolean;
  promotion?: PromotionResult | null;
  validation: PatchValidation;
}

export interface Recommendation {
  finding: string;
  evidence_ids: string[];
  affected_files: string[];
  expected_benefit: string;
  risks: string[];
  patch_justified: boolean;
}

export interface EvidenceItem {
  evidence_id: string;
  key: string;
  source: string;
  source_mode: "live" | "fixture";
  kind: string;
  weight: number;
  trusted: boolean;
  summary: string;
  artifact_path: string | null;
  detail?: Record<string, unknown>;
}

export interface Claim {
  claim: string;
  evidence_ids: string[];
  supported: boolean;
}

export interface ReportMetrics {
  metrics: {
    counters: Record<string, number>;
    values: Record<string, unknown>;
    elapsed_s?: number;
  };
  budgets: {
    limits: Record<string, number>;
    used: Record<string, number>;
    remaining: Record<string, number | null>;
  };
}

export interface Report {
  run_id: string;
  run_mode: RunMode;
  layer_modes: LayerModes;
  status: string;
  incident: IncidentInfo;
  diagnosis: Diagnosis;
  hypotheses: Hypothesis[];
  experiments: Experiment[];
  log_intelligence: LogIntelligence;
  historical_intelligence: HistoricalIntelligence;
  patch: PatchInfo;
  verification: VerificationResult | Record<string, never>;
  recommendations: Recommendation[];
  metrics: ReportMetrics;
  metrics_artifact: string;
  claims: Claim[];
  evidence: EvidenceItem[];
  errors: Array<Record<string, unknown>>;
  generated_at: string;
  artifact_path: string;
  markdown_artifact: string;
}
