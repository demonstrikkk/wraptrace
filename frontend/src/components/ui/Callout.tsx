import type { ReactNode } from "react";
import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import { cn } from "../../lib/utils";

export type CalloutTone = "info" | "success" | "warning" | "danger";

const TONE_CLASSES: Record<CalloutTone, string> = {
  info: "border-steel-400/30 bg-steel-400/10 text-steel-100",
  success: "border-sage-500/30 bg-sage-500/10 text-sage-100",
  warning: "border-brass-500/35 bg-brass-500/10 text-brass-100",
  danger: "border-rust-400/35 bg-rust-500/10 text-rust-100",
};

const ICONS: Record<CalloutTone, ReactNode> = {
  info: <Info className="h-4 w-4" />,
  success: <CheckCircle2 className="h-4 w-4" />,
  warning: <AlertTriangle className="h-4 w-4" />,
  danger: <XCircle className="h-4 w-4" />,
};

export function Callout({
  tone = "info",
  title,
  children,
  className,
  actions,
}: {
  tone?: CalloutTone;
  title?: ReactNode;
  children?: ReactNode;
  className?: string;
  actions?: ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-sm border px-3.5 py-3 text-xs leading-relaxed",
        TONE_CLASSES[tone],
        className,
      )}
    >
      <span className="mt-0.5 shrink-0">{ICONS[tone]}</span>
      <div className="min-w-0 flex-1">
        {title ? <div className="mb-0.5 font-semibold">{title}</div> : null}
        {children ? <div className="opacity-90">{children}</div> : null}
      </div>
      {actions ? <div className="shrink-0">{actions}</div> : null}
    </div>
  );
}
