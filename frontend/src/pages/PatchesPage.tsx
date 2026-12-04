import {
  CheckCircle2,
  ClipboardCheck,
  GitPullRequest,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useRunInventory } from "../hooks/useRuns";
import { diffStats } from "../lib/diff";
import { formatNumber, humanize, timeAgo } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { ApprovalDialog } from "../components/report/ApprovalDialog";
import { ApprovalRequestCard } from "../components/report/ApprovalRequestCard";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { SkeletonTable } from "../components/ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../components/ui/StatusBadge";

export function PatchesPage() {
  const inventory = useRunInventory(24);
  const [action, setAction] = useState<{ runId: string; mode: "approve" | "reject" } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const { awaiting, history, applied, promoted, rejected } = useMemo(() => {
    const awaitingRuns = inventory.snapshots.filter(
      (snapshot) => snapshot.status === "awaiting_approval" && snapshot.approval_request,
    );
    const withPatch = inventory.snapshots.filter((snapshot) => {
      const patch = snapshot.final_report?.patch;
      return Boolean(
        snapshot.approval_request || snapshot.lifecycle || patch?.proposed || patch?.applied,
      );
    });
    return {
      awaiting: awaitingRuns,
      history: withPatch,
      applied: withPatch.filter((snapshot) => snapshot.final_report?.patch.applied).length,
      promoted: withPatch.filter((snapshot) => snapshot.final_report?.patch.promoted).length,
      rejected: withPatch.filter(
        (snapshot) => snapshot.final_report?.patch.approval === "REJECTED",
      ).length,
    };
  }, [inventory.snapshots]);

  const selectedRequest = action
    ? inventory.snapshots.find((snapshot) => snapshot.run_id === action.runId)?.approval_request ?? null
    : null;

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        eyebrow="Patch & promotion center"
        title="Verified first. Approved second. Promoted last."
        description="WarpTrace applies candidate diffs only to an isolated copy. Promotion to the original repository requires verification PASS, explicit human approval, and a final staleness check."
        actions={
          <Button size="sm" variant="secondary" onClick={inventory.reload} loading={inventory.loading}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        }
        meta={
          <>
            <Badge tone={awaiting.length > 0 ? "brass" : "neutral"} dot>
              {awaiting.length} awaiting approval
            </Badge>
            <Badge tone="sage">{applied} applied in copy</Badge>
            <Badge tone={promoted > 0 ? "sage" : "neutral"}>{promoted} promoted</Badge>
            <Badge tone="rust">{rejected} rejected</Badge>
            <span className="text-2xs text-ivory-600">
              Most recent {Math.min(24, inventory.snapshots.length)} runs inspected
            </span>
          </>
        }
      />

      <Reveal delay={0.04} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <CommandStat
          label="Awaiting decision"
          value={inventory.loading && !inventory.snapshots.length ? "—" : awaiting.length}
          detail="operator gates"
          icon={<ClipboardCheck className="h-4 w-4" />}
          tone={awaiting.length > 0 ? "brass" : "neutral"}
          meter={awaiting.length}
          meterMax={Math.max(1, history.length)}
        />
        <CommandStat
          label="Candidate patches"
          value={inventory.loading && !inventory.snapshots.length ? "—" : history.length}
          detail="recent runs"
          icon={<GitPullRequest className="h-4 w-4" />}
          tone="steel"
          meter={history.length}
          meterMax={Math.max(1, history.length)}
        />
        <CommandStat
          label="Applied in copy"
          value={inventory.loading && !inventory.snapshots.length ? "—" : applied}
          detail="isolated worktree"
          icon={<ShieldCheck className="h-4 w-4" />}
          tone="sage"
          meter={applied}
          meterMax={Math.max(1, history.length)}
        />
        <CommandStat
          label="Promoted"
          value={inventory.loading && !inventory.snapshots.length ? "—" : promoted}
          detail={`${rejected} rejected`}
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone={promoted > 0 ? "sage" : "neutral"}
          meter={promoted}
          meterMax={Math.max(1, history.length)}
        />
      </Reveal>

      {notice ? (
        <Callout tone="success" title="Decision recorded">
          {notice}
        </Callout>
      ) : null}

      {inventory.error ? (
        <ErrorState message={inventory.error} onRetry={inventory.reload} />
      ) : (
        <>
          <Panel>
            <PanelHeader
              title="Awaiting your decision"
              eyebrow={`${awaiting.length} blocked`}
              description="The verified patch is waiting on an operator. Only PASS candidates can be promoted after approval."
              icon={<ClipboardCheck className="h-4 w-4" />}
            />
            {inventory.loading ? (
              <div className="p-4">
                <SkeletonTable rows={3} />
              </div>
            ) : awaiting.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-5 w-5 text-sage-300" />}
                title="No patch is waiting on a human"
                description="When an investigation reaches the approval gate, its diff and rationale will appear here."
              />
            ) : (
              <div className="space-y-3 p-4">
                {awaiting.map((snapshot) =>
                  snapshot.approval_request ? (
                    <ApprovalRequestCard
                      key={snapshot.run_id}
                      runId={snapshot.run_id}
                      request={snapshot.approval_request}
                      onApprove={() => setAction({ runId: snapshot.run_id, mode: "approve" })}
                      onReject={() => setAction({ runId: snapshot.run_id, mode: "reject" })}
                    />
                  ) : null,
                )}
              </div>
            )}
          </Panel>

          <Panel>
            <PanelHeader
              title="Patch history"
              eyebrow={`${history.length} runs with a candidate patch`}
              description="Lifecycle, verification, approval, and promotion state from the durable patch record. Fixture-backed verification is marked, never upgraded."
              icon={<GitPullRequest className="h-4 w-4" />}
            />
            {inventory.loading ? (
              <SkeletonTable rows={6} />
            ) : history.length === 0 ? (
              <EmptyState
                icon={<GitPullRequest className="h-5 w-5" />}
                title="No candidate patches"
                description="No recent investigation proposed a source or configuration change."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[52rem] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-graphite-700/70 text-2xs uppercase tracking-[0.1em] text-ivory-600">
                      <th className="px-4 py-2.5 font-medium">Run</th>
                      <th className="px-4 py-2.5 font-medium">Status</th>
                      <th className="px-4 py-2.5 font-medium">Files</th>
                      <th className="px-4 py-2.5 font-medium">Diff</th>
                      <th className="px-4 py-2.5 font-medium">Approval</th>
                      <th className="px-4 py-2.5 font-medium">Verification</th>
                      <th className="px-4 py-2.5 font-medium">Promotion</th>
                      <th className="px-4 py-2.5 font-medium">Recorded</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-graphite-700/50">
                    {history.map((snapshot) => {
                      const patch = snapshot.final_report?.patch;
                      const verification =
                        snapshot.final_report &&
                        "status" in snapshot.final_report.verification
                          ? (snapshot.final_report.verification as { status?: string }).status
                          : null;
                      const stats = diffStats(patch?.diff ?? snapshot.approval_request?.diff ?? "");
                      const files =
                        snapshot.approval_request?.changed_existing_files ??
                        patch?.changed_existing_files ??
                        [];
                      const lifecycleState =
                        snapshot.lifecycle?.state ?? patch?.lifecycle_state ?? null;
                      const promotion = patch?.promotion ?? null;
                      const promoted = Boolean(patch?.promoted);
                      return (
                        <tr key={snapshot.run_id} className="group hover:bg-graphite-850/50">
                          <td className="px-4 py-3">
                            <Link
                              to={`/patches/${encodeURIComponent(snapshot.run_id)}`}
                              className="mono text-xs text-ivory-100 group-hover:text-brass-100"
                            >
                              {snapshot.run_id}
                            </Link>
                            <div className="mt-1 flex items-center gap-1.5">
                              <ModeBadge mode={snapshot.run_mode} />
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <RunStatusBadge status={snapshot.status} />
                          </td>
                          <td className="px-4 py-3 text-xs text-ivory-400">
                            {files.length > 0 ? (
                              <span className="mono" title={files.join(", ")}>
                                {files.length} {files.length === 1 ? "file" : "files"}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="px-4 py-3">
                            <span className="mono text-[11px] text-sage-300">
                              +{formatNumber(stats.additions)}
                            </span>
                            <span className="mono ml-1.5 text-[11px] text-rust-300">
                              −{formatNumber(stats.removals)}
                            </span>
                          </td>
                          <td className="px-4 py-3">
                            <Badge
                              tone={
                                (patch?.approval ?? "PENDING") === "APPROVED"
                                  ? "sage"
                                  : (patch?.approval ?? "PENDING") === "REJECTED"
                                    ? "rust"
                                    : (patch?.approval ?? "NO_PATCH") === "NO_PATCH"
                                      ? "neutral"
                                      : "brass"
                              }
                            >
                              {humanize(patch?.approval ?? (snapshot.approval_request ? "pending" : "no patch"))}
                            </Badge>
                          </td>
                          <td className="px-4 py-3">
                            <VerdictBadge verdict={verification} />
                          </td>
                          <td className="px-4 py-3">
                            <div className="space-y-1">
                              <Badge
                                tone={
                                  promoted
                                    ? "sage"
                                    : promotion?.status === "failed" ||
                                        lifecycleState === "PROMOTION_FAILED"
                                      ? "rust"
                                      : "neutral"
                                }
                                mono
                              >
                                {humanize(
                                  promoted
                                    ? "PROMOTED"
                                    : (promotion?.status ??
                                        snapshot.promotion_status ??
                                        lifecycleState ??
                                        "not promoted"),
                                )}
                              </Badge>
                              {promotion?.reason ? (
                                <div
                                  className="max-w-[16rem] truncate text-2xs text-ivory-600"
                                  title={promotion.reason}
                                >
                                  {promotion.reason}
                                </div>
                              ) : null}
                            </div>
                          </td>
                          <td className="px-4 py-3 text-xs text-ivory-500">
                            {timeAgo(snapshot.finished_at ?? snapshot.created_at)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="panel flex items-center gap-3 px-4 py-3">
              <ShieldCheck className="h-4 w-4 text-sage-300" />
              <div>
                <div className="text-xs font-medium text-ivory-200">Apply and verify are isolated</div>
                <p className="mt-0.5 text-[11px] leading-relaxed text-ivory-500">
                  Candidate diffs land in a disposable worktree. The original repository is not
                  touched until promotion succeeds.
                </p>
              </div>
              <span className="ml-auto mono text-sm text-sage-300">{applied}</span>
            </div>
            <div className="panel flex items-center gap-3 px-4 py-3">
              <XCircle className="h-4 w-4 text-rust-300" />
              <div>
                <div className="text-xs font-medium text-ivory-200">Promotion is explicit</div>
                <p className="mt-0.5 text-[11px] leading-relaxed text-ivory-500">
                  Rejection, inconclusive evidence, stale candidates, and failed gate checks never
                  promote. Rollback restores original files on partial failure.
                </p>
              </div>
              <span className="ml-auto mono text-sm text-sage-300">{promoted}</span>
            </div>
          </div>
        </>
      )}

      {action ? (
        <ApprovalDialog
          runId={action.runId}
          open={Boolean(action)}
          mode={action.mode}
          changeCount={selectedRequest?.changed_existing_files.length ?? 0}
          promotable={selectedRequest?.promotable}
          onOpenChange={(open) => {
            if (!open) setAction(null);
          }}
          onDecided={(snapshot) => {
            setNotice(
              `${action.mode === "approve" ? "Approval" : "Rejection"} recorded for ${snapshot.run_id}.`,
            );
            setAction(null);
            inventory.reload();
          }}
        />
      ) : null}
    </CommandPage>
  );
}
