import {
  Activity,
  AlertTriangle,
  BadgeCheck,
  Boxes,
  FileText,
  FlaskConical,
  GitPullRequest,
  HelpCircle,
  ShieldQuestion,
  TerminalSquare,
  Users,
  Wrench,
} from "lucide-react";
import { motion } from "framer-motion";
import type { CardIcon, CardSpec } from "../../genui/registry";
import { provenanceLabel, provenanceTone } from "../../genui/registry";
import { useGenUIMotion } from "../../genui/motion";
import { Badge } from "../ui/Badge";
import { classNamesForTone, cn, formatTime, humanize } from "../../lib/utils";

const ICONS: Record<CardIcon, typeof Activity> = {
  experiment: FlaskConical,
  evidence: BadgeCheck,
  consensus: Users,
  verification: ShieldQuestion,
  report: FileText,
  patch: GitPullRequest,
  approval: Activity,
  diagnostics: Boxes,
  debate: Users,
  tool: Wrench,
  error: AlertTriangle,
  generic: HelpCircle,
};

export function CardIconChip({ icon, tone }: { icon: CardIcon; tone: CardSpec["tone"] }) {
  const Icon = ICONS[icon] ?? TerminalSquare;
  return (
    <span
      className={cn(
        "flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border",
        classNamesForTone(tone),
      )}
      aria-hidden="true"
    >
      <Icon className="h-3.5 w-3.5" />
    </span>
  );
}

/**
 * One backend event, rendered as evidence the user can read.
 *
 * Fixture-derived content carries a provenance badge: a demo value must never
 * read as a live measurement, so provenance is part of the card shell rather
 * than an optional decoration.
 */
export function EventCard({
  spec,
  density = "compact",
}: {
  spec: CardSpec;
  density?: "compact" | "comfortable";
}) {
  const motionPresets = useGenUIMotion();
  const showProvenance = spec.provenance === "fixture" || spec.provenance === "mixed";
  const compact = density === "compact";

  return (
    <motion.article
      initial="hidden"
      animate="visible"
      variants={motionPresets.card}
      transition={motionPresets.cardTransition}
      className={cn(
        "group relative overflow-hidden rounded-sm border bg-graphite-925/55",
        spec.tone === "rust"
          ? "border-rust-400/30"
          : spec.tone === "brass"
            ? "border-brass-500/25"
            : "border-graphite-700/70",
        compact ? "px-3 py-2.5" : "px-3.5 py-3",
      )}
    >
      <div className="flex items-start gap-2.5">
        <CardIconChip icon={spec.icon} tone={spec.tone} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h4
              className={cn(
                "min-w-0 truncate font-medium text-ivory-100",
                compact ? "text-[11.5px]" : "text-xs",
              )}
            >
              {spec.title}
            </h4>
            {spec.badges.map((badge) => (
              <Badge key={badge.label} tone={badge.tone} className="text-[9px]">
                {badge.label}
              </Badge>
            ))}
            {showProvenance ? (
              <Badge tone={provenanceTone(spec.provenance)} dot className="text-[9px]">
                {provenanceLabel(spec.provenance)} data
              </Badge>
            ) : null}
            <span className="mono ml-auto shrink-0 text-[9px] text-ivory-700">
              {formatTime(typeof spec.raw.ts === "string" ? spec.raw.ts : null)}
            </span>
          </div>

          {spec.subtitle ? (
            <p className="mt-0.5 text-[10px] text-ivory-500">{spec.subtitle}</p>
          ) : null}

          {spec.body ? (
            <p
              className={cn(
                "mt-1 whitespace-pre-wrap break-words leading-relaxed",
                compact ? "text-[11px]" : "text-[11.5px]",
                spec.tone === "rust" ? "text-rust-100" : "text-ivory-300",
              )}
            >
              {spec.body}
            </p>
          ) : null}

          {spec.metrics.length > 0 ? (
            <dl className="mt-2 flex flex-wrap gap-1.5">
              {spec.metrics.map((metric) => (
                <div
                  key={`${metric.label}-${metric.value}`}
                  className="rounded-xs border border-graphite-700/60 bg-graphite-950/40 px-2 py-1"
                >
                  <dt className="text-[8.5px] uppercase tracking-[0.1em] text-ivory-600">
                    {metric.label}
                  </dt>
                  <dd className="mono text-[11px] text-ivory-100">{metric.value}</dd>
                </div>
              ))}
            </dl>
          ) : null}

          {spec.details.length > 0 ? (
            <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
              {spec.details.map((detail) => (
                <div key={`${detail.label}-${detail.value}`} className="flex items-baseline gap-1.5">
                  <dt className="text-[9px] uppercase tracking-[0.08em] text-ivory-600">
                    {detail.label}
                  </dt>
                  <dd className="mono text-[10px] text-ivory-300">{humanize(detail.value)}</dd>
                </div>
              ))}
            </dl>
          ) : null}

          {spec.files && spec.files.length > 0 ? (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {spec.files.slice(0, 6).map((file) => (
                <span
                  key={file}
                  className="mono rounded-xs border border-graphite-700 bg-graphite-925 px-1.5 py-0.5 text-[9px] text-ivory-500"
                >
                  {file}
                </span>
              ))}
            </div>
          ) : null}

          {spec.artifact ? (
            <p className="mono mt-1.5 truncate text-[9px] text-ivory-700" title={spec.artifact}>
              artifact · {spec.artifact}
            </p>
          ) : null}
        </div>
      </div>
    </motion.article>
  );
}
