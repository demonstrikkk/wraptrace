import { Check, Circle, Loader2, Radio } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import { useMemo, useState } from "react";
import { PIPELINE_STAGES, stageForNode } from "../../lib/constants";
import type { TimelineEvent } from "../../types/api";
import { cn, formatTime } from "../../lib/utils";
import { Badge } from "../ui/Badge";

function deriveStageState(events: TimelineEvent[]) {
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

export function WorkflowRail({
  events,
  status,
  className,
}: {
  events: TimelineEvent[];
  status: string;
  className?: string;
}) {
  const reduceMotion = useReducedMotion();
  const { lastEvent, highest } = useMemo(() => deriveStageState(events), [events]);
  const [selectedId, setSelectedId] = useState("");
  const fallbackId = PIPELINE_STAGES[Math.max(0, highest)]?.id ?? PIPELINE_STAGES[0]!.id;
  const selected = PIPELINE_STAGES.find((stage) => stage.id === selectedId) ??
    PIPELINE_STAGES.find((stage) => stage.id === fallbackId) ??
    PIPELINE_STAGES[0]!;
  const selectedIndex = PIPELINE_STAGES.findIndex((stage) => stage.id === selected.id);
  const selectedEvent = lastEvent.get(selected.id);
  const selectedEvents = events.filter((event) => stageForNode(event.node)?.id === selected.id);
  const running = status === "running" || status === "awaiting_approval" || status === "queued";
  const blocked = status === "awaiting_approval";

  return (
    <div
      className={cn(
        "command-rail relative overflow-hidden rounded-md border border-graphite-700/70 bg-graphite-950/55",
        className,
      )}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(460px_140px_at_18%_0%,rgba(197,154,63,0.06),transparent_72%)]"
      />

      <div className="relative flex items-center justify-between gap-3 border-b border-graphite-700/60 px-3 py-2.5">
        <div className="flex items-center gap-2">
          <Radio className={cn("h-3.5 w-3.5 text-brass-300", running && "animate-pulse-soft")} />
          <span className="label-caps">Graph topology</span>
        </div>
        <span className="mono text-[10px] text-ivory-600">
          {events.length} emitted event{events.length === 1 ? "" : "s"}
        </span>
      </div>

      <div className="relative overflow-x-auto p-3 no-scrollbar">
        <ol className="flex min-w-[860px] items-stretch gap-1.5">
          {PIPELINE_STAGES.map((stage, index) => {
            const reached = blocked ? index < highest : index <= highest;
            const current = blocked ? index === highest : running && index === highest + 1;
            const active = selected.id === stage.id;
            return (
              <li key={stage.id} className="min-w-0 flex-1">
                <button
                  type="button"
                  onClick={() => setSelectedId(stage.id)}
                  aria-pressed={active}
                  className={cn(
                    "group relative h-full w-full overflow-hidden rounded-sm border px-2.5 py-2 text-left transition-colors",
                    active
                      ? "border-brass-500/40 bg-brass-500/[0.08]"
                      : reached
                        ? "border-sage-500/20 bg-sage-500/[0.035] hover:border-sage-500/35"
                        : current
                          ? "border-brass-500/25 bg-brass-500/[0.035] hover:border-brass-500/40"
                          : "border-graphite-700/60 bg-graphite-925/45 hover:border-graphite-600",
                  )}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="mono text-[9px] text-ivory-600">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    {reached ? (
                      <Check className="h-3 w-3 text-sage-300" />
                    ) : current ? (
                      <Loader2 className="h-3 w-3 animate-spin text-brass-300" />
                    ) : (
                      <Circle className="h-2.5 w-2.5 text-ivory-700" />
                    )}
                  </div>
                  <div
                    className={cn(
                      "mt-1.5 truncate text-[10px] font-medium",
                      active
                        ? "text-brass-100"
                        : reached
                          ? "text-sage-100"
                          : current
                            ? "text-brass-100"
                            : "text-ivory-500",
                    )}
                  >
                    {stage.label}
                  </div>
                  <span className="absolute inset-x-2 bottom-1 h-px overflow-hidden bg-graphite-700/80">
                    <motion.span
                      className={cn(
                        "block h-full origin-left",
                        reached ? "bg-sage-400/70" : "bg-brass-400/70",
                      )}
                      initial={false}
                      animate={{ scaleX: reached ? 1 : current ? 0.45 : 0 }}
                      transition={{ duration: reduceMotion ? 0 : 0.5, ease: [0.16, 1, 0.3, 1] }}
                    />
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>

      <div className="relative border-t border-graphite-700/60 px-3 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-ivory-200">{selected.label}</span>
          <Badge tone={selectedEvent ? "sage" : selectedIndex <= highest ? "brass" : "neutral"} mono>
            {selectedEvent
              ? "emitted"
              : selectedIndex === highest + 1 && running
                ? "active"
                : selectedIndex <= highest
                  ? "complete"
                  : "pending"}
          </Badge>
          <span className="mono text-[10px] text-ivory-600">
            {selectedEvents.length} node event{selectedEvents.length === 1 ? "" : "s"}
          </span>
          {selectedEvent?.ts ? (
            <span className="mono ml-auto text-[10px] text-ivory-600">
              {formatTime(selectedEvent.ts)}
            </span>
          ) : null}
        </div>
        <p className="mt-1 text-[11px] leading-relaxed text-ivory-500">
          {selectedEvent?.message ?? selected.description}
        </p>
      </div>
    </div>
  );
}
