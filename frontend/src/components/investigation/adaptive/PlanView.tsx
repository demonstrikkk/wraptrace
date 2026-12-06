import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Check, ChevronRight, Pencil, Plus, Trash2, X } from "lucide-react";
import { useDataMode } from "../../../data/DataModeProvider";
import { describeApiError } from "../../../lib/errors";
import type { Plan, PlanStep, RunSnapshot } from "../../../types/api";
import { Badge } from "../../ui/Badge";
import { Button } from "../../ui/Button";
import { Callout } from "../../ui/Callout";
import "./PlanView.css";

export type PlanStepStatus = "pending" | "awaiting approval" | "done" | "running" | "planned";

export type PlanEditOp = "add" | "remove" | "reorder" | "edit";

export interface PlanEdit {
  op: PlanEditOp;
  step_id: string;
}

export interface PlanViewProps {
  snapshot: RunSnapshot;
  onApproved?: (snapshot: RunSnapshot) => void;
}

const STATUS_TONE: Record<PlanStepStatus, "neutral" | "brass" | "sage" | "steel"> = {
  pending: "neutral",
  "awaiting approval": "brass",
  done: "sage",
  running: "steel",
  planned: "neutral",
};

const TERMINAL_DONE = new Set(["completed"]);

function currentNodeOf(snapshot: RunSnapshot): string | null {
  const direct = (snapshot as unknown as { current_node?: unknown }).current_node;
  if (typeof direct === "string" && direct) return direct;
  const fromMetrics = snapshot.metrics?.values?.current_node;
  return typeof fromMetrics === "string" && fromMetrics ? fromMetrics : null;
}

/** Deterministic per-step status derived from the run snapshot. */
export function deriveStepStatuses(snapshot: RunSnapshot, steps: PlanStep[]): PlanStepStatus[] {
  if (snapshot.status === "queued") return steps.map(() => "pending");
  if (snapshot.approval_request?.kind === "plan_approval") {
    return steps.map(() => "awaiting approval");
  }
  if (TERMINAL_DONE.has(snapshot.status)) return steps.map(() => "done");

  const agents = snapshot.agents ?? [];
  const node = currentNodeOf(snapshot);
  const fromAgents = steps.map((step): PlanStepStatus | null => {
    const matches = agents.filter((agent) => agent.agent_name === step.assigned_agent);
    if (matches.some((agent) => agent.status === "running")) return "running";
    if (matches.length > 0 && matches.every((agent) => agent.status === "completed")) return "done";
    return null;
  });

  const nodeIndex =
    node && snapshot.status === "running"
      ? steps.findIndex(
          (step) => step.id === node || step.assigned_agent === node || step.capability === node,
        )
      : -1;

  return steps.map((_, idx) => {
    const agentStatus = fromAgents[idx];
    if (agentStatus) return agentStatus;
    if (nodeIndex >= 0) {
      if (idx < nodeIndex) return "done";
      if (idx === nodeIndex) return "running";
    }
    return "planned";
  });
}

