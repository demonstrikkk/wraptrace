import { useId, useState } from "react";
import { cn } from "../../lib/utils";

/**
 * Index at which `text` should be cut so the preview shows at most `maxChars`
 * characters and at most `maxLines` lines. Returns `null` when the text fits.
 */
export function collapsePoint(
  text: string,
  maxChars: number,
  maxLines?: number,
): number | null {
  let cut = text.length > maxChars ? maxChars : null;
  if (maxLines !== undefined && maxLines > 0) {
    let newlines = 0;
    for (let index = 0; index < text.length; index += 1) {
      if (text[index] !== "\n") continue;
      newlines += 1;
      if (newlines === maxLines) {
        // Only a cut if there is content after this newline.
        if (text.slice(index + 1).trim().length > 0) {
          cut = cut === null ? index : Math.min(cut, index);
        }
        break;
      }
    }
  }
  return cut;
}

/** Shows long text clamped to a few lines with a Show more / Show less toggle. */
export function CollapsibleText({
  text,
  maxChars = 600,
  maxLines,
  className,
  mono = false,
}: {
  text: string;
  maxChars?: number;
  /** Also collapse when the text has more than this many lines. */
  maxLines?: number;
  className?: string;
  mono?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const contentId = useId();
  const cut = collapsePoint(text, maxChars, maxLines);
  const isLong = cut !== null;
  const shown = !isLong || expanded ? text : `${text.slice(0, cut).trimEnd()}…`;

  return (
    <div className="min-w-0">
      <p
        id={contentId}
        className={cn(
          "whitespace-pre-wrap break-words",
          mono && "font-mono",
          isLong && expanded && "scroll-area max-h-96 overflow-auto pr-2",
          className,
        )}
      >
        {shown}
      </p>
      {isLong ? (
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
          aria-controls={contentId}
          className="mt-1.5 text-[11px] text-brass-200 hover:text-brass-100 focus-ring"
        >
          {expanded ? "Show less" : `Show more (${text.length.toLocaleString()} characters)`}
        </button>
      ) : null}
    </div>
  );
}
