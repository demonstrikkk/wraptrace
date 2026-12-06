import { RefreshCw } from "lucide-react";
import { NavLink } from "react-router-dom";
import { useRuns } from "../../hooks/useRuns";
import { cn, timeAgo } from "../../lib/utils";

function statusDot(status: string): string {
  switch (status.toLowerCase()) {
    case "completed":
      return "bg-sage-300";
    case "awaiting_approval":
      return "bg-brass-300";
    case "running":
      return "bg-steel-300";
    case "failed":
      return "bg-rust-300";
    default:
      return "bg-ivory-600";
  }
}

export interface RunNavListProps {
  activeRunId?: string;
  onNavigate?: () => void;
}

export function RunNavList({ activeRunId, onNavigate }: RunNavListProps) {
  const runs = useRuns(24);
  const recent = (runs.data ?? []).slice(0, 12);

  return (
    <div>
      <div className="flex items-center justify-between px-2.5 pb-2">
        <span className="label-caps">Recent investigations</span>
        <button
          type="button"
          onClick={runs.reload}
          className="rounded-xs p-1 text-ivory-600 transition-colors hover:bg-graphite-800 hover:text-ivory-200"
          aria-label="Refresh recent investigations"
        >
          <RefreshCw className={cn("h-3 w-3", runs.loading && "animate-spin")} />
        </button>
      </div>

      {runs.error ? (
        <p className="mx-2.5 rounded-xs border border-rust-400/20 bg-rust-500/[0.06] px-2 py-2 text-[10px] leading-snug text-rust-200">
          {runs.error}
        </p>
      ) : recent.length === 0 ? (
        <p className="mx-2.5 rounded-xs border border-graphite-700 bg-graphite-925 px-2.5 py-2.5 text-[10px] leading-snug text-ivory-600">
          {runs.loading
            ? "Loading investigation records from the backend..."
            : "No investigations yet. Start one from the console."}
        </p>
      ) : (
        <ul className="space-y-0.5">
          {recent.map((run) => {
            const active = run.run_id === activeRunId;
            return (
              <li key={run.run_id}>
                <NavLink
                  to={`/chat/${encodeURIComponent(run.run_id)}`}
                  onClick={onNavigate}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "block rounded-sm border px-2.5 py-2 transition-colors",
                    active
                      ? "border-brass-500/25 bg-brass-500/[0.07]"
                      : "border-transparent hover:bg-graphite-850",
                  )}
                >
                  <div className="flex items-center gap-1.5">
                    <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", statusDot(run.status))} />
                    <span
                      className={cn(
                        "mono truncate text-[10px]",
                        active ? "text-brass-100" : "text-ivory-500",
                      )}
                    >
                      {run.run_id}
                    </span>
                    <span className="ml-auto shrink-0 text-[9px] text-ivory-600">
                      {timeAgo(run.finished_at ?? run.generated_at ?? run.created_at)}
                    </span>
                  </div>
                  <div
                    className={cn(
                      "mt-1 line-clamp-2 text-[11px] leading-snug",
                      active ? "text-ivory-200" : "text-ivory-400",
                    )}
                  >
                    {run.incident_text?.trim() || "Incident text is not available in this record."}
                  </div>
                </NavLink>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
