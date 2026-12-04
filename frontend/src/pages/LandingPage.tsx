import { MotionConfig } from "framer-motion";
import { useEffect } from "react";
import { ClosingSection } from "../components/landing/ClosingSection";
import { IntelligenceSection } from "../components/landing/IntelligenceSection";
import { LandingNav } from "../components/landing/LandingNav";
import { SafetySection } from "../components/landing/SafetySection";
import { WhySection } from "../components/landing/WhySection";
import { CardDeal, type DealCard } from "../components/ui/card-deal";
import { WarpTraceHero } from "../components/ui/syntra-hero";
import "./landing.css";

const workflowCards: DealCard[] = [
  {
    stage: "Detect",
    kicker: "01 · Signal",
    title: "Start with the failure, not a blank prompt.",
    body: "The incident text, run context and repository location enter a traceable investigation. Nothing is inferred before the record exists.",
    footer: "Output · structured incident",
    tone: "steel",
  },
  {
    stage: "Investigate",
    kicker: "02 · Evidence",
    title: "Build the evidence ledger.",
    body: "SIE extracts, classifies and embeds logs, metrics, source and history, then retrieves similar incidents with provenance intact.",
    footer: "Output · linked evidence graph",
    tone: "brass",
  },
  {
    stage: "Diagnose",
    kicker: "03 · Debate",
    title: "Let hypotheses compete.",
    body: "Specialist agents test alternatives. Support, contradiction and unresolved gaps are recorded instead of disappearing into a summary.",
    footer: "Output · consensus + dissent",
    tone: "sage",
  },
  {
    stage: "Repair",
    kicker: "04 · Candidate",
    title: "Keep the repair at arm’s length.",
    body: "A minimal diff is produced under an existing-file patch policy and applied in a disposable worktree, never the live checkout.",
    footer: "Output · isolated candidate",
    tone: "brass",
  },
  {
    stage: "Verify",
    kicker: "05 · Verdict",
    title: "Make the gates prove it.",
    body: "Build, correctness, quality and performance gates run with provenance. A fixture-backed mandatory gate cannot yield PASS.",
    footer: "Output · verdict + missing evidence",
    tone: "steel",
  },
  {
    stage: "Approve",
    kicker: "06 · Handoff",
    title: "Let a human own the decision.",
    body: "After a passing verdict, an operator approves promotion. A fresh digest and repository check guard the final handoff.",
    footer: "Output · audited promotion",
    tone: "sage",
  },
];

export function LandingPage() {
  useEffect(() => {
    const previousTitle = document.title;
    const root = document.documentElement;
    const previousScrollBehavior = root.style.scrollBehavior;

    document.title = "WarpTrace — Evidence-first ML reliability";
    root.style.scrollBehavior = "smooth";
    document.body.classList.add("wt-landing-body");

    return () => {
      document.title = previousTitle;
      root.style.scrollBehavior = previousScrollBehavior;
      document.body.classList.remove("wt-landing-body");
    };
  }, []);

  return (
    <MotionConfig reducedMotion="user">
      <div className="wt-landing min-h-screen bg-graphite-950 text-ivory-100">
        <LandingNav />
        <main>
        <WarpTraceHero />

        <section
          id="workflow"
          className="relative border-t border-graphite-800/70 bg-graphite-950"
        >
          <div className="mx-auto max-w-[1440px] px-5 pb-14 pt-24 sm:px-8 sm:pt-28 lg:px-12 lg:pb-20">
            <div className="grid gap-10 lg:grid-cols-[0.85fr_1.15fr] lg:items-end">
              <div>
                <div className="mono text-[10px] uppercase tracking-[0.2em] text-brass-300">
                  01 / Workflow
                </div>
                <h2 className="mt-5 max-w-[12ch] text-balance text-[clamp(2.5rem,4.7vw,4.9rem)] font-medium leading-[0.98] tracking-[-0.055em] text-ivory-50">
                  Six moves from signal to safe promotion.
                </h2>
              </div>
              <div className="lg:justify-self-end">
                <p className="max-w-[58ch] text-[14px] leading-[1.75] text-ivory-400">
                  The workflow is deliberately sequential. Detection creates the record,
                  investigation earns the diagnosis, repair stays isolated, verification produces a
                  verdict, and approval remains a human act.
                </p>
                <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-[10px] text-ivory-600">
                  <span>CPU workflow validated</span>
                  <span>GPU / Nsight paths explicitly gated</span>
                  <span>Illustrative lifecycle</span>
                </div>
              </div>
            </div>
          </div>

          <CardDeal cards={workflowCards} />

          <div className="mx-auto max-w-[1440px] px-5 pb-24 pt-8 sm:px-8 lg:px-12">
            <p className="max-w-[76ch] text-[10px] leading-[1.7] text-ivory-600">
              The cards describe the intended lifecycle, not a claim that every accelerator path is
              fully validated. Mandatory evidence that is unavailable leaves the verdict
              INCONCLUSIVE and keeps promotion locked.
            </p>
          </div>
        </section>

          <WhySection />
          <IntelligenceSection />
          <SafetySection />
          <ClosingSection />
        </main>
      </div>
    </MotionConfig>
  );
}
