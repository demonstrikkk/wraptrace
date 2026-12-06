import type {
  ArtifactAction,
  ArtifactEnvelope,
  ArtifactStatus,
  KnownArtifactType,
  Measurement,
} from "../../types/api";

/**
 * Demo-mode artifact fixtures (design §5.3).
 *
 * `fixtureArtifacts(runId)` returns one revision sequence per known artifact
 * type, each `[pending r1, streaming r2, complete r3]`, all with
 * `provenance: "fixture"`. The mock client replays these in order so the UI
 * shows each card moving pending → streaming → complete.
 *
 * Validates: Requirements 21.1, 21.2, 21.4
 */

const SCHEMA_VERSION = 1;
const SEQUENCE: ReadonlyArray<{ status: ArtifactStatus; revision: number }> = [
  { status: "pending", revision: 1 },
  { status: "streaming", revision: 2 },
  { status: "complete", revision: 3 },
];

type PayloadStages = readonly [
  Record<string, unknown>,
  Record<string, unknown>,
  Record<string, unknown>,
];

export function fixtureArtifactId(runId: string, type: KnownArtifactType): string {
  return `fixture-${runId}-${type}`;
}

function sequence(
  runId: string,
  type: KnownArtifactType,
  relatedEventIds: number[],
  payloads: PayloadStages,
  actions: ArtifactAction[] = [],
): ArtifactEnvelope[] {
  const id = fixtureArtifactId(runId, type);
  return SEQUENCE.map(({ status, revision }, index): ArtifactEnvelope => ({
    id,
    type,
    schema_version: SCHEMA_VERSION,
    run_id: runId,
    status,
    provenance: "fixture" as const,
    related_event_ids: relatedEventIds.slice(0, index + 1),
    payload: payloads[index] ?? {},
    actions,
    revision,
    owner_call_id: null,
  }));
}

const DIFF = [
  "--- a/kernels/attention.cu",
  "+++ b/kernels/attention.cu",
  "@@ -112,9 +112,11 @@ __global__ void attn_fwd(const half* q, const half* k, half* out, int seq) {",
  "-  for (int j = 0; j < seq; ++j) {",
  "-    acc += __half2float(q[row * seq + j]) * __half2float(k[j * seq + col]);",
  "-  }",
  "+  __shared__ half tile_k[TILE][TILE + 1];",
  "+  for (int t = 0; t < seq; t += TILE) {",
  "+    tile_k[threadIdx.y][threadIdx.x] = k[(t + threadIdx.y) * seq + col];",
  "+    __syncthreads();",
  "+    for (int j = 0; j < TILE; ++j) acc += __half2float(q[row * seq + t + j]) * __half2float(tile_k[j][threadIdx.x]);",
  "+    __syncthreads();",
  "+  }",
  "",
].join("\n");

const TELEMETRY_MEASUREMENTS: Measurement[] = [
  { name: "sm_utilization", value: 71.4, unit: "%", provenance: "fixture" },
  { name: "memory_used", value: 18432, unit: "MiB", provenance: "fixture" },
  { name: "power_draw", value: 287.5, unit: "W", provenance: "fixture" },
  // Intentionally unit-less: exercises the "unit unknown" rendering path.
  { name: "dram_throughput_ratio", value: 0.83, provenance: "fixture" },
];

const BENCHMARK_MEASUREMENTS: Measurement[] = [
  { name: "baseline_latency_p50", value: 4.82, unit: "ms", provenance: "fixture" },
  { name: "candidate_latency_p50", value: 3.61, unit: "ms", provenance: "fixture" },
  { name: "speedup", value: 1.34, unit: "x", provenance: "fixture" },
];

function approvalActions(runId: string): ArtifactAction[] {
  const endpoint = `/api/runs/${runId}/approval`;
  return [
    { id: "approve", label: "Approve", method: "POST", endpoint },
    { id: "reject", label: "Reject", method: "POST", endpoint },
  ];
}

/**
 * Returns, for each of the 7 known artifact types, the revision sequence
 * `[pending r1, streaming r2, complete r3]` for `runId`.
 *
 * `runId` should match `[A-Za-z0-9_-]+` so the approval action endpoint
 * passes the envelope validator's endpoint allow-list.
 */
