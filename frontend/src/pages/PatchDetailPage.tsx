import {
  CheckCircle2,
  ExternalLink,
  FileCode2,
  Gauge,
  GitPullRequest,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useDataMode } from "../data/DataModeProvider";
import { useRun } from "../hooks/useRun";
import { useRunProfiles } from "../hooks/useRunProfiles";
import { formatDateTime, humanize } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { ApprovalDialog } from "../components/report/ApprovalDialog";
import {
  ApprovalDecisionNotice,
  ApprovalRequestCard,
} from "../components/report/ApprovalRequestCard";
import { DiffViewer } from "../components/report/DiffViewer";
import { ProfilingPanel } from "../components/report/ProfilingPanel";
import { isVerification, VerificationGates } from "../components/report/VerificationGates";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { DefinitionList } from "../components/ui/DefinitionList";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { SkeletonRows } from "../components/ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../components/ui/StatusBadge";
import type { RunSnapshot } from "../types/api";

export function PatchDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const run = useRun(runId);
  const profiles = useRunProfiles(runId);
  const { client, isLive, isDemo } = useDataMode();
  const [action, setAction] = useState<"approve" | "reject" | null>(null);
  const [notice, setNotice] = useState<{
    approved: boolean;
    approver: string;
    comment: string;
  } | null>(null);

  const snapshot = run.snapshot;
  const report = snapshot?.final_report ?? null;
  const request = snapshot?.approval_request ?? null;
  const patch = report?.patch ?? null;
  const verification = report && isVerification(report.verification) ? report.verification : null;
  const diff = request?.diff ?? patch?.diff ?? "";
  const files = request?.changed_existing_files ?? patch?.changed_existing_files ?? [];
  const rationale = request?.rationale ?? patch?.rationale ?? null;
  const validation = patch?.validation ?? null;

  const validationEntries = useMemo(() => {
    if (!validation) return [];
    return Object.entries(validation).filter(([, value]) => value !== undefined && value !== null);
  }, [validation]);

  if (!runId) return <ErrorState message="No run identifier was provided." />;

  function handleDecision(next: RunSnapshot) {
    run.applySnapshot(next);
    const decision = next.approval_decision;
    setNotice({
      approved: decision?.approved ?? action === "approve",
      approver: decision?.approver ?? "operator",
      comment: decision?.comment ?? "",
    });
    setAction(null);
  }

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        backTo="/patches"
        backLabel="Patch & approval center"
        eyebrow="Patch review"
        title={<span className="mono">{runId}</span>}
        description="Inspect the verified candidate diff, approval decision, and promotion outcome. The original repository is only touched after approval and a final revalidation."
        actions={
          <>
            <Button size="sm" variant="secondary" onClick={run.reload} loading={run.loading}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button asChild size="sm" variant="outline">
              <Link to={`/investigations/${encodeURIComponent(runId)}`}>Open workspace</Link>
            </Button>
            <Button asChild size="sm" variant="outline">
              <Link to={`/verification/${encodeURIComponent(runId)}`}>
                <ShieldCheck className="h-3.5 w-3.5" />
                Verification
              </Link>
            </Button>
          </>
        }
        meta={
          snapshot ? (
            <>
              <RunStatusBadge status={snapshot.status} />
              <ModeBadge mode={snapshot.run_mode} />
              {patch?.approval ? (
                <Badge
                  tone={
                    patch.approval === "APPROVED"
                      ? "sage"
                      : patch.approval === "REJECTED"
                        ? "rust"
                        : "brass"
                  }
                >
                  {humanize(patch.approval)}
                </Badge>
              ) : null}
              {verification ? <VerdictBadge verdict={verification.status} /> : null}
              {patch?.lifecycle_state ? (
                <Badge
                  tone={
                    patch.lifecycle_state === "PROMOTED"
                      ? "sage"
                      : patch.lifecycle_state === "PROMOTION_FAILED"
                        ? "rust"
                        : "neutral"
                  }
                  mono
                >
                  {humanize(patch.lifecycle_state)}
                </Badge>
              ) : null}
              {patch?.promoted ? <Badge tone="sage">Promoted to repository</Badge> : null}
              <span className="text-2xs text-ivory-600">
                {formatDateTime(snapshot.created_at)}
              </span>
            </>
          ) : null
        }
      />

      {run.error ? <ErrorState message={run.error} onRetry={run.reload} /> : null}
      {snapshot?.error ? (
        <Callout tone="danger" title="Run failed">
          {snapshot.error}
        </Callout>
      ) : null}

      {snapshot ? (
        <Reveal delay={0.04} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <CommandStat
            label="Changed files"
            value={files.length}
            detail="candidate diff"
            icon={<FileCode2 className="h-4 w-4" />}
            tone="steel"
            meter={files.length}
            meterMax={Math.max(1, files.length)}
          />
          <CommandStat
            label="Verification gates"
            value={verification?.gates.length ?? 0}
            detail={verification ? humanize(verification.status) : "not run"}
            icon={<ShieldCheck className="h-4 w-4" />}
            tone={
              verification?.status === "PASS"
                ? "sage"
                : verification?.status === "FAIL"
                  ? "rust"
                  : "neutral"
            }
            meter={verification?.gates.filter((gate) => gate.passed).length ?? 0}
            meterMax={Math.max(1, verification?.gates.length ?? 0)}
          />
          <CommandStat
            label="Validation checks"
            value={validationEntries.length}
            detail="patch validation"
            icon={<Gauge className="h-4 w-4" />}
            tone={validationEntries.length > 0 ? "brass" : "neutral"}
            meter={validationEntries.length}
            meterMax={Math.max(1, validationEntries.length)}
          />
          <CommandStat
            label="Lifecycle"
            value={patch?.lifecycle_state ? humanize(patch.lifecycle_state) : "No patch"}
            detail={patch?.promoted ? "promoted to repository" : "candidate state"}
            icon={<GitPullRequest className="h-4 w-4" />}
            tone={patch?.promoted ? "sage" : patch ? "brass" : "neutral"}
          />
        </Reveal>
      ) : null}

      {notice ? (
        <ApprovalDecisionNotice
          approved={notice.approved}
          approver={notice.approver}
          comment={notice.comment}
          demo={isDemo}
        />
      ) : null}

      {run.loading && !snapshot ? (
        <Panel className="p-4">
          <SkeletonRows rows={10} />
        </Panel>
      ) : !snapshot ? (
        !run.error ? (
          <EmptyState title="Run not found" description="The backend did not return this investigation." />
        ) : null
      ) : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="min-w-0 space-y-4">
            {request ? (
              <ApprovalRequestCard
                runId={runId}
                request={request}
                showDiff={false}
                onApprove={() => setAction("approve")}
                onReject={() => setAction("reject")}
              />
            ) : null}

            {!patch?.proposed && !request ? (
              <Panel>
                <EmptyState
                  icon={<GitPullRequest className="h-5 w-5" />}
                  title="No candidate patch"
                  description={
                    report?.diagnosis.agreed_diagnosis ??
                    "This investigation did not propose a source or configuration change."
                  }
                  action={
                    <Button asChild size="sm" variant="secondary">
                      <Link to={`/investigations/${encodeURIComponent(runId)}`}>
                        Open the full report
                      </Link>
                    </Button>
                  }
                />
              </Panel>
            ) : (
              <>
                <Panel>
                  <PanelHeader
                    title="Candidate diff"
                    eyebrow={`${files.length} file${files.length === 1 ? "" : "s"}`}
                    description="Only existing files are eligible. New file creation and deletions are rejected by the patch policy."
                    icon={<GitPullRequest className="h-4 w-4" />}
                    actions={
                      <Badge
                        tone={
                          patch?.promoted
                            ? "sage"
                            : patch?.approval === "REJECTED"
                              ? "rust"
                              : request
                                ? "brass"
                                : patch?.applied
                                  ? "sage"
                                  : "neutral"
                        }
                        dot
                      >
                        {patch?.promoted
                          ? "Promoted"
                          : patch?.approval === "REJECTED"
                            ? "Rejected"
                            : request
                              ? "Awaiting approval"
                              : patch?.applied
                                ? "Applied in isolated copy"
                                : humanize(patch?.approval ?? "not applied")}
                      </Badge>
                    }
                  />
                  <div className="p-4">
                    <DiffViewer diff={diff} maxHeight="34rem" />
                  </div>
                </Panel>

                {rationale ? (
                  <Panel>
                    <PanelHeader
                      title="Rationale"
                      description="Why the patch author believes this change is the minimal verified repair."
                      icon={<FileCode2 className="h-4 w-4" />}
                    />
                    <div className="p-4">
                      <p className="text-xs leading-relaxed text-ivory-300">{rationale}</p>
                    </div>
                  </Panel>
                ) : null}

                {validation && validationEntries.length > 0 ? (
                  <Panel>
                    <PanelHeader
                      title="Patch validation"
                      description="Deterministic checks applied before the human gate."
                      icon={<ShieldCheck className="h-4 w-4" />}
                      actions={
                        validation.status ? (
                          <Badge tone={validation.status === "ok" ? "sage" : "rust"}>
                            {humanize(validation.status)}
                          </Badge>
                        ) : null
                      }
                    />
                    <div className="space-y-3 p-4">
                      <DefinitionList
                        columns={2}
                        items={validationEntries
                          .filter(([key]) => !["attempts", "checks"].includes(key))
                          .map(([key, value]) => ({
                            term: humanize(key),
                            value: Array.isArray(value)
                              ? value.join(", ")
                              : typeof value === "object"
                                ? JSON.stringify(value)
                                : String(value),
                          }))}
                      />
                      {validation.checks && validation.checks.length > 0 ? (
                        <div>
                          <div className="label-caps mb-1">Checks</div>
                          <div className="flex flex-wrap gap-1">
                            {validation.checks.map((check) => (
                              <span
                                key={check}
                                className="mono rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[10px] text-ivory-400"
                              >
                                {check}
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : null}
                      {validation.attempts && validation.attempts.length > 0 ? (
                        <div>
                          <div className="label-caps mb-1">Repair attempts</div>
                          <ul className="space-y-1.5">
                            {validation.attempts.map((attempt, index) => (
                              <li
                                key={index}
                                className="rounded-xs border border-graphite-700 bg-graphite-925/60 px-2 py-1.5"
                              >
                                <div className="flex items-center gap-2 text-[11px]">
                                  <Badge tone={attempt.returncode === 0 ? "sage" : "rust"} mono>
                                    exit {attempt.returncode}
                                  </Badge>
                                  <span className="mono text-ivory-500">{attempt.mode}</span>
                                </div>
                                {attempt.stderr ? (
                                  <pre className="mt-1 max-h-24 overflow-auto font-mono text-[10px] text-rust-200">
                                    {attempt.stderr}
                                  </pre>
                                ) : null}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>
                  </Panel>
                ) : null}
              </>
            )}

            {verification ? (
              <Panel>
                <PanelHeader
                  title="Verification after apply"
                  description="The patch is only useful if the gates support it. Fixture evidence cannot yield PASS."
                  icon={<ShieldCheck className="h-4 w-4" />}
                  actions={
                    <Button asChild size="xs" variant="ghost">
                      <Link to={`/verification/${encodeURIComponent(runId)}`}>
                        Full detail
                        <ExternalLink className="h-3 w-3" />
                      </Link>
                    </Button>
                  }
                />
                <div className="p-4">
                  <VerificationGates
                    verification={verification}
                    evidence={report?.evidence ?? []}
                    artifactHref={
                      isLive && verification.artifact_path
                        ? client.artifactUrl(runId, verification.artifact_path)
                        : null
                    }
                  />
                </div>
              </Panel>
            ) : report ? (
              <Panel>
                <EmptyState
                  icon={<ShieldCheck className="h-5 w-5" />}
                  title="Verification did not run"
                  description="No verification result is present in the report. This is expected when a patch was rejected or never proposed."
                />
              </Panel>
            ) : null}

            <Panel>
              <PanelHeader
                title="Profile comparison"
                description="Recorded CUDA, Nsight and training profiles with the deterministic current-vs-patched comparison."
                icon={<Gauge className="h-4 w-4" />}
              />
              <div className="p-4">
                <ProfilingPanel
                  data={profiles.data}
                  loading={profiles.loading}
                  error={profiles.error}
                  onReload={profiles.reload}
                  artifactHref={(path) => (isLive ? client.artifactUrl(runId, path) : null)}
                />
              </div>
            </Panel>
          </div>

          <aside className="min-w-0 space-y-4">
            <Panel>
              <PanelHeader
                title="Patch facts"
                description="Report values only."
                icon={<GitPullRequest className="h-4 w-4" />}
              />
              <div className="p-4">
                <DefinitionList
                  columns={1}
                  items={[
                    {
                      term: "Lifecycle",
                      value: humanize(
                        patch?.lifecycle_state ??
                          snapshot.lifecycle?.state ??
                          patch?.approval ??
                          "No patch",
                      ),
                      mono: true,
                    },
                    {
                      term: "Promotion",
                      value: patch?.promoted
                        ? "Promoted to original repository"
                        : humanize(
                            patch?.promotion?.status ??
                              snapshot.promotion_status ??
                              "not promoted",
                          ),
                    },
                    {
                      term: "Candidate digest",
                      value: patch?.candidate_sha256
                        ? `${patch.candidate_sha256.slice(0, 16)}…`
                        : "—",
                      mono: true,
                    },
                    {
                      term: "Files",
                      value:
                        files.length > 0 ? (
                          <ul className="space-y-1">
                            {files.map((file) => (
                              <li key={file} className="mono break-all text-[11px]">
                                {file}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          "—"
                        ),
                    },
                    {
                      term: "Worktree",
                      value: patch?.worktree ?? "—",
                      mono: true,
                    },
                    {
                      term: "Consensus",
                      value: request?.consensus ? humanize(request.consensus) : "—",
                    },
                  ]}
                />
              </div>
            </Panel>

            <Panel>
              <PanelHeader
                title="Approval decision"
                icon={
                  snapshot.approval_decision?.approved ? (
                    <CheckCircle2 className="h-4 w-4 text-sage-300" />
                  ) : snapshot.approval_decision ? (
                    <XCircle className="h-4 w-4 text-rust-300" />
                  ) : (
                    <GitPullRequest className="h-4 w-4" />
                  )
                }
              />
              <div className="p-4">
                {snapshot.approval_decision ? (
                  <div className="space-y-2">
                    <Badge tone={snapshot.approval_decision.approved ? "sage" : "rust"} dot>
                      {snapshot.approval_decision.approved ? "Approved" : "Rejected"}
                    </Badge>
                    <DefinitionList
                      items={[
                        { term: "Operator", value: snapshot.approval_decision.approver },
                        {
                          term: "Comment",
                          value: snapshot.approval_decision.comment || "—",
                        },
                      ]}
                    />
                  </div>
                ) : request ? (
                  <div className="space-y-2">
                    <p className="text-[11px] leading-relaxed text-ivory-500">
                      No decision has been recorded. The verified candidate stays in its isolated
                      copy and cannot be promoted until the backend confirms a decision.
                    </p>
                    <Button
                      size="sm"
                      variant="primary"
                      className="w-full"
                      onClick={() => setAction("approve")}
                    >
                      {request.promotable === false ? "Approve for audit" : "Approve & promote"}
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      className="w-full"
                      onClick={() => setAction("reject")}
                    >
                      Reject patch
                    </Button>
                  </div>
                ) : (
                  <p className="text-[11px] text-ivory-600">No decision was required.</p>
                )}
              </div>
            </Panel>

            {patch?.proposed ? (
              <Panel>
                <PanelHeader
                  title="Promotion"
                  description="Only a backend-confirmed promotion is shown as complete."
                  icon={<GitPullRequest className="h-4 w-4" />}
                />
                <div className="space-y-2 p-4">
                  <Badge tone={patch.promoted ? "sage" : "neutral"} dot>
                    {patch.promoted
                      ? "Promoted to original repository"
                      : humanize(patch.promotion?.status ?? "Not promoted")}
                  </Badge>
                  {patch.promotion?.reason ? (
                    <p className="text-[11px] leading-relaxed text-rust-300">
                      {patch.promotion.reason}
                    </p>
                  ) : null}
                  {patch.promotion?.rollback?.status ? (
                    <p className="text-[11px] leading-relaxed text-ivory-500">
                      Rollback: {humanize(patch.promotion.rollback.status)}
                    </p>
                  ) : null}
                </div>
              </Panel>
            ) : null}

            {report ? (
              <Panel>
                <PanelHeader
                  title="Report links"
                  description="Deep dive into the evidence behind this patch."
                  icon={<FileCode2 className="h-4 w-4" />}
                />
                <div className="space-y-2 p-4">
                  <Button asChild size="sm" variant="secondary" className="w-full justify-start">
                    <Link to={`/investigations/${encodeURIComponent(runId)}`}>
                      Investigation workspace
                    </Link>
                  </Button>
                  <Button asChild size="sm" variant="secondary" className="w-full justify-start">
                    <Link to={`/verification/${encodeURIComponent(runId)}`}>
                      Verification center
                    </Link>
                  </Button>
                  {isLive ? (
                    <Button asChild size="sm" variant="outline" className="w-full justify-start">
                      <a
                        href={client.reportMarkdownUrl(runId)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <ExternalLink className="h-3 w-3" />
                        Markdown report
                      </a>
                    </Button>
                  ) : null}
                </div>
              </Panel>
            ) : null}
          </aside>
        </div>
      )}

      {action ? (
        <ApprovalDialog
          runId={runId}
          open={Boolean(action)}
          mode={action}
          changeCount={files.length}
          promotable={request?.promotable}
          onOpenChange={(open) => {
            if (!open) setAction(null);
          }}
          onDecided={handleDecision}
        />
      ) : null}
    </CommandPage>
  );
}
