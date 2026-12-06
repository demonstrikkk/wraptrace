import { Ban } from "lucide-react";
import { useState } from "react";
import { describeApiError } from "../../../lib/errors";
import { useDataMode } from "../../../data/DataModeProvider";
import { applyRunSnapshot } from "../../../data/RunStore";
import { Button } from "../../ui/Button";

/** Statuses a run can still be cancelled from (Req 17.12). */
const CANCELLABLE = new Set(["queued", "running", "awaiting_approval"]);

export function isCancellable(status: string | null | undefined): boolean {
  return CANCELLABLE.has(status ?? "");
}

/**
 * Two-step cancel control: the first click asks for confirmation, the second
 * calls `client.cancelRun` and merges the returned snapshot into the RunStore.
 */
export function CancelRunButton({
  runId,
  status,
  size = "sm",
}: {
  runId: string;
  status: string | null | undefined;
  size?: "xs" | "sm";
}) {
  const { client } = useDataMode();
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isCancellable(status)) return null;

  async function cancel() {
    setPending(true);
    setError(null);
    try {
      const next = await client.cancelRun(runId);
      applyRunSnapshot(runId, next);
      setConfirming(false);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setPending(false);
    }
  }

  if (!confirming) {
    return (
      <Button
        size={size}
        variant="outline"
        onClick={() => setConfirming(true)}
        aria-label="Cancel run"
        title={error ?? "Cancel this run"}
      >
        <Ban className="h-3.5 w-3.5" />
        Cancel run
      </Button>
    );
  }

  return (
    <span className="inline-flex items-center gap-1.5" role="group" aria-label="Confirm cancel">
      <Button size={size} variant="danger" onClick={cancel} loading={pending} disabled={pending}>
        Confirm cancel
      </Button>
      <Button
        size={size}
        variant="ghost"
        onClick={() => setConfirming(false)}
        disabled={pending}
      >
        Keep running
      </Button>
      {error ? (
        <span role="alert" className="text-[10px] text-rust-300">
          {error}
        </span>
      ) : null}
    </span>
  );
}
