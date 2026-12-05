import {
  ArrowRight,
  Command,
  Cpu,
  Gauge,
  Layers,
  Radio,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  Wrench,
} from "lucide-react";
import { motion } from "framer-motion";
import { useRef, useState } from "react";
import { cn } from "../../lib/utils";

const DEFAULT_SUGGESTIONS = [
  "Analyze vector_add_3D.cu using nsys/ncu and optimize 3D indexing bottlenecks vs 1D on an isolated copy",
  "Training throughput dropped after the latest config commit",
  "GPU utilization collapsed during checkpointing",
];

function Knob({
  label,
  value,
  accent = false,
}: {
  label: string;
  value: string;
  accent?: boolean;
}) {
  return (
    <div className="flex flex-col items-center gap-2">
      <div
        className={cn(
          "relative h-11 w-11 rounded-full border p-[3px]",
          accent
            ? "border-brass-400/40 bg-graphite-950 shadow-[0_0_18px_rgba(197,154,63,0.12)]"
            : "border-graphite-600 bg-graphite-950",
        )}
      >
        <div
          className={cn(
            "flex h-full w-full items-center justify-center rounded-full border border-white/[0.04]",
            accent
              ? "bg-[conic-gradient(from_210deg,#3a2c14,#a97d2f,#3a2c14,#191e24,#a97d2f,#3a2c14)]"
              : "bg-[conic-gradient(from_210deg,#11151a,#2b3440,#11151a,#1e242b,#333c46,#11151a)]",
          )}
        >
          <span className="h-3.5 w-[2px] rounded-full bg-ivory-100/80" />
        </div>
      </div>
      <div className="text-center">
        <div className="mono text-[9px] uppercase tracking-[0.18em] text-ivory-600">
          {label}
        </div>
        <div className="mt-0.5 text-[10px] font-medium text-ivory-300">{value}</div>
      </div>
    </div>
  );
}

function Toggle({ label, active }: { label: string; active: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 border-t border-graphite-700/60 py-2 first:border-t-0">
      <span className="text-[10px] uppercase tracking-[0.12em] text-ivory-500">{label}</span>
      <span
        className={cn(
          "relative h-3.5 w-7 rounded-full border transition-colors",
          active
            ? "border-brass-400/50 bg-brass-500/25"
            : "border-graphite-600 bg-graphite-950",
        )}
      >
        <span
          className={cn(
            "absolute top-1/2 h-2 w-2 -translate-y-1/2 rounded-full transition-all",
            active ? "left-3.5 bg-brass-200" : "left-1 bg-ivory-600",
          )}
        />
      </span>
    </div>
  );
}

export interface RetroAiChatProps {
  onSubmit: (prompt: string) => void;
  onOpenForm: (prompt?: string) => void;
  suggestions?: string[];
  disabled?: boolean;
  modeLabel?: string;
  approvalLabel?: string;
}

