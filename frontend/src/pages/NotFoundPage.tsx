import { Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/Panel";

export function NotFoundPage() {
  return (
    <div className="panel">
      <EmptyState
        icon={<Compass className="h-5 w-5" />}
        title="Route not found"
        description="This console only exposes the conversation, overview, investigation, history, patch, verification and tool views."
        action={
          <Button asChild size="sm" variant="secondary">
            <Link to="/overview">Return to overview</Link>
          </Button>
        }
      />
    </div>
  );
}
