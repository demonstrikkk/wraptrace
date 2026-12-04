export type ProfileStatus = "ok" | "disabled" | "unavailable";

export interface RunProfile {
  profile_id: string;
  run_id: string;
  phase: "current" | "patched" | string;
  repo_root: string;
  target_sha: string | null;
  command: string | null;
  source_mode: string;
  metrics: Record<string, unknown>;
  nsys_status: string;
  nsys: Record<string, unknown>;
  nsys_artifact_path: string | null;
  ncu_status: string;
  ncu: Record<string, unknown>;
  ncu_artifact_path: string | null;
  created_at: string;
}

export interface ProfileMetricComparison {
  current?: number | null;
  patched?: number | null;
  before?: number | null;
  after?: number | null;
  change_pct?: number | null;
  improvement_pct?: number | null;
  delta?: number | null;
  delta_pct?: number | null;
  improved?: boolean | null;
}

export interface ProfileComparison {
  sources?: { current: string; patched: string };
  speedup_x?: number | null;
  metrics?: Record<string, ProfileMetricComparison>;
  correctness?: { current: unknown; patched: unknown };
  nsys?: {
    before_status?: string;
    after_status?: string;
    total_kernel_time_ms?: ProfileMetricComparison;
    [key: string]: unknown;
  };
  ncu?: {
    before_status?: string;
    after_status?: string;
    avg_sm_throughput_pct?: ProfileMetricComparison;
    avg_dram_throughput_pct?: ProfileMetricComparison;
    avg_occupancy_pct?: ProfileMetricComparison;
    [key: string]: unknown;
  };
  highlights?: string[];
}

export interface ProfileComparisonRecord {
  baseline_profile_id: string | null;
  patched_profile_id: string | null;
  verdict: string | null;
  approved: boolean;
  promoted_to_repo: boolean;
  promoted_files: string[];
  approver: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface RunProfilesResponse {
  run_id: string;
  enabled: boolean;
  status: ProfileStatus | string;
  reason: string | null;
  profiles: RunProfile[];
  comparison: ProfileComparison | null;
  comparison_record: ProfileComparisonRecord | null;
  source?: string;
  generated_at: string;
}
