import { motion } from "framer-motion";
import { Activity, ArrowDown, ArrowUpRight, ChevronDown, Sparkles, User } from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link } from "react-router-dom";
import type { ChatMessage, ChatPart, TimelineEvent } from "../../types/api";
import { useGenUIMotion } from "../../genui/motion";
import { resolveCard } from "../../genui/registry";
import { Badge } from "../ui/Badge";
import { CollapsibleText } from "../ui/CollapsibleText";
import { EventCard } from "../genui/EventCard";
import { MarkdownText } from "../genui/MarkdownText";
import { ToolPartCard } from "../genui/ToolPartCard";
import { ArtifactRenderer } from "../artifacts/ArtifactRenderer";
import { cn, formatTime, humanize } from "../../lib/utils";

/** Distance from the bottom (px) still treated as "at the bottom" (design §2.3). */
export const AT_BOTTOM_THRESHOLD = 48;

/** User bubbles longer than this collapse behind "Show more". */
const USER_MAX_CHARS = 1200;
const USER_MAX_LINES = 12;

export function isAtBottom(node: {
  scrollHeight: number;
  scrollTop: number;
  clientHeight: number;
}): boolean {
  return node.scrollHeight - node.scrollTop - node.clientHeight < AT_BOTTOM_THRESHOLD;
}

function UnknownPart({ part }: { part: unknown }) {
  const record = (part ?? {}) as Record<string, unknown>;
  // An `opaque` part is the server's wrapper for a part type it did not
  // recognise; show the original type and its data, not the wrapper.
  const isOpaque = record.type === "opaque" && typeof record.originalType === "string";
  const kind = isOpaque
    ? (record.originalType as string)
    : typeof record.type === "string"
      ? record.type
      : "untyped";
  const data = isOpaque ? record.data : record;
  let json: string;
  try {
    json = JSON.stringify(data, null, 2) ?? String(data);
  } catch {
    json = String(data);
  }
  return (
    <div className="my-1.5 rounded-sm border border-graphite-700 border-dashed bg-graphite-950 px-3 py-2">
      <div className="flex items-center gap-2">
        <Badge tone="neutral" mono className="text-[9px]">
          {kind}
        </Badge>
        <span className="text-[10px] text-ivory-600">
          This build does not have a renderer for this part.
        </span>
      </div>
      <pre className="scroll-area mono mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words text-[9px] text-ivory-600">
        {json}
      </pre>
    </div>
  );
}

/**
 * Renders a message's structured parts in order.
 *
 * Legacy messages only have `content`; they become a single text part here so
 * the old transcript renders through the same path as a new one. An unknown
 * part is never dropped silently — it renders as inspectable data.
 */
export function MessageParts({
  parts,
  content,
}: {
  parts?: ChatPart[];
  content?: string;
}) {
  const list: unknown[] =
    parts && parts.length > 0
      ? parts
      : content
        ? [{ type: "text", text: content }]
        : [];

  if (list.length === 0) {
    return <p className="text-[11px] italic text-ivory-600">Empty message.</p>;
  }

  return (
    <div className="space-y-1">
      {list.map((raw, index) => {
        const part = raw as Record<string, unknown>;
        if (part.type === "text" && typeof part.text === "string") {
          return <MarkdownText key={`text-${index}`}>{part.text}</MarkdownText>;
        }
        if (part.type === "tool" && typeof part.callId === "string") {
          return <ToolPartCard key={part.callId} part={raw as Extract<ChatPart, { type: "tool" }>} />;
        }
        if (
          part.type === "artifact" &&
          typeof part.artifactId === "string" &&
          typeof part.runId === "string"
        ) {
          return (
            <ArtifactRenderer
              key={`artifact-${part.artifactId}`}
              runId={part.runId}
              artifactId={part.artifactId}
            />
          );
        }
        return <UnknownPart key={`unknown-${index}`} part={raw} />;
      })}
    </div>
  );
}

export function messageText(message: ChatMessage): string {
  if (message.parts && message.parts.length > 0) {
    const text = message.parts
      .filter((part): part is Extract<ChatPart, { type: "text" }> => part.type === "text")
      .map((part) => part.text)
      .join("");
    if (text) return text;
  }
  return message.content ?? "";
}

