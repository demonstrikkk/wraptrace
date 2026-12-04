import { ArrowDownToLine, ExternalLink, Radio, WifiOff } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { StreamStatus, TimelineEvent } from "../../types/api";
import { useDataMode } from "../../data/DataModeProvider";
import { stageForNode } from "../../lib/constants";
import { cn, formatTime, humanize } from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/Panel";

function nodeTone(node: string): "rust" | "brass" | "sage" | "steel" | "neutral" {
  if (node === "error") return "rust";
  if (node === "approval_gate") return "brass";
  if (node === "verify" || node === "final_report") return "sage";
  if (node.includes("specialist") || node.includes("consensus") || node.includes("debate")) {
    return "steel";
  }
  return "neutral";
}

function EventRow({ event, artifactHref }: { event: TimelineEvent; artifactHref?: string }) {
  const stage = stageForNode(event.node);
  const files = Array.isArray(event.files) ? event.files : [];
  return (
    <li className="group relative flex gap-3 px-3 py-2.5 transition-colors hover:bg-graphite-850/50">
      <div className="flex w-[4.4rem] shrink-0 flex-col items-end pt-0.5">
        <span className="mono text-[10px] text-ivory-600">{formatTime(event.ts)}</span>
        {typeof event.seq === "number" ? (
          <span className="mono text-[10px] text-ivory-700">#{event.seq}</span>
        ) : null}
      </div>
      <div className="relative flex flex-col items-center">
        <span
          className={cn(
            "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full",
            event.node === "error" ? "bg-rust-400" : "bg-ivory-600",
          )}
        />
        <span className="mt-1 w-px flex-1 bg-graphite-700/70" />
      </div>
      <div className="min-w-0 flex-1 pb-0.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={nodeTone(event.node)} mono>
            {event.node}
          </Badge>
          {stage ? <span className="text-[10px] text-ivory-700">{stage.label}</span> : null}
          {event.tool ? <Badge tone="steel">{event.tool}</Badge> : null}
          {typeof event.weight === "number" ? (
            <Badge tone="neutral" mono>
              weight {event.weight}
            </Badge>
          ) : null}
          {event.status ? <Badge tone="neutral">{event.status}</Badge> : null}
          {artifactHref ? (
            <a
              href={artifactHref}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[10px] font-medium text-brass-200 hover:text-brass-100"
            >
              artifact <ExternalLink className="h-2.5 w-2.5" />
            </a>
          ) : null}
        </div>
        <p
          className={cn(
            "mt-1 whitespace-pre-wrap break-words text-xs leading-relaxed",
            event.node === "error" ? "text-rust-100" : "text-ivory-300",
          )}
        >
          {event.message}
        </p>
        {files.length > 0 ? (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {files.slice(0, 6).map((file) => (
              <span
                key={file}
                className="mono rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[10px] text-ivory-500"
              >
                {file}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </li>
  );
}

export function InvestigationTimeline({
  runId,
  events,
  stream,
  malformedCount = 0,
  emptyTitle = "No events yet",
  emptyDescription = "The backend has not emitted an event for this investigation.",
  className,
}: {
  runId: string;
  events: TimelineEvent[];
  stream: StreamStatus;
  malformedCount?: number;
  emptyTitle?: string;
  emptyDescription?: string;
  className?: string;
}) {
  const { client, isLive } = useDataMode();
  const [autoScroll, setAutoScroll] = useState(true);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const ordered = useMemo(() => {
    return [...events].sort((a, b) => {
      if (typeof a.seq === "number" && typeof b.seq === "number") return a.seq - b.seq;
      if (typeof a.seq === "number") return -1;
      if (typeof b.seq === "number") return 1;
      return (a.ts || "").localeCompare(b.ts || "");
    });
  }, [events]);

  useEffect(() => {
    if (!autoScroll) return;
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [ordered.length, autoScroll]);

  function handleScroll() {
    const node = scrollRef.current;
    if (!node) return;
    const distance = node.scrollHeight - node.scrollTop - node.clientHeight;
    if (distance < 48 && !autoScroll) setAutoScroll(true);
    if (distance >= 48 && autoScroll) setAutoScroll(false);
  }

  const live = stream.state === "live";
  const unavailable = stream.state === "unavailable";

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex flex-wrap items-center gap-2 border-b border-graphite-700/60 bg-graphite-925/40 px-3 py-2">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-xs border px-1.5 py-0.5 text-2xs font-medium",
            live
              ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
              : unavailable
                ? "border-rust-400/30 bg-rust-500/10 text-rust-200"
                : "border-graphite-600 bg-graphite-800 text-ivory-400",
          )}
        >
          {unavailable ? <WifiOff className="h-3 w-3" /> : <Radio className={cn("h-3 w-3", live && "animate-pulse-soft")} />}
          {live
            ? "Streaming"
            : stream.state === "connecting"
              ? "Connecting"
              : stream.state === "reconnecting"
                ? "Reconnecting"
                : stream.state === "done"
                  ? "Stream complete"
                  : "Not streaming"}
        </span>
        <span className="mono text-2xs text-ivory-600">{ordered.length} events</span>
        {stream.detail ? (
          <span className="text-2xs text-ivory-600">{stream.detail}</span>
        ) : null}
        {malformedCount > 0 ? (
          <span className="text-2xs text-rust-300">{malformedCount} malformed</span>
        ) : null}
        <Button
          variant="ghost"
          size="xs"
          className="ml-auto"
          onClick={() => {
            setAutoScroll(true);
            const node = scrollRef.current;
            if (node) node.scrollTop = node.scrollHeight;
          }}
        >
          <ArrowDownToLine className="h-3 w-3" />
          Latest
        </Button>
      </div>

      {ordered.length === 0 ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          className="min-h-0 flex-1 overflow-y-auto scroll-area"
        >
          <ul className="divide-y divide-graphite-700/40">
            {ordered.map((event, index) => {
              const href =
                isLive && typeof event.artifact === "string" && event.artifact
                  ? client.artifactUrl(runId, event.artifact)
                  : undefined;
              return (
                <EventRow
                  key={`${event.seq ?? "e"}-${event.ts}-${event.node}-${index}`}
                  event={event}
                  artifactHref={href}
                />
              );
            })}
          </ul>
        </div>
      )}
      {!autoScroll ? (
        <div className="border-t border-graphite-700/60 bg-graphite-925/60 px-3 py-1.5 text-2xs text-ivory-500">
          Follow paused while you review earlier events. Use Latest to resume.
          <span className="ml-1 text-ivory-600">({humanize(stream.state)})</span>
        </div>
      ) : null}
    </div>
  );
}
