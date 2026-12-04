import { ArrowUpRight, Inbox } from "lucide-react";
import { Link } from "react-router-dom";
import type { RunSummary } from "../../types/api";
import { formatDateTime, timeAgo } from "../../lib/utils";
import { EmptyState } from "../ui/Panel";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../ui/StatusBadge";

export function RunTable({
  runs,
  basePath,
  emptyTitle = "No investigations",
  emptyDescription = "No investigations match the current filters.",
  compact = false,
}: {
  runs: RunSummary[];
  basePath: string;
  emptyTitle?: string;
  emptyDescription?: string;
  compact?: boolean;
}) {
  if (runs.length === 0) {
    return (
      <EmptyState
        icon={<Inbox className="h-5 w-5" />}
        title={emptyTitle}
        description={emptyDescription}
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[42rem] border-collapse text-left">
        <thead>
          <tr className="border-b border-graphite-700/70 text-2xs uppercase tracking-[0.12em] text-ivory-600">
            <th className="px-4 py-2.5 font-medium">Run</th>
            <th className="px-4 py-2.5 font-medium">Status</th>
            <th className="px-4 py-2.5 font-medium">Mode</th>
            <th className="px-4 py-2.5 font-medium">Verdict</th>
            {!compact ? <th className="px-4 py-2.5 font-medium">Recorded</th> : null}
            <th className="px-4 py-2.5" />
          </tr>
        </thead>
        <tbody className="divide-y divide-graphite-700/50">
          {runs.map((run) => (
            <tr
              key={run.run_id}
              className="table-row-accent group transition-colors hover:bg-graphite-850/50"
            >
              <td className="px-4 py-3">
                <Link
                  to={`${basePath}/${encodeURIComponent(run.run_id)}`}
                  className="mono text-xs font-medium text-ivory-100 group-hover:text-brass-100"
                >
                  {run.run_id}
                </Link>
              </td>
              <td className="px-4 py-3">
                <RunStatusBadge status={run.status} />
              </td>
              <td className="px-4 py-3">
                <ModeBadge mode={run.run_mode} />
              </td>
              <td className="px-4 py-3">
                <VerdictBadge verdict={run.verdict} />
              </td>
              {!compact ? (
                <td
                  className="px-4 py-3 text-xs text-ivory-500"
                  title={formatDateTime(run.generated_at)}
                >
                  {timeAgo(run.generated_at)}
                </td>
              ) : null}
              <td className="px-4 py-3 text-right">
                <Link
                  to={`${basePath}/${encodeURIComponent(run.run_id)}`}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-xs text-ivory-600 transition-colors hover:bg-graphite-800 hover:text-ivory-100"
                  aria-label={`Open ${run.run_id}`}
                >
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
