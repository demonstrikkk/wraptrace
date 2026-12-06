import {
  AlertTriangle,
  ArrowUpRight,
  ClipboardCheck,
  Download,
  ExternalLink,
  FileJson,
  FileText,
  FlaskConical,
  Gauge,
  GitPullRequest,
  History,
  ListTree,
  MessageSquare,
  RefreshCw,
  ScrollText,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useDataMode } from "../data/DataModeProvider";
import { loadRunArtifacts } from "../data/RunStore";
import { useRun } from "../hooks/useRun";
import { holdInspectorExpanded } from "../state/inspectorStore";
import { artifactEntryId, groupArtifacts } from "../genui/groupArtifacts";
import { ArtifactRenderer } from "../components/artifacts/ArtifactRenderer";
import { useRunProfiles } from "../hooks/useRunProfiles";
import { isVerification } from "../components/report/VerificationGates";
import {
  formatDateTime,
  formatDuration,
  formatNumber,
  humanize,
  stringifyValue,
} from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { InvestigationTimeline } from "../components/investigation/InvestigationTimeline";
import { PipelineStages } from "../components/investigation/PipelineStages";
import { WorkflowRail } from "../components/investigation/WorkflowRail";
import { ApprovalDialog } from "../components/report/ApprovalDialog";
import {
  ApprovalDecisionNotice,
  ApprovalRequestCard,
} from "../components/report/ApprovalRequestCard";
import { EvidenceList } from "../components/report/EvidenceList";
import { HistoricalMatches } from "../components/report/HistoricalMatches";
import { HypothesisList } from "../components/report/HypothesisList";
import { LogIntelligencePanel } from "../components/report/LogIntelligencePanel";
import { ProfilingPanel } from "../components/report/ProfilingPanel";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { AnimatedMeter, CommandPage, Reveal } from "../components/ui/CommandKit";
import { CollapsibleText } from "../components/ui/CollapsibleText";
import { CopyButton } from "../components/ui/CopyButton";
import { DefinitionList } from "../components/ui/DefinitionList";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { SkeletonRows } from "../components/ui/Skeleton";
import {
  ConsensusBadge,
  ModeBadge,
  RunStatusBadge,
  SeverityBadge,
  VerdictBadge,
} from "../components/ui/StatusBadge";
import { Tabs } from "../components/ui/Tabs";
import { AgentTreeView } from "../components/investigation/adaptive/AgentTreeView";
import { CancelRunButton } from "../components/investigation/adaptive/CancelRunButton";
import { EvidenceView } from "../components/investigation/adaptive/EvidenceView";
import { MemoryRunPanel } from "../components/investigation/adaptive/MemoryRunPanel";
import { PlanView } from "../components/investigation/adaptive/PlanView";
import { applyRunSnapshot } from "../data/RunStore";
import { usePrefersReducedMotion } from "../hooks/usePrefersReducedMotion";
import type { RunSnapshot } from "../types/api";

type AdaptiveTab = "plan" | "agents" | "memory" | "evidence";

type ReportTab =
  | "diagnosis"
  | "evidence"
  | "hypotheses"
  | "logs"
  | "history"
  | "profiling";

