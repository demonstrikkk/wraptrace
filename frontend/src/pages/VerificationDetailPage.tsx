import {
  ExternalLink,
  GitPullRequest,
  RefreshCw,
  ShieldCheck,
  ShieldX,
  TriangleAlert,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { useDataMode } from "../data/DataModeProvider";
import { useRun } from "../hooks/useRun";
import { formatDateTime, formatDuration, humanize } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { isVerification, VerificationGates } from "../components/report/VerificationGates";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { DefinitionList } from "../components/ui/DefinitionList";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { SkeletonRows } from "../components/ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../components/ui/StatusBadge";

export function VerificationDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const run = useRun(runId);
  const { client, isLive } = useDataMode();

  const snapshot = run.snapshot;
  const report = snapshot?.final_report ?? null;
  const verification = report && isVerification(report.verification) ? report.verification : null;
  const patch = report?.patch ?? null;

  if (!runId) return <ErrorState message="No run identifier was provided." />;

  const passedGates = verification?.gates.filter((gate) => gate.passed).length ?? 0;
  const mandatoryFailures =
    verification?.gates.filter((gate) => gate.mandatory && !gate.passed).length ?? 0;

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        backTo="/verification"
        backLabel="Verification center"
        eyebrow="Verification detail"
        title={<span className="mono">{runId}</span>}
        description="The verifier runs build, correctness, quality and performance gates. This page reproduces the recorded results without strengthening them."
        actions={
          <>
            <Button size="sm" variant="secondary" onClick={run.reload} loading={run.loading}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button asChild size="sm" variant="outline">
              <Link to={`/investigations/${encodeURIComponent(runId)}`}>Workspace</Link>
            </Button>
            <Button asChild size="sm" variant="outline">
              <Link to={`/patches/${encodeURIComponent(runId)}`}>
                <GitPullRequest className="h-3.5 w-3.5" />
                Patch
              </Link>
            </Button>
          </>
        }
        meta={
          snapshot ? (
            <>
              <RunStatusBadge status={snapshot.status} />
              <ModeBadge mode={snapshot.run_mode} />
              <VerdictBadge verdict={verification?.status} />
              {verification?.blocked_by_fixture ? (
                <Badge tone="brass" dot>
                  Fixture-blocked
                </Badge>
              ) : null}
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
            label="Gates passed"
            value={verification ? passedGates : "—"}
            detail={`${verification?.gates.length ?? 0} total gates`}
            icon={<ShieldCheck className="h-4 w-4" />}
            tone={verification?.status === "PASS" ? "sage" : "neutral"}
            meter={passedGates}
            meterMax={Math.max(1, verification?.gates.length ?? 0)}
          />
          <CommandStat
            label="Mandatory failures"
            value={verification ? mandatoryFailures : "—"}
            detail="blocking gates"
            icon={<ShieldX className="h-4 w-4" />}
            tone={mandatoryFailures > 0 ? "rust" : "sage"}
            meter={mandatoryFailures}
            meterMax={Math.max(1, verification?.gates.length ?? 0)}
          />
          <CommandStat
            label="Verdict"
            value={verification ? humanize(verification.status) : "Not run"}
            detail="recorded result"
            icon={<GitPullRequest className="h-4 w-4" />}
            tone={
              verification?.status === "PASS"
                ? "sage"
                : verification?.status === "REJECT"
                  ? "rust"
                  : "brass"
            }
          />
          <CommandStat
            label="Fixture-blocked"
            value={verification?.blocked_by_fixture ? "Yes" : "No"}
            detail="provenance cap"
            icon={<TriangleAlert className="h-4 w-4" />}
            tone={verification?.blocked_by_fixture ? "brass" : "neutral"}
          />
        </Reveal>
      ) : null}

      {run.loading && !snapshot ? (
        <Panel className="p-4">
          <SkeletonRows rows={10} />
        </Panel>
      ) : !snapshot ? (
        !run.error ? (
          <EmptyState title="Run not found" description="The backend did not return this investigation." />
        ) : null
      ) : !verification ? (
        <Panel>
          <EmptyState
            icon={<ShieldCheck className="h-5 w-5" />}
            title="No verification result"
            description={
              snapshot.status === "awaiting_approval"
                ? "Verification has not run because the investigation is still waiting at the human approval gate."
                : snapshot.status === "failed"
                  ? "The run failed before the verification stage was reached."
                  : "The report does not contain a verification section. This happens when no patch was applied or the run ended before verification."
            }
            action={
              <Button asChild size="sm" variant="secondary">
                <Link to={`/investigations/${encodeURIComponent(runId)}`}>Open the full report</Link>
              </Button>
            }
          />
        </Panel>
      ) : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="min-w-0 space-y-4">
            <div
              className={
                verification.status === "PASS"
                  ? "rounded-md border border-sage-500/30 bg-sage-500/[0.06] p-4"
                  : verification.status === "REJECT"
                    ? "rounded-md border border-rust-400/30 bg-rust-500/[0.06] p-4"
                    : "rounded-md border border-brass-500/30 bg-brass-500/[0.06] p-4"
              }
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  <span className="mt-0.5">
                    {verification.status === "PASS" ? (
                      <ShieldCheck className="h-7 w-7 text-sage-300" />
                    ) : verification.status === "REJECT" ? (
                      <ShieldX className="h-7 w-7 text-rust-300" />
                    ) : (
                      <TriangleAlert className="h-7 w-7 text-brass-300" />
                    )}
                  </span>
                  <div>
                    <div className="label-caps">Recorded verdict</div>
                    <div className="mt-1 flex items-center gap-2">
                      <VerdictBadge verdict={verification.status} />
                      <span className="text-xs text-ivory-500">
                        {passedGates} of {verification.gates.length} gates passed
                      </span>
                    </div>
                    <p className="mt-2 max-w-2xl text-xs leading-relaxed text-ivory-300">
                      {verification.reason || "No reason was recorded by the verifier."}
                    </p>
                  </div>
                </div>
                <div className="text-right">
                  <div className="label-caps">Mandatory failures</div>
                  <div
                    className={
                      mandatoryFailures > 0
                        ? "mono mt-1 text-2xl text-rust-200"
                        : "mono mt-1 text-2xl text-sage-200"
                    }
                  >
                    {mandatoryFailures}
                  </div>
                </div>
              </div>
              {verification.blocked_by_fixture ? (
                <p className="mt-3 border-t border-brass-500/20 pt-2.5 text-[11px] leading-relaxed text-brass-200/80">
                  At least one mandatory gate used fixture evidence. The verdict is capped at
                  INCONCLUSIVE even if every individual gate result looks positive.
                </p>
              ) : null}
            </div>

            <Panel>
              <PanelHeader
                title="Gates"
                eyebrow={`${verification.gates.length} evaluated`}
                description="Each gate records its own provenance, mandatory flag, detail and metrics."
                icon={<ShieldCheck className="h-4 w-4" />}
                actions={
                  isLive && verification.artifact_path ? (
                    <Button asChild size="xs" variant="outline">
                      <a
                        href={client.artifactUrl(runId, verification.artifact_path)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        verification.json
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </Button>
                  ) : null
                }
              />
              <div className="p-4">
                <VerificationGates
                  verification={verification}
                  evidence={report?.evidence ?? []}
                />
              </div>
            </Panel>

            {report ? (
              <Panel>
                <PanelHeader
                  title="What was verified"
                  description="The verifier assesses the applied patch, not the original incident alone."
                  icon={<GitPullRequest className="h-4 w-4" />}
                />
                <div className="p-4">
                  <DefinitionList
                    columns={2}
                    items={[
                      { term: "Patch proposed", value: patch?.proposed ? "Yes" : "No" },
                      { term: "Patch applied", value: patch?.applied ? "Yes" : "No" },
                      { term: "Approval", value: humanize(patch?.approval ?? "—") },
                      {
                        term: "Changed files",
                        value:
                          patch && patch.changed_existing_files.length > 0 ? (
                            <ul className="space-y-0.5">
                              {patch.changed_existing_files.map((file) => (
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
                      { term: "Run mode", value: humanize(report.run_mode), mono: true },
                    ]}
                  />
                </div>
              </Panel>
            ) : null}
          </div>

          <aside className="min-w-0 space-y-4">
            <Panel>
              <PanelHeader
                title="Verification facts"
                description="Reported by the backend."
                icon={<ShieldCheck className="h-4 w-4" />}
              />
              <div className="p-4">
                <DefinitionList
                  columns={1}
                  items={[
                    { term: "Status", value: <RunStatusBadge status={snapshot.status} /> },
                    { term: "Verdict", value: <VerdictBadge verdict={verification.status} /> },
                    {
                      term: "Failure category",
                      value: verification.failure_category ?? "—",
                    },
                    {
                      term: "Failed gates",
                      value:
                        verification.failed_gates.length > 0
                          ? verification.failed_gates.join(", ")
                          : "none",
                      mono: verification.failed_gates.length > 0,
                    },
                    {
                      term: "Fixture blocked",
                      value: verification.blocked_by_fixture ? "yes" : "no",
                    },
                    {
                      term: "Generated",
                      value: formatDateTime(report?.generated_at),
                      mono: true,
                    },
                    {
                      term: "Elapsed",
                      value: formatDuration(report?.metrics.metrics.elapsed_s),
                    },
                  ]}
                />
              </div>
            </Panel>

            <Panel>
              <PanelHeader
                title="Trace"
                description="Follow the verdict back to the patch and evidence."
                icon={<GitPullRequest className="h-4 w-4" />}
              />
              <div className="space-y-2 p-4">
                <Button asChild size="sm" variant="secondary" className="w-full justify-start">
                  <Link to={`/patches/${encodeURIComponent(runId)}`}>Candidate patch</Link>
                </Button>
                <Button asChild size="sm" variant="secondary" className="w-full justify-start">
                  <Link to={`/investigations/${encodeURIComponent(runId)}`}>
                    Evidence ledger
                  </Link>
                </Button>
                {isLive && report ? (
                  <Button asChild size="sm" variant="outline" className="w-full justify-start">
                    <a href={client.reportJsonUrl(runId)} target="_blank" rel="noreferrer">
                      <ExternalLink className="h-3 w-3" />
                      report.json
                    </a>
                  </Button>
                ) : null}
              </div>
            </Panel>

            {verification.failure_evidence_ids.length > 0 ? (
              <Panel>
                <PanelHeader
                  title="Failure evidence"
                  description="Evidence attached by the verifier to the failing gates."
                  icon={<TriangleAlert className="h-4 w-4" />}
                />
                <ul className="divide-y divide-graphite-700/50">
                  {verification.failure_evidence_ids.map((id) => (
                    <li key={id} className="px-4 py-2.5">
                      <span className="mono text-[11px] text-ivory-400">{id}</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            ) : null}
          </aside>
        </div>
      )}
    </CommandPage>
  );
}
