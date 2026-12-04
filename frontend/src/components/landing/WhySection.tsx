import { motion } from "framer-motion";
import {
  Braces,
  Check,
  FileWarning,
  GitBranch,
  GitPullRequest,
  History,
  MessageSquare,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

const without: { title: string; body: string; icon: LucideIcon }[] = [
  {
    title: "Context scattered across tools",
    body: "Logs, notebooks, dashboards and chat threads describe different versions of the same failure.",
    icon: FileWarning,
  },
  {
    title: "A root cause without provenance",
    body: "A plausible explanation can survive long after the evidence that would contradict it was missed.",
    icon: MessageSquare,
  },
  {
    title: "Repairs applied to the live checkout",
    body: "Trial editing in the working tree makes it hard to separate exploration from a deployable patch.",
    icon: GitBranch,
  },
  {
    title: "Verification reduced to a vibe check",
    body: "A local test run is not the same as independent gates, recorded evidence and an approval boundary.",
    icon: ShieldAlert,
  },
];

const withTrace: { title: string; body: string; icon: LucideIcon }[] = [
  {
    title: "One evidence ledger",
    body: "SIE extracts and links signals across logs, metrics, source, history and profiling output.",
    icon: Braces,
  },
  {
    title: "Hypotheses that can lose",
    body: "Specialist agents test competing explanations and leave support, contradiction and gaps visible.",
    icon: History,
  },
  {
    title: "A patch kept at arm’s length",
    body: "Candidates are constrained to existing files and applied inside a disposable worktree.",
    icon: GitPullRequest,
  },
  {
    title: "Proof before promotion",
    body: "Build, correctness, quality and performance gates precede an explicit human approval step.",
    icon: ShieldCheck,
  },
];

function PathItem({
  item,
  index,
  tone,
  positive,
}: {
  item: { title: string; body: string; icon: LucideIcon };
  index: number;
  tone: "rust" | "brass";
  positive?: boolean;
}) {
  const Icon = item.icon;
  return (
    <motion.li
      initial={{ opacity: 0, y: 16 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-80px" }}
      transition={{ duration: 0.5, delay: index * 0.06, ease: [0.16, 1, 0.3, 1] }}
      className="wt-path-item relative pl-8"
    >
      <span
        className={
          tone === "rust"
            ? "wt-path-dot border-rust-400/40 bg-rust-500/15 text-rust-200"
            : "wt-path-dot border-brass-400/45 bg-brass-500/15 text-brass-200"
        }
      >
        {positive ? <Check className="h-3 w-3" /> : <X className="h-3 w-3" />}
      </span>
      <div className="pb-7">
        <div className="flex items-center gap-2">
          <Icon className={tone === "rust" ? "h-3.5 w-3.5 text-rust-300" : "h-3.5 w-3.5 text-brass-300"} />
          <h3 className="text-sm font-medium text-ivory-100">{item.title}</h3>
        </div>
        <p className="mt-2 max-w-[42ch] text-[12px] leading-[1.65] text-ivory-500">{item.body}</p>
      </div>
    </motion.li>
  );
}

export function WhySection() {
  return (
    <section id="why" className="relative overflow-hidden border-t border-graphite-800/70 py-24 sm:py-32">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(800px_520px_at_88%_16%,rgba(107,152,118,0.065),transparent_60%)]" />
      <div className="relative mx-auto max-w-[1440px] px-5 sm:px-8 lg:px-12">
        <div className="grid gap-14 lg:grid-cols-[0.82fr_1.18fr] lg:gap-20">
          <div className="lg:sticky lg:top-32 lg:self-start">
            <div className="mono text-[10px] uppercase tracking-[0.2em] text-brass-300">
              02 / Why WarpTrace
            </div>
            <h2 className="mt-5 max-w-[11ch] text-balance text-[clamp(2.5rem,4.7vw,4.9rem)] font-medium leading-[0.98] tracking-[-0.055em] text-ivory-50">
              A diagnosis is only as good as its trail.
            </h2>
            <p className="mt-6 max-w-[42ch] text-[14px] leading-[1.75] text-ivory-400">
              ML failures rarely arrive as a single clean error. WarpTrace treats the investigation
              as a system of record: every claim has provenance, every repair is isolated, and every
              promotion has a gate.
            </p>

            <div className="mt-9 max-w-[430px] border-l border-brass-500/40 pl-5">
              <p className="text-[13px] leading-[1.7] text-ivory-300">
                The difference is not more automation. It is a trace you can inspect, challenge,
                and defend.
              </p>
            </div>

            <div className="mt-8 flex items-center gap-3 text-[10px] uppercase tracking-[0.16em] text-ivory-600">
              <Terminal className="h-4 w-4 text-ivory-500" />
              Evidence over assertion
            </div>
          </div>

          <div className="grid gap-8 md:grid-cols-2 md:gap-0">
            <div className="relative md:pr-10">
              <div className="mb-7 flex items-center gap-2">
                <span className="h-1.5 w-1.5 rounded-full bg-rust-300" />
                <span className="mono text-[10px] uppercase tracking-[0.18em] text-rust-200">
                  Without a trace
                </span>
              </div>
              <div className="wt-path wt-path-rust relative">
                <ul>
                  {without.map((item, index) => (
                    <PathItem key={item.title} item={item} index={index} tone="rust" />
                  ))}
                </ul>
              </div>
            </div>

            <div className="relative border-t border-graphite-700 pt-8 md:border-l md:border-t-0 md:pl-10 md:pt-0">
              <div className="mb-7 flex items-center gap-2">
                <span className="h-1.5 w-1.5 rounded-full bg-brass-300 shadow-[0_0_10px_rgba(215,176,93,0.65)]" />
                <span className="mono text-[10px] uppercase tracking-[0.18em] text-brass-200">
                  With WarpTrace
                </span>
              </div>
              <div className="wt-path wt-path-brass relative">
                <ul>
                  {withTrace.map((item, index) => (
                    <PathItem key={item.title} item={item} index={index} tone="brass" positive />
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
