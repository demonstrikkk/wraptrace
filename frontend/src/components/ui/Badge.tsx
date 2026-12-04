import type { ReactNode } from "react";
import { cn, classNamesForTone, type Tone } from "../../lib/utils";

export interface BadgeProps {
  children: ReactNode;
  tone?: Tone;
  className?: string;
  mono?: boolean;
  dot?: boolean;
  title?: string;
}

export function Badge({ children, tone = "neutral", className, mono, dot, title }: BadgeProps) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-xs border px-1.5 py-0.5 text-2xs font-medium uppercase tracking-[0.08em]",
        classNamesForTone(tone),
        mono && "mono normal-case tracking-normal",
        className,
      )}
    >
      {dot ? <span className="h-1.5 w-1.5 rounded-full bg-current opacity-80" /> : null}
      {children}
    </span>
  );
}
