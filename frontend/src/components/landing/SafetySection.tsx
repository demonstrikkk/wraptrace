import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  Boxes,
  FileCode,
  GitBranch,
  Lock,
  Rocket,
  ShieldCheck,
  UserCheck,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { cn } from "../../lib/utils";

interface SafetyStep {
  label: string;
  title: string;
  caption: string;
  icon: LucideIcon;
}

const steps: SafetyStep[] = [
  {
    label: "Proposed",
    title: "A candidate, not a command",
    caption: "The repair is a reviewable diff with a recorded rationale and evidence links.",
    icon: FileCode,
  },
  {
    label: "Isolated",
    title: "Applied away from your checkout",
    caption: "The candidate is materialized in a disposable worktree; the original checkout is untouched.",
    icon: GitBranch,
  },
  {
    label: "Verified",
    title: "Evidence, not optimism",
    caption: "Mandatory gates and their provenance determine whether the verdict can be PASS.",
    icon: ShieldCheck,
  },
  {
    label: "Approved",
    title: "A human boundary",
    caption: "An operator must approve the candidate after verification. Silence is not approval.",
    icon: UserCheck,
  },
  {
    label: "Promoted",
    title: "The last check is staleness",
    caption: "Promotion requires a fresh candidate match, a clean target state and a recorded backup.",
    icon: Rocket,
  },
];

const gates = [
  { name: "Build", kind: "mandatory", evidence: "live build evidence required", tone: "brass" },
  { name: "Correctness", kind: "mandatory", evidence: "fixture evidence cannot pass", tone: "rust" },
  { name: "Quality", kind: "advisory", evidence: "recorded with provenance", tone: "steel" },
  { name: "Performance", kind: "mandatory", evidence: "live tool or explicit gap", tone: "brass" },
] as const;

