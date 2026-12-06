import type {
  HealthResponse,
  LayerModes,
  RunSnapshot,
  RunSummary,
  TimelineEvent,
} from "../../../types/api";
import type {
  ProfileComparison,
  ProfileMetricComparison,
  RunProfile,
  RunProfilesResponse,
} from "../../../types/profiles";
import type {
  GateResult,
  HistoricalMatch,
  Report,
  VerificationResult,
} from "../../../types/report";
import reportJson from "./wt-001-report.json";
import eventsJson from "./wt-001-events.json";
import historyJson from "./history-incidents.json";
import markdown from "./wt-001-report.md?raw";

const BASE_TIME = Date.now();

function clone<T>(value: T): T {
  return structuredClone(value);
}

function isoMinutesAgo(minutes: number): string {
  return new Date(BASE_TIME - minutes * 60_000).toISOString();
}

function isoHoursAgo(hours: number): string {
  return new Date(BASE_TIME - hours * 3_600_000).toISOString();
}

function isoDaysAgo(days: number): string {
  return new Date(BASE_TIME - days * 86_400_000).toISOString();
}

export const demoHealth: HealthResponse = {
  ok: true,
  version: "0.1.0-demo",
  modes: { run_mode: "fixture", sie: "fixture", llm: "fixture", tools: "fixture" },
  repository_root: "fixtures/repo",
  fixture_root: "fixtures",
  approval_required: true,
  demo: true,
};

export const demoIncident = {
  incident_id: "WT-001",
  title: "Training throughput halved after a configuration commit",
  text: "Training throughput dropped from about 5,500 samples/sec to 2,575 samples/sec after the latest configuration commit. GPU utilisation is around 35% and dataloader wait time rose to roughly 176 ms per step. Loss is still decreasing and there are no NaNs. The only change in the commit was batch_size 64 -> 512 and num_workers 4 -> 0.",
  repo_root: "fixtures/repo",
  existing_script_paths: ["train.py", "configs/train.yaml"],
  base_sha: "411e60ab265382c685d92727a860fb4be1df72bf",
  target_sha: "8ff9d941e49a7c90e15974f1b6fab2ecf56c8ad2",
  training_command: "python train.py --config configs/train.yaml",
  log_path: null,
  log_dir: "fixtures/logs/WT-001",
};

export const demoHistoryIncidents = historyJson as unknown as Array<{
  incident_id: string;
  title: string;
  summary: string;
  root_cause: string;
  fix: string;
  fix_verified: boolean;
  tags: string[];
  metrics: Record<string, number>;
}>;

const baseReport = clone(reportJson) as unknown as Report;
const baseEvents = clone(eventsJson) as unknown as TimelineEvent[];

function liveModes(): LayerModes {
  return { run_mode: "live", sie: "live", llm: "live", tools: "live" };
}

function asVerification(value: Report["verification"]): VerificationResult {
  return value as VerificationResult;
}

function makePassReport(runId: string): Report {
  const report = clone(baseReport);
  report.run_id = runId;
  report.run_mode = "live";
  report.layer_modes = liveModes();
  report.status = "completed";
  report.generated_at = isoHoursAgo(2);
  report.patch = {
    ...report.patch,
    approval: "APPROVED",
    lifecycle_state: "PROMOTED",
    promoted: true,
    promotion: { status: "promoted", files: report.patch.changed_existing_files },
  };
  report.evidence = report.evidence.map((item) => ({ ...item, source_mode: "live" as const }));
  const verification = asVerification(report.verification);
  report.verification = {
    ...verification,
    status: "PASS",
    reason: "all mandatory gates passed with live evidence",
    blocked_by_fixture: false,
    failure_category: null,
    failed_gates: [],
    failure_evidence_ids: [],
    gates: verification.gates.map(
      (gate): GateResult => ({ ...gate, source_mode: "live" }),
    ),
  };
  report.incident = {
    ...report.incident,
    text: "Throughput regression reproduced on a live training host. The dataloader wait rose above 170 ms per step after num_workers was set to 0.",
    repository: "fixtures/repo (live measurements)",
  };
  return report;
}

