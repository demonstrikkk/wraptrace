import { ChevronRight, GitBranch } from "lucide-react";
import { Badge } from "../../ui/Badge";
import { Panel, PanelHeader } from "../../ui/Panel";
import { PIPELINE_STAGES, stageForNode } from "../../../lib/constants";
import { cn, humanize, isRecord, safeString, stringifyValue, type Tone } from "../../../lib/utils";
import type { AgentAggregate, AgentLifecycle, AgentResult, RunSnapshot } from "../../../types/api";
import "./AgentTreeView.css";

export interface AgentTreeViewProps {
  snapshot: RunSnapshot;
}

type NodeStatus = "running" | "finished" | "failed" | "cancelled" | "pending";

interface TreeNode {
  key: string;
  agentId: string | null;
  agentName: string;
  depth: number;
  status: NodeStatus;
  rawStatus: string;
  objective: string | null;
  spawnedReason: string | null;
  tools: string[];
  discoveries: string[];
  usefulness: string | null;
  endReason: string | null;
  fixed: boolean;
  children: TreeNode[];
}

const ORCHESTRATOR_IDS = new Set(["orchestrator", "master", "master_orchestrator", ""]);
const SPECIALISTS = ["code_specialist", "gpu_specialist", "ml_specialist"] as const;
const TERMINAL_RUN = new Set(["completed", "failed", "rejected", "cancelled"]);

const STATUS_TONE: Record<NodeStatus, Tone> = {
  running: "steel",
  finished: "sage",
  failed: "rust",
  cancelled: "brass",
  pending: "neutral",
};

function normalizeStatus(status: string | null | undefined): NodeStatus {
  switch ((status ?? "").toLowerCase()) {
    case "running":
      return "running";
    case "completed":
    case "finished":
    case "done":
      return "finished";
    case "failed":
    case "timed_out":
    case "error":
      return "failed";
    case "cancelled":
    case "canceled":
      return "cancelled";
    default:
      return "pending";
  }
}

function currentNodeOf(snapshot: RunSnapshot): string | null {
  const direct = (snapshot as unknown as Record<string, unknown>)["current_node"];
  if (typeof direct === "string" && direct) return direct;
  const fromMetrics = snapshot.metrics?.values?.["current_node"];
  return typeof fromMetrics === "string" && fromMetrics ? fromMetrics : null;
}

/** Specialist status derived from run progress relative to `investigation_debate`. */
function specialistStatus(snapshot: RunSnapshot): NodeStatus {
  const debateIndex = PIPELINE_STAGES.findIndex((stage) =>
    stage.nodes.includes("investigation_debate"),
  );
  const node = currentNodeOf(snapshot);
  const stage = node ? stageForNode(node) : undefined;
  if (stage) {
    const index = PIPELINE_STAGES.findIndex((item) => item.id === stage.id);
    if (index > debateIndex) return "finished";
    if (index === debateIndex) return "running";
    return "pending";
  }
  const runStatus = (snapshot.status ?? "").toLowerCase();
  if (snapshot.final_report || runStatus === "completed") return "finished";
  if (TERMINAL_RUN.has(runStatus)) return "pending";
  return runStatus === "running" ? "running" : "pending";
}

function compareNodes(a: TreeNode, b: TreeNode): number {
  if (a.depth !== b.depth) return a.depth - b.depth;
  const byName = a.agentName.localeCompare(b.agentName);
  if (byName !== 0) return byName;
  return a.key.localeCompare(b.key);
}

function sortTree(nodes: TreeNode[]): TreeNode[] {
  const sorted = [...nodes].sort(compareNodes);
  for (const node of sorted) node.children = sortTree(node.children);
  return sorted;
}

function lifecycleToNode(agent: AgentLifecycle): TreeNode {
  return {
    key: `agent:${agent.agent_id}`,
    agentId: agent.agent_id,
    agentName: agent.agent_name,
    depth: typeof agent.depth === "number" ? agent.depth : 1,
    status: normalizeStatus(agent.status),
    rawStatus: String(agent.status ?? ""),
    objective: agent.objective || null,
    spawnedReason: agent.spawned_reason || null,
    tools: Array.isArray(agent.tools) ? agent.tools : [],
    discoveries: Array.isArray(agent.discoveries) ? agent.discoveries : [],
    usefulness: agent.usefulness ?? null,
    endReason: agent.end_reason ?? null,
    fixed: false,
    children: [],
  };
}