export function fixtureArtifacts(runId: string): ArtifactEnvelope[][] {
  const candidateId = `${runId}-cand-1`;

  const finding = sequence(runId, "finding", [3, 5, 7], [
    { title: "Uncoalesced K reads in attn_fwd" },
    {
      title: "Uncoalesced K reads in attn_fwd",
      severity: "high",
      summary: "Profiling in progress: inner loop strides K by seq elements per thread.",
    },
    {
      title: "Uncoalesced K reads in attn_fwd",
      severity: "high",
      summary:
        "Each thread reads K with a stride of seq elements, so global loads are not coalesced. DRAM throughput sits at 83% of peak while SM utilization stays near 71%.",
      evidence_ids: ["ev-ncu-001", "ev-src-attention-112"],
      affected_files: ["kernels/attention.cu"],
      risks: ["Shared-memory tiling increases register pressure at TILE=32."],
    },
  ]);

  const execution = sequence(runId, "execution", [4, 6, 8], [
    { tool: "ncu", command: "ncu --set full ./bench_attn --seq 2048" },
    {
      tool: "ncu",
      command: "ncu --set full ./bench_attn --seq 2048",
      started_at: "2026-01-14T10:02:11Z",
      output_excerpt: "==PROF== Connected to process 41822\n==PROF== Profiling \"attn_fwd\" - 0: 0%....50%",
    },
    {
      tool: "ncu",
      command: "ncu --set full ./bench_attn --seq 2048",
      started_at: "2026-01-14T10:02:11Z",
      elapsed_s: 42.7,
      exit_code: 0,
      output_excerpt:
        "==PROF== Connected to process 41822\n==PROF== Profiling \"attn_fwd\" - 0: 0%....50%....100% - 38 passes\n==PROF== Disconnected from process 41822\n[demo fixture output]",
    },
  ]);

  const codeDiff = sequence(runId, "code_diff", [9, 10, 11], [
    { candidate_id: candidateId, lifecycle_state: "drafting" },
    {
      candidate_id: candidateId,
      lifecycle_state: "drafting",
      files: ["kernels/attention.cu"],
      rationale: "Tile K into shared memory so warps read contiguous rows.",
    },
    {
      candidate_id: candidateId,
      lifecycle_state: "proposed",
      files: ["kernels/attention.cu"],
      rationale: "Tile K into shared memory so warps read contiguous rows.",
      diff: DIFF,
    },
  ]);

  const verification = sequence(runId, "verification_summary", [12, 13, 14], [
    { attempt: 1 },
    {
      attempt: 1,
      checks: [
        { name: "build", result: "passed" },
        { name: "unit_tests", result: "passed" },
      ],
    },
    {
      attempt: 1,
      counts: { passed: 3, failed: 0, skipped: 1 },
      checks: [
        { name: "build", result: "passed" },
        { name: "unit_tests", result: "passed" },
        { name: "numerical_parity", result: "passed", detail: "max abs err 3.1e-4" },
        { name: "multi_gpu_smoke", result: "skipped", detail: "single GPU host" },
      ],
    },
  ]);

  const approval = sequence(
    runId,
    "approval",
    [15, 16, 17],
    [
      { candidate_id: candidateId },
      { candidate_id: candidateId, patch_ref: `patches/${candidateId}.diff` },
      { candidate_id: candidateId, patch_ref: `patches/${candidateId}.diff`, decision: "pending" },
    ],
    approvalActions(runId),
  );

  const telemetry = sequence(runId, "gpu_telemetry", [2, 4, 6], [
    { status: "pending", note: "Waiting for first GPU sample." },
    { status: "ok", measurements: TELEMETRY_MEASUREMENTS.slice(0, 2) },
    { status: "ok", device: "Demo GPU (fixture)", measurements: TELEMETRY_MEASUREMENTS },
  ]);

  const benchmark = sequence(runId, "benchmark", [18, 19, 20], [
    { experiment: "attn-tiling-1" },
    { experiment: "attn-tiling-1", measurements: BENCHMARK_MEASUREMENTS.slice(0, 1) },
    { experiment: "attn-tiling-1", iterations: 200, measurements: BENCHMARK_MEASUREMENTS },
  ]);

  return [finding, execution, codeDiff, verification, approval, telemetry, benchmark];
}