export function UserBubble({ message }: { message: ChatMessage }) {
  const motionPresets = useGenUIMotion();
  const text = messageText(message);
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={motionPresets.message}
      transition={motionPresets.messageTransition}
      className="flex justify-end"
    >
      <div className="min-w-0 max-w-[86%] rounded-md rounded-br-xs border border-brass-500/25 bg-brass-500/[0.08] px-4 py-2.5">
        <span className="sr-only">You said:</span>
        <div className="flex items-center gap-2" aria-hidden="true">
          <User className="h-3 w-3 text-brass-300/80" />
          <span className="label-caps text-brass-200/80">You</span>
          {message.ts ? (
            <span className="mono ml-auto text-[9px] text-ivory-600">{formatTime(message.ts)}</span>
          ) : null}
        </div>
        <div className="mt-1">
          {text ? (
            <CollapsibleText
              text={text}
              maxChars={USER_MAX_CHARS}
              maxLines={USER_MAX_LINES}
              className="text-base leading-relaxed text-ivory-100"
            />
          ) : (
            <p className="text-base leading-relaxed text-ivory-600">Empty message.</p>
          )}
        </div>
      </div>
    </motion.div>
  );
}

export function AssistantBubble({
  message,
  streaming = false,
}: {
  message: ChatMessage;
  streaming?: boolean;
}) {
  const motionPresets = useGenUIMotion();
  const spawned = message.spawned_run_id;
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={motionPresets.message}
      transition={motionPresets.messageTransition}
      className="flex gap-3"
    >
      <span
        className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-steel-500/30 bg-steel-500/10 text-steel-200"
        aria-hidden="true"
      >
        <Sparkles className="h-4 w-4" />
      </span>
      <div
        className={cn(
          "min-w-0 flex-1 rounded-md rounded-tl-xs border bg-graphite-900 px-4 py-3",
          streaming ? "border-brass-500/30" : "border-graphite-700",
        )}
      >
        <span className="sr-only">Assistant said:</span>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-ivory-100" aria-hidden="true">
            {streaming ? "WarpTrace agent · composing" : "WarpTrace agent"}
          </span>
          {message.mode ? (
            <Badge tone={message.mode === "live" ? "sage" : "brass"} className="text-[9px]">
              {message.mode}
            </Badge>
          ) : null}
          {message.status === "stopped" ? (
            <Badge tone="neutral" className="text-[9px]">
              Stopped
            </Badge>
          ) : message.status === "error" ? (
            <Badge tone="rust" className="text-[9px]">
              Failed
            </Badge>
          ) : null}
          {spawned ? (
            <Link
              to={`/chat/${encodeURIComponent(spawned)}`}
              className="mono inline-flex items-center gap-1 rounded-xs border border-brass-500/35 bg-brass-500/10 px-2 py-0.5 text-[10px] text-brass-200 hover:bg-brass-500/20"
            >
              Run {spawned}
              <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          ) : null}
          {message.ts ? (
            <span className="mono ml-auto text-[9px] text-ivory-600">{formatTime(message.ts)}</span>
          ) : null}
        </div>

        <div className="mt-2 min-w-0">
          <MessageParts parts={message.parts} content={message.content} />
          {streaming ? <span className="stream-caret" aria-hidden="true" /> : null}
          {message.status === "stopped" ? (
            <p className="mt-2 text-[11px] italic text-ivory-600">
              Stopped before the response finished. The content above is what arrived.
            </p>
          ) : message.status === "error" ? (
            <p className="mt-2 text-[11px] italic text-rust-300">
              The response failed before it finished. The content above is what arrived.
            </p>
          ) : null}
        </div>
      </div>
    </motion.div>
  );
}

/** One transcript entry; picks the user or assistant presentation by role. */
export function MessageBubble({
  message,
  streaming = false,
}: {
  message: ChatMessage;
  streaming?: boolean;
}) {
  return message.role === "user" ? (
    <UserBubble message={message} />
  ) : (
    <AssistantBubble message={message} streaming={streaming} />
  );
}

