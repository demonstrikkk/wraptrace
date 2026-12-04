import {
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from "framer-motion";
import {
  Activity,
  ArrowRight,
  Code2,
  Gauge,
  GitBranch,
  History,
  Layers3,
  MessageSquare,
  ScanSearch,
  ShieldCheck,
  Terminal,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { cn } from "../../lib/utils";

interface Stage {
  label: string;
  short: string;
  detail: string;
  icon: LucideIcon;
}

const stages: Stage[] = [
  {
    label: "Signal intake",
    short: "Intake",
    detail: "Incident text, run context and repository location",
    icon: Activity,
  },
  {
    label: "Evidence + SIE",
    short: "SIE",
    detail: "Extract, classify, embed and link the evidence",
    icon: Layers3,
  },
  {
    label: "Specialist debate",
    short: "Debate",
    detail: "Hypotheses tested across logs, source and history",
    icon: MessageSquare,
  },
  {
    label: "Isolated repair",
    short: "Repair",
    detail: "A minimal candidate diff in a disposable worktree",
    icon: GitBranch,
  },
  {
    label: "Verified decision",
    short: "Verify",
    detail: "Independent gates, then a human approval boundary",
    icon: ShieldCheck,
  },
];

const evidenceNodes: { label: string; icon: LucideIcon; className: string }[] = [
  { label: "logs", icon: Terminal, className: "wt-node-1" },
  { label: "metrics", icon: Gauge, className: "wt-node-2" },
  { label: "source", icon: Code2, className: "wt-node-3" },
  { label: "history", icon: History, className: "wt-node-4" },
  { label: "profilers", icon: ScanSearch, className: "wt-node-5" },
];

function StageCard({
  stage,
  index,
  active,
  onActivate,
  className,
}: {
  stage: Stage;
  index: number;
  active: boolean;
  onActivate: () => void;
  className?: string;
}) {
  const Icon = stage.icon;
  return (
    <button
      type="button"
      onMouseEnter={onActivate}
      onFocus={onActivate}
      onClick={onActivate}
      className={cn("wt-stage-card", active && "is-active", className)}
    >
      <span className="wt-stage-index">{String(index + 1).padStart(2, "0")}</span>
      <span className="min-w-0">
        <span className="flex items-center gap-1.5 text-[11px] font-medium text-ivory-100">
          <Icon className="h-3 w-3 text-brass-300" />
          {stage.label}
        </span>
        <span className="mt-1 block text-[10px] leading-[1.45] text-ivory-500">
          {stage.detail}
        </span>
      </span>
    </button>
  );
}

export function WarpTraceHero() {
  const reduceMotion = useReducedMotion();
  const [active, setActive] = useState(2);
  const [expanded, setExpanded] = useState(false);

  const spotlightX = useMotionValue(0);
  const spotlightY = useMotionValue(0);
  const tiltX = useMotionValue(0.5);
  const tiltY = useMotionValue(0.5);

  const rotateX = useSpring(useTransform(tiltY, [0, 1], [5, -5]), {
    stiffness: 120,
    damping: 24,
  });
  const rotateY = useSpring(useTransform(tiltX, [0, 1], [-7, 7]), {
    stiffness: 120,
    damping: 24,
  });

  return (
    <section id="top" className="wt-landing-hero relative overflow-hidden">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(900px_520px_at_74%_22%,rgba(197,154,63,0.13),transparent_62%),radial-gradient(720px_420px_at_12%_0%,rgba(107,152,118,0.07),transparent_56%)]" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-brass-400/25 to-transparent" />

      <div className="relative mx-auto grid max-w-[1440px] items-center gap-16 px-5 pb-24 pt-32 sm:px-8 lg:grid-cols-[0.9fr_1.1fr] lg:gap-8 lg:px-12 lg:pb-32 lg:pt-40">
        <motion.div
          initial={reduceMotion ? false : { opacity: 0, y: 22 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.75, ease: [0.16, 1, 0.3, 1] }}
          className="relative z-10 max-w-[680px]"
        >
          <div className="inline-flex items-center gap-2 rounded-full border border-brass-500/30 bg-brass-500/[0.07] px-3 py-1.5 text-[10px] font-medium uppercase tracking-[0.16em] text-brass-200">
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brass-300 opacity-50" />
              <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-brass-300" />
            </span>
            Evidence-first ML reliability
          </div>

          <h1 className="mt-7 max-w-[13ch] text-balance text-[clamp(3.2rem,6.3vw,6.4rem)] font-medium leading-[0.92] tracking-[-0.065em] text-ivory-50">
            Debug ML failures{" "}
            <span className="bg-[linear-gradient(110deg,#f4e6c1_0%,#d7b05d_48%,#a97d2f_100%)] bg-clip-text text-transparent">
              with evidence,
            </span>{" "}
            not guesswork.
          </h1>

          <p className="mt-7 max-w-[570px] text-pretty text-[15px] leading-[1.75] text-ivory-400 sm:text-base">
            WarpTrace investigates training incidents across logs, metrics, source code and
            history. Specialist agents challenge the diagnosis, a minimal patch is isolated in a
            disposable worktree, and nothing ships without independent verification and human
            approval.
          </p>

          <div className="mt-9 flex flex-col gap-3 sm:flex-row">
            <Link
              to="/chat"
              className="group inline-flex h-11 items-center justify-center gap-2 rounded-sm border border-brass-400/60 bg-brass-300 px-5 text-sm font-medium text-graphite-950 shadow-brass transition-colors hover:bg-brass-200"
            >
              Open the console
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
            <a
              href="#workflow"
              className="inline-flex h-11 items-center justify-center gap-2 rounded-sm border border-graphite-600 bg-graphite-900/60 px-5 text-sm font-medium text-ivory-200 transition-colors hover:border-brass-500/40 hover:text-brass-100"
            >
              Walk the workflow
            </a>
          </div>

          <div className="mt-10 grid max-w-[590px] gap-3 border-t border-graphite-700/70 pt-6 sm:grid-cols-3">
            {["Evidence ledger", "Human approval gate", "Isolated patch worktree"].map((item) => (
              <div key={item} className="flex items-start gap-2 text-[11px] leading-[1.45] text-ivory-400">
                <ShieldCheck className="mt-px h-3.5 w-3.5 shrink-0 text-sage-300" />
                {item}
              </div>
            ))}
          </div>

          <p className="mt-5 max-w-[560px] text-[10px] leading-[1.6] text-ivory-600">
            The CPU workflow is validated. GPU, CUDA and Nsight paths remain explicitly
            fixture-gated or live-tool-gated until their evidence is available.
          </p>
        </motion.div>

        <motion.div
          initial={reduceMotion ? false : { opacity: 0, scale: 0.96, y: 18 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          transition={{ duration: 0.9, delay: 0.12, ease: [0.16, 1, 0.3, 1] }}
          className="relative z-10"
        >
          <div
            className="wt-core-scene"
            onPointerMove={(event) => {
              if (reduceMotion) return;
              const rect = event.currentTarget.getBoundingClientRect();
              const x = (event.clientX - rect.left) / rect.width;
              const y = (event.clientY - rect.top) / rect.height;
              spotlightX.set((x - 0.5) * rect.width);
              spotlightY.set((y - 0.5) * rect.height);
              tiltX.set(x);
              tiltY.set(y);
            }}
            onPointerLeave={() => {
              spotlightX.set(0);
              spotlightY.set(0);
              tiltX.set(0.5);
              tiltY.set(0.5);
              setExpanded(false);
            }}
          >
            <div className="wt-floor" aria-hidden="true" />
            <motion.div
              className="pointer-events-none absolute left-1/2 top-1/2 z-0 -ml-[210px] -mt-[210px] h-[420px] w-[420px] rounded-full bg-[radial-gradient(circle,rgba(215,176,93,0.16),transparent_68%)]"
              style={{ x: spotlightX, y: spotlightY }}
              aria-hidden="true"
            />

            <div className="wt-core-meta">
              <span className="flex items-center gap-1.5">
                <span className="h-1.5 w-1.5 rounded-full bg-sage-300 shadow-[0_0_9px_rgba(143,181,152,0.8)]" />
                Evidence core
              </span>
              <span className="wt-core-hint">{expanded ? "layers separated" : "hover to separate"}</span>
            </div>

            <div className="wt-orbit wt-orbit-outer" aria-hidden="true" />
            <div className="wt-orbit wt-orbit-inner" aria-hidden="true" />

            <div className="wt-evidence-nodes" aria-hidden="true">
              {evidenceNodes.map((node) => {
                const Icon = node.icon;
                return (
                  <span key={node.label} className={cn("wt-node", node.className)}>
                    <Icon className="h-3 w-3" />
                    {node.label}
                  </span>
                );
              })}
            </div>

            <motion.div
              className="wt-core-tilt"
              style={reduceMotion ? undefined : { rotateX, rotateY }}
            >
              <button
                type="button"
                className="wt-core-stack"
                onClick={() => setExpanded((value) => !value)}
                onMouseEnter={() => setExpanded(true)}
                aria-label="Separate the WarpTrace evidence layers"
                aria-expanded={expanded}
              >
                {stages.map((stage, index) => {
                  const Icon = stage.icon;
                  const z = expanded ? 32 + index * 38 : index * 11;
                  return (
                    <span
                      key={stage.label}
                      className={cn("wt-plate", active === index && "is-active")}
                      style={{
                        zIndex: stages.length - index,
                        transform: `translateZ(${z}px)`,
                      }}
                      onMouseEnter={() => setActive(index)}
                    >
                      <span className="wt-plate-sheen" />
                      <span className="wt-plate-body">
                        <span className="wt-plate-index">{String(index + 1).padStart(2, "0")}</span>
                        <Icon className="h-5 w-5 text-brass-200" />
                        <span className="wt-plate-label">{stage.short}</span>
                      </span>
                    </span>
                  );
                })}
                <span className="wt-core-seam" aria-hidden="true" />
              </button>
            </motion.div>

            <div className="wt-stage-map">
              {stages.map((stage, index) => (
                <StageCard
                  key={stage.label}
                  stage={stage}
                  index={index}
                  active={active === index}
                  onActivate={() => {
                    setActive(index);
                    setExpanded(true);
                  }}
                  className={`wt-stage-${index}`}
                />
              ))}
            </div>

            <div className="wt-core-caption">
              <span className="mono text-[9px] uppercase tracking-[0.2em] text-ivory-600">
                Investigate · Diagnose · Repair · Verify
              </span>
            </div>
          </div>

          <div className="wt-stage-grid mt-7 grid grid-cols-2 gap-2 md:grid-cols-3">
            {stages.map((stage, index) => (
              <StageCard
                key={stage.label}
                stage={stage}
                index={index}
                active={active === index}
                onActivate={() => setActive(index)}
              />
            ))}
          </div>
        </motion.div>
      </div>

      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-32 bg-gradient-to-t from-graphite-950 to-transparent" />
    </section>
  );
}

export default WarpTraceHero;