/** One-line summary of long incident text for the page header. */
function summarize(text: string | null | undefined, max = 240): string {
  const flat = (text ?? "").replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max).trimEnd()}…` : flat;
}

/** Report arrays can be missing on real runs; treat anything else as empty. */
function list<T>(value: readonly T[] | null | undefined): readonly T[] {
  return Array.isArray(value) ? value : [];
}

const LIST_PREVIEW = 5;

/** Bulleted list of report strings: each item clamped, long lists folded. */
function ClampedList({
  items,
  dotClassName,
  empty,
}: {
  items: readonly string[];
  dotClassName: string;
  empty: string;
}) {
  const [showAll, setShowAll] = useState(false);
  if (items.length === 0) {
    return <p className="text-[11px] text-ivory-600">{empty}</p>;
  }
  const shown = showAll ? items : items.slice(0, LIST_PREVIEW);
  return (
    <div>
      <ul className="space-y-1.5 text-[11px] leading-relaxed text-ivory-400">
        {shown.map((item, index) => (
          <li key={index} className="flex gap-1.5">
            <span className={`mt-1.5 h-1 w-1 shrink-0 rounded-full ${dotClassName}`} />
            <CollapsibleText text={String(item ?? "")} maxChars={220} maxLines={3} />
          </li>
        ))}
      </ul>
      {items.length > LIST_PREVIEW ? (
        <button
          type="button"
          onClick={() => setShowAll((value) => !value)}
          aria-expanded={showAll}
          className="mt-1.5 text-[11px] text-brass-200 hover:text-brass-100"
        >
          {showAll ? "Show fewer" : `Show all ${items.length}`}
        </button>
      ) : null}
    </div>
  );
}

function artifactGroupLabel(type: string, invalid: boolean): string {
  if (invalid) return "Invalid artifacts";
  return humanize(type);
}

export function InvestigationWorkspacePage() {
  const { runId } = useParams<{ runId: string }>();
  const run = useRun(runId);
  const profiles = useRunProfiles(runId);
  const { client, isLive, isDemo } = useDataMode();
  const [tab, setTab] = useState<ReportTab>("diagnosis");
  const [approvalMode, setApprovalMode] = useState<"approve" | "reject" | null>(null);
  const [decisionNotice, setDecisionNotice] = useState<{
    approved: boolean;
    approver: string;
    comment: string;
  } | null>(null);

  const snapshot = run.snapshot;
  const report = snapshot?.final_report ?? null;
  const verification = report && isVerification(report.verification) ? report.verification : null;
  const rawApprovalRequest = snapshot?.approval_request ?? null;
  // Req 17.1: plan approval interrupts are handled by PlanView; a missing
  // `kind` is a patch approval (backward compatibility).
  const isPlanApproval = rawApprovalRequest?.kind === "plan_approval";
  const approvalRequest = isPlanApproval ? null : rawApprovalRequest;
  const reducedMotion = usePrefersReducedMotion();
  const [adaptiveTab, setAdaptiveTab] = useState<AdaptiveTab>("plan");

  useEffect(() => {
    if (isPlanApproval) setAdaptiveTab("plan");
  }, [isPlanApproval]);

  const elapsed = useMemo(() => {
    if (!snapshot?.created_at || !snapshot.finished_at) {
      return report?.metrics?.metrics?.elapsed_s ?? null;
    }
    const start = new Date(snapshot.created_at).getTime();
    const end = new Date(snapshot.finished_at).getTime();
    if (Number.isNaN(start) || Number.isNaN(end)) return null;
    return Math.max(0, (end - start) / 1000);
  }, [snapshot, report]);

  const budgets = snapshot?.budgets ?? report?.metrics?.budgets ?? null;

  // Req 16.1: the Context_Inspector is expanded while this page is mounted.
  // The hold is released on unmount and never touches the stored preference.
  useEffect(() => holdInspectorExpanded(), []);

  // Archived artifacts load once per run into the shared RunStore entry.
  useEffect(() => {
    if (!runId || run.artifactsLoaded) return;
    loadRunArtifacts(runId, client).catch(() => {
      /* Archive unavailable: artifacts streamed over SSE still appear. */
    });
  }, [runId, client, run.artifactsLoaded]);

  const artifactGroups = useMemo(() => groupArtifacts(run.artifacts), [run.artifacts]);
  const artifactCount = artifactGroups.reduce((total, group) => total + group.entries.length, 0);

  const evidence = list(report?.evidence);
  const hypotheses = list(report?.hypotheses);
  const dissent = list(report?.diagnosis?.dissent);
  const missingEvidence = list(report?.diagnosis?.missing_evidence);
  const experiments = list(report?.experiments);
  const recommendations = list(report?.recommendations);

  if (!runId) {
    return <ErrorState message="No run identifier was provided." />;
  }

  function handleDecision(next: RunSnapshot) {
    run.applySnapshot(next);
    const decision = next.approval_decision;
    setDecisionNotice({
      approved: decision?.approved ?? approvalMode === "approve",
      approver: decision?.approver ?? "operator",
      comment: decision?.comment ?? "",
    });
    setApprovalMode(null);
  }

  const tabs = [
    { value: "diagnosis" as const, label: "Diagnosis" },
    { value: "evidence" as const, label: "Evidence", count: evidence.length },
    { value: "hypotheses" as const, label: "Hypotheses", count: hypotheses.length },
    {
      value: "logs" as const,
      label: "Logs",
      count: report?.log_intelligence?.groups?.length ?? 0,
    },
    {
      value: "history" as const,
      label: "History",
      count: report?.historical_intelligence?.matches?.length ?? 0,
    },
    {
      value: "profiling" as const,
      label: "Profiling",
      count: profiles.data?.profiles.length,
    },
  ];

  const artifactItems = report
    ? [
        { label: "report.json", path: report.artifact_path, icon: <FileJson className="h-3 w-3" /> },
        {
          label: "report.md",
          path: report.markdown_artifact,
          icon: <FileText className="h-3 w-3" />,
        },
        {
          label: "metrics.json",
          path: report.metrics_artifact,
          icon: <Gauge className="h-3 w-3" />,
        },
        {
          label: "patch.diff",
          path: report.patch?.diff_artifact ?? null,
          icon: <GitPullRequest className="h-3 w-3" />,
        },
        {
          label: "verification.json",
          path: verification?.artifact_path ?? null,
          icon: <ShieldCheck className="h-3 w-3" />,
        },
        {
          label: "log_analysis.json",
          path: report.log_intelligence?.artifact ?? null,
          icon: <ScrollText className="h-3 w-3" />,
        },
      ].filter((item) => Boolean(item.path))
    : [];

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        backTo="/investigations"
        backLabel="All investigations"
        eyebrow="Investigation workspace"
        title={<span className="mono">{runId}</span>}
        description={
          report
            ? summarize(report.incident.text)
            : snapshot
              ? "Waiting for the backend to finish this investigation. The event stream attaches automatically while the run is active."
              : "Loading the investigation record."
        }
        actions={
          <>
            <CopyButton value={runId} label="Copy run ID" />
            <CancelRunButton runId={runId} status={snapshot?.status} />
            <Button asChild size="sm" variant="outline">
              <Link to={`/chat/${encodeURIComponent(runId)}`}>
                <MessageSquare className="h-3.5 w-3.5" />
                Open conversation
              </Link>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={run.reload}
              loading={run.loading}
              aria-label="Refresh investigation"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
            {report && isLive ? (
              <>
                <Button asChild size="sm" variant="outline">
                  <a
                    href={client.reportMarkdownUrl(runId)}
                    target="_blank"
                    rel="noreferrer"
                    title="Open the Markdown report"
                  >
                    <FileText className="h-3.5 w-3.5" />
                    Markdown
                  </a>
                </Button>
                <Button asChild size="sm" variant="outline">
                  <a
                    href={client.reportJsonUrl(runId)}
                    target="_blank"
                    rel="noreferrer"
                    title="Open the JSON report"
                  >
                    <FileJson className="h-3.5 w-3.5" />
                    JSON
                  </a>
                </Button>
              </>
            ) : null}
          </>
        }
        meta={
          snapshot ? (
            <>
              <RunStatusBadge status={snapshot.status} />
              <ModeBadge mode={snapshot.run_mode} />
              {verification ? <VerdictBadge verdict={verification.status} /> : null}
              {report ? <ConsensusBadge status={report.diagnosis?.consensus_status} /> : null}
              {report ? <SeverityBadge severity={report.incident.severity} /> : null}
              <span className="text-2xs text-ivory-600">
                started {formatDateTime(snapshot.created_at)}
              </span>
            </>
          ) : null
        }
      />

      {run.error ? <ErrorState message={run.error} onRetry={run.reload} /> : null}
      {snapshot?.error ? (
        <Callout tone="danger" title="Run failed">
          <CollapsibleText text={snapshot.error} maxChars={400} maxLines={5} mono />
        </Callout>
      ) : null}

      {snapshot?.status === "cancelled" || snapshot?.status === "canceled" ? (
        <Callout tone="info" title="Run cancelled">
          The run was cancelled before completion. Partial results recorded up to that point are
          shown below.
        </Callout>
      ) : null}
      {snapshot?.status === "budget_exhausted" ? (
        <Callout tone="warning" title="Budget exhausted">
          The run stopped because it reached a configured budget limit. Partial results recorded
          up to that point are shown below.
        </Callout>
      ) : null}

      {snapshot ? (
        <Reveal delay={reducedMotion ? 0 : 0.04}>
          <WorkflowRail events={run.events} status={snapshot.status} />
        </Reveal>
      ) : null}

      {run.loading && !snapshot ? (
        <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="space-y-4">
            <Panel className="p-4">
              <SkeletonRows rows={5} />
            </Panel>
            <Panel className="h-80 p-4">
              <SkeletonRows rows={8} />
            </Panel>
          </div>
          <Panel className="p-4">
            <SkeletonRows rows={10} />
          </Panel>
        </div>
      ) : !snapshot ? (
        !run.error ? (
          <EmptyState title="Investigation not found" description="The backend did not return this run." />
        ) : null
      ) : (
        <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="min-w-0 space-y-4">
            {decisionNotice ? (
              <ApprovalDecisionNotice
                approved={decisionNotice.approved}
                approver={decisionNotice.approver}
                comment={decisionNotice.comment}
                demo={isDemo}
              />
            ) : null}

            {approvalRequest ? (
              <ApprovalRequestCard
                runId={runId}
                request={approvalRequest}
                onApprove={() => setApprovalMode("approve")}
                onReject={() => setApprovalMode("reject")}
              />
            ) : null}

            <Panel className={isPlanApproval ? "border-brass-500/35" : undefined}>
              <div className="flex flex-wrap items-center gap-2 border-b border-graphite-700 px-3 py-2.5">
                <Tabs
                  items={[
                    { value: "plan" as const, label: "Plan" },
                    { value: "agents" as const, label: "Agents" },
                    { value: "memory" as const, label: "Memory" },
                    { value: "evidence" as const, label: "Evidence" },
                  ]}
                  value={adaptiveTab}
                  onChange={setAdaptiveTab}
                  ariaLabel="Adaptive run views"
                />
                {isPlanApproval ? (
                  <Badge tone="brass" dot className="ml-auto">
                    Plan awaiting approval
                  </Badge>
                ) : null}
                {adaptiveTab === "memory" ? (
                  <Button asChild size="xs" variant="outline" className="ml-auto">
                    <Link to="/memory">
                      Memory intelligence
                      <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  </Button>
                ) : null}
              </div>
              <div className="p-4">
                {adaptiveTab === "plan" ? (
                  <PlanView
                    snapshot={snapshot}
                    onApproved={(next) => applyRunSnapshot(runId, next)}
                  />
                ) : null}
                {adaptiveTab === "agents" ? <AgentTreeView snapshot={snapshot} /> : null}
                {adaptiveTab === "memory" ? <MemoryRunPanel snapshot={snapshot} /> : null}
                {adaptiveTab === "evidence" ? <EvidenceView snapshot={snapshot} /> : null}
              </div>
            </Panel>

            {report ? (
              <Panel>
                <PanelHeader
                  title="Incident"
                  eyebrow={humanize(report.incident.type ?? "unclassified")}
                  description="The normalised incident record that anchored the investigation."
                  icon={<AlertTriangle className="h-4 w-4" />}
                  actions={
                    <>
                      <ModeBadge mode={report.run_mode} />
                      {report.incident.confidence !== null ? (
                        <Badge tone="neutral" mono>
                          confidence {report.incident.confidence.toFixed(2)}
                        </Badge>
                      ) : null}
                    </>
                  }
                />
                <div className="space-y-3 p-4">
                  <CollapsibleText
                    text={report.incident.text ?? ""}
                    maxChars={360}
                    maxLines={4}
                    className="text-xs leading-relaxed text-ivory-300"
                  />
                  <DefinitionList
                    columns={2}
                    items={[
                      { term: "Repository", value: report.incident.repository ?? "—", mono: true },
                      { term: "Severity", value: report.incident.severity ?? "—" },
                      { term: "Base SHA", value: report.incident.base_sha ?? "—", mono: true },
                      { term: "Target SHA", value: report.incident.target_sha ?? "—", mono: true },
                    ]}
                  />
                </div>
              </Panel>
            ) : null}

            {!report ? (
              <Panel>
                <EmptyState
                  icon={<FlaskConical className="h-5 w-5" />}
                  title={
                    isPlanApproval
                      ? "Waiting for plan approval"
                      : snapshot.status === "awaiting_approval"
                      ? "Blocked at the human gate"
                      : snapshot.status === "failed" ||
                          snapshot.status === "cancelled" ||
                          snapshot.status === "budget_exhausted"
                        ? "No report produced"
                        : "Report pending"
                  }
                  description={
                    isPlanApproval
                      ? "Review the proposed plan above. Approve it as is, or edit it before execution starts."
                      : snapshot.status === "cancelled"
                      ? "The run was cancelled before a report was written."
                      : snapshot.status === "budget_exhausted"
                      ? "The run reached a budget limit before a report was written."
                      : snapshot.status === "awaiting_approval"
                      ? "The candidate has been applied and verified in an isolated copy. It is paused until an operator approves or rejects promotion."
                      : snapshot.status === "failed"
                        ? "The run ended before a report could be written. See the failure message and timeline above."
                        : "The final report will appear as soon as the backend writes it."
                  }
                />
              </Panel>
            ) : (
              <Panel>
                <div className="flex flex-wrap items-center gap-2 border-b border-graphite-700 px-3 py-2.5">
                  <Tabs items={tabs} value={tab} onChange={setTab} ariaLabel="Report sections" />
                  <div className="ml-auto flex items-center gap-2">
                    {report.patch?.proposed ? (
                      <Button asChild size="xs" variant="outline">
                        <Link to={`/patches/${encodeURIComponent(runId)}`}>
                          <GitPullRequest className="h-3 w-3" />
                          Patch
                        </Link>
                      </Button>
                    ) : null}
                    <Button asChild size="xs" variant="outline">
                      <Link to={`/verification/${encodeURIComponent(runId)}`}>
                        <ShieldCheck className="h-3 w-3" />
                        Verification
                      </Link>
                    </Button>
                  </div>
                </div>

                <div className="p-4">
                  {tab === "diagnosis" ? (
                    <div className="space-y-4">
                      <div className="flex flex-wrap items-center gap-2">
                        <ConsensusBadge status={report.diagnosis?.consensus_status} />
                        {report.diagnosis?.next_action ? (
                          <Badge tone="brass" mono>
                            {report.diagnosis?.next_action}
                          </Badge>
                        ) : null}
                        {report.diagnosis?.root_cause_hypothesis_id ? (
                          <Badge tone="steel" mono>
                            root cause {report.diagnosis?.root_cause_hypothesis_id}
                          </Badge>
                        ) : null}
                        <span className="ml-auto text-2xs text-ivory-600">
                          {hypotheses.length} hypotheses · {evidence.length} evidence
                        </span>
                      </div>

                      <div>
                        <div className="label-caps mb-1">Agreed diagnosis</div>
                        <CollapsibleText
                          text={
                            report.diagnosis?.agreed_diagnosis ??
                            "No agreed diagnosis was reached. Review the hypotheses and missing evidence."
                          }
                          maxChars={900}
                          className="text-sm leading-relaxed text-ivory-200"
                        />
                      </div>
                      {report.diagnosis?.rationale ? (
                        <div>
                          <div className="label-caps mb-1">Rationale</div>
                          <CollapsibleText
                            text={report.diagnosis?.rationale}
                            maxChars={700}
                            className="text-xs leading-relaxed text-ivory-400"
                          />
                        </div>
                      ) : null}

                      <div className="grid gap-3 md:grid-cols-2">
                        <div className="rounded-sm border border-rust-400/20 bg-rust-500/[0.04] p-3">
                          <div className="label-caps mb-1.5 text-rust-300">Dissent</div>
                          <ClampedList
                            items={dissent}
                            dotClassName="bg-rust-400/70"
                            empty="No dissent recorded."
                          />
                        </div>
                        <div className="rounded-sm border border-brass-500/20 bg-brass-500/[0.04] p-3">
                          <div className="label-caps mb-1.5 text-brass-300">Missing evidence</div>
                          <ClampedList
                            items={missingEvidence}
                            dotClassName="bg-brass-400/70"
                            empty="No missing evidence listed."
                          />
                        </div>
                      </div>

                      {experiments.length > 0 ? (
                        <div>
                          <div className="label-caps mb-2">Experiments</div>
                          <div className="grid gap-3 md:grid-cols-2">
                            {experiments.map((experiment, index) => (
                              <div
                                key={index}
                                className="rounded-sm border border-graphite-700 bg-graphite-925 p-3"
                              >
                                <div className="flex items-center gap-2">
                                  <FlaskConical className="h-3.5 w-3.5 text-ivory-500" />
                                  <span className="text-xs font-medium text-ivory-200">
                                    {humanize(experiment.status ?? "experiment")}
                                  </span>
                                  {experiment.artifact_path && isLive ? (
                                    <a
                                      href={client.artifactUrl(runId, experiment.artifact_path)}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="ml-auto inline-flex items-center gap-1 text-[10px] text-brass-200"
                                    >
                                      artifact <ExternalLink className="h-2.5 w-2.5" />
                                    </a>
                                  ) : null}
                                </div>
                                {experiment.overrides ? (
                                  <div className="mt-2">
                                    <div className="label-caps mb-1">Overrides</div>
                                    <pre className="max-h-28 overflow-auto rounded-xs bg-graphite-950 p-2 font-mono text-[10px] text-ivory-400">
                                      {stringifyValue(experiment.overrides)}
                                    </pre>
                                  </div>
                                ) : null}
                                {experiment.metrics ? (
                                  <div className="mt-2">
                                    <div className="label-caps mb-1">Metrics</div>
                                    <pre className="max-h-32 overflow-auto rounded-xs bg-graphite-950 p-2 font-mono text-[10px] text-ivory-400">
                                      {stringifyValue(experiment.metrics)}
                                    </pre>
                                  </div>
                                ) : null}
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {recommendations.length > 0 ? (
                        <div>
                          <div className="label-caps mb-2">Recommendations</div>
                          <ul className="space-y-2">
                            {recommendations.map((recommendation, index) => {
                              const evidenceIds = list(recommendation?.evidence_ids);
                              const files = list(recommendation?.affected_files);
                              const risks = list(recommendation?.risks);
                              return (
                                <li
                                  key={index}
                                  className="rounded-sm border border-graphite-700 bg-graphite-925 p-3"
                                >
                                  <div className="flex flex-wrap items-center gap-2">
                                    <Badge
                                      tone={recommendation?.patch_justified ? "brass" : "neutral"}
                                    >
                                      {recommendation?.patch_justified
                                        ? "Patch justified"
                                        : "Recommend only"}
                                    </Badge>
                                    <span className="text-[11px] text-ivory-600">
                                      {evidenceIds.length} evidence references
                                    </span>
                                  </div>
                                  <div className="mt-1.5">
                                    <CollapsibleText
                                      text={recommendation?.finding ?? "No finding text."}
                                      maxChars={320}
                                      maxLines={4}
                                      className="text-xs leading-relaxed text-ivory-300"
                                    />
                                  </div>
                                  {files.length > 0 ? (
                                    <div className="mt-2 flex flex-wrap gap-1">
                                      {files.slice(0, 12).map((file) => (
                                        <span
                                          key={file}
                                          title={file}
                                          className="mono max-w-full truncate rounded-xs border border-graphite-700 px-1.5 py-0.5 text-[10px] text-ivory-500"
                                        >
                                          {file}
                                        </span>
                                      ))}
                                      {files.length > 12 ? (
                                        <span className="px-1 py-0.5 text-[10px] text-ivory-600">
                                          +{files.length - 12} more
                                        </span>
                                      ) : null}
                                    </div>
                                  ) : null}
                                  {risks.length > 0 ? (
                                    <div className="mt-2">
                                      <div className="label-caps mb-1">Risks</div>
                                      <ClampedList
                                        items={risks}
                                        dotClassName="bg-rust-400/60"
                                        empty=""
                                      />
                                    </div>
                                  ) : null}
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {tab === "evidence" ? (
                    <EvidenceList runId={runId} items={[...evidence]} />
                  ) : null}

                  {tab === "hypotheses" ? (
                    <HypothesisList hypotheses={[...hypotheses]} />
                  ) : null}

                  {tab === "logs" ? (
                    <LogIntelligencePanel runId={runId} data={report.log_intelligence} />
                  ) : null}

                  {tab === "profiling" ? (
                    <ProfilingPanel
                      data={profiles.data}
                      loading={profiles.loading}
                      error={profiles.error}
                      onReload={profiles.reload}
                      artifactHref={(path) =>
                        isLive ? client.artifactUrl(runId, path) : null
                      }
                    />
                  ) : null}

                  {tab === "history" ? (
                    <div className="space-y-4">
                      <HistoricalMatches matches={report.historical_intelligence?.matches ?? []} />
                      {(report.historical_intelligence?.verified_fixes?.length ?? 0) > 0 ? (
                        <div>
                          <div className="label-caps mb-2">Verified fixes from history</div>
                          <ul className="space-y-2">
                            {(report.historical_intelligence?.verified_fixes ?? []).map((fix) => (
                              <li
                                key={fix.incident_id}
                                className="rounded-sm border border-sage-500/20 bg-sage-500/[0.04] px-3 py-2"
                              >
                                <div className="flex flex-wrap items-center gap-2">
                                  <Badge tone="sage" dot>
                                    {fix.fix_verified ? "Verified" : "Unverified"}
                                  </Badge>
                                  <span className="mono text-[10px] text-ivory-500">
                                    {fix.incident_id}
                                  </span>
                                </div>
                                <p className="mt-1 text-xs text-ivory-300">
                                  {summarize(fix.title ?? fix.fix, 160)}
                                </p>
                                {fix.fix && fix.title ? (
                                  <div className="mt-1">
                                    <CollapsibleText
                                      text={fix.fix}
                                      maxChars={260}
                                      maxLines={3}
                                      className="text-[11px] leading-relaxed text-ivory-500"
                                    />
                                  </div>
                                ) : null}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </Panel>
            )}

            <Panel className="overflow-hidden">
              <PanelHeader
                title="Run artifacts"
                eyebrow="Grouped by type"
                description="Structured results the run emitted. Select a card header to show its details and related events in the inspector."
                icon={<FileJson className="h-4 w-4" />}
                actions={
                  <Badge tone="neutral" mono>
                    {artifactCount}
                  </Badge>
                }
              />
              {artifactGroups.length === 0 ? (
                <EmptyState
                  title={run.artifactsLoaded ? "No artifacts" : "Loading artifacts"}
                  description={
                    run.artifactsLoaded
                      ? "This run has not emitted any structured artifacts."
                      : "Reading the run's archived artifacts."
                  }
                />
              ) : (
                <div className="scroll-area max-h-[36rem] space-y-2 overflow-y-auto p-3">
                  {artifactGroups.map((group, groupIndex) => (
                    <details
                      key={group.type}
                      open={groupIndex === 0}
                      className="group rounded-sm border border-graphite-700 bg-graphite-925"
                    >
                      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-xs text-ivory-200 hover:bg-graphite-850">
                        <span className="text-ivory-600 transition-transform group-open:rotate-90">›</span>
                        <span className="font-medium">
                          {artifactGroupLabel(group.type, group.invalid)}
                        </span>
                        {!group.invalid ? (
                          <span className="mono text-[10px] text-ivory-600">{group.type}</span>
                        ) : null}
                        <Badge tone={group.invalid ? "rust" : "neutral"} mono className="ml-auto">
                          {group.entries.length}
                        </Badge>
                      </summary>
                      <div className="space-y-2 border-t border-graphite-700 p-2">
                        {group.entries.map((entry) => {
                          const id = artifactEntryId(entry);
                          return <ArtifactRenderer key={id} runId={runId} artifactId={id} />;
                        })}
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </Panel>

            <Panel className="overflow-hidden">
              <PanelHeader
                title="Event log"
                eyebrow="Ordered by sequence"
                description="Real graph nodes as they complete. Unknown or malformed events are counted, never fabricated."
                icon={<ListTree className="h-4 w-4" />}
                actions={
                  run.malformedCount > 0 ? (
                    <Badge tone="rust">{run.malformedCount} malformed</Badge>
                  ) : null
                }
              />
              <div className="h-[22rem]">
                <InvestigationTimeline
                  runId={runId}
                  events={run.events}
                  stream={run.stream}
                  malformedCount={run.malformedCount}
                  className="h-full"
                  emptyTitle={snapshot.status === "queued" ? "Queued" : "No events archived"}
                  emptyDescription={
                    snapshot.status === "queued"
                      ? "The run is queued and has not emitted its first event yet."
                      : "The backend did not expose an archived event log for this run."
                  }
                />
              </div>
            </Panel>
          </div>

          <aside className="grid min-w-0 content-start gap-4 md:grid-cols-2 2xl:grid-cols-1">
            <Panel>
              <PanelHeader
                title="Run facts"
                description="Recorded by the API; no client-side estimates."
                icon={<Gauge className="h-4 w-4" />}
              />
              <div className="p-4">
                <DefinitionList
                  columns={2}
                  items={[
                    { term: "Status", value: <RunStatusBadge status={snapshot.status} /> },
                    { term: "Mode", value: <ModeBadge mode={snapshot.run_mode} /> },
                    {
                      term: "Tool layer",
                      value: <ModeBadge mode={snapshot.tools_mode ?? snapshot.layer_modes?.tools ?? null} />,
                    },
                    { term: "Created", value: formatDateTime(snapshot.created_at), mono: true },
                    { term: "Finished", value: formatDateTime(snapshot.finished_at), mono: true },
                    { term: "Elapsed", value: formatDuration(elapsed) },
                    { term: "Persisted", value: snapshot.persisted ? "yes" : "no" },
                    { term: "Verdict", value: <VerdictBadge verdict={verification?.status} /> },
                    {
                      term: "Consensus",
                      value: <ConsensusBadge status={report?.diagnosis?.consensus_status} />,
                    },
                  ]}
                />
                {snapshot.approval_decision ? (
                  <div className="mt-3 border-t border-graphite-700 pt-3">
                    <div className="label-caps mb-1">Operational decision</div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={snapshot.approval_decision.approved ? "sage" : "rust"} dot>
                        {snapshot.approval_decision.approved ? "Approved" : "Rejected"}
                      </Badge>
                      <span className="text-[11px] text-ivory-400">
                        by {snapshot.approval_decision.approver}
                      </span>
                    </div>
                    {snapshot.approval_decision.comment ? (
                      <div className="mt-1">
                        <CollapsibleText
                          text={snapshot.approval_decision.comment}
                          maxChars={240}
                          maxLines={3}
                          className="text-[11px] leading-relaxed text-ivory-500"
                        />
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </Panel>

            <Panel>
              <PanelHeader
                title="Pipeline"
                description="Derived from emitted node names."
                icon={<ListTree className="h-4 w-4" />}
              />
              <div className="p-4">
                <PipelineStages
                  events={run.events}
                  status={snapshot.status}
                  showDescription={false}
                />
              </div>
            </Panel>

            {budgets ? (
              <Panel>
                <PanelHeader
                  title="Budgets"
                  description="Bounded loops, specialist calls, experiments and repairs."
                  icon={<Gauge className="h-4 w-4" />}
                />
                <div className="space-y-2.5 p-4">
                  {Object.entries(budgets.limits ?? {}).map(([key, limit]) => {
                    const used = budgets.used?.[key] ?? 0;
                    const pct = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
                    return (
                      <div key={key}>
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="text-[11px] capitalize text-ivory-400">
                            {key.replace(/_/g, " ")}
                          </span>
                          <span className="mono text-[10px] text-ivory-500">
                            {formatNumber(used)} / {formatNumber(limit)}
                          </span>
                        </div>
                        <AnimatedMeter
                          value={used}
                          max={limit}
                          tone={pct >= 100 ? "rust" : pct >= 75 ? "brass" : "sage"}
                          className="mt-1.5"
                        />
                      </div>
                    );
                  })}
                </div>
              </Panel>
            ) : null}

            {report ? (
              <Panel>
                <PanelHeader
                  title="Artifacts"
                  description={
                    isLive
                      ? "Served from the run's artifact directory."
                      : "Artifact names are shown from the bundled report. Download links require the live API."
                  }
                  icon={<Download className="h-4 w-4" />}
                />
                <ul className="divide-y divide-graphite-700">
                  {artifactItems.map((item) => {
                    const href =
                      isLive && item.path ? client.artifactUrl(runId, item.path) : null;
                    return (
                      <li key={item.label} className="flex items-center gap-2 px-4 py-2.5">
                        <span className="text-ivory-500">{item.icon}</span>
                        <span className="mono truncate text-[11px] text-ivory-400">
                          {item.label}
                        </span>
                        {href ? (
                          <a
                            href={href}
                            target="_blank"
                            rel="noreferrer"
                            className="ml-auto inline-flex items-center gap-1 text-[10px] text-brass-200 hover:text-brass-100"
                          >
                            open <ExternalLink className="h-2.5 w-2.5" />
                          </a>
                        ) : (
                          <span className="ml-auto text-[10px] text-ivory-600">demo</span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </Panel>
            ) : null}

            {approvalRequest ? (
              <Panel>
                <PanelHeader
                  title="Human gate"
                  description="The run cannot pass this point without a recorded decision."
                  icon={<ClipboardCheck className="h-4 w-4" />}
                />
                <div className="space-y-2 p-4">
                  <Button
                    className="w-full"
                    size="sm"
                    variant="primary"
                    onClick={() => setApprovalMode("approve")}
                  >
                    {approvalRequest.promotable === false ? "Approve for audit" : "Approve & promote"}
                  </Button>
                  <Button
                    className="w-full"
                    size="sm"
                    variant="danger"
                    onClick={() => setApprovalMode("reject")}
                  >
                    Reject patch
                  </Button>
                  <Button asChild className="w-full" size="sm" variant="ghost">
                    <Link to={`/patches/${encodeURIComponent(runId)}`}>
                      Review diff first
                      <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  </Button>
                </div>
              </Panel>
            ) : null}

            <Panel>
              <PanelHeader
                title="Evidence mix"
                description="Weight distribution across the ledger."
                icon={<History className="h-4 w-4" />}
              />
              <div className="p-4">
                {evidence.length > 0 ? (
                  <ul className="space-y-1.5">
                    {(() => {
                      const weights = [3, 2, 1, 0];
                      const counts = weights.map(
                        (weight) => evidence.filter((item) => item?.weight === weight).length,
                      );
                      const max = Math.max(1, ...counts);
                      return weights.map((weight, index) => (
                        <li key={weight} className="flex items-center gap-2">
                          <span className="mono w-6 text-[10px] text-ivory-600">W{weight}</span>
                          <span className="h-1 flex-1 overflow-hidden rounded-full bg-graphite-700">
                            <span
                              className="block h-full rounded-full bg-brass-400/60"
                              style={{ width: `${Math.round(((counts[index] ?? 0) / max) * 100)}%` }}
                            />
                          </span>
                          <span className="mono w-5 text-right text-[10px] text-ivory-500">
                            {counts[index] ?? 0}
                          </span>
                        </li>
                      ));
                    })()}
                  </ul>
                ) : (
                  <p className="text-[11px] text-ivory-600">No evidence ledger yet.</p>
                )}
              </div>
            </Panel>
          </aside>
        </div>
      )}

      {approvalMode && runId ? (
        <ApprovalDialog
          runId={runId}
          open={Boolean(approvalMode)}
          mode={approvalMode}
          changeCount={approvalRequest?.changed_existing_files.length ?? 0}
          promotable={approvalRequest?.promotable}
          onOpenChange={(open) => {
            if (!open) setApprovalMode(null);
          }}
          onDecided={handleDecision}
        />
      ) : null}
    </CommandPage>
  );
}
