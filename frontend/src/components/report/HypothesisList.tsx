import { FlaskConical, MessageSquareQuote } from "lucide-react";
import { useState } from "react";
import type { Hypothesis } from "../../types/report";
import { agentLabel } from "../../lib/constants";
import { formatPercent } from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { CollapsibleText } from "../ui/CollapsibleText";
import { EmptyState } from "../ui/Panel";
import { HypothesisStatusBadge } from "../ui/StatusBadge";

const PREVIEW = 4;

function arr<T>(value: readonly T[] | null | undefined): readonly T[] {
  return Array.isArray(value) ? value : [];
}

/** Observations list: each item clamped, lists longer than PREVIEW folded. */
function ObservationList({ items, dotClassName }: { items: readonly string[]; dotClassName: string }) {
  const [showAll, setShowAll] = useState(false);
  if (items.length === 0) {
    return <p className="text-[11px] text-ivory-600">None recorded</p>;
  }
  const shown = showAll ? items : items.slice(0, PREVIEW);
  return (
    <div>
      <ul className="space-y-1 text-[11px] leading-relaxed text-ivory-400">
        {shown.map((observation, index) => (
          <li key={index} className="flex gap-1.5">
            <span className={`mt-1.5 h-1 w-1 shrink-0 rounded-full ${dotClassName}`} />
            <CollapsibleText text={String(observation ?? "")} maxChars={220} maxLines={3} />
          </li>
        ))}
      </ul>
      {items.length > PREVIEW ? (
        <button
          type="button"
          onClick={() => setShowAll((value) => !value)}
          aria-expanded={showAll}
          className="mt-1 text-[11px] text-brass-200 hover:text-brass-100"
        >
          {showAll ? "Show fewer" : `Show all ${items.length}`}
        </button>
      ) : null}
    </div>
  );
}

function EvidenceIds({ ids, className }: { ids: readonly string[]; className: string }) {
  if (ids.length === 0) return null;
  return (
    <div className="mt-1.5 flex flex-wrap gap-1">
      {ids.slice(0, 12).map((id) => (
        <span key={id} className={`mono rounded-xs border px-1 py-0.5 text-[10px] ${className}`}>
          {id}
        </span>
      ))}
      {ids.length > 12 ? (
        <span className="px-1 py-0.5 text-[10px] text-ivory-600">+{ids.length - 12} more</span>
      ) : null}
    </div>
  );
}

export function HypothesisList({
  hypotheses,
}: {
  hypotheses: readonly Hypothesis[] | null | undefined;
}) {
  const items = arr(hypotheses).filter((item): item is Hypothesis => Boolean(item));

  if (items.length === 0) {
    return (
      <EmptyState
        icon={<MessageSquareQuote className="h-5 w-5" />}
        title="No hypotheses recorded"
        description="The specialist debate did not write hypotheses into this report."
      />
    );
  }

  return (
    <ul className="space-y-3">
      {items.map((hypothesis, index) => {
        const confidence =
          typeof hypothesis.confidence === "number" && Number.isFinite(hypothesis.confidence)
            ? Math.max(0, Math.min(1, hypothesis.confidence))
            : null;
        const experiments = arr(hypothesis.proposed_experiments);
        return (
          <li
            key={hypothesis.hypothesis_id ?? index}
            className="rounded-sm border border-graphite-700 bg-graphite-925 p-3.5"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="steel">{agentLabel(hypothesis.agent_id)}</Badge>
              <HypothesisStatusBadge status={hypothesis.status} />
              <span className="mono text-[10px] text-ivory-600">{hypothesis.hypothesis_id}</span>
              <span className="ml-auto inline-flex items-center gap-2 text-2xs text-ivory-500">
                confidence
                <span className="mono text-ivory-200">
                  {confidence === null ? "—" : formatPercent(confidence * 100, 0)}
                </span>
                <span className="h-1 w-16 overflow-hidden rounded-full bg-graphite-700">
                  <span
                    className="block h-full rounded-full bg-brass-400/70"
                    style={{ width: `${Math.round((confidence ?? 0) * 100)}%` }}
                  />
                </span>
              </span>
            </div>
            <div className="mt-2">
              <CollapsibleText
                text={hypothesis.claim ?? ""}
                maxChars={360}
                maxLines={4}
                className="text-xs leading-relaxed text-ivory-200"
              />
            </div>

            <div className="mt-3 grid gap-3 md:grid-cols-2">
              <div>
                <div className="label-caps mb-1 text-sage-300">Supporting</div>
                <ObservationList
                  items={arr(hypothesis.supporting_observations)}
                  dotClassName="bg-sage-400/70"
                />
                <EvidenceIds
                  ids={arr(hypothesis.supporting_evidence_ids)}
                  className="border-sage-500/20 bg-sage-500/[0.06] text-sage-200"
                />
              </div>
              <div>
                <div className="label-caps mb-1 text-rust-300">Contradicting</div>
                <ObservationList
                  items={arr(hypothesis.contradicting_observations)}
                  dotClassName="bg-rust-400/70"
                />
                <EvidenceIds
                  ids={arr(hypothesis.contradicting_evidence_ids)}
                  className="border-rust-400/20 bg-rust-500/[0.06] text-rust-200"
                />
              </div>
            </div>

            {experiments.length > 0 ? (
              <div className="mt-3 border-t border-graphite-700 pt-2.5">
                <div className="label-caps mb-1 flex items-center gap-1.5">
                  <FlaskConical className="h-3 w-3" />
                  Proposed experiments
                </div>
                <ObservationList items={experiments} dotClassName="bg-ivory-600" />
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
