import { ArrowUp, Command, Loader2, Plus } from "lucide-react";
import { useRef, useState } from "react";

export function ChatComposer({
  onSubmit,
  onOpenForm,
  disabled = false,
  sending = false,
}: {
  onSubmit: (prompt: string) => void;
  onOpenForm: (prompt?: string) => void;
  disabled?: boolean;
  sending?: boolean;
}) {
  const [prompt, setPrompt] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const trimmed = prompt.trim();
  const busy = disabled || sending;

  function submit() {
    if (busy || !trimmed) return;
    onSubmit(trimmed);
    setPrompt("");
  }

  return (
    <div className="border-t border-graphite-700/60 bg-graphite-950/88 px-4 py-3 backdrop-blur-md sm:px-6">
      <form
        className="mx-auto flex w-full max-w-[860px] items-end gap-2 rounded-md border border-graphite-600/80 bg-graphite-900/90 p-2 shadow-[0_1px_0_rgba(255,255,255,0.03)_inset,0_16px_50px_rgba(0,0,0,0.28)] focus-within:border-brass-500/45"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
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
        <textarea
          ref={textareaRef}
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              submit();
            } else if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
              event.preventDefault();
              submit();
            }
          }}
          rows={1}
          disabled={busy}
          placeholder={
            sending
              ? "Waiting for agent response / live optimization..."
              : "Ask about this run, or ask the agent to diagnose, optimize & benchmark on an isolated copy..."
          }
          className="max-h-32 min-h-9 flex-1 resize-none bg-transparent px-1 py-2 text-sm leading-relaxed text-ivory-100 placeholder:text-ivory-600 focus:outline-none disabled:opacity-50"
          aria-label="Message the WarpTrace engineering assistant"
        />
        <button
          type="submit"
          disabled={busy || !trimmed}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm border border-brass-400/60 bg-brass-300 text-graphite-950 transition-colors hover:bg-brass-200 disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Send message to WarpTrace agent"
          title="Send to WarpTrace agent"
        >
          {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}
        </button>
      </form>
      <div className="mx-auto mt-1.5 flex w-full max-w-[860px] flex-wrap items-center gap-x-3 gap-y-1 px-1 text-[9px] uppercase tracking-[0.1em] text-ivory-600">
        <span className="inline-flex items-center gap-1">
          <Command className="h-2.5 w-2.5" />
          Enter
        </span>
        <span>Chats with WarpTrace agent on this run</span>
        <span className="ml-auto hidden sm:inline">Isolated copy first · + starts a new form run</span>
      </div>
    </div>
  );
}
