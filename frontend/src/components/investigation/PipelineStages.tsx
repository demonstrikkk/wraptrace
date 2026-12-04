import { Check, Circle, Loader2 } from "lucide-react";
import { PIPELINE_STAGES, stageForNode } from "../../lib/constants";
import type { TimelineEvent } from "../../types/api";
import { cn } from "../../lib/utils";

function stageProgress(events: TimelineEvent[]) {
  const lastEvent = new Map<string, TimelineEvent>();
  let highest = -1;
  for (const event of events) {
    const stage = stageForNode(event.node);
    if (!stage) continue;
    lastEvent.set(stage.id, event);
    const index = PIPELINE_STAGES.findIndex((item) => item.id === stage.id);
    highest = Math.max(highest, index);
  }
  return { lastEvent, highest };
}

export function PipelineStages({
  events,
  status,
  orientation = "vertical",
  showDescription = true,
}: {
  events: TimelineEvent[];
  status: string;
  orientation?: "vertical" | "horizontal";
  showDescription?: boolean;
}) {
  const { lastEvent, highest } = stageProgress(events);
  const running = status === "running" || status === "awaiting_approval" || status === "queued";
  const blocked = status === "awaiting_approval";

  if (orientation === "horizontal") {
    return (
      <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
        {PIPELINE_STAGES.map((stage, index) => {
          const reached = blocked ? index < highest : index <= highest;
          const current = blocked ? index === highest : running && index === highest + 1;
          return (
            <li
              key={stage.id}
              className={cn(
                "rounded-sm border px-3 py-2.5",
                reached
                  ? "border-sage-500/25 bg-sage-500/[0.06]"
                  : current
                    ? "border-brass-500/30 bg-brass-500/[0.06]"
                    : "border-graphite-700/70 bg-graphite-925/50",
              )}
            >
              <div className="flex items-center gap-2">
                {reached ? (
                  <Check className="h-3.5 w-3.5 text-sage-300" />
                ) : current ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-brass-300" />
                ) : (
                  <Circle className="h-3 w-3 text-ivory-700" />
                )}
                <span
                  className={cn(
                    "text-2xs font-semibold uppercase tracking-[0.08em]",
                    reached ? "text-sage-200" : current ? "text-brass-100" : "text-ivory-500",
                  )}
                >
                  {stage.label}
                </span>
                <span className="mono ml-auto text-[10px] text-ivory-700">
                  {String(index + 1).padStart(2, "0")}
                </span>
              </div>
              {showDescription ? (
                <p className="mt-1.5 text-[11px] leading-snug text-ivory-600">{stage.description}</p>
              ) : null}
            </li>
          );
        })}
      </ol>
    );
  }

  return (
    <ol className="space-y-0">
      {PIPELINE_STAGES.map((stage, index) => {
        const reached = blocked ? index < highest : index <= highest;
        const current = blocked ? index === highest : running && index === highest + 1;
        const event = lastEvent.get(stage.id);
        return (
          <li key={stage.id} className="relative flex gap-3 pb-3.5 last:pb-0">
            {index < PIPELINE_STAGES.length - 1 ? (
              <span
                className={cn(
                  "absolute left-[7px] top-4 h-full w-px",
                  reached ? "bg-sage-500/30" : "bg-graphite-700",
                )}
              />
            ) : null}
            <span
              className={cn(
                "relative z-10 mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border",
                reached
                  ? "border-sage-400/50 bg-sage-500/20 text-sage-300"
                  : current
                    ? "border-brass-400/60 bg-brass-500/20 text-brass-200"
                    : "border-graphite-600 bg-graphite-900 text-ivory-700",
              )}
            >
              {reached ? (
                <Check className="h-2.5 w-2.5" />
              ) : current ? (
                <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-current" />
              ) : null}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-2">
                <span
                  className={cn(
                    "text-[11px] font-medium",
                    reached ? "text-ivory-200" : current ? "text-brass-100" : "text-ivory-500",
                  )}
                >
                  {stage.label}
                </span>
                {event ? (
                  <span className="mono shrink-0 text-[10px] text-ivory-700">
                    {event.ts ? new Date(event.ts).toLocaleTimeString([], { hour12: false }) : ""}
                  </span>
                ) : null}
              </div>
              {event ? (
                <p className="mt-0.5 line-clamp-1 text-[11px] leading-snug text-ivory-600">
                  {event.message}
                </p>
              ) : showDescription ? (
                <p className="mt-0.5 text-[11px] leading-snug text-ivory-700">{stage.description}</p>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
