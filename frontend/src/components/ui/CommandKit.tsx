import { motion, useReducedMotion, type HTMLMotionProps } from "framer-motion";
import type { HTMLAttributes, PointerEvent, ReactNode } from "react";
import { cn, type Tone } from "../../lib/utils";

const EASE = [0.16, 1, 0.3, 1] as const;

const TONE_TEXT: Record<Tone, string> = {
  brass: "text-brass-200",
  sage: "text-sage-200",
  rust: "text-rust-200",
  steel: "text-steel-200",
  neutral: "text-ivory-300",
};

const TONE_FILL: Record<Tone, string> = {
  brass: "bg-brass-400/80",
  sage: "bg-sage-400/80",
  rust: "bg-rust-400/80",
  steel: "bg-steel-400/80",
  neutral: "bg-ivory-500/70",
};

export function Reveal({
  children,
  className,
  delay = 0,
  ...props
}: HTMLMotionProps<"div"> & { delay?: number }) {
  const reduceMotion = useReducedMotion();
  return (
    <motion.div
      initial={reduceMotion ? false : { opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.48, delay, ease: EASE }}
      className={className}
      {...props}
    >
      {children}
    </motion.div>
  );
}

export function SpotlightCard({
  className,
  children,
  onPointerMove,
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  function handlePointerMove(event: PointerEvent<HTMLDivElement>) {
    onPointerMove?.(event);
    const rect = event.currentTarget.getBoundingClientRect();
    event.currentTarget.style.setProperty("--spot-x", `${event.clientX - rect.left}px`);
    event.currentTarget.style.setProperty("--spot-y", `${event.clientY - rect.top}px`);
  }

  return (
    <div className={cn("spotlight-card", className)} onPointerMove={handlePointerMove} {...props}>
      {children}
    </div>
  );
}

export function AnimatedMeter({
  value,
  max = 100,
  tone = "brass",
  className,
  delay = 0.08,
}: {
  value: number;
  max?: number;
  tone?: Tone;
  className?: string;
  delay?: number;
}) {
  const reduceMotion = useReducedMotion();
  const percent = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;

  return (
    <span
      className={cn("block h-1 overflow-hidden rounded-full bg-graphite-700/90", className)}
      aria-hidden="true"
    >
      <motion.span
        className={cn("block h-full rounded-full", TONE_FILL[tone])}
        initial={reduceMotion ? false : { width: 0 }}
        animate={{ width: `${percent}%` }}
        transition={{ duration: 0.8, delay, ease: EASE }}
      />
    </span>
  );
}

export function MeterRow({
  label,
  value,
  max = 100,
  tone = "brass",
  detail,
  className,
}: {
  label: ReactNode;
  value: number;
  max?: number;
  tone?: Tone;
  detail?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[11px] text-ivory-400">{label}</span>
        <span className="mono text-[10px] text-ivory-500">{detail ?? value}</span>
      </div>
      <AnimatedMeter value={value} max={max} tone={tone} className="mt-1.5" />
    </div>
  );
}

export function CommandStat({
  label,
  value,
  detail,
  icon,
  tone = "steel",
  meter,
  meterMax = 100,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  detail?: ReactNode;
  icon?: ReactNode;
  tone?: Tone;
  meter?: number;
  meterMax?: number;
  className?: string;
}) {
  return (
    <SpotlightCard
      className={cn(
        "panel command-stat relative overflow-hidden px-4 py-4",
        className,
      )}
    >
      <div className="relative flex items-start justify-between gap-2">
        <span className="label-caps">{label}</span>
        {icon ? <span className={cn("shrink-0", TONE_TEXT[tone])}>{icon}</span> : null}
      </div>
      <div className="relative mt-3 flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className="mono text-3xl font-semibold leading-none tracking-tight text-ivory-50">
          {value}
        </span>
        {detail ? <span className="text-[11px] text-ivory-600">{detail}</span> : null}
      </div>
      {typeof meter === "number" ? (
        <AnimatedMeter value={meter} max={meterMax} tone={tone} className="relative mt-3" />
      ) : null}
    </SpotlightCard>
  );
}

export function CommandPage({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("command-page relative space-y-6", className)}>
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-72 bg-[radial-gradient(680px_240px_at_28%_0%,rgba(197,154,63,0.055),transparent_70%),radial-gradient(520px_220px_at_82%_0%,rgba(107,152,118,0.04),transparent_72%)]"
      />
      <div className="relative space-y-6">{children}</div>
    </div>
  );
}
