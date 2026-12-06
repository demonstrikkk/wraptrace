import { AnimatePresence, motion } from "framer-motion";
import {
  Check,
  ChevronDown,
  CircleDashed,
  Loader2,
  SquareTerminal,
  TriangleAlert,
  ArrowUpRight,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ChatPart } from "../../types/api";
import { useGenUIMotion } from "../../genui/motion";
import { toolStateTone } from "../../genui/registry";
import { Badge } from "../ui/Badge";
import { cn, formatTime, humanize, stringifyValue } from "../../lib/utils";

type ToolChatPart = Extract<ChatPart, { type: "tool" }>;

/**
 * A tool call inside an assistant turn.
 *
 * While the tool runs it shows the child run's *real* pipeline stages as they
 * are emitted — not a synthetic progress bar. Once it settles the stage list
 * collapses to a summary, and the raw payload stays one click away so the
 * claim can be audited.
 */
export function ToolPartCard({ part }: { part: ToolChatPart }) {
  const motionPresets = useGenUIMotion();
  const [open, setOpen] = useState(false);
  const tone = toolStateTone(part.state);
  const running = part.state === "input-streaming";
  const progress = part.progress ?? [];
  const latest = progress[progress.length - 1];

  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={motionPresets.card}
      transition={motionPresets.cardTransition}
      className={cn(
        "my-2 overflow-hidden rounded-sm border bg-graphite-950/45",
        tone === "rust"
          ? "border-rust-400/30"
          : tone === "sage"
            ? "border-sage-500/25"
            : "border-steel-400/25",
      )}
    >
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-start gap-2.5 px-3 py-2.5 text-left transition-colors hover:bg-graphite-900/50"
      >
        <span
          className={cn(
            "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-xs border",
            tone === "rust"
              ? "border-rust-400/35 bg-rust-500/10 text-rust-200"
              : tone === "sage"
                ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
                : "border-steel-400/30 bg-steel-400/10 text-steel-100",
          )}
          aria-hidden="true"
        >
          {part.state === "error" ? (
            <TriangleAlert className="h-3 w-3" />
          ) : running ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : (
            <SquareTerminal className="h-3 w-3" />
          )}
        </span>

        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11.5px] font-medium text-ivory-100">
              {part.label ?? humanize(part.name)}
            </span>
            <Badge tone={tone} className="text-[9px]">
              {running ? "running" : part.state === "error" ? "failed" : "complete"}
            </Badge>
            {latest ? (
              <span className="mono truncate text-[9px] text-ivory-600">
                {humanize(latest.node)}
              </span>
            ) : null}
          </span>
          <span className="mt-0.5 block text-[10.5px] leading-relaxed text-ivory-400">
            {running
              ? latest?.message || latest?.label || "Contacting the live pipeline…"
              : part.summary || "Tool completed."}
          </span>
        </span>

        <ChevronDown
          className={cn(
            "mt-1 h-3.5 w-3.5 shrink-0 text-ivory-600 transition-transform",
            open && "rotate-180",
          )}
        />
      </button>

      {running && progress.length > 0 ? (
        <div className="border-t border-graphite-700/50 px-3 py-2">
          <ol className="space-y-1">
            {progress.slice(-6).map((event, index, list) => {
              const active = index === list.length - 1;
              return (
                <li key={`${event.node}-${event.ts ?? ""}-${index}`} className="flex items-start gap-2">
                  <span className="mt-[3px] shrink-0">
                    {active ? (
                      <CircleDashed className="h-3 w-3 animate-spin text-brass-300" />
                    ) : (
                      <Check className="h-3 w-3 text-sage-400" />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="text-[10.5px] text-ivory-300">{event.label}</span>
                    {event.message ? (
                      <span className="mono ml-2 text-[9px] text-ivory-600">{event.message}</span>
                    ) : null}
                  </span>
                  {event.ts ? (
                    <span className="mono shrink-0 text-[9px] text-ivory-600">
                      {formatTime(event.ts)}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ol>
        </div>
      ) : null}

      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            key="payload"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={motionPresets.reduced ? { duration: 0.12 } : { duration: 0.2 }}
            className="overflow-hidden border-t border-graphite-700/50"
          >
            <div className="px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="label-caps text-[9px]">Invocation</span>
                <span className="mono text-[10px] text-ivory-400">{part.callId}</span>
              </div>
              <pre className="scroll-area mono mt-1.5 max-h-56 overflow-auto rounded-xs bg-graphite-950/80 p-2 text-[10px] leading-relaxed text-ivory-400">
                {stringifyValue(part.output ?? { state: part.state, summary: part.summary })}
              </pre>
              {part.spawnedRunId ? (
                <Link
                  to={`/chat/${encodeURIComponent(part.spawnedRunId)}`}
                  className="mono mt-2 inline-flex items-center gap-1 rounded-xs border border-brass-500/35 bg-brass-500/10 px-2 py-0.5 text-[10px] text-brass-200 transition-colors hover:bg-brass-500/20"
                >
                  Open spawned run {part.spawnedRunId}
                  <ArrowUpRight className="h-3 w-3" />
                </Link>
              ) : null}
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </motion.div>
  );
}
