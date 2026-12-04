import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "../../lib/utils";

export function Panel({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("panel", className)} {...props} />;
}

export function PanelFlat({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("panel-flat", className)} {...props} />;
}

export interface PanelHeaderProps {
  title: ReactNode;
  eyebrow?: ReactNode;
  description?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
  className?: string;
}

export function PanelHeader({
  title,
  eyebrow,
  description,
  icon,
  actions,
  className,
}: PanelHeaderProps) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-start justify-between gap-3 border-b border-graphite-700/70 px-4 py-3",
        className,
      )}
    >
      <div className="flex min-w-0 items-start gap-3">
        {icon ? (
          <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border border-graphite-600 bg-graphite-850 text-ivory-400">
            {icon}
          </span>
        ) : null}
        <div className="min-w-0">
          {eyebrow ? <div className="label-caps mb-1">{eyebrow}</div> : null}
          <h2 className="text-sm font-semibold tracking-tight text-ivory-100">{title}</h2>
          {description ? (
            <p className="mt-1 max-w-prose text-xs leading-relaxed text-ivory-500">
              {description}
            </p>
          ) : null}
        </div>
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function SectionHeading({
  title,
  description,
  actions,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-start justify-between gap-3", className)}>
      <div>
        <h2 className="text-base font-semibold tracking-tight text-ivory-100">{title}</h2>
        {description ? (
          <p className="mt-1 text-xs leading-relaxed text-ivory-500">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-3 px-6 py-12 text-center",
        className,
      )}
    >
      {icon ? (
        <span className="flex h-10 w-10 items-center justify-center rounded-md border border-graphite-700 bg-graphite-850 text-ivory-500">
          {icon}
        </span>
      ) : null}
      <div>
        <p className="text-sm font-medium text-ivory-200">{title}</p>
        {description ? (
          <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-ivory-500">
            {description}
          </p>
        ) : null}
      </div>
      {action}
    </div>
  );
}