export function ThinkingBubble({ label }: { label?: string }) {
  const motionPresets = useGenUIMotion();
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={motionPresets.message}
      transition={motionPresets.messageTransition}
      className="flex gap-3"
    >
      <span
        className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-steel-500/30 bg-steel-500/10 text-steel-200"
        aria-hidden="true"
      >
        <Sparkles className="h-4 w-4" />
      </span>
      <div className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md rounded-tl-xs border border-graphite-700 bg-graphite-900 px-4 py-3">
        <span className="flex items-center gap-1" aria-hidden="true">
          <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brass-300" />
          <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brass-300 [animation-delay:180ms]" />
          <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brass-300 [animation-delay:360ms]" />
        </span>
        <span className="text-[11.5px] text-ivory-400">
          <span className="sr-only">Assistant is working: </span>
          {label ?? "Reading the run record and preparing a reply…"}
        </span>
      </div>
    </motion.div>
  );
}

export function StreamingBubble({ parts }: { parts: ChatPart[] }) {
  if (parts.length === 0) {
    return <ThinkingBubble label="Contacting the agent…" />;
  }
  return (
    <AssistantBubble
      streaming
      message={{ id: "streaming", role: "assistant", parts }}
    />
  );
}

/**
 * Run events that no tool part in the transcript claims (Req 6.10).
 *
 * A tool part owns an event when the event's `seq` is listed in the part's
 * `progressSeqs`, or when one of its `progress` entries came from the same run
 * with the same `seq`. Artifact events are not activity; RunStore keeps them
 * in the artifact collection.
 */
export function unownedEvents(
  events: TimelineEvent[],
  messages: Array<Pick<ChatMessage, "parts">>,
): TimelineEvent[] {
  const ownedSeqs = new Set<number>();
  const ownedRunSeqs = new Set<string>();
  for (const message of messages) {
    for (const part of message.parts ?? []) {
      if (part.type !== "tool") continue;
      for (const seq of part.progressSeqs ?? []) ownedSeqs.add(seq);
      for (const progress of part.progress ?? []) {
        ownedRunSeqs.add(`${progress.child_run_id}#${progress.seq}`);
      }
    }
  }
  return events.filter((event) => {
    if (event.node === "artifact") return false;
    if (typeof event.seq !== "number") return true;
    if (ownedSeqs.has(event.seq)) return false;
    return !ownedRunSeqs.has(`${event.run_id}#${event.seq}`);
  });
}

/**
 * Run progress that no tool call owns, shown as one compact, collapsible line
 * in the conversation instead of a synthetic "pipeline" tool card.
 */
