import { ArrowRight, ChevronLeft, ChevronRight } from "lucide-react";
import { useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { cn } from "../../lib/utils";

export interface DealCard {
  stage: string;
  title: string;
  kicker: string;
  body: string;
  footer: string;
  tone?: "brass" | "sage" | "steel" | "rust";
}

interface CardDealProps {
  cards: DealCard[];
  className?: string;
}

const stackTargets = [
  { x: 15, y: 28, rotate: -9, scale: 0.58 },
  { x: 84, y: 24, rotate: 8, scale: 0.56 },
  { x: 12, y: 67, rotate: -6, scale: 0.54 },
  { x: 87, y: 66, rotate: 7, scale: 0.57 },
  { x: 30, y: 82, rotate: -4, scale: 0.48 },
  { x: 70, y: 82, rotate: 5, scale: 0.48 },
];

const toneStyles: Record<NonNullable<DealCard["tone"]>, { bg: string; edge: string; ink: string }> = {
  brass: {
    bg: "linear-gradient(158deg, #2a241a 0%, #171511 56%, #0e0f10 100%)",
    edge: "rgba(215,176,93,0.42)",
    ink: "#f4e6c1",
  },
  sage: {
    bg: "linear-gradient(158deg, #1b2620 0%, #131a16 56%, #0d0f0e 100%)",
    edge: "rgba(143,181,152,0.36)",
    ink: "#d9e8dc",
  },
  steel: {
    bg: "linear-gradient(158deg, #1b2229 0%, #12171c 56%, #0c0e10 100%)",
    edge: "rgba(135,153,170,0.34)",
    ink: "#d6e0e8",
  },
  rust: {
    bg: "linear-gradient(158deg, #2a1c18 0%, #191311 56%, #0f0d0c 100%)",
    edge: "rgba(213,128,111,0.36)",
    ink: "#f4d5cf",
  },
};

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function lerp(from: number, to: number, amount: number): number {
  return from + (to - from) * amount;
}

function easeOutCubic(value: number): number {
  return 1 - Math.pow(1 - value, 3);
}

interface CardPose {
  x: number;
  y: number;
  rotate: number;
  scale: number;
  opacity: number;
  zIndex: number;
}

function poseFor(index: number, position: number, compact: boolean): CardPose {
  const target = stackTargets[index] ?? stackTargets[stackTargets.length - 1]!;
  const center = Math.round(position);

  if (index === center) {
    const offset = position - index;
    return {
      x: 50,
      y: 50 + offset * 1.2,
      rotate: -1.8 + offset * 2.4,
      scale: 1 - Math.abs(offset) * 0.04,
      opacity: 1,
      zIndex: 30,
    };
  }

  if (index < center) {
    const amount = easeOutCubic(clamp((position - index - 0.5) * 2, 0, 1));
    const targetX = compact ? 50 : target.x;
    const targetY = compact ? 53 : target.y;
    const targetRotate = compact ? -2 + index * 1.2 : target.rotate;
    const targetScale = compact ? 0.82 : target.scale;

    return {
      x: lerp(50, targetX, amount),
      y: lerp(50, targetY, amount),
      rotate: lerp(-1.8, targetRotate, amount),
      scale: lerp(1, targetScale, amount),
      opacity: compact ? lerp(0.86, 0.12, amount) : 0.9,
      zIndex: Math.max(1, 30 - (center - index) * 6),
    };
  }

  const distance = index - position;
  return {
    x: 50,
    y: 50 + distance * 2.2,
    rotate: -1.8 + distance * 2.4,
    scale: Math.max(0.76, 1 - distance * 0.04),
    opacity: distance > 3.4 ? 0 : 1,
    zIndex: Math.max(1, 30 - (index - center) * 6),
  };
}

function applyPose(element: HTMLDivElement, pose: CardPose, width: number, height: number) {
  const x = ((pose.x - 50) / 100) * width;
  const y = ((pose.y - 50) / 100) * height;
  element.style.transform = `translate(-50%, -50%) translate3d(${x.toFixed(2)}px, ${y.toFixed(
    2,
  )}px, 0) rotate(${pose.rotate.toFixed(2)}deg) scale(${pose.scale.toFixed(3)})`;
  element.style.opacity = String(pose.opacity);
  element.style.zIndex = String(pose.zIndex);
}

function CardFace({ card, index }: { card: DealCard; index: number }) {
  const tone = card.tone ?? "brass";
  const palette = toneStyles[tone];
  return (
    <div
      className="wt-deal-card-surface"
      style={
        {
          "--deal-bg": palette.bg,
          "--deal-edge": palette.edge,
          "--deal-ink": palette.ink,
        } as CSSProperties
      }
    >
      <div className="flex items-center justify-between">
        <span className="mono text-[9px] uppercase tracking-[0.2em] text-ivory-600">
          {card.stage}
        </span>
        <span
          className={cn(
            "h-1.5 w-1.5 rounded-full",
            tone === "brass" && "bg-brass-300",
            tone === "sage" && "bg-sage-300",
            tone === "steel" && "bg-steel-300",
            tone === "rust" && "bg-rust-300",
          )}
        />
      </div>

      <div className="mt-auto">
        <span className="text-[10px] font-medium uppercase tracking-[0.16em] text-ivory-600">
          {card.kicker}
        </span>
        <h3 className="mt-2 text-[clamp(1.5rem,2.4vw,2.15rem)] font-medium leading-[1.02] tracking-[-0.045em] text-[var(--deal-ink)]">
          {card.title}
        </h3>
        <p className="mt-3 text-[12px] leading-[1.65] text-ivory-400">{card.body}</p>
      </div>

      <div className="mt-6 flex items-center justify-between gap-3 border-t border-white/[0.07] pt-4">
        <span className="text-[10px] leading-[1.4] text-ivory-500">{card.footer}</span>
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-white/[0.09] text-ivory-500">
          <ArrowRight className="h-3 w-3" />
        </span>
      </div>

      <span className="wt-deal-index" aria-hidden="true">
        {String(index + 1).padStart(2, "0")}
      </span>
    </div>
  );
}

export function CardDeal({ cards, className }: CardDealProps) {
  const sectionRef = useRef<HTMLDivElement | null>(null);
  const layerRef = useRef<HTMLDivElement | null>(null);
  const cardRefs = useRef<Array<HTMLDivElement | null>>([]);
  const progressRef = useRef<HTMLDivElement | null>(null);
  const frameRef = useRef<number | null>(null);
  const activeRef = useRef(0);
  const [activeIndex, setActiveIndex] = useState(0);

  const maxIndex = Math.max(0, cards.length - 1);

  useLayoutEffect(() => {
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

    const update = () => {
      const section = sectionRef.current;
      const layer = layerRef.current;
      if (!section || !layer || cards.length === 0) return;

      const rect = section.getBoundingClientRect();
      if (rect.bottom < -160 || rect.top > window.innerHeight + 160) return;

      const travel = Math.max(1, rect.height - window.innerHeight);
      const progress = clamp(-rect.top / travel, 0, 1);
      const position = reducedMotion.matches
        ? Math.round(progress * maxIndex)
        : progress * maxIndex;
      const compact = window.innerWidth < 768;
      const width = layer.clientWidth;
      const height = layer.clientHeight;

      cardRefs.current.forEach((element, index) => {
        if (!element) return;
        applyPose(element, poseFor(index, position, compact), width, height);
      });

      if (progressRef.current) {
        progressRef.current.style.transform = `scaleX(${Math.max(0.02, progress)})`;
      }

      const nextActive = Math.min(maxIndex, Math.round(position));
      if (nextActive !== activeRef.current) {
        activeRef.current = nextActive;
        setActiveIndex(nextActive);
      }
    };

    const schedule = () => {
      if (frameRef.current !== null) return;
      frameRef.current = window.requestAnimationFrame(() => {
        frameRef.current = null;
        update();
      });
    };

    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      if (frameRef.current !== null) {
        window.cancelAnimationFrame(frameRef.current);
        frameRef.current = null;
      }
    };
  }, [cards.length, maxIndex]);

  const goToStage = (index: number) => {
    const section = sectionRef.current;
    if (!section) return;

    const clamped = clamp(index, 0, maxIndex);
    const rect = section.getBoundingClientRect();
    const travel = Math.max(1, section.offsetHeight - window.innerHeight);
    const top = window.scrollY + rect.top + (clamped / Math.max(1, maxIndex)) * travel;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    setActiveIndex(clamped);
    window.scrollTo({ top, behavior: reduceMotion ? "auto" : "smooth" });
  };

  return (
    <div
      ref={sectionRef}
      className={cn("relative", className)}
      style={{ height: `${Math.max(280, cards.length * 64)}vh` }}
      role="region"
      aria-label="Operation Trace workflow"
    >
      <div className="sticky top-0 flex h-[100svh] flex-col overflow-hidden border-y border-graphite-800/80 bg-[#0a0b0d]">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(800px_500px_at_50%_40%,rgba(197,154,63,0.1),transparent_70%)]" />
        <div className="pointer-events-none absolute inset-0 grid-bg opacity-40" />

        <div className="relative z-10 flex items-center justify-between gap-4 px-5 pt-20 sm:px-8 lg:px-12">
          <div>
            <div className="mono text-[9px] uppercase tracking-[0.2em] text-brass-300">
              The operating trace
            </div>
            <p className="mt-1 text-[11px] text-ivory-600">
              Scroll or use the stage controls to advance the incident.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <div className="mono hidden text-[10px] uppercase tracking-[0.18em] text-ivory-600 sm:block">
              {String(Math.min(cards.length, activeIndex + 1)).padStart(2, "0")} /{" "}
              {String(cards.length).padStart(2, "0")}
            </div>
            <button
              type="button"
              onClick={() => goToStage(activeIndex - 1)}
              disabled={activeIndex === 0}
              className="inline-flex h-8 w-8 items-center justify-center rounded-sm border border-graphite-700 text-ivory-500 transition-colors hover:border-brass-500/40 hover:text-brass-200 disabled:pointer-events-none disabled:opacity-35"
              aria-label="Previous Operation Trace stage"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => goToStage(activeIndex + 1)}
              disabled={activeIndex === maxIndex}
              className="inline-flex h-8 w-8 items-center justify-center rounded-sm border border-graphite-700 text-ivory-500 transition-colors hover:border-brass-500/40 hover:text-brass-200 disabled:pointer-events-none disabled:opacity-35"
              aria-label="Next Operation Trace stage"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div ref={layerRef} className="relative z-10 flex-1">
          {cards.map((card, index) => (
            <div
              key={card.title}
              ref={(element) => {
                cardRefs.current[index] = element;
              }}
              className="wt-deal-card"
              aria-hidden="true"
            >
              <CardFace card={card} index={index} />
            </div>
          ))}
        </div>

        <div className="relative z-10 px-5 pb-7 sm:px-8 lg:px-12">
          <div className="mx-auto max-w-[900px]">
            <div
              className="grid grid-cols-3 gap-x-3 gap-y-2 sm:grid-cols-6"
              role="group"
              aria-label="Operation Trace stage selection"
            >
              {cards.map((card, index) => (
                <button
                  key={`${card.stage}-${card.title}`}
                  type="button"
                  onClick={() => goToStage(index)}
                  aria-current={index === activeIndex ? "step" : undefined}
                  className={cn(
                    "flex items-center gap-1.5 border-t pt-2 text-left text-[9px] uppercase tracking-[0.12em] transition-colors",
                    index <= activeIndex
                      ? "border-brass-400/50 text-brass-200"
                      : "border-graphite-700 text-ivory-600 hover:text-ivory-300",
                  )}
                >
                  <span className="mono">{String(index + 1).padStart(2, "0")}</span>
                  <span className="truncate">{card.stage}</span>
                </button>
              ))}
            </div>
            <div className="mt-4 h-px w-full overflow-hidden bg-graphite-800">
              <div
                ref={progressRef}
                className="h-full w-full origin-left bg-gradient-to-r from-brass-500 via-brass-300 to-brass-200"
                style={{ transform: "scaleX(0.02)" }}
              />
            </div>
          </div>
        </div>
      </div>

      <ol className="sr-only">
        {cards.map((card) => (
          <li key={`${card.stage}-${card.title}-sr`}>
            {card.stage}: {card.title}. {card.body} {card.footer}
          </li>
        ))}
      </ol>
    </div>
  );
}

export default CardDeal;
