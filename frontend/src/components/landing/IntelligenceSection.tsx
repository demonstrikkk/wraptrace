import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  Braces,
  Code2,
  FileSearch,
  Fingerprint,
  Gauge,
  History,
  Layers3,
  ScanSearch,
  Sparkles,
  Terminal,
  Waypoints,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useState } from "react";
import { cn } from "../../lib/utils";

type EvidenceKey = "logs" | "metrics" | "source" | "history" | "profiling";

interface EvidenceSource {
  key: EvidenceKey;
  label: string;
  caption: string;
  icon: LucideIcon;
}

const sources: EvidenceSource[] = [
  {
    key: "logs",
    label: "Logs",
    caption: "Templates, anomalies and novel clusters",
    icon: Terminal,
  },
  {
    key: "metrics",
    label: "Metrics",
    caption: "Loss, throughput and utilization windows",
    icon: Gauge,
  },
  {
    key: "source",
    label: "Source",
    caption: "Files, call paths and candidate hypotheses",
    icon: Code2,
  },
  {
    key: "history",
    label: "History",
    caption: "Prior incidents and verified repairs",
    icon: History,
  },
  {
    key: "profiling",
    label: "Profiling",
    caption: "CPU traces and live-gated accelerator tools",
    icon: ScanSearch,
  },
];

const sieStages = ["Extract", "Classify", "Embed", "Retrieve", "Link"];

function LogsPanel() {
  return (
    <div className="grid gap-4">
      <div className="grid gap-2 sm:grid-cols-2">
        {[
          { label: "Template group 04", value: "DataLoader worker restarts", tone: "rust" },
          { label: "Novel line cluster", value: "gradient norm spike", tone: "brass" },
          { label: "Recurring noise", value: "warmup warnings", tone: "steel" },
          { label: "First seen", value: "epoch 03 / step 118", tone: "sage" },
        ].map((item) => (
          <div key={item.label} className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-3">
            <div className="flex items-center gap-2">
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  item.tone === "rust" && "bg-rust-300",
                  item.tone === "brass" && "bg-brass-300",
                  item.tone === "steel" && "bg-steel-300",
                  item.tone === "sage" && "bg-sage-300",
                )}
              />
              <span className="text-[10px] uppercase tracking-[0.12em] text-ivory-600">{item.label}</span>
            </div>
            <p className="mono mt-2 text-[11px] text-ivory-200">{item.value}</p>
          </div>
        ))}
      </div>

      <div className="rounded-sm border border-graphite-700 bg-[#0b0d10]">
        <div className="flex items-center justify-between border-b border-graphite-800 px-3 py-2">
          <span className="mono text-[9px] uppercase tracking-[0.16em] text-ivory-600">
            training.log · excerpt
          </span>
          <span className="mono text-[9px] text-ivory-600">illustrative</span>
        </div>
        <div className="space-y-1.5 overflow-hidden p-3 font-mono text-[10px] leading-[1.65]">
          <p className="text-ivory-600">118  epoch 03 · loss 1.842 · lr 4.0e-5</p>
          <p className="rounded-xs bg-rust-500/10 px-1.5 py-0.5 text-rust-200">
            119  WARN worker 7 exited before batch ack
          </p>
          <p className="rounded-xs bg-brass-500/10 px-1.5 py-0.5 text-brass-200">
            120  WARN gradient norm 6.1e+3 exceeds rolling p99
          </p>
          <p className="text-ivory-600">121  epoch 03 · loss 2.004 · checkpoint deferred</p>
        </div>
      </div>
    </div>
  );
}

