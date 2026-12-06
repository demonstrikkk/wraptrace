import { useState } from "react";
import { Check, X } from "lucide-react";
import type { ArtifactEnvelope } from "../../types/api";
import { ArtifactFrame } from "./ArtifactFrame";
import { Button } from "../ui/Button";
import { na } from "./format";
import { useDataMode } from "../../data/DataModeProvider";
import { describeApiError } from "../../lib/errors";

/**
 * Renders an `approval` Artifact with Approve/Reject controls that call the
 * existing backend patch approval endpoint. Never optimistically marks the
 * artifact decided — the displayed state only changes once the backend
 * confirms or emits an updated artifact (the caller re-renders this card
 * from the next envelope revision).
 *
 * Validates: Requirements 11.6, 13.3, 13.4, 13.5, 13.6, 13.7
 */
export function ApprovalCard({
  envelope,
  onSelect,
  interrupted = false,
}: {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}) {
  const { client } = useDataMode();
  const [pending, setPending] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const payload = envelope.payload;
  const candidateId = typeof payload.candidate_id === "string" ? payload.candidate_id : undefined;
  const patchRef = typeof payload.patch_ref === "string" ? payload.patch_ref : undefined;
  const decision = typeof payload.decision === "string" ? payload.decision : "pending";

  const actions = envelope.actions ?? [];
  const approveAction = actions.find((action) => action.id === "approve");
  const rejectAction = actions.find((action) => action.id === "reject");
  const showControls = decision === "pending" && (approveAction || rejectAction);

  async function decide(approved: boolean) {
    setPending(approved ? "approve" : "reject");
    setError(null);
    try {
      await client.decideApproval(envelope.run_id, {
        approved,
        approver: "web-user",
        comment: "",
      });
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setPending(null);
    }
  }

  return (
    <ArtifactFrame
      title="Approval"
      status={envelope.status}
      interrupted={interrupted}
      provenance={envelope.provenance}
      onSelect={onSelect}
    >
      <div className="space-y-2 text-xs text-ivory-400">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
          <dt className="text-ivory-600">Candidate</dt>
          <dd className="mono text-ivory-300">{na(candidateId ?? patchRef)}</dd>
          <dt className="text-ivory-600">Decision</dt>
          <dd className="mono text-ivory-300">{na(decision)}</dd>
        </dl>

        {error ? (
          <p role="alert" className="rounded-xs border border-rust-400/35 bg-rust-500/10 px-2 py-1 text-[11px] text-rust-200">
            {error}
          </p>
        ) : null}

        {showControls ? (
          <div className="flex items-center gap-2 pt-1">
            <Button
              size="sm"
              variant="primary"
              disabled={pending !== null}
              loading={pending === "approve"}
              onClick={() => void decide(true)}
            >
              <Check className="h-3.5 w-3.5" />
              Approve
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={pending !== null}
              loading={pending === "reject"}
              onClick={() => void decide(false)}
            >
              <X className="h-3.5 w-3.5" />
              Reject
            </Button>
          </div>
        ) : null}
      </div>
    </ArtifactFrame>
  );
}
