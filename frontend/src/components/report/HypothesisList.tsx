import { FlaskConical, MessageSquareQuote } from "lucide-react";
import type { Hypothesis } from "../../types/report";
import { agentLabel } from "../../lib/constants";
import { formatPercent } from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/Panel";
import { HypothesisStatusBadge } from "../ui/StatusBadge";

export function HypothesisList({ hypotheses }: { hypotheses: Hypothesis[] }) {
  if (hypotheses.length === 0) {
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
      {hypotheses.map((hypothesis) => (
        <li
          key={hypothesis.hypothesis_id}
          className="rounded-sm border border-graphite-700/70 bg-graphite-925/50 p-3.5"
        >
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="steel">{agentLabel(hypothesis.agent_id)}</Badge>
            <HypothesisStatusBadge status={hypothesis.status} />
            <span className="mono text-[10px] text-ivory-600">{hypothesis.hypothesis_id}</span>
            <span className="ml-auto inline-flex items-center gap-2 text-2xs text-ivory-500">
              confidence
              <span className="mono text-ivory-200">
                {formatPercent(hypothesis.confidence * 100, 0)}
              </span>
              <span className="h-1 w-16 overflow-hidden rounded-full bg-graphite-700">
                <span
                  className="block h-full rounded-full bg-brass-400/70"
                  style={{ width: `${Math.round(hypothesis.confidence * 100)}%` }}
                />
              </span>
            </span>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-ivory-200">{hypothesis.claim}</p>

          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <div>
              <div className="label-caps mb-1 text-sage-300">Supporting</div>
              {hypothesis.supporting_observations.length > 0 ? (
                <ul className="space-y-1 text-[11px] leading-relaxed text-ivory-400">
                  {hypothesis.supporting_observations.map((observation, index) => (
                    <li key={index} className="flex gap-1.5">
                      <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-sage-400/70" />
                      <span>{observation}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[11px] text-ivory-600">None recorded</p>
              )}
              {hypothesis.supporting_evidence_ids.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {hypothesis.supporting_evidence_ids.map((id) => (
                    <span
                      key={id}
                      className="mono rounded-xs border border-sage-500/20 bg-sage-500/[0.06] px-1 py-0.5 text-[10px] text-sage-200"
                    >
                      {id}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
            <div>
              <div className="label-caps mb-1 text-rust-300">Contradicting</div>
              {hypothesis.contradicting_observations.length > 0 ? (
                <ul className="space-y-1 text-[11px] leading-relaxed text-ivory-400">
                  {hypothesis.contradicting_observations.map((observation, index) => (
                    <li key={index} className="flex gap-1.5">
                      <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-rust-400/70" />
                      <span>{observation}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[11px] text-ivory-600">None recorded</p>
              )}
              {hypothesis.contradicting_evidence_ids.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {hypothesis.contradicting_evidence_ids.map((id) => (
                    <span
                      key={id}
                      className="mono rounded-xs border border-rust-400/20 bg-rust-500/[0.06] px-1 py-0.5 text-[10px] text-rust-200"
                    >
                      {id}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          </div>

          {hypothesis.proposed_experiments.length > 0 ? (
            <div className="mt-3 border-t border-graphite-700/50 pt-2.5">
              <div className="label-caps mb-1 flex items-center gap-1.5">
                <FlaskConical className="h-3 w-3" />
                Proposed experiments
              </div>
              <ul className="space-y-1 text-[11px] text-ivory-400">
                {hypothesis.proposed_experiments.map((experiment, index) => (
                  <li key={index}>{experiment}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
