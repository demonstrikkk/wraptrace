import type { ToolCatalogEntry } from "../types/tools";

/**
 * Mirrors the built-in registrations in `app/tools/*.py` for demo mode. The
 * connected UI prefers the live `/api/tools` registry when the backend is
 * reachable.
 */
export const TOOL_CATALOG: ToolCatalogEntry[] = [
  {
    name: "inspect_existing_script",
    description:
      "Read an existing file inside the approved repository and summarise its structure.",
    agents: ["code_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "repository",
    source: "app/tools/git_tools.py",
    available: "builtin",
  },
  {
    name: "inspect_git_history",
    description: "List recent git commits for the repository under investigation.",
    agents: ["code_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "repository",
    source: "app/tools/git_tools.py",
    available: "builtin",
  },
  {
    name: "get_git_diff",
    description: "Return the unified diff between two commit SHAs.",
    agents: ["code_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "repository",
    source: "app/tools/git_tools.py",
    available: "builtin",
  },
  {
    name: "collect_gpu_telemetry",
    description: "Collect current GPU utilisation, memory and temperature.",
    agents: ["gpu_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "gpu",
    source: "app/tools/gpu_tools.py",
    available: "builtin",
  },
  {
    name: "capture_profiler_trace",
    description: "Sample GPU utilisation over a short window and report idle periods.",
    agents: ["gpu_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "gpu",
    source: "app/tools/gpu_tools.py",
    available: "builtin",
  },
  {
    name: "run_training_benchmark",
    description:
      "Run the configured training command for a bounded number of steps and collect metrics.",
    agents: ["gpu_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "gpu",
    source: "app/tools/gpu_tools.py",
    available: "builtin",
  },
  {
    name: "benchmark_config_override",
    description:
      "Run a counterfactual training configuration (one or two config overrides) without modifying the repository, and collect metrics.",
    agents: ["gpu_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "gpu",
    source: "app/tools/gpu_tools.py",
    available: "builtin",
  },
  {
    name: "run_nsight_profiling",
    description:
      "Profile a bounded Python or CUDA target with Nsight Systems or Nsight Compute when profiling is enabled.",
    agents: ["gpu_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "gpu",
    source: "app/tools/nsight.py",
    available: "builtin",
  },
  {
    name: "query_profile_history",
    description:
      "Read recorded current and patched profiles and their deterministic speedup and correctness comparison.",
    agents: ["gpu_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "gpu",
    source: "app/tools/gpu_tools.py",
    available: "builtin",
  },
  {
    name: "inspect_training_metrics",
    description: "Summarise loss, throughput, step time and validation metrics for a run.",
    agents: ["ml_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "training",
    source: "app/tools/training_tools.py",
    available: "builtin",
  },
  {
    name: "detect_nan_inf",
    description: "Scan a run's loss and gradient records for NaN or infinite values.",
    agents: ["ml_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "training",
    source: "app/tools/training_tools.py",
    available: "builtin",
  },
  {
    name: "inspect_validation_quality",
    description: "Report validation loss and accuracy for a run.",
    agents: ["ml_specialist"],
    permissionLevel: 1,
    origin: "builtin",
    group: "training",
    source: "app/tools/training_tools.py",
    available: "builtin",
  },
];

export const TOOL_GROUPS = ["repository", "gpu", "training"] as const;

export const TOOL_POLICY = [
  "Tools are constructed per run and bound to that run's repository, artifact store and path policy.",
  "An agent receives only the tools it is permitted to call. Permission is enforced by construction, not by prompting.",
  "Agent-exposed tools are capped at permission level 1. Higher-privilege helpers stay outside the agent toolset.",
  "Toolforge can register generated tools at runtime. Those registrations are recorded in run evidence and are not part of the built-in catalog.",
];
