import { motion } from "framer-motion";
import { ArrowUpRight, Sparkles, User } from "lucide-react";
import { Link } from "react-router-dom";
import type { ChatMessage, ChatPart } from "../../types/api";
import { useGenUIMotion } from "../../genui/motion";
import { Badge } from "../ui/Badge";
import { MarkdownText } from "../genui/MarkdownText";
import { ToolPartCard } from "../genui/ToolPartCard";
import { cn, formatTime } from "../../lib/utils";

function UnknownPart({ part }: { part: unknown }) {
  const record = (part ?? {}) as Record<string, unknown>;
  const kind = typeof record.type === "string" ? record.type : "untyped";
  return (
    <div className="my-1.5 rounded-sm border border-graphite-700/70 border-dashed bg-graphite-950/40 px-3 py-2">
      <div className="flex items-center gap-2">
        <Badge tone="neutral" mono className="text-[9px]">
          {kind}
        </Badge>
        <span className="text-[10px] text-ivory-600">
          This build does not have a renderer for this part.
        </span>
      </div>
      <pre className="mono mt-1 max-h-32 overflow-auto text-[9px] text-ivory-600">
        {JSON.stringify(record, null, 2)}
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
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={motionPresets.message}
      transition={motionPresets.messageTransition}
      className="flex justify-end"
    >
      <div className="max-w-[86%] rounded-md rounded-br-xs border border-brass-500/25 bg-brass-500/[0.08] px-4 py-2.5">
        <div className="flex items-center gap-2">
          <User className="h-3 w-3 text-brass-300/80" aria-hidden="true" />
          <span className="label-caps text-brass-200/80">You</span>
          {message.ts ? (
            <span className="mono ml-auto text-[9px] text-ivory-600">{formatTime(message.ts)}</span>
          ) : null}
        </div>
        <p className="mt-1 whitespace-pre-wrap break-words text-sm leading-relaxed text-ivory-100">
          {messageText(message) || <span className="text-ivory-600">Empty message.</span>}
        </p>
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
      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-steel-500/30 bg-steel-500/10 text-steel-200">
        <Sparkles className="h-4 w-4" aria-hidden="true" />
      </span>
      <div
        className={cn(
          "min-w-0 flex-1 rounded-md rounded-tl-xs border bg-graphite-900/75 px-4 py-3",
          streaming ? "border-brass-500/30" : "border-graphite-700/80",
        )}
        aria-live={streaming ? "polite" : undefined}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-ivory-100">
            {streaming ? "WarpTrace agent · composing" : "WarpTrace agent"}
          </span>
          {message.mode ? (
            <Badge tone={message.mode === "live" ? "sage" : "brass"} className="text-[9px]">
              {message.mode}
            </Badge>
          ) : null}
          {spawned ? (
            <Link
              to={`/chat/${encodeURIComponent(spawned)}`}
              className="mono inline-flex items-center gap-1 rounded-xs border border-brass-500/35 bg-brass-500/10 px-2 py-0.5 text-[10px] text-brass-200 hover:bg-brass-500/20"
            >
              Run {spawned}
              <ArrowUpRight className="h-3 w-3" />
            </Link>
          ) : null}
          {message.ts ? (
            <span className="mono ml-auto text-[9px] text-ivory-600">{formatTime(message.ts)}</span>
          ) : null}
        </div>

        <div className="mt-2">
          <MessageParts parts={message.parts} content={message.content} />
          {streaming ? <span className="stream-caret" aria-hidden="true" /> : null}
        </div>
      </div>
    </motion.div>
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
      aria-live="polite"
    >
      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-steel-500/30 bg-steel-500/10 text-steel-200">
        <Sparkles className="h-4 w-4" aria-hidden="true" />
      </span>
      <div className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md rounded-tl-xs border border-graphite-700/80 bg-graphite-900/60 px-4 py-3">
        <span className="flex items-center gap-1" aria-hidden="true">
          <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brass-300" />
          <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brass-300 [animation-delay:180ms]" />
          <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brass-300 [animation-delay:360ms]" />
        </span>
        <span className="text-[11.5px] text-ivory-400">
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

