import { CheckCircle2, ExternalLink, XCircle } from "lucide-react";
import type { EvidenceItem, GateResult, VerificationResult } from "../../types/report";
import { cn, formatPercent, stringifyValue, verdictTone } from "../../lib/utils";
import { Badge } from "../ui/Badge";
import { Callout } from "../ui/Callout";
import { ModeBadge, VerdictBadge } from "../ui/StatusBadge";

export function isVerification(
  value: VerificationResult | Record<string, never> | null | undefined,
): value is VerificationResult {
  return Boolean(value && "gates" in value && Array.isArray((value as VerificationResult).gates));
}

function GateCard({ gate }: { gate: GateResult }) {
  const detail = gate.detail || (gate.passed ? "Gate passed" : "Gate did not pass");
  const metrics = Object.entries(gate.metrics ?? {}).slice(0, 6);
  return (
    <div
      className={cn(
        "rounded-sm border bg-graphite-925/60 p-3.5",
        gate.passed ? "border-sage-500/25" : "border-rust-400/30",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          {gate.passed ? (
            <CheckCircle2 className="h-4 w-4 text-sage-300" />
          ) : (
            <XCircle className="h-4 w-4 text-rust-300" />
          )}
          <span className="text-xs font-semibold uppercase tracking-[0.08em] text-ivory-100">
            {gate.gate}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <ModeBadge mode={gate.source_mode} />
          {gate.mandatory ? (
            <Badge tone="neutral">Mandatory</Badge>
          ) : (
            <Badge tone="neutral">Optional</Badge>
          )}
        </div>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-ivory-400">{detail}</p>
      {metrics.length > 0 ? (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 border-t border-graphite-700/60 pt-2.5">
          {metrics.map(([key, value]) => (
            <div key={key} className="min-w-0">
              <dt className="truncate text-[10px] uppercase tracking-[0.08em] text-ivory-600">
                {key.replace(/_/g, " ")}
              </dt>
              <dd className="mono mt-0.5 truncate text-[11px] text-ivory-300">
                {typeof value === "number" && key.includes("rate")
                  ? formatPercent(value * 100, 1)
                  : stringifyValue(value).replace(/\n/g, " ")}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  );
}

export function VerificationGates({
  verification,
  evidence = [],
  artifactHref,
}: {
  verification: VerificationResult;
  evidence?: EvidenceItem[];
  artifactHref?: string | null;
}) {
  const evidenceById = new Map(evidence.map((item) => [item.evidence_id, item]));
  const failedEvidence = verification.failure_evidence_ids
    .map((id) => evidenceById.get(id))
    .filter((item): item is EvidenceItem => Boolean(item));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <VerdictBadge verdict={verification.status} />
        <Badge tone={verdictTone(verification.status)}>
          {verification.failed_gates.length} failed gate
          {verification.failed_gates.length === 1 ? "" : "s"}
        </Badge>
        {verification.blocked_by_fixture ? (
          <Badge tone="brass" dot>
            Fixture-blocked
          </Badge>
        ) : null}
        {verification.failure_category ? (
          <Badge tone="rust">Category: {verification.failure_category}</Badge>
        ) : null}
        {artifactHref ? (
          <a
            href={artifactHref}
            target="_blank"
            rel="noreferrer"
            className="ml-auto inline-flex items-center gap-1 text-2xs font-medium text-brass-200 hover:text-brass-100"
          >
            <ExternalLink className="h-3 w-3" />
            verification artifact
          </a>
        ) : null}
      </div>

      {verification.reason ? (
        <p className="max-w-3xl text-xs leading-relaxed text-ivory-400">{verification.reason}</p>
      ) : null}

      {verification.blocked_by_fixture ? (
        <Callout
          tone="warning"
          title="Fixture evidence cannot be treated as proof"
        >
          At least one mandatory gate ran against fixture data. This run cannot receive a PASS
          verdict regardless of the individual gate results. Reproduce against a live tool layer to
          obtain a decisive verdict.
        </Callout>
      ) : null}

      <div className="grid gap-3 md:grid-cols-2">
        {verification.gates.map((gate) => (
          <GateCard key={`${gate.gate}-${gate.source_mode}`} gate={gate} />
        ))}
      </div>

      {verification.failed_gates.length > 0 ? (
        <div className="rounded-sm border border-rust-400/25 bg-rust-500/[0.06] p-3.5">
          <div className="text-2xs font-semibold uppercase tracking-[0.12em] text-rust-200">
            Failed gates
          </div>
          <ul className="mt-2 space-y-1 text-xs text-rust-100">
            {verification.failed_gates.map((gate) => (
              <li key={gate} className="mono">
                {gate}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {failedEvidence.length > 0 ? (
        <div>
          <div className="label-caps mb-2">Evidence attached to the failure</div>
          <ul className="space-y-2">
            {failedEvidence.map((item) => (
              <li
                key={item.evidence_id}
                className="rounded-sm border border-graphite-700/70 bg-graphite-900/60 px-3 py-2"
              >
                <div className="flex items-center gap-2">
                  <span className="mono text-[11px] text-ivory-500">{item.evidence_id}</span>
                  <Badge tone="neutral">{item.kind}</Badge>
                  <ModeBadge mode={item.source_mode} />
                </div>
                <p className="mt-1 text-xs text-ivory-300">{item.summary}</p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
