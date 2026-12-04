import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { cn } from "../../lib/utils";

const links = [
  { href: "#workflow", label: "Workflow" },
  { href: "#why", label: "Why WarpTrace" },
  { href: "#intelligence", label: "Intelligence" },
  { href: "#safety", label: "Safety" },
];

export function WarpTraceMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={className} fill="none">
      <path d="M16 3 29 10.4 16 17.8 3 10.4 16 3Z" fill="currentColor" opacity="0.24" />
      <path d="M16 10 29 17.4 16 24.8 3 17.4 16 10Z" fill="currentColor" opacity="0.5" />
      <path d="M16 17 29 24.4 16 31.8 3 24.4 16 17Z" fill="currentColor" />
      <path d="M16 3 29 10.4 16 17.8 3 10.4 16 3Z" stroke="currentColor" strokeWidth="1.1" />
      <path d="M16 10 29 17.4 16 24.8 3 17.4 16 10Z" stroke="currentColor" strokeWidth="1.1" />
      <path d="M16 17 29 24.4 16 31.8 3 24.4 16 17Z" stroke="currentColor" strokeWidth="1.1" />
    </svg>
  );
}

export function LandingNav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const scrolledRef = useRef(false);
  const frameRef = useRef<number | null>(null);

  useEffect(() => {
    const update = () => {
      const next = window.scrollY > 14;
      if (next === scrolledRef.current) return;
      scrolledRef.current = next;
      setScrolled(next);
    };

    const onScroll = () => {
      if (frameRef.current !== null) return;
      frameRef.current = window.requestAnimationFrame(() => {
        frameRef.current = null;
        update();
      });
    };

    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      if (frameRef.current !== null) {
        window.cancelAnimationFrame(frameRef.current);
        frameRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header
      className={cn(
        "fixed inset-x-0 top-0 z-50 border-b transition-colors duration-300",
        scrolled
          ? "border-graphite-700/70 bg-graphite-950/88 backdrop-blur-xl"
          : "border-transparent bg-transparent",
      )}
    >
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between px-5 sm:px-8 lg:px-12">
        <Link to="/landing" className="group flex items-center gap-3" aria-label="WarpTrace landing page">
          <span className="flex h-9 w-9 items-center justify-center rounded-sm border border-brass-500/35 bg-brass-500/10 text-brass-300 shadow-brass">
            <WarpTraceMark className="h-5 w-5" />
          </span>
          <span className="leading-none">
            <span className="block text-[15px] font-semibold tracking-[-0.015em] text-ivory-50">
              WarpTrace
            </span>
            <span className="mt-1 block text-[10px] uppercase tracking-[0.18em] text-ivory-600">
              Incident intelligence
            </span>
          </span>
        </Link>

        <nav className="hidden items-center gap-1 lg:flex" aria-label="Landing sections">
          {links.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="rounded-sm px-3 py-2 text-[13px] text-ivory-400 transition-colors hover:bg-graphite-800/70 hover:text-ivory-100"
            >
              {link.label}
            </a>
          ))}
        </nav>

        <div className="hidden items-center gap-2 lg:flex">
          <Link
            to="/investigations"
            className="rounded-sm px-3 py-2 text-[13px] text-ivory-400 transition-colors hover:text-ivory-100"
          >
            Investigations
          </Link>
          <Link
            to="/chat"
            className="inline-flex h-9 items-center gap-2 rounded-sm border border-brass-400/60 bg-brass-300 px-4 text-[13px] font-medium text-graphite-950 transition-colors hover:bg-brass-200"
          >
            Open console
            <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          className="inline-flex h-9 w-9 items-center justify-center rounded-sm border border-graphite-600 text-ivory-200 lg:hidden"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
        >
          {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      <AnimatePresence>
        {open ? (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}
            className="overflow-hidden border-t border-graphite-800 bg-graphite-950/96 lg:hidden"
          >
            <div className="mx-auto grid max-w-[1440px] gap-1 px-5 py-5 sm:px-8">
              {links.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  onClick={() => setOpen(false)}
                  className="rounded-sm px-3 py-2.5 text-sm text-ivory-300 hover:bg-graphite-850 hover:text-ivory-50"
                >
                  {link.label}
                </a>
              ))}
              <Link
                to="/investigations"
                onClick={() => setOpen(false)}
                className="rounded-sm px-3 py-2.5 text-sm text-ivory-300 hover:bg-graphite-850 hover:text-ivory-50"
              >
                Investigations
              </Link>
              <Link
                to="/chat"
                onClick={() => setOpen(false)}
                className="mt-3 inline-flex h-10 items-center justify-center gap-2 rounded-sm border border-brass-400/60 bg-brass-300 px-4 text-sm font-medium text-graphite-950"
              >
                Open console
                <ArrowUpRight className="h-4 w-4" />
              </Link>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </header>
  );
}
