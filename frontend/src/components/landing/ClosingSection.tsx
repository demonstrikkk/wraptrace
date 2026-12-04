import { ArrowRight, ArrowUpRight, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { WarpTraceMark } from "./LandingNav";

const consoleLinks = [
  ["Overview", "/overview"],
  ["Investigations", "/investigations"],
  ["History", "/history"],
  ["Patches", "/patches"],
  ["Verification", "/verification"],
  ["Tools", "/tools"],
] as const;

const sectionLinks = [
  ["Workflow", "#workflow"],
  ["Why WarpTrace", "#why"],
  ["Intelligence", "#intelligence"],
  ["Safety", "#safety"],
] as const;

export function ClosingSection() {
  return (
    <>
      <section id="start" className="relative overflow-hidden border-t border-graphite-800/70 py-24 sm:py-32">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(760px_480px_at_50%_50%,rgba(197,154,63,0.14),transparent_66%)]" />
        <div className="wt-cta-orbit wt-cta-orbit-1" aria-hidden="true" />
        <div className="wt-cta-orbit wt-cta-orbit-2" aria-hidden="true" />

        <div className="relative mx-auto max-w-[1000px] px-5 text-center sm:px-8">
          <div className="mono text-[10px] uppercase tracking-[0.2em] text-brass-300">
            05 / Start with the trace
          </div>
          <h2 className="mx-auto mt-6 max-w-[15ch] text-balance text-[clamp(2.8rem,6vw,6rem)] font-medium leading-[0.94] tracking-[-0.06em] text-ivory-50">
            Open the console. Bring a failure.
          </h2>
          <p className="mx-auto mt-6 max-w-[56ch] text-[14px] leading-[1.75] text-ivory-400">
            Investigate an incident, inspect the evidence, review the candidate repair and decide
            what gets promoted. The operator remains in the loop from first signal to final check.
          </p>

          <div className="mt-9 flex flex-col justify-center gap-3 sm:flex-row">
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

          <div className="mt-8 flex flex-wrap items-center justify-center gap-x-4 gap-y-2 text-[10px] text-ivory-600">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-3 w-3 text-sage-300" />
              No account setup in this frontend
            </span>
            <span className="h-1 w-1 rounded-full bg-graphite-600" />
            <span>Local-first operator console</span>
            <span className="h-1 w-1 rounded-full bg-graphite-600" />
            <span>GPU paths gated and labeled</span>
          </div>
        </div>
      </section>

      <footer className="relative border-t border-graphite-800/80 bg-graphite-950/80">
        <div className="mx-auto max-w-[1440px] px-5 py-12 sm:px-8 lg:px-12">
          <div className="grid gap-10 lg:grid-cols-[1.4fr_0.6fr_0.6fr]">
            <div>
              <Link
                to="/landing"
                className="inline-flex items-center gap-3"
                aria-label="WarpTrace landing page"
              >
                <span className="flex h-9 w-9 items-center justify-center rounded-sm border border-brass-500/35 bg-brass-500/10 text-brass-300">
                  <WarpTraceMark className="h-5 w-5" />
                </span>
                <span>
                  <span className="block text-[15px] font-semibold tracking-[-0.015em] text-ivory-50">
                    WarpTrace
                  </span>
                  <span className="mt-0.5 block text-[10px] uppercase tracking-[0.18em] text-ivory-600">
                    Incident intelligence
                  </span>
                </span>
              </Link>
              <p className="mt-4 max-w-[40ch] text-[11px] leading-[1.7] text-ivory-600">
                Evidence-first investigation, isolated repair and independent verification for ML
                training failures. Built for operators who need to show their work.
              </p>
              <p className="mt-4 max-w-[46ch] text-[10px] leading-[1.6] text-ivory-600/80">
                GPU, CUDA and Nsight capabilities depend on the local toolchain and are explicitly
                labeled when evidence is fixture-backed or unavailable.
              </p>
            </div>

            <div>
              <h3 className="mono text-[9px] uppercase tracking-[0.18em] text-ivory-600">Console</h3>
              <ul className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 lg:grid-cols-1">
                {consoleLinks.map(([label, href]) => (
                  <li key={href}>
                    <Link
                      to={href}
                      className="group inline-flex items-center gap-1 text-[11px] text-ivory-400 transition-colors hover:text-brass-200"
                    >
                      {label}
                      <ArrowUpRight className="h-2.5 w-2.5 opacity-0 transition-opacity group-hover:opacity-100" />
                    </Link>
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <h3 className="mono text-[9px] uppercase tracking-[0.18em] text-ivory-600">Landing</h3>
              <ul className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 lg:grid-cols-1">
                {sectionLinks.map(([label, href]) => (
                  <li key={href}>
                    <a
                      href={href}
                      className="text-[11px] text-ivory-400 transition-colors hover:text-brass-200"
                    >
                      {label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="mt-12 flex flex-col gap-3 border-t border-graphite-800 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[10px] text-ivory-600">
              © 2026 WarpTrace. Evidence over assertion.
            </p>
            <p className="mono text-[9px] uppercase tracking-[0.14em] text-ivory-600">
              CPU workflow validated · accelerator paths live-gated
            </p>
          </div>
        </div>
      </footer>
    </>
  );
}
