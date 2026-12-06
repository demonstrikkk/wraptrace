import type { MouseEvent } from "react";

/** Skip link that moves focus to the main content region (Req 19.7). */
export function SkipLink({ targetId = "main" }: { targetId?: string }) {
  const onClick = (event: MouseEvent<HTMLAnchorElement>) => {
    const target = document.getElementById(targetId);
    if (!target) return;
    event.preventDefault();
    target.focus();
    target.scrollIntoView?.({ block: "start" });
  };

  return (
    <a
      href={`#${targetId}`}
      onClick={onClick}
      className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-sm focus:border focus:border-brass-300 focus:bg-graphite-900 focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:text-ivory-100 focus-ring"
    >
      Skip to main content
    </a>
  );
}