function MetricsPanel() {
  const bars = [38, 44, 42, 58, 64, 52, 86, 78, 46, 41, 56, 63];
  return (
    <div className="grid gap-4">
      <div className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-4">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-[11px] font-medium text-ivory-200">Training throughput</div>
            <div className="mt-0.5 text-[10px] text-ivory-600">relative windows · illustrative</div>
          </div>
          <span className="rounded-full border border-rust-400/30 bg-rust-500/10 px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-rust-200">
            deviation
          </span>
        </div>
        <div className="mt-5 flex h-28 items-end gap-1.5">
          {bars.map((height, index) => (
            <motion.span
              key={`${height}-${index}`}
              initial={{ scaleY: 0 }}
              animate={{ scaleY: 1 }}
              transition={{ duration: 0.45, delay: index * 0.025, ease: [0.16, 1, 0.3, 1] }}
              style={{ height: `${height}%`, transformOrigin: "bottom" }}
              className={cn(
                "min-w-0 flex-1 rounded-t-[2px]",
                index >= 6 && index <= 7
                  ? "bg-gradient-to-t from-rust-500/20 to-rust-300/80"
                  : "bg-gradient-to-t from-steel-500/15 to-steel-300/60",
              )}
            />
          ))}
        </div>
        <div className="mt-3 flex justify-between border-t border-graphite-800 pt-2 text-[9px] uppercase tracking-[0.12em] text-ivory-600">
          <span>window 01</span>
          <span>incident window</span>
          <span>window 12</span>
        </div>
      </div>

      <div className="grid gap-2 sm:grid-cols-3">
        {[
          ["Loss", "diverging", "rust"],
          ["Throughput", "drop detected", "brass"],
          ["Utilization", "unstable", "steel"],
        ].map(([label, state, tone]) => (
          <div key={label} className="rounded-sm border border-graphite-700 bg-graphite-950 p-3">
            <div className="text-[9px] uppercase tracking-[0.14em] text-ivory-600">{label}</div>
            <div
              className={cn(
                "mt-2 text-[12px] font-medium",
                tone === "rust" && "text-rust-200",
                tone === "brass" && "text-brass-200",
                tone === "steel" && "text-steel-200",
              )}
            >
              {state}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function SourcePanel() {
  return (
    <div className="grid gap-4">
      <div className="rounded-sm border border-graphite-700 bg-[#0b0d10]">
        <div className="flex items-center justify-between border-b border-graphite-800 px-3 py-2">
          <span className="mono text-[10px] text-ivory-400">src/data/loader.py</span>
          <span className="mono text-[9px] text-ivory-600">candidate context</span>
        </div>
        <div className="space-y-1 p-3 font-mono text-[10px] leading-[1.8]">
          <p className="text-ivory-600">178  def build_loader(config, rank):</p>
          <p className="text-ivory-500">179      workers = config.workers</p>
          <p className="text-ivory-500">180      if rank == 0:</p>
          <p className="rounded-xs bg-brass-500/10 px-1.5 text-brass-200">
            181          workers = max(1, workers - 1)
          </p>
          <p className="text-ivory-500">182      return DataLoader(</p>
          <p className="text-ivory-500">183          dataset, num_workers=workers,</p>
          <p className="text-ivory-500">184          persistent_workers=True,</p>
          <p className="text-ivory-500">185      )</p>
        </div>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        <div className="rounded-sm border border-sage-500/25 bg-sage-500/[0.06] p-3">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.12em] text-sage-200">
            <Sparkles className="h-3 w-3" />
            Linked evidence
          </div>
          <p className="mt-2 text-[11px] leading-[1.6] text-ivory-400">
            Worker lifecycle matches the first restart cluster. The loader policy is a viable
            hypothesis, not yet a verdict.
          </p>
        </div>
        <div className="rounded-sm border border-graphite-700 bg-graphite-950 p-3">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.12em] text-ivory-500">
            <Fingerprint className="h-3 w-3" />
            Policy
          </div>
          <p className="mt-2 text-[11px] leading-[1.6] text-ivory-400">
            Candidate repairs may only touch existing files. New files require a changed proposal.
          </p>
        </div>
      </div>
    </div>
  );
}

function HistoryPanel() {
  return (
    <div className="grid gap-3">
      {[
        {
          title: "Loader restart after rank-local override",
          meta: "prior investigation · verified repair",
          status: "similar signature",
          tone: "sage",
        },
        {
          title: "Gradient clipping masked a throughput regression",
          meta: "prior investigation · qualified consensus",
          status: "contradicts",
          tone: "rust",
        },
        {
          title: "Checkpoint stall caused by storage backpressure",
          meta: "prior investigation · inconclusive",
          status: "weak match",
          tone: "steel",
        },
      ].map((item) => (
        <div
          key={item.title}
          className="flex flex-col gap-3 rounded-sm border border-graphite-700 bg-graphite-925/80 p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <History className="h-3.5 w-3.5 shrink-0 text-brass-300" />
              <h4 className="truncate text-[12px] font-medium text-ivory-100">{item.title}</h4>
            </div>
            <p className="mt-1 text-[10px] text-ivory-600">{item.meta}</p>
          </div>
          <span
            className={cn(
              "w-fit shrink-0 rounded-full border px-2 py-1 text-[9px] uppercase tracking-[0.12em]",
              item.tone === "sage" && "border-sage-500/30 bg-sage-500/10 text-sage-200",
              item.tone === "rust" && "border-rust-400/30 bg-rust-500/10 text-rust-200",
              item.tone === "steel" && "border-steel-400/30 bg-steel-400/10 text-steel-200",
            )}
          >
            {item.status}
          </span>
        </div>
      ))}
      <p className="text-[10px] leading-[1.6] text-ivory-600">
        Retrieved history is evidence, not a shortcut. Prior outcomes are rechecked against the
        current incident before they can support a diagnosis.
      </p>
    </div>
  );
}

function ProfilingPanel() {
  return (
    <div className="grid gap-4">
      <div className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-4">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-[11px] font-medium text-ivory-200">Profiler readiness</div>
            <div className="mt-0.5 text-[10px] text-ivory-600">
              Tool truth is recorded; unsupported paths do not become silent PASSes.
            </div>
          </div>
          <Activity className="h-4 w-4 text-brass-300" />
        </div>
        <div className="mt-4 grid gap-2">
          {[
            { label: "CPU trace", status: "validated workflow", tone: "sage" },
            { label: "CUDA / GPU", status: "live-tool gated", tone: "brass" },
            { label: "Nsight Systems", status: "fixture-gated", tone: "brass" },
          ].map((tool) => (
            <div
              key={tool.label}
              className="flex items-center justify-between gap-3 rounded-sm border border-graphite-700 bg-graphite-950 px-3 py-2.5"
            >
              <span className="text-[11px] text-ivory-300">{tool.label}</span>
              <span
                className={cn(
                  "rounded-full border px-2 py-0.5 text-[9px] uppercase tracking-[0.12em]",
                  tool.tone === "sage"
                    ? "border-sage-500/30 bg-sage-500/10 text-sage-200"
                    : "border-brass-500/30 bg-brass-500/10 text-brass-200",
                )}
              >
                {tool.status}
              </span>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-sm border border-brass-500/25 bg-brass-500/[0.055] p-4">
        <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.14em] text-brass-200">
          <Waypoints className="h-3.5 w-3.5" />
          Missing evidence stays visible
        </div>
        <p className="mt-2 text-[11px] leading-[1.65] text-ivory-400">
          If a mandatory profiler is unavailable, the trace records that gap. The verification
          policy can return INCONCLUSIVE instead of inventing a result.
        </p>
      </div>
    </div>
  );
}

function EvidencePanel({ active }: { active: EvidenceKey }) {
  switch (active) {
    case "logs":
      return <LogsPanel />;
    case "metrics":
      return <MetricsPanel />;
    case "source":
      return <SourcePanel />;
    case "history":
      return <HistoryPanel />;
    case "profiling":
      return <ProfilingPanel />;
    default:
      return <LogsPanel />;
  }
}

export function IntelligenceSection() {
  const [active, setActive] = useState<EvidenceKey>("logs");
  const activeSource = sources.find((source) => source.key === active) ?? sources[0]!;

  return (
    <section
      id="intelligence"
      className="relative overflow-hidden border-t border-graphite-800/70 py-24 sm:py-32"
    >
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(900px_500px_at_18%_30%,rgba(197,154,63,0.09),transparent_62%)]" />
      <div className="relative mx-auto max-w-[1440px] px-5 sm:px-8 lg:px-12">
        <div className="grid gap-10 lg:grid-cols-[0.78fr_1.22fr] lg:items-end">
          <div>
            <div className="mono text-[10px] uppercase tracking-[0.2em] text-brass-300">
              03 / Investigation intelligence
            </div>
            <h2 className="mt-5 max-w-[12ch] text-balance text-[clamp(2.5rem,4.7vw,4.9rem)] font-medium leading-[0.98] tracking-[-0.055em] text-ivory-50">
              SIE turns signals into a case file.
            </h2>
          </div>
          <p className="max-w-[56ch] text-[14px] leading-[1.75] text-ivory-400 lg:justify-self-end">
            The Structured Investigation Engine extracts and links evidence, then retrieves similar
            history and exposes the gaps. You can inspect what the agents saw before you trust what
            they concluded.
          </p>
        </div>

        <div className="mt-12 overflow-hidden rounded-md border border-graphite-700 bg-graphite-925/80 shadow-panel">
          <div className="flex flex-col gap-4 border-b border-graphite-800 px-4 py-4 sm:px-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              {sieStages.map((stage, index) => (
                <div key={stage} className="flex items-center gap-2">
                  <span className="rounded-xs border border-graphite-700 bg-graphite-900 px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-ivory-400">
                    {stage}
                  </span>
                  {index < sieStages.length - 1 ? (
                    <span className="h-px w-4 bg-graphite-600" aria-hidden="true" />
                  ) : null}
                </div>
              ))}
            </div>
            <div className="flex items-center gap-2 text-[9px] uppercase tracking-[0.14em] text-ivory-600">
              <Layers3 className="h-3.5 w-3.5 text-brass-300" />
              Illustrative workspace · not live data
            </div>
          </div>

          <div className="grid lg:grid-cols-[290px_1fr]">
            <div className="border-b border-graphite-800 p-3 lg:border-b-0 lg:border-r">
              <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-1">
                {sources.map((source) => {
                  const Icon = source.icon;
                  const selected = active === source.key;
                  return (
                    <button
                      key={source.key}
                      type="button"
                      onClick={() => setActive(source.key)}
                      className={cn(
                        "flex items-start gap-3 rounded-sm border px-3 py-3 text-left transition-colors",
                        selected
                          ? "border-brass-500/35 bg-brass-500/[0.08]"
                          : "border-transparent bg-transparent hover:border-graphite-700 hover:bg-graphite-900/70",
                      )}
                      aria-pressed={selected}
                    >
                      <span
                        className={cn(
                          "mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border",
                          selected
                            ? "border-brass-400/40 bg-brass-500/15 text-brass-200"
                            : "border-graphite-700 bg-graphite-900 text-ivory-500",
                        )}
                      >
                        <Icon className="h-3.5 w-3.5" />
                      </span>
                      <span className="min-w-0">
                        <span
                          className={cn(
                            "block text-[12px] font-medium",
                            selected ? "text-ivory-50" : "text-ivory-300",
                          )}
                        >
                          {source.label}
                        </span>
                        <span className="mt-1 block text-[10px] leading-[1.45] text-ivory-600">
                          {source.caption}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="mt-3 hidden rounded-sm border border-graphite-700 bg-graphite-950 p-3 lg:block">
                <div className="flex items-center gap-2 text-[9px] uppercase tracking-[0.14em] text-brass-200">
                  <FileSearch className="h-3.5 w-3.5" />
                  Retrieval policy
                </div>
                <p className="mt-2 text-[10px] leading-[1.6] text-ivory-600">
                  Evidence is embedded, but assertions do not become measurements. Weight and
                  provenance stay attached.
                </p>
              </div>
            </div>

            <div className="min-w-0 p-4 sm:p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-graphite-800 pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Braces className="h-3.5 w-3.5 text-brass-300" />
                    <h3 className="text-[13px] font-medium text-ivory-100">
                      {activeSource.label} evidence
                    </h3>
                  </div>
                  <p className="mt-1 text-[10px] text-ivory-600">{activeSource.caption}</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded-full border border-sage-500/25 bg-sage-500/10 px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-sage-200">
                    linked
                  </span>
                  <span className="rounded-full border border-graphite-700 bg-graphite-900 px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-ivory-500">
                    source-backed
                  </span>
                </div>
              </div>

              <AnimatePresence mode="wait">
                <motion.div
                  key={active}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}
                >
                  <EvidencePanel active={active} />
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