function buildTree(snapshot: RunSnapshot): TreeNode[] {
  const specStatus = specialistStatus(snapshot);
  const rootChildren: TreeNode[] = SPECIALISTS.map((name) => ({
    key: `specialist:${name}`,
    agentId: null,
    agentName: name,
    depth: 1,
    status: specStatus,
    rawStatus: specStatus,
    objective: null,
    spawnedReason: "Fixed debate specialist",
    tools: [],
    discoveries: [],
    usefulness: null,
    endReason: null,
    fixed: true,
    children: [],
  }));

  const agents = snapshot.agents ?? [];
  const byId = new Map<string, TreeNode>();
  for (const agent of agents) byId.set(agent.agent_id, lifecycleToNode(agent));

  for (const agent of agents) {
    const node = byId.get(agent.agent_id);
    if (!node) continue;
    const parentId = agent.spawned_by ?? "";
    const parent =
      !ORCHESTRATOR_IDS.has(parentId) && parentId !== agent.agent_id ? byId.get(parentId) : undefined;
    if (parent) parent.children.push(node);
    else rootChildren.push(node);
  }

  return sortTree(rootChildren);
}

function findResult(aggregate: AgentAggregate | null | undefined, node: TreeNode): AgentResult | null {
  const results = aggregate?.results ?? [];
  if (node.agentId) {
    return results.find((result) => result.agent_id === node.agentId) ?? null;
  }
  return results.find((result) => !result.agent_id && result.agent_name === node.agentName) ?? null;
}

function describeRecord(record: Record<string, unknown>): string {
  const who = safeString(record.agent_name) || safeString(record.agent_id);
  const why =
    safeString(record.reason) ||
    safeString(record.error) ||
    safeString(record.end_reason) ||
    safeString(record.summary) ||
    safeString(record.description);
  if (who && why) return `${who}: ${why}`;
  if (who || why) return who || why;
  return stringifyValue(record);
}

function NodeField({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;
  return (
    <div className="text-[11px] leading-snug">
      <span className="label-caps mr-1.5">{label}</span>
      <span className="text-ivory-300">{value}</span>
    </div>
  );
}

function ResultBlock({ result }: { result: AgentResult }) {
  // Aggregated results carry `{finding, agent_name, agent_id, evidence_refs}`
  // objects; raw Agent_Results carry plain strings. Normalise to text.
  const findings = (Array.isArray(result.findings) ? result.findings : [])
    .map((item) =>
      typeof item === "string"
        ? item
        : isRecord(item) && typeof item.finding === "string"
          ? item.finding
          : stringifyValue(item),
    )
    .filter((text) => text.trim() !== "");
  const refs = Array.isArray(result.evidence_refs) ? result.evidence_refs : [];
  return (
    <div className="mt-2 rounded-xs border border-graphite-700 bg-graphite-925 px-2.5 py-2">
      <div className="flex items-center gap-2">
        <span className="label-caps">Result</span>
        <Badge tone={STATUS_TONE[normalizeStatus(result.status)]}>{humanize(result.status)}</Badge>
      </div>
      {findings.length > 0 ? (
        <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px] leading-snug text-ivory-300">
          {findings.map((finding, index) => (
            <li key={`${index}-${finding}`}>{finding}</li>
          ))}
        </ul>
      ) : (
        <p className="mt-1.5 text-[11px] text-ivory-600">No findings reported.</p>
      )}
      {refs.length > 0 ? (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {refs.map((ref) => (
            <Badge key={ref} mono tone="steel">
              {ref}
            </Badge>
          ))}
        </div>
      ) : null}
      {result.capability_gap ? (
        <NodeField label="Capability gap" value={result.capability_gap} />
      ) : null}
    </div>
  );
}