export function RetroAiChat({
  onSubmit,
  onOpenForm,
  suggestions = DEFAULT_SUGGESTIONS,
  disabled = false,
  modeLabel = "Local console",
  approvalLabel = "Approval gate enforced",
}: RetroAiChatProps) {
  const [prompt, setPrompt] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const trimmed = prompt.trim();

  function submit() {
    if (disabled || !trimmed) return;
    onSubmit(trimmed);
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: [0.2, 0.8, 0.2, 1] }}
      className="relative mx-auto w-full max-w-[920px]"
    >
      <div
        aria-hidden="true"
        className="absolute -inset-8 rounded-[2rem] bg-[radial-gradient(closest-side,rgba(197,154,63,0.12),transparent_72%)] blur-2xl"
      />
      <div className="relative overflow-hidden rounded-[1.4rem] border border-graphite-600/80 bg-[linear-gradient(145deg,#222932_0%,#11151a_24%,#0b0d10_58%,#181e25_100%)] p-[1px] shadow-[0_30px_90px_rgba(0,0,0,0.55),0_1px_0_rgba(255,255,255,0.06)_inset]">
        <div className="relative overflow-hidden rounded-[1.35rem] border border-black/50 bg-graphite-950/95">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 opacity-50 [background-image:linear-gradient(rgba(230,220,203,0.035)_1px,transparent_1px),linear-gradient(90deg,rgba(230,220,203,0.035)_1px,transparent_1px)] [background-size:38px_38px]"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-24 bg-gradient-to-b from-brass-500/[0.07] to-transparent"
          />

          <div className="relative border-b border-graphite-700/70 px-4 py-3 sm:px-6">
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full border border-rust-400/40 bg-rust-500/30" />
                <span className="h-2 w-2 rounded-full border border-brass-400/40 bg-brass-500/25" />
                <span className="h-2 w-2 rounded-full border border-sage-400/40 bg-sage-500/25" />
              </div>
              <div className="h-3 w-px bg-graphite-700" />
              <span className="mono text-[10px] uppercase tracking-[0.22em] text-ivory-500">
                WarpTrace field console
              </span>
              <span className="ml-auto inline-flex items-center gap-1.5 rounded-xs border border-sage-500/25 bg-sage-500/[0.07] px-2 py-1 text-[9px] font-medium uppercase tracking-[0.12em] text-sage-200">
                <span className="h-1 w-1 rounded-full bg-sage-300" />
                {disabled ? "Connecting" : "Ready"}
              </span>
            </div>
          </div>

          <div className="relative grid lg:grid-cols-[8.5rem_minmax(0,1fr)]">
            <aside className="hidden border-r border-graphite-700/60 bg-graphite-950/55 px-4 py-5 lg:flex lg:flex-col">
              <div className="space-y-5">
                <Knob label="Trace" value="Active" accent />
                <Knob label="Budget" value="Bounded" />
                <Knob label="Worktree" value="Isolated" />
              </div>
              <div className="mt-auto pt-6">
                <div className="space-y-1">
                  <Toggle label="Ledger" active />
                  <Toggle label="Approval" active />
                  <Toggle label="Live tools" active={false} />
                </div>
              </div>
            </aside>

            <div className="min-w-0 p-4 sm:p-6">
              <div className="mx-auto max-w-[680px]">
                <div className="flex items-center gap-2">
                  <span className="flex h-7 w-7 items-center justify-center rounded-sm border border-brass-500/35 bg-brass-500/10 text-brass-200">
                    <TerminalSquare className="h-3.5 w-3.5" />
                  </span>
                  <div className="mono text-[10px] uppercase tracking-[0.18em] text-brass-200/80">
                    Incident intake
                  </div>
                </div>

                <h1 className="mt-4 text-balance text-[clamp(1.65rem,3.8vw,2.6rem)] font-medium leading-[1.03] tracking-[-0.045em] text-ivory-50">
                  What should WarpTrace trace?
                </h1>
                <p className="mt-2 max-w-[56ch] text-[13px] leading-relaxed text-ivory-500">
                  Describe the symptom, time window and any suspected change. WarpTrace will
                  investigate with specialist agents, preserve the evidence and stop at a human
                  approval gate before promotion.
                </p>

                <div className="relative mt-5 rounded-md border border-graphite-600/80 bg-graphite-950/80 p-3 shadow-[0_1px_0_rgba(255,255,255,0.03)_inset] focus-within:border-brass-500/45">
                  <textarea
                    ref={textareaRef}
                    value={prompt}
                    onChange={(event) => setPrompt(event.target.value)}
                    onKeyDown={(event) => {
                      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                        event.preventDefault();
                        submit();
                      }
                    }}
                    rows={4}
                    disabled={disabled}
                    placeholder={
                      disabled
                        ? "Connecting to the backend before accepting an incident..."
                        : "Example: Training throughput fell from 5,500 to 2,575 samples/sec after commit 8ff9d9. GPU utilization stayed near 30%..."
                    }
                    className="min-h-28 w-full resize-none bg-transparent px-1 py-0.5 text-sm leading-relaxed text-ivory-100 placeholder:text-ivory-600 focus:outline-none disabled:cursor-not-allowed disabled:opacity-55"
                    aria-label="Describe the incident to investigate"
                  />
                  <div className="flex flex-wrap items-center gap-2 border-t border-graphite-700/60 px-1 pt-2.5">
                    <span className="inline-flex items-center gap-1 text-[9px] uppercase tracking-[0.1em] text-ivory-600">
                      <Command className="h-2.5 w-2.5" />
                      Ctrl + Enter
                    </span>
                    <span className="text-ivory-700">/</span>
                    <span className="text-[10px] text-ivory-600">
                      Opens the full form before anything runs
                    </span>
                    <button
                      type="button"
                      onClick={() => onOpenForm(trimmed)}
                      disabled={disabled}
                      className="ml-auto inline-flex h-7 items-center gap-1.5 rounded-xs border border-graphite-600 px-2 text-[10px] font-medium text-ivory-300 transition-colors hover:border-brass-500/40 hover:text-brass-100 disabled:opacity-45"
                    >
                      Full form
                      <ArrowRight className="h-3 w-3" />
                    </button>
                  </div>
                </div>

                <div className="mt-4">
                  <div className="mono text-[9px] uppercase tracking-[0.16em] text-ivory-600">
                    Try a signal
                  </div>
                  <div className="mt-2 grid gap-1.5 sm:grid-cols-3">
                    {suggestions.map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        disabled={disabled}
                        onClick={() => {
                          setPrompt(suggestion);
                          textareaRef.current?.focus();
                        }}
                        className="group rounded-sm border border-graphite-700/70 bg-graphite-925/60 px-2.5 py-2 text-left text-[10px] leading-snug text-ivory-400 transition-colors hover:border-brass-500/30 hover:bg-brass-500/[0.05] hover:text-ivory-200 disabled:opacity-45"
                      >
                        <Sparkles className="mb-1 h-3 w-3 text-ivory-600 transition-colors group-hover:text-brass-300" />
                        {suggestion}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="mt-5 flex flex-wrap items-center gap-2">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[9px] uppercase tracking-[0.1em] text-ivory-600">
                    <span className="inline-flex items-center gap-1">
                      <Radio className="h-2.5 w-2.5 text-sage-300" />
                      {modeLabel}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <ShieldCheck className="h-2.5 w-2.5 text-brass-300" />
                      {approvalLabel}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={submit}
                    disabled={disabled || !trimmed}
                    className="ml-auto inline-flex h-10 items-center gap-2 rounded-sm border border-brass-400/60 bg-brass-300 px-4 text-sm font-medium text-graphite-950 shadow-brass transition-colors hover:bg-brass-200 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Continue to intake
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div className="relative flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-graphite-700/60 bg-graphite-950/70 px-4 py-2.5 text-[9px] uppercase tracking-[0.12em] text-ivory-600 sm:px-6">
            <span className="inline-flex items-center gap-1">
              <Cpu className="h-2.5 w-2.5" />
              Backend graph
            </span>
            <span className="inline-flex items-center gap-1">
              <Layers className="h-2.5 w-2.5" />
              Evidence ledger
            </span>
            <span className="inline-flex items-center gap-1">
              <Gauge className="h-2.5 w-2.5" />
              Bounded budgets
            </span>
            <span className="inline-flex items-center gap-1">
              <Wrench className="h-2.5 w-2.5" />
              Isolated worktree
            </span>
            <span className="ml-auto hidden items-center gap-1 sm:inline-flex">
              <span className="h-1 w-1 rounded-full bg-brass-300" />
              No run starts until confirmation
            </span>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