function makeRecommendationReport(runId: string): Report {
  const report = clone(baseReport);
  report.run_id = runId;
  report.run_mode = "live";
  report.layer_modes = liveModes();
  report.status = "recommendation_only";
  report.generated_at = isoDaysAgo(1);
  report.verification = {} as Report["verification"];
  report.patch = {
    proposed: false,
    changed_existing_files: [],
    rationale: null,
    diff: "",
    applied: false,
    worktree: null,
    diff_artifact: null,
    approval: "NO_PATCH",
    validation: {},
  };
  report.diagnosis = {
    ...report.diagnosis,
    consensus_status: "UNRESOLVED",
    root_cause_hypothesis_id: null,
    agreed_diagnosis:
      "The available evidence does not clear the weight-3 measurement floor required to justify an autonomous patch. The team recommends capturing a fresh baseline before proposing a change.",
    rationale:
      "GPU telemetry and the benchmark are unavailable on the investigation host. The configuration diff is strong repository evidence, but the ledger requires at least one reproducible measurement before a patch can be proposed.",
    next_action: "RECOMMEND",
    dissent: [
      "The ML specialist agrees the throughput signal is real but cannot rule out a host-side scheduling effect without a controlled benchmark.",
    ],
    missing_evidence: [
      "A benchmark with num_workers restored to 4 on the same host.",
      "GPU telemetry captured during the regression window.",
    ],
  };
  report.recommendations = [
    {
      finding:
        "Restore num_workers=4 and re-benchmark before changing any source file. No autonomous patch is justified yet.",
      evidence_ids: report.evidence.slice(0, 6).map((item) => item.evidence_id),
      affected_files: ["configs/train.yaml"],
      expected_benefit: "",
      risks: ["A patch against unmeasured evidence could mask the real cause."],
      patch_justified: false,
    },
  ];
  return report;
}

const awaitingReport = baseReport;

const awaitSnapshot: RunSnapshot = {
  run_id: "WT-002",
  status: "awaiting_approval",
  parent_run_id: null,
  run_mode: "fixture",
  layer_modes: {
    run_mode: "fixture",
    sie: "fixture",
    llm: "fixture",
    tools: "fixture",
  },
  created_at: isoMinutesAgo(4),
  finished_at: null,
  error: null,
  approval_request: {
    run_id: "WT-002",
    diff: awaitingReport.patch.diff,
    changed_existing_files: awaitingReport.patch.changed_existing_files,
    rationale: awaitingReport.patch.rationale ?? "",
    consensus: "QUALIFIED_CONSENSUS",
    verification: {
      status: (awaitingReport.verification as VerificationResult).status,
      reason: (awaitingReport.verification as VerificationResult).reason,
      gates: (awaitingReport.verification as VerificationResult).gates,
      blocked_by_fixture: (awaitingReport.verification as VerificationResult).blocked_by_fixture,
    },
    promotable: false,
  },
  approval_decision: null,
  lifecycle: {
    run_id: "WT-002",
    state: "AWAITING_APPROVAL",
    candidate_id: "WT-002:demo",
    candidate_sha256: null,
    verification_status: (awaitingReport.verification as VerificationResult).status,
    approval_status: "PENDING",
    promotion_status: null,
    details: {},
    history: [],
    created_at: isoMinutesAgo(4),
    updated_at: isoMinutesAgo(4),
  },
  patch_lifecycle_state: "AWAITING_APPROVAL",
  final_report: null,
  budgets: awaitingReport.metrics.budgets,
  metrics: awaitingReport.metrics.metrics,
  persisted: false,
};

const passReport = makePassReport("WT-003");
const recommendationReport = makeRecommendationReport("WT-004");

const completedSnapshot: RunSnapshot = {
  run_id: "WT-001",
  status: "completed",
  parent_run_id: null,
  run_mode: "fixture",
  layer_modes: baseReport.layer_modes,
  created_at: isoMinutesAgo(38),
  finished_at: baseReport.generated_at,
  error: null,
  approval_request: null,
  approval_decision: { approved: true, approver: "demo-operator", comment: "demo approval" },
  final_report: baseReport,
  lifecycle: {
    run_id: "WT-001",
    state: "PROMOTED",
    candidate_id: "WT-001:demo",
    candidate_sha256: baseReport.patch.candidate_sha256 ?? null,
    verification_status: (baseReport.verification as VerificationResult).status,
    approval_status: "APPROVED",
    promotion_status: "PROMOTED",
    details: {},
    history: [],
    created_at: isoMinutesAgo(38),
    updated_at: baseReport.generated_at,
  },
  patch_lifecycle_state: "PROMOTED",
  promotion_status: "PROMOTED",
  budgets: baseReport.metrics.budgets,
  metrics: baseReport.metrics.metrics,
  persisted: false,
};

