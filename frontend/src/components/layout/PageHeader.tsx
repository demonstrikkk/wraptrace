import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "../../lib/utils";
import { Reveal } from "../ui/CommandKit";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  backTo,
  backLabel,
  meta,
  className,
}: {
  eyebrow?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  backTo?: string;
  backLabel?: string;
  meta?: ReactNode;
  className?: string;
}) {
  return (
    <Reveal className={cn("relative", className)}>
      {backTo ? (
        <Link
          to={backTo}
          className="mb-4 inline-flex items-center gap-1.5 text-2xs font-medium uppercase tracking-[0.12em] text-ivory-500 transition-colors hover:text-brass-200"
        >
          <ArrowLeft className="h-3 w-3" />
          {backLabel ?? "Back"}
        </Link>
      ) : null}

      <div className="flex flex-wrap items-end justify-between gap-5">
        <div className="min-w-0 max-w-4xl">
          {eyebrow ? (
            <div className="mb-2.5 flex items-center gap-3">
              <div className="command-eyebrow">{eyebrow}</div>
              <span className="h-px min-w-8 flex-1 bg-gradient-to-r from-brass-500/25 to-transparent" />
            </div>
          ) : null}
          <h1 className="text-balance text-2xl font-semibold leading-[1.08] tracking-[-0.035em] text-ivory-50 sm:text-[1.8rem] lg:text-[2.15rem]">
            {title}
          </h1>
          {description ? (
            <p className="mt-2.5 max-w-3xl text-sm leading-relaxed text-ivory-500">
              {description}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>

      {meta ? (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-graphite-700/50 pt-3">
          {meta}
        </div>
      ) : null}
    </Reveal>
  );
}