function StepVisual({ active }: { active: number }) {
  if (active === 0) {
    return (
      <div className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
        <div className="rounded-sm border border-graphite-700 bg-[#0b0d10]">
          <div className="flex items-center justify-between border-b border-graphite-800 px-3 py-2">
            <span className="mono text-[10px] text-ivory-400">candidate.patch</span>
            <span className="rounded-full border border-brass-500/30 bg-brass-500/10 px-2 py-0.5 text-[9px] uppercase tracking-[0.12em] text-brass-200">
              illustrative diff
            </span>
          </div>
          <div className="space-y-1 p-3 font-mono text-[10px] leading-[1.8]">
            <p className="text-ivory-600">diff --git a/src/data/loader.py b/src/data/loader.py</p>
            <p className="text-steel-300">@@ -178,4 +178,4 @@ def build_loader(config, rank):</p>
            <p className="rounded-xs bg-rust-500/10 px-1.5 text-rust-200">
              -    workers = config.workers
            </p>
            <p className="rounded-xs bg-sage-500/10 px-1.5 text-sage-200">
              +    workers = max(1, config.workers - 1)
            </p>
            <p className="text-ivory-600">     return DataLoader(</p>
            <p className="text-ivory-600">         dataset, num_workers=workers,</p>
          </div>
        </div>
        <div className="grid gap-2">
          {[
            ["Evidence linked", "worker restart cluster + source policy"],
            ["Change scope", "existing files only"],
            ["Review state", "candidate · not promoted"],
          ].map(([label, value]) => (
            <div key={label} className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-3">
              <div className="text-[9px] uppercase tracking-[0.14em] text-ivory-600">{label}</div>
              <div className="mt-1.5 text-[11px] leading-[1.5] text-ivory-200">{value}</div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (active === 1) {
    return (
      <div className="grid gap-4 lg:grid-cols-[0.9fr_1.1fr]">
        <div className="rounded-sm border border-sage-500/25 bg-sage-500/[0.055] p-5">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.14em] text-sage-200">
            <ShieldCheck className="h-4 w-4" />
            Original checkout untouched
          </div>
          <p className="mt-3 text-[12px] leading-[1.7] text-ivory-400">
            Investigation reads context and evaluates a candidate in an isolated worktree. The
            operator workspace is not the staging area.
          </p>
          <div className="mt-5 flex items-center gap-2 rounded-sm border border-graphite-700 bg-graphite-950 px-3 py-2">
            <Lock className="h-3.5 w-3.5 text-sage-300" />
            <span className="mono text-[10px] text-ivory-400">
              worktrees / warptrace-candidate-7f3a
            </span>
          </div>
        </div>
        <div className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-4">
          <div className="mono text-[9px] uppercase tracking-[0.16em] text-ivory-600">
            candidate worktree
          </div>
          <div className="mt-3 space-y-1.5 font-mono text-[10px] leading-[1.8]">
            <p className="text-ivory-500">├── src/</p>
            <p className="text-ivory-500">│   └── data/loader.py</p>
            <p className="rounded-xs bg-brass-500/10 px-1.5 text-brass-200">
              │       modified · 1 file
            </p>
            <p className="text-ivory-500">├── tests/</p>
            <p className="text-ivory-500">└── warptrace.patch</p>
          </div>
          <div className="mt-4 flex items-center gap-2 border-t border-graphite-800 pt-3 text-[10px] text-ivory-600">
            <Boxes className="h-3.5 w-3.5 text-brass-300" />
            Disposable by design
          </div>
        </div>
      </div>
    );
  }

  if (active === 2) {
    return (
      <div className="grid gap-4 lg:grid-cols-[1.1fr_0.9fr]">
        <div className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-4">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-[11px] font-medium text-ivory-200">Verification gates</span>
            <span className="text-[9px] uppercase tracking-[0.12em] text-ivory-600">
              policy illustration
            </span>
          </div>
          <div className="grid gap-2">
            {gates.map((gate) => (
              <div
                key={gate.name}
                className="flex flex-col gap-2 rounded-sm border border-graphite-700 bg-graphite-950 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-center gap-2">
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      gate.tone === "brass" && "bg-brass-300",
                      gate.tone === "rust" && "bg-rust-300",
                      gate.tone === "steel" && "bg-steel-300",
                    )}
                  />
                  <span className="text-[11px] text-ivory-200">{gate.name}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[9px] text-ivory-600">{gate.evidence}</span>
                  <span
                    className={cn(
                      "rounded-full border px-2 py-0.5 text-[8px] uppercase tracking-[0.12em]",
                      gate.kind === "mandatory"
                        ? "border-brass-500/30 bg-brass-500/10 text-brass-200"
                        : "border-steel-400/30 bg-steel-400/10 text-steel-200",
                    )}
                  >
                    {gate.kind}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="flex flex-col justify-between rounded-sm border border-brass-500/30 bg-brass-500/[0.06] p-5">
          <div>
            <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.14em] text-brass-200">
              <AlertTriangle className="h-4 w-4" />
              Verdict rule
            </div>
            <p className="mt-3 text-[13px] leading-[1.65] text-ivory-300">
              A mandatory gate backed only by fixture evidence cannot produce a PASS. The verdict
              is INCONCLUSIVE, and promotion remains locked.
            </p>
          </div>
          <div className="mt-6 rounded-sm border border-graphite-700 bg-graphite-950 px-3 py-2">
            <div className="text-[9px] uppercase tracking-[0.14em] text-ivory-600">example state</div>
            <div className="mt-1 text-[12px] font-medium text-brass-200">INCONCLUSIVE · pending evidence</div>
          </div>
        </div>
      </div>
    );
  }

  if (active === 3) {
    return (
      <div className="grid gap-4 lg:grid-cols-[1.1fr_0.9fr]">
        <div className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-5">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.14em] text-brass-200">
            <UserCheck className="h-4 w-4" />
            Operator approval
          </div>
          <h4 className="mt-3 text-lg font-medium tracking-[-0.03em] text-ivory-50">
            A person owns the decision.
          </h4>
          <p className="mt-2 max-w-[48ch] text-[12px] leading-[1.7] text-ivory-400">
            The interface records who approved the candidate, what evidence they saw, and when the
            decision was made. Approval is a separate action from verification.
          </p>
          <div className="mt-5 grid gap-2 sm:grid-cols-2">
            <div className="rounded-sm border border-graphite-700 bg-graphite-950 p-3">
              <div className="text-[9px] uppercase tracking-[0.14em] text-ivory-600">Decision</div>
              <div className="mt-1 text-[12px] text-brass-200">Awaiting operator</div>
            </div>
            <div className="rounded-sm border border-graphite-700 bg-graphite-950 p-3">
              <div className="text-[9px] uppercase tracking-[0.14em] text-ivory-600">Promotion</div>
              <div className="mt-1 text-[12px] text-rust-200">Locked</div>
            </div>
          </div>
        </div>
        <div className="flex min-h-[220px] flex-col items-center justify-center rounded-sm border border-dashed border-graphite-600 bg-graphite-950/60 p-6 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-full border border-brass-500/30 bg-brass-500/10">
            <Lock className="h-5 w-5 text-brass-300" />
          </span>
          <p className="mt-4 text-[12px] font-medium text-ivory-200">Promotion gate</p>
          <p className="mt-1 max-w-[30ch] text-[10px] leading-[1.6] text-ivory-600">
            Approval and a passing verdict are both required. Neither can substitute for the other.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[0.92fr_1.08fr]">
      <div className="rounded-sm border border-sage-500/25 bg-sage-500/[0.055] p-5">
        <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.14em] text-sage-200">
          <Rocket className="h-4 w-4" />
          Promotion sequence
        </div>
        <h4 className="mt-3 text-lg font-medium tracking-[-0.03em] text-ivory-50">
          Fresh evidence, then a controlled handoff.
        </h4>
        <p className="mt-2 text-[12px] leading-[1.7] text-ivory-400">
          A previously approved candidate is not enough. WarpTrace rechecks the candidate digest and
          repository state before promotion, then records a backup and the final outcome.
        </p>
      </div>
      <div className="rounded-sm border border-graphite-700 bg-graphite-925/80 p-4">
        {[
          ["Candidate digest", "must still match"],
          ["Repository state", "must be clean and unchanged"],
          ["Backup", "recorded before handoff"],
          ["Outcome", "audited with the decision"],
        ].map(([label, value], index) => (
          <div
            key={label}
            className={cn(
              "flex items-center justify-between gap-3 py-3",
              index !== 3 && "border-b border-graphite-800",
            )}
          >
            <div className="flex items-center gap-2">
              <span className="mono text-[9px] text-brass-300">
                {String(index + 1).padStart(2, "0")}
              </span>
              <span className="text-[11px] text-ivory-300">{label}</span>
            </div>
            <span className="text-right text-[9px] uppercase tracking-[0.1em] text-ivory-600">
              {value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function SafetySection() {
  const [active, setActive] = useState(2);

  return (
    <section id="safety" className="relative overflow-hidden border-t border-graphite-800/70 py-24 sm:py-32">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(900px_500px_at_75%_60%,rgba(107,152,118,0.065),transparent_62%)]" />
      <div className="relative mx-auto max-w-[1440px] px-5 sm:px-8 lg:px-12">
        <div className="grid gap-10 lg:grid-cols-[0.8fr_1.2fr] lg:items-end">
          <div>
            <div className="mono text-[10px] uppercase tracking-[0.2em] text-brass-300">
              04 / Safe patching
            </div>
            <h2 className="mt-5 max-w-[12ch] text-balance text-[clamp(2.5rem,4.7vw,4.9rem)] font-medium leading-[0.98] tracking-[-0.055em] text-ivory-50">
              A repair should earn its way in.
            </h2>
          </div>
          <p className="max-w-[56ch] text-[14px] leading-[1.75] text-ivory-400 lg:justify-self-end">
            Proposed. Isolated. Verified. Approved. Promoted. Each step narrows what can happen next.
            The original checkout stays out of the blast radius, and a missing gate never becomes a
            silent success.
          </p>
        </div>

        <div className="mt-12 overflow-hidden rounded-md border border-graphite-700 bg-graphite-925/80 shadow-panel">
          <div className="grid gap-0 lg:grid-cols-[240px_1fr]">
            <div className="border-b border-graphite-800 p-3 lg:border-b-0 lg:border-r">
              <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-1">
                {steps.map((step, index) => {
                  const Icon = step.icon;
                  const selected = active === index;
                  return (
                    <button
                      key={step.label}
                      type="button"
                      onClick={() => setActive(index)}
                      className={cn(
                        "flex items-start gap-3 rounded-sm border px-3 py-3 text-left transition-colors",
                        selected
                          ? "border-brass-500/35 bg-brass-500/[0.08]"
                          : "border-transparent hover:border-graphite-700 hover:bg-graphite-900/70",
                      )}
                      aria-pressed={selected}
                    >
                      <span
                        className={cn(
                          "mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border",
                          selected
                            ? "border-brass-400/40 bg-brass-500/15 text-brass-200"
                            : "border-graphite-700 bg-graphite-900 text-ivory-500",
                        )}
                      >
                        <Icon className="h-3.5 w-3.5" />
                      </span>
                      <span className="min-w-0">
                        <span className="mono text-[8px] uppercase tracking-[0.16em] text-ivory-600">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        <span
                          className={cn(
                            "mt-1 block text-[12px] font-medium",
                            selected ? "text-ivory-50" : "text-ivory-300",
                          )}
                        >
                          {step.label}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="min-w-0 p-4 sm:p-5">
              <div className="mb-5 flex flex-wrap items-end justify-between gap-3 border-b border-graphite-800 pb-4">
                <div>
                  <div className="mono text-[9px] uppercase tracking-[0.16em] text-brass-300">
                    {steps[active]?.label}
                  </div>
                  <h3 className="mt-1.5 text-[17px] font-medium tracking-[-0.025em] text-ivory-50">
                    {steps[active]?.title}
                  </h3>
                  <p className="mt-1 text-[11px] leading-[1.55] text-ivory-500">
                    {steps[active]?.caption}
                  </p>
                </div>
                <span className="rounded-full border border-graphite-700 bg-graphite-900 px-2.5 py-1 text-[8px] uppercase tracking-[0.14em] text-ivory-500">
                  lifecycle illustration
                </span>
              </div>

              <AnimatePresence mode="wait">
                <motion.div
                  key={active}
                  initial={{ opacity: 0, x: 10 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -10 }}
                  transition={{ duration: 0.24, ease: [0.2, 0.8, 0.2, 1] }}
                >
                  <StepVisual active={active} />
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        </div>

        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            "Existing-file patch policy",
            "Disposable worktree",
            "Mandatory evidence gates",
            "Human approval boundary",
          ].map((item) => (
            <div
              key={item}
              className="flex items-center gap-2 rounded-sm border border-graphite-700/70 bg-graphite-925/60 px-3 py-2.5 text-[11px] text-ivory-400"
            >
              <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-sage-300" />
              {item}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