const passSnapshot: RunSnapshot = {
  run_id: "WT-003",
  status: "completed",
  parent_run_id: null,
  run_mode: "live",
  layer_modes: passReport.layer_modes,
  created_at: isoHoursAgo(3),
  finished_at: passReport.generated_at,
  error: null,
  approval_request: null,
  approval_decision: { approved: true, approver: "demo-operator", comment: "demo approval" },
  final_report: passReport,
  lifecycle: {
    run_id: "WT-003",
    state: "PROMOTED",
    candidate_id: "WT-003:demo",
    candidate_sha256: null,
    verification_status: "PASS",
    approval_status: "APPROVED",
    promotion_status: "PROMOTED",
    details: {},
    history: [],
    created_at: isoHoursAgo(3),
    updated_at: passReport.generated_at,
  },
  patch_lifecycle_state: "PROMOTED",
  promotion_status: "PROMOTED",
  budgets: passReport.metrics.budgets,
  metrics: passReport.metrics.metrics,
  persisted: false,
};

const recommendationSnapshot: RunSnapshot = {
  run_id: "WT-004",
  status: "completed",
  parent_run_id: null,
  run_mode: "live",
  layer_modes: recommendationReport.layer_modes,
  created_at: isoDaysAgo(1.2),
  finished_at: recommendationReport.generated_at,
  error: null,
  approval_request: null,
  approval_decision: null,
  final_report: recommendationReport,
  budgets: recommendationReport.metrics.budgets,
  metrics: recommendationReport.metrics.metrics,
  persisted: false,
};

const failedSnapshot: RunSnapshot = {
  run_id: "WT-005",
  status: "failed",
  parent_run_id: null,
  run_mode: "fixture",
  layer_modes: {
    run_mode: "fixture",
    sie: "fixture",
    llm: "fixture",
    tools: "fixture",
  },
  created_at: isoDaysAgo(3),
  finished_at: isoDaysAgo(3),
  error: "FixtureMiss: gpu_tools.gpu.json: run=WT-005 is not present in fixtures/runs",
  approval_request: null,
  approval_decision: null,
  final_report: null,
  budgets: null,
  metrics: null,
  persisted: false,
};

export const initialSnapshots: RunSnapshot[] = [
  awaitSnapshot,
  completedSnapshot,
  passSnapshot,
  recommendationSnapshot,
  failedSnapshot,
];

function eventsFor(runId: string, status: string): TimelineEvent[] {
  const source = clone(baseEvents);
  let events = source;
  if (runId === "WT-002") {
    const gateIndex = source.findIndex((event) => event.node === "approval_gate");
    events = gateIndex >= 0 ? source.slice(0, gateIndex + 1) : source;
    events = events.map((event) =>
      event.node === "approval_gate"
        ? { ...event, message: "awaiting operator approval (approval_required=true)" }
        : event,
    );
  }
  if (runId === "WT-004") events = source.slice(0, 26);
  if (runId === "WT-005") {
    events = source.slice(0, 14);
    events.push({
      ts: isoDaysAgo(3),
      run_id: runId,
      node: "error",
      message: "FixtureMiss: gpu_tools.gpu.json is missing for this run",
    });
  }
  if (status === "failed" && !events.some((event) => event.node === "error")) {
    events = [
      ...events,
      {
        ts: isoDaysAgo(3),
        run_id: runId,
        node: "error",
        message: "Run failed before a report could be produced.",
      },
    ];
  }
  return events.map((event) => ({
    ...event,
    run_id: runId,
    message: event.message.replaceAll("WT-001", runId),
  }));
}

export const initialEvents: Record<string, TimelineEvent[]> = Object.fromEntries(
  initialSnapshots.map((snapshot) => [
    snapshot.run_id,
    eventsFor(snapshot.run_id, snapshot.status),
  ]),
);

export function summarizeReport(runId: string, report: Report | null): RunSummary | null {
  if (!report) return null;
  const verification = report.verification as Partial<VerificationResult>;
  return {
    run_id: runId,
    status: report.status,
    parent_run_id: null,
    run_mode: report.run_mode,
    verdict: verification.status ?? null,
    generated_at: report.generated_at,
  };
}