export function RunActivity({
  events,
  messages = [],
  live = false,
}: {
  events: TimelineEvent[];
  messages?: Array<Pick<ChatMessage, "parts">>;
  live?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const activity = useMemo(() => unownedEvents(events, messages), [events, messages]);
  const latest = activity[activity.length - 1];
  if (!latest) return null;
  const count = activity.length;

  return (
    <section
      aria-label="Run activity"
      className="overflow-hidden rounded-sm border border-graphite-700 bg-graphite-950"
    >
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center gap-2.5 px-3 py-2 text-left transition-colors hover:bg-graphite-900"
      >
        <Activity
          className={cn("h-3.5 w-3.5 shrink-0 text-steel-200", live && "animate-pulse-soft")}
          aria-hidden="true"
        />
        <span className="text-[11.5px] font-medium text-ivory-200">Run activity</span>
        <span className="mono text-[10px] text-ivory-600">
          {count} event{count === 1 ? "" : "s"}
        </span>
        <span className="min-w-0 flex-1 truncate text-[10.5px] text-ivory-400">
          {humanize(latest.node)}
          {latest.message ? ` · ${latest.message}` : ""}
        </span>
        <ChevronDown
          className={cn(
            "h-3.5 w-3.5 shrink-0 text-ivory-600 transition-transform",
            open && "rotate-180",
          )}
          aria-hidden="true"
        />
      </button>
      {open ? (
        <div className="scroll-area max-h-72 space-y-1.5 overflow-y-auto border-t border-graphite-700 p-2">
          {activity.map((event, index) => (
            <EventCard
              key={`${event.seq ?? "e"}-${event.ts}-${event.node}-${index}`}
              spec={resolveCard(event)}
              density="compact"
            />
          ))}
        </div>
      ) : null}
    </section>
  );
}

export function JumpToLatest({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Jump to latest"
      className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-brass-500/40 bg-graphite-900 px-3 py-1.5 text-[11px] text-brass-100 shadow-lg transition-colors hover:bg-graphite-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brass-300"
    >
      <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
      Jump to latest
    </button>
  );
}

/**
 * The conversation column and its scroll container.
 *
 * While the reader is at the bottom (within {@link AT_BOTTOM_THRESHOLD}px) new
 * content keeps the newest entry in view; once they scroll up the position is
 * left alone and a "Jump to latest" control appears (design §2.3).
 */
export function ChatMessages({
  messages,
  streamingParts = null,
  sending = false,
  events = [],
  live = false,
  contentKey,
  header,
  footer,
  className,
}: {
  messages: ChatMessage[];
  /** Parts of the assistant turn currently streaming, if any. */
  streamingParts?: ChatPart[] | null;
  /** A turn was sent and no frame has arrived yet. */
  sending?: boolean;
  /** `RunEntry.events`; only events no tool part owns are shown. */
  events?: TimelineEvent[];
  live?: boolean;
  /** Extra change signal, e.g. artifact revisions, that should follow the bottom. */
  contentKey?: string | number;
  header?: ReactNode;
  footer?: ReactNode;
  className?: string;
}) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const atBottomRef = useRef(true);
  const [atBottom, setAtBottom] = useState(true);

  const scrollToBottom = useCallback(() => {
    const node = scrollRef.current;
    if (!node) return;
    node.scrollTop = node.scrollHeight;
    atBottomRef.current = true;
    setAtBottom(true);
  }, []);

  const handleScroll = useCallback(() => {
    const node = scrollRef.current;
    if (!node) return;
    const next = isAtBottom(node);
    atBottomRef.current = next;
    setAtBottom(next);
  }, []);

  const transcript = useMemo(
    () => (streamingParts ? [...messages, { parts: streamingParts }] : messages),
    [messages, streamingParts],
  );

  const last = transcript[transcript.length - 1];
  const lastParts = last?.parts ?? [];
  const lastPart = lastParts[lastParts.length - 1];
  const signature = [
    messages.length,
    streamingParts ? streamingParts.length : -1,
    lastParts.length,
    lastPart?.type === "text" ? lastPart.text.length : 0,
    lastPart?.type === "tool" ? `${lastPart.state}:${lastPart.progress?.length ?? 0}` : "",
    sending ? 1 : 0,
    events.length,
    contentKey ?? "",
  ].join("|");

  useLayoutEffect(() => {
    if (!atBottomRef.current) return;
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [signature]);

  // Cards that load asynchronously (artifacts, highlighted code) change height
  // without changing the transcript; keep following the bottom through those.
  useEffect(() => {
    const content = contentRef.current;
    if (!content || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (!atBottomRef.current) return;
      const node = scrollRef.current;
      if (node) node.scrollTop = node.scrollHeight;
    });
    observer.observe(content);
    return () => observer.disconnect();
  }, []);

  return (
    <div className={cn("relative flex min-h-0 flex-1 flex-col", className)}>
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="scroll-area min-h-0 flex-1 overflow-y-auto"
        data-testid="chat-messages-scroll"
      >
        <div
          ref={contentRef}
          className="mx-auto w-full max-w-[820px] space-y-6 px-4 py-6 sm:px-6 lg:py-8"
        >
          {header}
          {messages.map((message, index) => (
            <MessageBubble
              key={message.id ?? `${message.role}-${message.ts ?? index}`}
              message={message}
            />
          ))}
          {streamingParts ? (
            <StreamingBubble parts={streamingParts} />
          ) : sending ? (
            <StreamingBubble parts={[]} />
          ) : null}
          <RunActivity events={events} messages={transcript} live={live} />
          {footer}
        </div>
      </div>
      {!atBottom ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-3 flex justify-center">
          <JumpToLatest onClick={scrollToBottom} />
        </div>
      ) : null}
    </div>
  );
}
