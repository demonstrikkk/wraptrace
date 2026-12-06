import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "../../lib/utils";

/** How long the Copy button reads "Copied" after a successful copy. */
export const COPIED_RESET_MS = 1_500;

/**
 * Fenced code block: a header with the language label and a Copy control,
 * above a body that scrolls in both directions inside a capped height so a
 * long listing never stretches the conversation column or the page.
 *
 * `code` is the plain text copied to the clipboard; `children` is the
 * (possibly syntax-highlighted) content shown in the body. When `children`
 * is omitted the plain text is shown.
 */
export function CodeBlock({
  code,
  language,
  children,
  className,
}: {
  code: string;
  language?: string | null;
  children?: ReactNode;
  className?: string;
}) {
  const label = language && language.trim() !== "" ? language : "text";
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), COPIED_RESET_MS);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div
      className={cn(
        "my-3 overflow-hidden rounded-sm border border-graphite-700 bg-graphite-950",
        className,
      )}
    >
      <div className="flex items-center gap-2 border-b border-graphite-700 bg-graphite-900 px-3 py-1.5">
        <span className="mono text-xs uppercase tracking-[0.1em] text-ivory-500">{label}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="ml-auto inline-flex h-7 items-center gap-1.5 rounded-xs border border-graphite-600 bg-graphite-800 px-2 text-xs font-medium text-ivory-300 transition-colors hover:border-graphite-500 hover:text-ivory-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brass-400"
        >
          {copied ? (
            <Check aria-hidden="true" className="h-3.5 w-3.5 text-sage-300" />
          ) : (
            <Copy aria-hidden="true" className="h-3.5 w-3.5" />
          )}
          <span aria-live="polite">{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre className="scroll-area max-h-[28rem] overflow-auto px-3 py-2.5 text-sm leading-relaxed">
        <code className={cn("mono whitespace-pre", language ? `language-${language}` : undefined)}>
          {children ?? code}
        </code>
      </pre>
    </div>
  );
}