export function summarizeSnapshot(snapshot: RunSnapshot): RunSummary {
  const verification = snapshot.final_report
    ? (snapshot.final_report.verification as Partial<VerificationResult>)
    : null;
  return {
    run_id: snapshot.run_id,
    status: snapshot.status,
    parent_run_id: snapshot.parent_run_id,
    run_mode: snapshot.run_mode,
    verdict: verification?.status ?? null,
    generated_at: snapshot.finished_at ?? snapshot.created_at,
  };
}

export const mockMarkdownByRun: Record<string, string> = {
  "WT-001": markdown,
};

function metricPair(
  current: number,
  patched: number,
  lowerIsBetter = false,
): ProfileMetricComparison {
  const change = current === 0 ? null : (patched - current) / Math.abs(current);
  return {
    current,
    patched,
    change_pct: change,
    improvement_pct:
      change === null ? null : lowerIsBetter ? -change : change,
  };
}

function profile(
  runId: string,
  phase: "current" | "patched",
  sourceMode: "fixture" | "live",
  metrics: Record<string, number>,
  nsysStatus: string,
  ncuStatus: string,
  createdAt: string,
): RunProfile {
  return {
    profile_id: `PROF-${runId}-${phase}`,
    run_id: runId,
    phase,
    repo_root: "fixtures/repo",
    target_sha: phase === "current" ? demoIncident.base_sha : demoIncident.target_sha,
    command: demoIncident.training_command,
    source_mode: sourceMode,
    metrics,
    nsys_status: nsysStatus,
    nsys: { status: nsysStatus },
    nsys_artifact_path: null,
    ncu_status: ncuStatus,
    ncu: { status: ncuStatus },
    ncu_artifact_path: null,
    created_at: createdAt,
  };
}

function comparison(
  current: RunProfile,
  patched: RunProfile,
  speedup: number | null,
  highlights: string[],
): ProfileComparison {
  const currentSps = Number(current.metrics.samples_per_second ?? 0);
  const patchedSps = Number(patched.metrics.samples_per_second ?? 0);
  const currentStep = Number(current.metrics.median_step_time_ms ?? 0);
  const patchedStep = Number(patched.metrics.median_step_time_ms ?? 0);
  return {
    sources: { current: current.profile_id, patched: patched.profile_id },
    speedup_x: speedup,
    metrics: {
      samples_per_second: metricPair(currentSps, patchedSps),
      median_step_time_ms: metricPair(currentStep, patchedStep, true),
    },
    correctness: { current: true, patched: true },
    highlights,
  };
}