function clonePlan(plan: Plan): Plan {
  return { ...plan, steps: plan.steps.map((step) => ({ ...step })) };
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

let newStepCounter = 0;
function newStepId(existing: PlanStep[]): string {
  const ids = new Set(existing.map((step) => step.id));
  let id: string;
  do {
    newStepCounter += 1;
    id = `step-new-${newStepCounter}`;
  } while (ids.has(id));
  return id;
}

export function PlanView({ snapshot, onApproved }: PlanViewProps) {
  const { client } = useDataMode();
  const request = snapshot.approval_request;
  const awaitingPlanApproval =
    snapshot.status === "awaiting_approval" && request?.kind === "plan_approval";
  const sourcePlan: Plan | null = snapshot.plan ?? request?.plan ?? null;
  const runType = snapshot.run_type ?? request?.run_type ?? null;

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Plan | null>(sourcePlan ? clonePlan(sourcePlan) : null);
  const [edits, setEdits] = useState<PlanEdit[]>([]);
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Reset the draft whenever the server-side plan changes and the user is not editing.
  useEffect(() => {
    if (!editing) {
      setDraft(sourcePlan ? clonePlan(sourcePlan) : null);
      setEdits([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourcePlan, editing]);

  const shownPlan = editing && draft ? draft : sourcePlan;
  const statuses = useMemo(
    () => (shownPlan ? deriveStepStatuses(snapshot, shownPlan.steps) : []),
    [snapshot, shownPlan],
  );

  if (!shownPlan) {
    return (
      <section aria-label="Investigation plan" className="rounded-sm border border-graphite-700 bg-graphite-900 px-4 py-3">
        <p className="text-xs text-ivory-500">No plan has been produced for this run yet.</p>
      </section>
    );
  }

  const record = (op: PlanEditOp, stepId: string) =>
    setEdits((prev) =>
      op === "edit" && prev.some((e) => e.op === "edit" && e.step_id === stepId)
        ? prev
        : [...prev, { op, step_id: stepId }],
    );

  const updateSteps = (fn: (steps: PlanStep[]) => PlanStep[]) =>
    setDraft((prev) => (prev ? { ...prev, steps: fn(prev.steps) } : prev));

  const editStep = (idx: number, field: "description" | "assigned_agent", value: string) => {
    const step = draft?.steps[idx];
    if (!step) return;
    updateSteps((steps) => steps.map((s, i) => (i === idx ? { ...s, [field]: value } : s)));
    record("edit", step.id);
  };

  const moveStep = (idx: number, delta: -1 | 1) => {
    const target = idx + delta;
    const step = draft?.steps[idx];
    if (!step || !draft || target < 0 || target >= draft.steps.length) return;
    updateSteps((steps) => {
      const next = steps.slice();
      const [moved] = next.splice(idx, 1);
      if (moved) next.splice(target, 0, moved);
      return next;
    });
    record("reorder", step.id);
  };

  const removeStep = (idx: number) => {
    const step = draft?.steps[idx];
    if (!step) return;
    updateSteps((steps) => steps.filter((_, i) => i !== idx));
    record("remove", step.id);
  };

  const addStep = () => {
    if (!draft) return;
    const id = newStepId(draft.steps);
    updateSteps((steps) => [
      ...steps,
      { id, description: "", assigned_agent: "", capability: "custom" },
    ]);
    record("add", id);
  };

  const cancelEdit = () => {
    setEditing(false);
    setDraft(sourcePlan ? clonePlan(sourcePlan) : null);
    setEdits([]);
  };

  const submit = async (approved: boolean) => {
    setBusy(approved ? "approve" : "reject");
    setError(null);
    try {
      const payload =
        approved && edits.length > 0 && draft
          ? { approved, edited_plan: draft, edits }
          : { approved, edited_plan: null, edits: [] };
      const next = await client.approvePlan(snapshot.run_id, payload);
      setEditing(false);
      setEdits([]);
      onApproved?.(next);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(null);
    }
  };

  const invalidDraft =
    editing &&
    (!draft ||
      draft.steps.length === 0 ||
      draft.steps.some((s) => !s.description.trim() || !s.assigned_agent.trim()));

  const revisions = snapshot.plan_revisions ?? [];

  return (
    <section
      aria-label="Investigation plan"
      className="rounded-sm border border-graphite-700 bg-graphite-900"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-graphite-700 px-4 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold text-ivory-100">Plan</h3>
            {runType ? <Badge tone={runType === "complex" ? "brass" : "neutral"}>{runType}</Badge> : null}
          </div>
          <p className="mt-1 text-xs text-ivory-400">
            <span className="font-medium text-ivory-300">Why: </span>
            {shownPlan.requires_patch ? "requires a patch" : "no patch required"} ·{" "}
            {shownPlan.requires_verification ? "requires verification" : "no verification required"} ·{" "}
            {shownPlan.specialist_count} specialist{shownPlan.specialist_count === 1 ? "" : "s"}
          </p>
        </div>
        {awaitingPlanApproval ? <Badge tone="brass" dot>Awaiting approval</Badge> : null}
      </header>

      <ol className="space-y-1.5 px-4 py-3" aria-label="Plan steps">
        {shownPlan.steps.map((step, idx) => {
          const status = statuses[idx] ?? "planned";
          const n = idx + 1;
          return (
            <li
              key={step.id}
              className="plan-view__step flex items-start gap-3 rounded-xs border border-graphite-750 bg-graphite-925 px-3 py-2"
            >
              <span className="mono mt-0.5 w-5 shrink-0 text-right text-2xs text-ivory-600">{n}</span>
              {editing ? (
                <div className="flex min-w-0 flex-1 flex-col gap-1.5 sm:flex-row">
                  <label className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className="text-2xs text-ivory-500">Description</span>
                    <input
                      type="text"
                      value={step.description}
                      aria-label={`Step ${n} description`}
                      onChange={(e) => editStep(idx, "description", e.target.value)}
                      className="focus-ring rounded-xs border border-graphite-600 bg-graphite-950 px-2 py-1 text-xs text-ivory-100"
                    />
                  </label>
                  <label className="flex flex-col gap-0.5 sm:w-44">
                    <span className="text-2xs text-ivory-500">Agent</span>
                    <input
                      type="text"
                      value={step.assigned_agent}
                      aria-label={`Step ${n} agent`}
                      onChange={(e) => editStep(idx, "assigned_agent", e.target.value)}
                      className="mono focus-ring rounded-xs border border-graphite-600 bg-graphite-950 px-2 py-1 text-xs text-ivory-100"
                    />
                  </label>
                  <div className="flex items-end gap-1">
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Move step ${n} up`}
                      disabled={idx === 0}
                      onClick={() => moveStep(idx, -1)}
                    >
                      <ArrowUp className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Move step ${n} down`}
                      disabled={idx === shownPlan.steps.length - 1}
                      onClick={() => moveStep(idx, 1)}
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="danger"
                      aria-label={`Remove step ${n}`}
                      onClick={() => removeStep(idx)}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  <div className="min-w-0 flex-1">
                    <p className="text-xs leading-relaxed text-ivory-200">{step.description}</p>
                    <p className="mono mt-0.5 text-[11px] text-ivory-500">{step.assigned_agent}</p>
                  </div>
                  <Badge tone={STATUS_TONE[status]}>{status}</Badge>
                </>
              )}
            </li>
          );
        })}
        {shownPlan.steps.length === 0 ? (
          <li className="text-xs text-ivory-500">The plan has no steps.</li>
        ) : null}
      </ol>

      {awaitingPlanApproval ? (
        <div className="space-y-2 border-t border-graphite-700 px-4 py-3">
          {error ? (
            <Callout tone="danger" title="Plan decision failed">
              {error}
            </Callout>
          ) : null}
          {invalidDraft ? (
            <p className="text-2xs text-brass-200" role="status">
              Every step needs a description and an agent, and the plan needs at least one step.
            </p>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="primary"
              loading={busy === "approve"}
              disabled={busy !== null || invalidDraft}
              onClick={() => void submit(true)}
            >
              <Check className="h-3.5 w-3.5" />
              {editing && edits.length > 0 ? "Approve edited plan" : "Approve plan"}
            </Button>
            {editing ? (
              <>
                <Button type="button" size="sm" variant="outline" disabled={busy !== null} onClick={addStep}>
                  <Plus className="h-3.5 w-3.5" />
                  Add step
                </Button>
                <Button type="button" size="sm" variant="ghost" disabled={busy !== null} onClick={cancelEdit}>
                  Cancel edits
                </Button>
              </>
            ) : (
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={busy !== null}
                onClick={() => setEditing(true)}
              >
                <Pencil className="h-3.5 w-3.5" />
                Edit plan
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              variant="danger"
              loading={busy === "reject"}
              disabled={busy !== null}
              onClick={() => void submit(false)}
              className="ml-auto"
            >
              <X className="h-3.5 w-3.5" />
              Reject plan
            </Button>
          </div>
          {editing && edits.length > 0 ? (
            <p className="text-2xs text-ivory-500" aria-live="polite">
              {edits.length} pending edit{edits.length === 1 ? "" : "s"}
            </p>
          ) : null}
        </div>
      ) : null}

      {revisions.length > 0 ? (
        <details className="plan-view__revisions border-t border-graphite-700 px-4 py-3">
          <summary className="focus-ring flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-ivory-300">
            <ChevronRight className="plan-view__revisions-toggle-icon h-3.5 w-3.5" aria-hidden="true" />
            Plan revisions ({revisions.length})
          </summary>
          <ol className="mt-2 space-y-1.5">
            {revisions.map((revision, idx) => (
              <li
                key={`${revision.revised_at}-${idx}`}
                className="rounded-xs border border-graphite-750 bg-graphite-925 px-3 py-2"
              >
                <p className="text-xs text-ivory-200">{revision.reason}</p>
                <p className="mono mt-0.5 text-[11px] text-ivory-500">
                  <time dateTime={revision.revised_at}>{formatDate(revision.revised_at)}</time> · previous
                  plan had {revision.previous_plan?.steps?.length ?? 0} step
                  {(revision.previous_plan?.steps?.length ?? 0) === 1 ? "" : "s"}
                </p>
              </li>
            ))}
          </ol>
        </details>
      ) : null}
    </section>
  );
}
