import { AlertOctagon, RotateCw } from "lucide-react";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/Panel";

export function ErrorState({
  title = "Could not load this view",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="panel">
      <EmptyState
        icon={<AlertOctagon className="h-5 w-5 text-rust-300" />}
        title={title}
        description={message}
        action={
          onRetry ? (
            <Button size="sm" variant="secondary" onClick={onRetry}>
              <RotateCw className="h-3.5 w-3.5" />
              Try again
            </Button>
          ) : null
        }
      />
    </div>
  );
}