export function getMockProfiles(runId: string): RunProfilesResponse {
  const generatedAt = new Date().toISOString();
  if (runId === "WT-004") {
    return {
      run_id: runId,
      enabled: false,
      status: "disabled",
      reason: "Nsight profiling is disabled (ENABLE_NSIGHT_PROFILING=false)",
      profiles: [],
      comparison: null,
      comparison_record: null,
      source: "profile-db",
      generated_at: generatedAt,
    };
  }

  if (runId === "WT-001" || runId === "WT-002") {
    const current = profile(
      runId,
      "current",
      "fixture",
      { samples_per_second: 2575, median_step_time_ms: 176 },
      "unavailable",
      "unavailable",
      isoMinutesAgo(runId === "WT-002" ? 4 : 38),
    );
    if (runId === "WT-002") {
      return {
        run_id: runId,
        enabled: true,
        status: "ok",
        reason: null,
        profiles: [current],
        comparison: null,
        comparison_record: null,
        source: "profile-db",
        generated_at: generatedAt,
      };
    }
    const patched = profile(
      runId,
      "patched",
      "fixture",
      { samples_per_second: 5500, median_step_time_ms: 62 },
      "unavailable",
      "unavailable",
      isoMinutesAgo(36),
    );
    return {
      run_id: runId,
      enabled: true,
      status: "ok",
      reason: null,
      profiles: [current, patched],
      comparison: comparison(current, patched, 2.136, [
        "Throughput: 2575.00 -> 5500.00 samples/s (+113.6%, 2.14x)",
        "Step time: 176.00 -> 62.00 ms (-64.8%)",
        "Fixture comparison only; it is not a live measurement.",
      ]),
      comparison_record: {
        baseline_profile_id: current.profile_id,
        patched_profile_id: patched.profile_id,
        verdict: "INCONCLUSIVE",
        approved: true,
        promoted_to_repo: false,
        promoted_files: [],
        approver: "demo-operator",
        created_at: current.created_at,
        updated_at: patched.created_at,
      },
      source: "profile-db",
      generated_at: generatedAt,
    };
  }

  if (runId === "WT-003") {
    const current = profile(
      runId,
      "current",
      "live",
      { samples_per_second: 2600, median_step_time_ms: 171 },
      "ok",
      "ok",
      isoHoursAgo(3),
    );
    const patched = profile(
      runId,
      "patched",
      "live",
      { samples_per_second: 5480, median_step_time_ms: 63 },
      "ok",
      "ok",
      isoHoursAgo(2),
    );
    return {
      run_id: runId,
      enabled: true,
      status: "ok",
      reason: null,
      profiles: [current, patched],
      comparison: {
        ...comparison(current, patched, 2.108, [
          "Throughput: 2600.00 -> 5480.00 samples/s (+110.8%, 2.11x)",
          "Step time: 171.00 -> 63.00 ms (-63.2%)",
          "nsys kernel time: 20.00 -> 5.00 ms (-75.0%)",
          "ncu SM throughput: 20.0% -> 65.0%",
        ]),
        nsys: {
          before_status: "ok",
          after_status: "ok",
          total_kernel_time_ms: {
            before: 20,
            after: 5,
            delta: -15,
            delta_pct: -75,
            improved: true,
          },
        },
        ncu: {
          before_status: "ok",
          after_status: "ok",
          avg_sm_throughput_pct: {
            before: 20,
            after: 65,
            delta: 45,
            delta_pct: 225,
            improved: true,
          },
        },
      },
      comparison_record: {
        baseline_profile_id: current.profile_id,
        patched_profile_id: patched.profile_id,
        verdict: "PASS",
        approved: true,
        promoted_to_repo: true,
        promoted_files: ["configs/train.yaml"],
        approver: "demo-operator",
        created_at: current.created_at,
        updated_at: patched.created_at,
      },
      source: "profile-db",
      generated_at: generatedAt,
    };
  }

  return {
    run_id: runId,
    enabled: true,
    status: "ok",
    reason: null,
    profiles: [],
    comparison: null,
    comparison_record: null,
    source: "profile-db",
    generated_at: generatedAt,
  };
}

export const mockHistoricalMatches = demoHistoryIncidents.map(
  (incident, index): HistoricalMatch => ({
    ...incident,
    similarity: 0.44 - index * 0.04,
    score: 0.44 - index * 0.05,
    log_groups: [],
    metric_comparison: {
      metrics: {},
      regressions: [],
      improvements: [],
      shared_metrics: [],
    },
  }),
);

export function buildMockReport(
  runId: string,
  incidentText: string,
  approved: boolean,
  promotable = true,
): Report {
  const report = approved && promotable ? makePassReport(runId) : clone(baseReport);
  report.run_id = runId;
  report.generated_at = new Date().toISOString();
  report.incident = {
    ...report.incident,
    text: incidentText,
  };
  if (!approved) {
    report.status = "rejected";
    report.patch = {
      ...report.patch,
      proposed: true,
      applied: false,
      approval: "REJECTED",
      lifecycle_state: "REJECTED",
      promoted: false,
      promotion: { status: "skipped", reason: "the operator rejected the candidate" },
      worktree: null,
      diff_artifact: null,
    };
    report.verification = {
      status: "REJECT",
      gates: [],
      reason: "the operator rejected the candidate patch before promotion",
      blocked_by_fixture: false,
      failure_category: "UNKNOWN",
      failed_gates: [],
      failure_evidence_ids: [],
    };
  } else if (!promotable) {
    report.status = "inconclusive";
    report.patch = {
      ...report.patch,
      proposed: true,
      approval: "APPROVED",
      lifecycle_state: "APPROVED",
      promoted: false,
      promotion: {
        status: "skipped",
        reason: "verification did not permit promotion",
      },
    };
  }
  return report;
}

export const mockFailureSnapshot = failedSnapshot;