function AgentNode({ node, aggregate }: { node: TreeNode; aggregate: AgentAggregate | null | undefined }) {
  const result = findResult(aggregate, node);
  const statusLabel =
    node.rawStatus && node.rawStatus.toLowerCase() === "timed_out" ? "failed · timed out" : node.status;
  return (
    <li className="relative">
      <div
        className={cn(
          "agent-tree-node rounded-sm border px-3 py-2.5",
          node.status === "failed"
            ? "border-rust-400/30 bg-rust-500/[0.05]"
            : "border-graphite-700 bg-graphite-900 hover:border-graphite-600",
        )}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="mono text-xs font-medium text-ivory-100">{node.agentName}</span>
          <Badge mono>depth {node.depth}</Badge>
          <Badge tone={STATUS_TONE[node.status]} dot>
            {statusLabel}
          </Badge>
          {node.fixed ? <Badge>specialist</Badge> : null}
        </div>
        <div className="mt-1.5 space-y-0.5">
          <NodeField label="Objective" value={node.objective} />
          <NodeField label="Spawned because" value={node.spawnedReason} />
          <NodeField label="End reason" value={node.endReason} />
          <NodeField label="Usefulness" value={node.usefulness} />
        </div>
        {node.tools.length > 0 ? (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {node.tools.map((tool) => (
              <Badge key={tool} mono tone="neutral">
                {tool}
              </Badge>
            ))}
          </div>
        ) : null}
        {node.discoveries.length > 0 ? (
          <details className="agent-tree-details mt-1.5">
            <summary className="flex cursor-pointer items-center gap-1 text-[11px] text-ivory-400 hover:text-ivory-200">
              <ChevronRight className="agent-tree-chevron h-3 w-3" aria-hidden />
              {node.discoveries.length} {node.discoveries.length === 1 ? "discovery" : "discoveries"}
            </summary>
            <ul className="mt-1 list-disc space-y-0.5 pl-6 text-[11px] leading-snug text-ivory-300">
              {node.discoveries.map((item, index) => (
                <li key={`${index}-${item}`}>{item}</li>
              ))}
            </ul>
          </details>
        ) : null}
        {result ? <ResultBlock result={result} /> : null}
      </div>
      {node.children.length > 0 ? (
        <ul className="ml-4 mt-2 space-y-2 border-l border-graphite-700 pl-3">
          {node.children.map((child) => (
            <AgentNode key={child.key} node={child} aggregate={aggregate} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

function SummaryList({
  title,
  tone,
  items,
}: {
  title: string;
  tone: Tone;
  items: Record<string, unknown>[];
}) {
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-2">
        <span className="label-caps">{title}</span>
        <Badge tone={items.length > 0 ? tone : "neutral"}>{items.length}</Badge>
      </div>
      {items.length > 0 ? (
        <ul className="mt-1 space-y-0.5 text-[11px] leading-snug text-ivory-300">
          {items.map((item, index) => (
            <li key={index} className="break-words">
              {isRecord(item) ? describeRecord(item) : stringifyValue(item)}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function AgentTreeView({ snapshot }: AgentTreeViewProps) {
  const tree = buildTree(snapshot);
  const aggregate = snapshot.agent_aggregate ?? null;
  const delegated = snapshot.agents ?? [];
  const conflicts = aggregate?.conflicts ?? [];
  const failed = aggregate?.failed_agents ?? [];
  const invalid = aggregate?.invalid_results ?? [];

  return (
    <Panel>
      <PanelHeader
        icon={<GitBranch className="h-3.5 w-3.5" />}
        eyebrow="Orchestration"
        title="Agent tree"
        description="Master orchestrator, debate specialists and delegated sub-agents."
      />
      <div className="space-y-3 px-4 py-3">
        <ul className="space-y-2">
          <li>
            <div className="agent-tree-node rounded-sm border border-brass-500/30 bg-brass-500/[0.06] px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-ivory-100">Master orchestrator</span>
                <Badge mono>depth 0</Badge>
                <Badge tone={STATUS_TONE[normalizeStatus(snapshot.status)]} dot>
                  {normalizeStatus(snapshot.status)}
                </Badge>
              </div>
            </div>
            <ul className="ml-4 mt-2 space-y-2 border-l border-graphite-700 pl-3">
              {tree.map((node) => (
                <AgentNode key={node.key} node={node} aggregate={aggregate} />
              ))}
            </ul>
          </li>
        </ul>

        {delegated.length === 0 ? (
          <p className="rounded-xs border border-graphite-700 bg-graphite-925 px-3 py-2 text-[11px] text-ivory-500">
            No sub-agents were needed for this run.
          </p>
        ) : null}

        {aggregate ? (
          <div className="grid gap-3 rounded-xs border border-graphite-700 bg-graphite-925 px-3 py-2.5 sm:grid-cols-3">
            <SummaryList title="Conflicts" tone="brass" items={conflicts} />
            <SummaryList title="Failed agents" tone="rust" items={failed} />
            <SummaryList title="Invalid results" tone="rust" items={invalid} />
          </div>
        ) : null}
      </div>
    </Panel>
  );
}

export default AgentTreeView;
