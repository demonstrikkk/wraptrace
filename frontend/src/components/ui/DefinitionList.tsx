import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

export interface DefinitionItem {
  term: ReactNode;
  value: ReactNode;
  mono?: boolean;
  className?: string;
}

export function DefinitionList({
  items,
  columns = 1,
  className,
}: {
  items: DefinitionItem[];
  columns?: 1 | 2 | 3;
  className?: string;
}) {
  return (
    <dl
      className={cn(
        "grid gap-x-6 gap-y-3",
        columns === 2 && "sm:grid-cols-2",
        columns === 3 && "sm:grid-cols-2 lg:grid-cols-3",
        className,
      )}
    >
      {items.map((item, index) => (
        <div key={index} className={cn("min-w-0", item.className)}>
          <dt className="text-2xs uppercase tracking-[0.12em] text-ivory-600">{item.term}</dt>
          <dd
            className={cn(
              "mt-1 break-words text-xs leading-relaxed text-ivory-200",
              item.mono && "mono text-[12px]",
            )}
          >
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
