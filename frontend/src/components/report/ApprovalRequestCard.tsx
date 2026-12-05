import { Check, ClipboardCheck, FileCode2, ShieldAlert, X } from "lucide-react";
import { Link } from "react-router-dom";
import type { ApprovalRequest } from "../../types/api";
import { diffStats } from "../../lib/diff";
import { formatNumber } from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { DiffViewer } from "./DiffViewer";

export function ApprovalRequestCard({
  runId,
  request,
  showDiff = false,
  onApprove,
  onReject,
}: {
  runId: string;
  request: ApprovalRequest;
  showDiff?: boolean;
  onApprove: () => void;
  onReject: () => void;
}) {
  const stats = diffStats(request.diff);
  return (
    <div className="rounded-sm border border-brass-500/35 bg-brass-500/[0.05]">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-brass-500/20 px-4 py-3">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex h-7 w-7 items-center justify-center rounded-xs border border-brass-500/30 bg-brass-500/10 text-brass-200">
            <ClipboardCheck className="h-4 w-4" />
          </span>
          <div>
            <div className="text-sm font-semibold text-brass-100">
              {request.promotable === false
                ? "Human review required"
                : "Human approval required before promotion"}
            </div>
            <p className="mt-0.5 max-w-2xl text-xs leading-relaxed text-brass-200/70">
              {request.promotable === false
                ? "The patch was applied and verified in an isolated copy, but verification is inconclusive. It cannot be promoted to the repository."
                : "The patch was applied and verified in an isolated copy. Approval promotes it to the original repository."}
            </p>
          </div>
        </div>
        {request.consensus ? <Badge tone="brass">{request.consensus.replace(/_/g, " ")}</Badge> : null}
      </div>

      <div className="space-y-3 px-4 py-3">
        {request.rationale ? (
          <p className="text-xs leading-relaxed text-ivory-300">{request.rationale}</p>
        ) : null}

        {request.comparison?.highlights && request.comparison.highlights.length > 0 ? (
          <ul className="space-y-1 rounded-xs border border-sage-500/25 bg-sage-500/[0.05] px-3 py-2">
            {request.comparison.highlights.map((highlight, idx) => (
              <li key={idx} className="mono text-[11px] text-sage-200">
                {highlight}
              </li>
            ))}
          </ul>
        ) : null}

        <div className="flex flex-wrap items-center gap-2">
          {request.changed_existing_files.map((file) => (
            <span
              key={file}
              className="mono inline-flex items-center gap-1 rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[10px] text-ivory-400"
            >
              <FileCode2 className="h-2.5 w-2.5" />
              {file}
            </span>
          ))}
          <span className="mono ml-auto text-[11px] text-sage-300">+{formatNumber(stats.additions)}</span>
          <span className="mono text-[11px] text-rust-300">−{formatNumber(stats.removals)}</span>
        </div>

        {request.verification ? (
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              tone={
                request.verification.status === "PASS"
                  ? "sage"
                  : request.verification.status === "REJECT"
                    ? "rust"
                    : "brass"
              }
            >
              Verification {request.verification.status ?? "unknown"}
            </Badge>
            {request.verification.blocked_by_fixture ? (
              <span className="text-2xs text-rust-300">
                Fixture evidence cannot authorize promotion.
              </span>
            ) : null}
            {request.worktree ? (
              <span className="mono ml-auto truncate text-[10px] text-ivory-600" title={request.worktree}>
                {request.worktree}
              </span>
            ) : null}
          </div>
        ) : null}

        {showDiff ? (
          <DiffViewer diff={request.diff} maxHeight="18rem" />
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button asChild size="sm" variant="outline">
              <Link to={`/patches/${encodeURIComponent(runId)}`}>Review full diff</Link>
            </Button>
            <span className="inline-flex items-center gap-1 text-2xs text-brass-200/60">
              <ShieldAlert className="h-3 w-3" />
              Approval is recorded by the backend, not this browser.
            </span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 border-t border-brass-500/20 pt-3">
          <Button size="sm" variant="primary" onClick={onApprove}>
            <Check className="h-3.5 w-3.5" />
            {request.promotable === false ? "Approve for audit" : "Approve & promote"}
          </Button>
          <Button size="sm" variant="danger" onClick={onReject}>
            <X className="h-3.5 w-3.5" />
            Reject patch
          </Button>
          {showDiff ? (
            <Button asChild size="sm" variant="ghost" className="ml-auto">
              <Link to={`/patches/${encodeURIComponent(runId)}`}>Open patch center</Link>
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function ApprovalDecisionNotice({
  approved,
  approver,
  comment,
  demo,
}: {
  approved: boolean;
  approver: string;
  comment: string;
  demo: boolean;
}) {
  return (
    <Callout
      tone={approved ? "success" : "warning"}
      title={approved ? "Approval recorded" : "Rejection recorded"}
    >
      {approved
        ? "The backend accepted the approval. Promotion revalidates the candidate before touching the repository."
        : "The backend recorded the rejection. The candidate stays in its isolated copy and is never promoted."}{" "}
      Operator <span className="mono">{approver}</span>
      {comment ? ` — ${comment}` : ""}
      {demo ? " (demo session)" : ""}
    </Callout>
  );
}
