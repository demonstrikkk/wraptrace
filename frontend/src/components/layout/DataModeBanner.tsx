import { Database, PlugZap, ShieldAlert } from "lucide-react";
import { useDataMode } from "../../data/DataModeProvider";
import { Button } from "../ui/Button";
import { cn } from "../../lib/utils";

export function DataModeBanner({ className }: { className?: string }) {
  const { isDemo, isLive, health, retryLive, probing, probeError } = useDataMode();

  if (isDemo) {
    return (
      <div
        className={cn(
          "flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-brass-500/25 bg-brass-500/[0.07] px-4 py-2.5 text-xs text-brass-100",
          className,
        )}
      >
        <Database className="h-3.5 w-3.5 shrink-0" />
        <span className="font-medium">Demo mode</span>
        <span className="text-brass-200/70">
          The live API was not reachable. Every screen is populated from bundled fixture reports
          captured by the real backend; nothing here is a live result.
        </span>
        {probeError ? (
          <span className="mono hidden rounded-xs border border-brass-500/25 px-1.5 py-0.5 text-[11px] text-brass-200/60 xl:inline">
            {probeError}
          </span>
        ) : null}
        <Button
          size="xs"
          variant="outline"
          className="ml-auto border-brass-500/40 text-brass-100 hover:border-brass-300/60"
          loading={probing}
          onClick={() => void retryLive()}
        >
          <PlugZap className="h-3 w-3" />
          Retry live API
        </Button>
      </div>
    );
  }

  if (isLive && health) {
    const fixtureLayers = (["sie", "llm", "tools"] as const).filter(
      (layer) => health.modes[layer] === "fixture",
    );
    if (fixtureLayers.length === 0 && health.modes.run_mode === "live") return null;
    return (
      <div
        className={cn(
          "flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-steel-400/20 bg-steel-400/[0.06] px-4 py-2 text-xs text-steel-100",
          className,
        )}
      >
        <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
        <span className="font-medium">Live API connected</span>
        <span className="text-steel-200/70">
          Execution layers are fixture-backed
          {fixtureLayers.length > 0 ? ` (${fixtureLayers.join(", ")})` : ""}. Fixture evidence can
          never produce a PASS verdict, and the verification screen labels it explicitly.
        </span>
      </div>
    );
  }

  return null;
}
