import { Activity } from "lucide-react";
import { Link } from "react-router-dom";

export function Wordmark({ compact = false }: { compact?: boolean }) {
  return (
    <Link
      to="/landing"
      className="group flex items-center gap-2.5"
      aria-label="WarpTrace landing page"
    >
      <span className="relative flex h-8 w-8 items-center justify-center rounded-sm border border-brass-500/40 bg-brass-500/10 text-brass-200">
        <Activity className="h-4 w-4" />
        <span className="absolute -right-0.5 -top-0.5 h-1.5 w-1.5 rounded-full bg-brass-300" />
      </span>
      <span className="leading-none">
        <span className="block text-sm font-semibold tracking-tight text-ivory-50">
          WarpTrace
        </span>
        {compact ? null : (
          <span className="mt-1 block text-[10px] uppercase tracking-[0.18em] text-ivory-600">
            Incident intelligence
          </span>
        )}
      </span>
    </Link>
  );
}
