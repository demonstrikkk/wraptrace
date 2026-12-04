import { Check, ShieldCheck, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { RunSnapshot } from "../../types/api";
import { useDataMode } from "../../data/DataModeProvider";
import { describeApiError } from "../../hooks/useAsync";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { Dialog, DialogBody, DialogContent, DialogFooter, DialogHeader } from "../ui/Dialog";
import { Field, Input, Textarea } from "../ui/Field";

const APPROVER_KEY = "wraptrace.approver";

export function ApprovalDialog({
  runId,
  open,
  mode,
  onOpenChange,
  onDecided,
  changeCount,
  promotable = true,
}: {
  runId: string;
  open: boolean;
  mode: "approve" | "reject";
  onOpenChange: (open: boolean) => void;
  onDecided: (snapshot: RunSnapshot) => void;
  changeCount: number;
  promotable?: boolean;
}) {
  const { client } = useDataMode();
  const [approver, setApprover] = useState("");
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setComment("");
    try {
      setApprover(window.localStorage.getItem(APPROVER_KEY) ?? "");
    } catch {
      setApprover("");
    }
  }, [open, mode]);

  const approving = mode === "approve";
  const trimmedApprover = approver.trim();
  const approverInvalid = trimmedApprover.length === 0 || trimmedApprover.length > 120;
  const commentInvalid = comment.length > 2000 || (!approving && comment.trim().length < 5);

  async function submit() {
    if (approverInvalid || commentInvalid) return;
    setSubmitting(true);
    setError(null);
    try {
      const snapshot = await client.decideApproval(runId, {
        approved: approving,
        approver: trimmedApprover,
        comment: comment.trim(),
      });
      try {
        window.localStorage.setItem(APPROVER_KEY, trimmedApprover);
      } catch {
        // Storage may be unavailable; the decision already succeeded.
      }
      onDecided(snapshot);
      onOpenChange(false);
    } catch (cause) {
      setError(describeApiError(cause));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!submitting ? onOpenChange(next) : undefined)}>
      <DialogContent>
        <DialogHeader
          title={approving ? "Approve candidate patch" : "Reject candidate patch"}
          description={
            approving
              ? promotable
                ? `Approval allows WarpTrace to promote ${changeCount} verified file change${changeCount === 1 ? "" : "s"} to the original repository after a final stale-candidate check.`
                : "Verification did not permit promotion. Approval records the operator decision for audit only and leaves the repository untouched."
              : "The patch will not be promoted. Record why so the decision remains auditable."
          }
        />
        <DialogBody className="space-y-4">
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Field
            label="Operator"
            htmlFor="approval-approver"
            required
            hint={`${approver.length}/120`}
            error={approver.length > 120 ? "Use 120 characters or fewer" : undefined}
          >
            <Input
              id="approval-approver"
              value={approver}
              onChange={(event) => setApprover(event.target.value)}
              placeholder="Your name or operator handle"
              autoComplete="name"
              maxLength={200}
            />
          </Field>
          <Field
            label="Comment"
            htmlFor="approval-comment"
            required={!approving}
            hint={`${comment.length}/2000`}
            description={
              approving
                ? "Optional context for the audit trail."
                : "A rejection needs a short rationale (at least 5 characters)."
            }
            error={
              comment.length > 2000
                ? "Use 2000 characters or fewer"
                : !approving && comment.trim().length > 0 && comment.trim().length < 5
                  ? "Add a little more detail"
                  : undefined
            }
          >
            <Textarea
              id="approval-comment"
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              placeholder={
                approving
                  ? promotable
                    ? "Why is this patch safe to promote?"
                    : "Why should this decision be recorded?"
                  : "What is wrong with this candidate patch?"
              }
              maxLength={2200}
            />
          </Field>
          <p className="text-2xs leading-relaxed text-ivory-600">
            The decision is only recorded when the backend confirms it. This dialog will report an
            error instead of showing a success state if the API rejects the request.
          </p>
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)} disabled={submitting}>
            Cancel
          </Button>
          <Button
            variant={approving ? "primary" : "danger"}
            size="sm"
            loading={submitting}
            disabled={approverInvalid || commentInvalid}
            onClick={() => void submit()}
          >
            {approving ? <Check className="h-3.5 w-3.5" /> : <X className="h-3.5 w-3.5" />}
            {approving
              ? promotable
                ? "Confirm approval"
                : "Record approval"
              : "Confirm rejection"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ApprovalShieldIcon({ rejecting }: { rejecting?: boolean }) {
  return rejecting ? (
    <X className="h-4 w-4 text-rust-300" />
  ) : (
    <ShieldCheck className="h-4 w-4 text-brass-200" />
  );
}
