import { cn } from "../../lib/utils";

export interface TabItem<T extends string> {
  value: T;
  label: string;
  count?: number;
}

export function Tabs<T extends string>({
  items,
  value,
  onChange,
  className,
  ariaLabel,
}: {
  items: ReadonlyArray<TabItem<T>>;
  value: T;
  onChange: (value: T) => void;
  className?: string;
  ariaLabel?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        "flex items-center gap-1 overflow-x-auto rounded-sm border border-graphite-700/70 bg-graphite-925/60 p-1 no-scrollbar",
        className,
      )}
    >
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={item.value}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(item.value)}
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 rounded-xs px-2.5 py-1.5 text-xs font-medium transition-colors",
              active
                ? "bg-graphite-750 text-brass-100 shadow-[inset_0_0_0_1px_rgba(197,154,63,0.22)]"
                : "text-ivory-500 hover:bg-graphite-850 hover:text-ivory-200",
            )}
          >
            {item.label}
            {typeof item.count === "number" ? (
              <span className="mono text-2xs text-ivory-600">{item.count}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
