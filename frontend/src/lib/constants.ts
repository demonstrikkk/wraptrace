export interface PipelineStage {
  id: string;
  label: string;
  description: string;
  nodes: string[];
}

/**
 * The stage groups mirror the compiled LangGraph topology in
 * `app/graph/builder.py`. Node names are the real emitted event names.
 */
export const PIPELINE_STAGES: PipelineStage[] = [
  {
    id: "intake",
    label: "Intake",
    description: "Validate, redact, extract entities, classify, route",
    nodes: [
      "intake",
      "preprocess_logs",
      "extract_incident",
      "classify_incident",
      "route_incident",
    ],
  },
  {
    id: "diagnostics",
    label: "Diagnostics",
    description: "History, reproduction, GPU, training, source, logs",
    nodes: [
      "retrieve_history",
      "reproduce_incident",
      "gpu_diagnostics",
      "training_diagnostics",
      "source_inspection",
      "analyze_logs",
      "history",
    ],
  },
  {
    id: "debate",
    label: "Specialist debate",
    description: "Three specialists, critique, response, experiment",
    nodes: [
      "investigation_debate",
      "debate_entry",
      "aggregate_opinions",
      "increment_round",
      "cross_agent_critique",
      "specialist_response",
      "gpu_specialist",
      "ml_specialist",
      "code_specialist",
      "consensus_round",
      "run_experiment",
      "debate_exit",
      "tool_proposal",
      "tool_builder",
      "tool_validator",
      "tool_sandbox",
      "tool_register",
      "tool_execute",
      "tool_evidence",
    ],
  },
  {
    id: "recommend",
    label: "Recommend",
    description: "Consensus becomes a repair decision",
    nodes: ["recommend", "human_review"],
  },
  {
    id: "patch",
    label: "Patch authoring",
    description: "Model authors a minimal diff to existing files",
    nodes: ["patch_proposal"],
  },
  {
    id: "approval",
    label: "Human gate",
    description: "Approval required before any apply",
    nodes: ["approval_gate"],
  },
  {
    id: "apply",
    label: "Worktree apply",
    description: "Policy check and git apply in isolation",
    nodes: ["apply_patch"],
  },
  {
    id: "verify",
    label: "Verification",
    description: "Build, correctness, quality, performance",
    nodes: ["verify", "retry_prepare", "retry_router"],
  },
  {
    id: "report",
    label: "Report",
    description: "Deterministic report and evidence index",
    nodes: ["final_report"],
  },
];

export function stageForNode(node: string): PipelineStage | undefined {
  return PIPELINE_STAGES.find((stage) => stage.nodes.includes(node));
}

export const AGENT_LABELS: Record<string, string> = {
  gpu_specialist: "GPU specialist",
  ml_specialist: "ML specialist",
  code_specialist: "Code specialist",
  consensus: "Consensus",
  orchestrator: "Orchestrator",
  patch_author: "Patch author",
};

export function agentLabel(agentId: string): string {
  return AGENT_LABELS[agentId] ?? agentId.replace(/_/g, " ");
}

export const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { to: "/chat", label: "Conversation" },
      { to: "/overview", label: "Overview", end: true },
      { to: "/investigations", label: "Investigations" },
      { to: "/history", label: "Historical intelligence" },
      { to: "/memory", label: "Memory" },
    ],
  },
  {
    label: "Engineering",
    items: [
      { to: "/verification", label: "Verification" },
      { to: "/patches", label: "Patch & approval" },
      { to: "/tools", label: "Tool registry" },
    ],
  },
] as const;

export const NAV_ITEMS = NAV_GROUPS.flatMap(
  (group): readonly { to: string; label: string; end?: boolean }[] => group.items,
);

export const RUN_STATUS_FILTERS = [
  "all",
  "running",
  "awaiting_approval",
  "completed",
  "failed",
  "cancelled",
  "budget_exhausted",
] as const;

export const VERDICT_FILTERS = ["all", "PASS", "REJECT", "INCONCLUSIVE"] as const;
