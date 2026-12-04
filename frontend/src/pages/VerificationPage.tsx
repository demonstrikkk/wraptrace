import {
  CheckCircle2,
  MinusCircle,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useRunInventory } from "../hooks/useRuns";
import { isVerification } from "../components/report/VerificationGates";
import { formatDateTime, humanize, timeAgo } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { ErrorState } from "../components/layout/ErrorState";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { SkeletonTable } from "../components/ui/Skeleton";
import { ModeBadge, RunStatusBadge, VerdictBadge } from "../components/ui/StatusBadge";
import { Tabs } from "../components/ui/Tabs";

type VerificationFilter = "all" | "PASS" | "REJECT" | "INCONCLUSIVE" | "not_run";

export function VerificationPage() {
  const inventory = useRunInventory(24);
  const [filter, setFilter] = useState<VerificationFilter>("all");

  const rows = useMemo(() => {
    return inventory.snapshots.map((snapshot) => {
      const verification =
        snapshot.final_report && isVerification(snapshot.final_report.verification)
          ? snapshot.final_report.verification
          : null;
      return {
        snapshot,
        verification,
        status: verification?.status ?? "not run",
      };
    });
  }, [inventory.snapshots]);

  const counts = useMemo(() => {
    return {
      all: rows.length,
      PASS: rows.filter((row) => row.status === "PASS").length,
      REJECT: rows.filter((row) => row.status === "REJECT").length,
      INCONCLUSIVE: rows.filter((row) => row.status === "INCONCLUSIVE").length,
      not_run: rows.filter((row) => row.status === "not run" || !row.verification).length,
    };
  }, [rows]);

  const filtered = rows.filter((row) => {
    if (filter === "all") return true;
    if (filter === "not_run") return !row.verification;
    return row.verification?.status === filter;
  });

  const fixtureBlocked = rows.filter((row) => row.verification?.blocked_by_fixture).length;

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        eyebrow="Verification center"
        title="Evidence-backed verdicts, never inferred"
        description="Four gates decide whether a candidate patch is safe: build, correctness, quality and performance. A mandatory gate backed by fixture data can never contribute to a PASS."
        actions={
          <Button size="sm" variant="secondary" onClick={inventory.reload} loading={inventory.loading}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        }
        meta={
          <>
            <Badge tone="sage" dot>
              {counts.PASS} PASS
            </Badge>
            <Badge tone="brass" dot>
              {counts.INCONCLUSIVE} INCONCLUSIVE
            </Badge>
            <Badge tone="rust" dot>
              {counts.REJECT} REJECT
            </Badge>
            <Badge tone="neutral">
              {fixtureBlocked} fixture-blocked
            </Badge>
          </>
        }
      />

      {inventory.error ? (
        <ErrorState message={inventory.error} onRetry={inventory.reload} />
      ) : (
        <>
          <Reveal delay={0.04} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <CommandStat
              label="PASS"
              value={counts.PASS}
              detail="live mandatory gates"
              icon={<CheckCircle2 className="h-4 w-4" />}
              tone="sage"
              meter={counts.PASS}
              meterMax={Math.max(1, counts.all)}
            />
            <CommandStat
              label="INCONCLUSIVE"
              value={counts.INCONCLUSIVE}
              detail="evidence not decisive"
              icon={<MinusCircle className="h-4 w-4" />}
              tone="brass"
              meter={counts.INCONCLUSIVE}
              meterMax={Math.max(1, counts.all)}
            />
            <CommandStat
              label="REJECT"
              value={counts.REJECT}
              detail="mandatory gate failed"
              icon={<XCircle className="h-4 w-4" />}
              tone="rust"
              meter={counts.REJECT}
              meterMax={Math.max(1, counts.all)}
            />
            <CommandStat
              label="Fixture-blocked"
              value={fixtureBlocked}
              detail="provenance caps verdict"
              icon={<ShieldAlert className="h-4 w-4" />}
              tone={fixtureBlocked > 0 ? "brass" : "neutral"}
              meter={fixtureBlocked}
              meterMax={Math.max(1, counts.all)}
            />
          </Reveal>

          <Callout tone="info" title="Why a fixture run cannot pass">
            The verifier requires every mandatory gate to be backed by live tooling before it will
            return PASS. Fixture gates are still shown with their individual results, but the report
            records <span className="mono">blocked_by_fixture = true</span> and returns INCONCLUSIVE.
          </Callout>

          <Panel>
            <PanelHeader
              title="Gate matrix"
              description="Every verification result in the recent run window, including runs where verification never ran."
              icon={<ShieldCheck className="h-4 w-4" />}
              actions={
                <Tabs
                  items={[
                    { value: "all", label: "All", count: counts.all },
                    { value: "PASS", label: "PASS", count: counts.PASS },
                    { value: "REJECT", label: "REJECT", count: counts.REJECT },
                    { value: "INCONCLUSIVE", label: "INCONCLUSIVE", count: counts.INCONCLUSIVE },
                    { value: "not_run", label: "Not run", count: counts.not_run },
                  ]}
                  value={filter}
                  onChange={setFilter}
                  ariaLabel="Filter verification results"
                />
              }
            />
            {inventory.loading ? (
              <SkeletonTable rows={7} />
            ) : filtered.length === 0 ? (
              <EmptyState
                icon={<ShieldCheck className="h-5 w-5" />}
                title="No verification results"
                description="No runs match this verification filter."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[52rem] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-graphite-700/70 text-2xs uppercase tracking-[0.1em] text-ivory-600">
                      <th className="px-4 py-2.5 font-medium">Run</th>
                      <th className="px-4 py-2.5 font-medium">Verdict</th>
                      <th className="px-4 py-2.5 font-medium">Gates</th>
                      <th className="px-4 py-2.5 font-medium">Failed</th>
                      <th className="px-4 py-2.5 font-medium">Provenance</th>
                      <th className="px-4 py-2.5 font-medium">Run status</th>
                      <th className="px-4 py-2.5 font-medium">Recorded</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-graphite-700/50">
                    {filtered.map(({ snapshot, verification }) => {
                      const failed = verification?.failed_gates.length ?? 0;
                      const failedMandatory =
                        verification?.gates.filter((gate) => gate.mandatory && !gate.passed).length ??
                        0;
                      return (
                        <tr key={snapshot.run_id} className="group hover:bg-graphite-850/50">
                          <td className="px-4 py-3">
                            <Link
                              to={`/verification/${encodeURIComponent(snapshot.run_id)}`}
                              className="mono text-xs text-ivory-100 group-hover:text-brass-100"
                            >
                              {snapshot.run_id}
                            </Link>
                            <div className="mt-1">
                              <ModeBadge mode={snapshot.run_mode} />
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <VerdictBadge verdict={verification?.status} />
                          </td>
                          <td className="px-4 py-3 text-xs text-ivory-400">
                            {verification ? (
                              <span className="mono">
                                {verification.gates.filter((gate) => gate.passed).length} /{" "}
                                {verification.gates.length}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="px-4 py-3">
                            {failed > 0 || failedMandatory > 0 ? (
                              <Badge tone="rust">
                                {failedMandatory} mandatory · {failed} total
                              </Badge>
                            ) : (
                              <span className="text-xs text-ivory-600">none</span>
                            )}
                          </td>
                          <td className="px-4 py-3">
                            {verification?.blocked_by_fixture ? (
                              <Badge tone="brass" dot>
                                fixture
                              </Badge>
                            ) : verification ? (
                              <Badge tone="sage">live</Badge>
                            ) : (
                              <span className="text-xs text-ivory-600">—</span>
                            )}
                          </td>
                          <td className="px-4 py-3">
                            <RunStatusBadge status={snapshot.status} />
                          </td>
                          <td
                            className="px-4 py-3 text-xs text-ivory-500"
                            title={formatDateTime(snapshot.finished_at ?? snapshot.created_at)}
                          >
                            {timeAgo(snapshot.finished_at ?? snapshot.created_at)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <div className="border-t border-graphite-700/60 px-4 py-2.5 text-2xs text-ivory-600">
              Showing the most recent {Math.min(24, inventory.snapshots.length)} runs.{" "}
              {filter !== "all" ? `Filtered by ${humanize(filter)}.` : ""}
            </div>
          </Panel>
        </>
      )}
    </CommandPage>
  );
}
