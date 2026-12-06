import { ArrowUp, Loader2, Plus, Square } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { RunStatusBadge } from "../ui/StatusBadge";

/** Maximum composer height as a fraction of the viewport height (Req 10.1). */
const MAX_HEIGHT_FRACTION = 0.4;

export type ChatComposerProps = {
  /** Called with the trimmed message when the user sends. */
  onSubmit: (prompt: string) => void;
  /** Opens the separate investigation form. The "+" button only renders when provided. */
  onOpenForm?: (prompt?: string) => void;
  /** Disables input entirely (e.g. while probing the backend). */
  disabled?: boolean;
  /** True while a send request is being dispatched, before streaming begins. */
  sending?: boolean;
  /** True while a chat turn is streaming. Shows Stop in place of Send (Req 10.4). */
  streaming?: boolean;
  /** Aborts the in-flight chat stream. Called by Stop and by Escape while streaming (Req 10.5). */
  onAbort?: () => void;
  /** Current run id, shown in the footer (Req 10.7). */
  runId?: string;
  /** Current run status, shown as a badge in the footer (Req 10.7). */
  status?: string;
};

/**
 * Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8
 */
export function ChatComposer({
  onSubmit,
  onOpenForm,
  disabled = false,
  sending = false,
  streaming = false,
  onAbort,
  runId,
  status,
}: ChatComposerProps) {
  const [prompt, setPrompt] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const trimmed = prompt.trim();
  const busy = disabled || sending || streaming;
  const canStop = streaming && Boolean(onAbort);

  // Autosize: grow with content up to 40% of the viewport, then scroll.
  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    const max = MAX_HEIGHT_FRACTION * window.innerHeight;
    const next = Math.min(el.scrollHeight, max);
    el.style.height = `${next}px`;
    el.style.overflowY = el.scrollHeight > max ? "auto" : "hidden";
  }, [prompt]);

  function submit() {
    if (busy || !trimmed) return;
    onSubmit(trimmed);
    setPrompt("");
  }

  function abort() {
    if (streaming) onAbort?.();
  }

  return (
    <div className="border-t border-graphite-700 bg-graphite-950 px-4 py-3 sm:px-6">
      <form
        className="mx-auto flex w-full max-w-[860px] items-end gap-2 rounded-md border border-graphite-600 bg-graphite-900 p-2 shadow-panel focus-within:border-brass-400 focus-within:ring-1 focus-within:ring-focus"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        {onOpenForm ? (
          <button
            type="button"
            onClick={() => onOpenForm(trimmed)}
            disabled={busy}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm border border-graphite-600 text-ivory-400 transition-colors hover:border-brass-500/40 hover:text-brass-100 disabled:opacity-45"
            aria-label="Open new investigation form"
            title="Start a separate investigation form"
          >
            <Plus className="h-4 w-4" />
          </button>
        ) : null}
        <textarea
          ref={textareaRef}
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape" && streaming) {
              event.preventDefault();
              abort();
              return;
            }
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              submit();
            }
            // Shift+Enter falls through to the default newline insertion.
          }}
          rows={1}
          disabled={disabled}
          placeholder={
            streaming
              ? "Agent is responding. Press Esc to stop."
              : "Ask about this run, or ask the agent to diagnose, optimize & benchmark on an isolated copy..."
          }
          style={{ maxHeight: "40vh" }}
          className="min-h-9 flex-1 resize-none bg-transparent px-1 py-2 text-sm leading-relaxed text-ivory-100 placeholder:text-ivory-600 focus:outline-none disabled:opacity-50"
          aria-label="Message the WarpTrace engineering assistant"
        />
        {canStop ? (
          <button
            type="button"
            onClick={abort}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm border border-graphite-500 bg-graphite-700 text-ivory-100 transition-colors hover:bg-graphite-600"
            aria-label="Stop response"
            title="Stop response (Esc)"
          >
            <Square className="h-3.5 w-3.5 fill-current" />
          </button>
        ) : (
          <button
            type="submit"
            disabled={busy || !trimmed}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm border border-brass-400/60 bg-brass-300 text-graphite-950 transition-colors hover:bg-brass-200 disabled:cursor-not-allowed disabled:opacity-40"
            aria-label="Send message"
            title="Send (Enter) · Shift+Enter for newline"
          >
            {sending || streaming ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}
          </button>
        )}
      </form>
      <div className="mx-auto mt-1.5 flex w-full max-w-[860px] items-center gap-3 px-1 text-[11px] text-ivory-600">
        {runId ? (
          <span className="mono min-w-0 max-w-[16rem] truncate text-ivory-500" title={runId}>
            {runId}
          </span>
        ) : null}
        {status ? <RunStatusBadge status={status} /> : null}
        <span className="ml-auto hidden shrink-0 sm:inline">Enter to send · Shift+Enter for newline</span>
      </div>
    </div>
  );
}
