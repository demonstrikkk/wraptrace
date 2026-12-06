import { Save, SlidersHorizontal } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, formatValidRange } from "../../api/client";
import { useDataMode } from "../../data/DataModeProvider";
import { describeApiError, useAsync } from "../../hooks/useAsync";
import type { RunSettings } from "../../types/api";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { Field, Input } from "../ui/Field";
import { Panel, PanelHeader } from "../ui/Panel";
import { SkeletonRows } from "../ui/Skeleton";
import "./RunSettingsForm.css";

type NumericKey = Exclude<keyof RunSettings, "plan_approval_required">;

const NUMERIC_FIELDS: { key: NumericKey; label: string; description: string }[] = [
  {
    key: "verification_seed_count",
    label: "Verification seeds",
    description: "Seeds a candidate fix must pass before it is called verified.",
  },
  { key: "parallel_cap", label: "Parallel specialists", description: "Maximum concurrent sub-agents." },
  { key: "budget_llm_calls", label: "LLM call budget", description: "Model calls per run." },
  {
    key: "budget_estimated_tokens",
    label: "Token budget",
    description: "Estimated tokens per run.",
  },
  { key: "budget_tool_calls", label: "Tool call budget", description: "Tool invocations per run." },
  { key: "budget_elapsed_s", label: "Time budget (s)", description: "Wall-clock seconds per run." },
  { key: "budget_sub_agents", label: "Sub-agent budget", description: "Specialists spawned per run." },
];

interface Rejection {
  field: string | null;
  message: string;
  range: string;
}

function rangeBound(range: Record<string, unknown> | undefined, ...keys: string[]): number | undefined {
  if (!range) return undefined;
  for (const key of keys) {
    const value = range[key];
    if (typeof value === "number") return value;
  }
  return undefined;
}

/** Edits the persisted run settings and shows the server's accepted ranges. */
export function RunSettingsForm() {
  const { client } = useDataMode();
  const loaded = useAsync((signal) => client.getSettings(signal), [client]);
  const [draft, setDraft] = useState<RunSettings | null>(null);
  const [ranges, setRanges] = useState<Record<string, Record<string, unknown>>>({});
  const [saving, setSaving] = useState(false);
  const [rejection, setRejection] = useState<Rejection | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!loaded.data) return;
    setDraft(loaded.data.settings);
    setRanges(loaded.data.ranges ?? {});
  }, [loaded.data]);

  const baseline = loaded.data?.settings ?? null;

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!draft || !baseline) return;
    const changes: Partial<RunSettings> = {};
    (Object.keys(draft) as (keyof RunSettings)[]).forEach((key) => {
      if (draft[key] !== baseline[key]) (changes as Record<string, unknown>)[key] = draft[key];
    });
    setRejection(null);
    setSaved(false);
    if (Object.keys(changes).length === 0) {
      setSaved(true);
      return;
    }
    setSaving(true);
    try {
      const response = await client.updateSettings(changes);
      setDraft(response.settings);
      setRanges(response.ranges ?? ranges);
      setSaved(true);
      loaded.reload();
    } catch (cause) {
      if (cause instanceof ApiError) {
        setRejection({
          field: cause.field,
          message: cause.detail,
          range: formatValidRange(cause.validRange ?? (cause.field ? ranges[cause.field] : null)),
        });
      } else {
        setRejection({ field: null, message: describeApiError(cause), range: "" });
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Panel className="run-settings">
      <PanelHeader
        title="Run settings"
        description="Verification seeds, parallelism, budgets and plan approval for new investigations. Values outside the accepted range are rejected by the server."
        icon={<SlidersHorizontal className="h-4 w-4" />}
      />
      {loaded.loading && !draft ? (
        <div className="p-4">
          <SkeletonRows rows={4} />
        </div>
      ) : loaded.error && !draft ? (
        <div className="p-4">
          <Callout tone="danger" title="Settings could not be loaded">
            {loaded.error}
          </Callout>
        </div>
      ) : draft ? (
        <form className="space-y-4 p-4" onSubmit={onSubmit} aria-label="Run settings" noValidate>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {NUMERIC_FIELDS.map(({ key, label, description }) => {
              const range = ranges[key];
              const rangeText = formatValidRange(range);
              const id = `run-settings-${key}`;
              const invalid = rejection?.field === key;
              return (
                <Field
                  key={key}
                  label={label}
                  htmlFor={id}
                  hint={rangeText ? <span className="mono">{rangeText}</span> : undefined}
                  description={description}
                  error={
                    invalid
                      ? `${rejection.message}${rejection.range && !rejection.message.includes(rejection.range) ? ` (valid range: ${rejection.range})` : ""}`
                      : undefined
                  }
                >
                  <Input
                    id={id}
                    type="number"
                    inputMode="numeric"
                    className="run-settings__input h-8 text-xs"
                    value={Number.isFinite(draft[key]) ? draft[key] : ""}
                    min={rangeBound(range, "ge", "min", "gt")}
                    max={rangeBound(range, "le", "max", "lt")}
                    aria-invalid={invalid || undefined}
                    onChange={(event) => {
                      const value = event.target.valueAsNumber;
                      setSaved(false);
                      setDraft((current) =>
                        current ? { ...current, [key]: Number.isNaN(value) ? NaN : value } : current,
                      );
                    }}
                  />
                </Field>
              );
            })}
          </div>

          <label className="flex items-center gap-2 text-xs text-ivory-200">
            <input
              type="checkbox"
              className="run-settings__checkbox"
              checked={draft.plan_approval_required}
              onChange={(event) => {
                const checked = event.target.checked;
                setSaved(false);
                setDraft((current) =>
                  current ? { ...current, plan_approval_required: checked } : current,
                );
              }}
            />
            Require plan approval before execution
          </label>

          {rejection && !NUMERIC_FIELDS.some((item) => item.key === rejection.field) ? (
            <Callout tone="danger" title="Settings rejected">
              <span role="alert">
                {rejection.field ? `${rejection.field}: ` : ""}
                {rejection.message}
                {rejection.range && !rejection.message.includes(rejection.range)
                  ? ` (valid range: ${rejection.range})`
                  : ""}
              </span>
            </Callout>
          ) : null}
          {rejection && NUMERIC_FIELDS.some((item) => item.key === rejection.field) ? (
            <p role="alert" className="sr-only">
              {rejection.message}
            </p>
          ) : null}

          <div className="flex items-center gap-3">
            <Button type="submit" size="sm" variant="primary" loading={saving}>
              <Save className="h-3.5 w-3.5" />
              Save settings
            </Button>
            {saved ? (
              <span className="text-2xs text-sage-300" role="status">
                Settings saved
              </span>
            ) : null}
          </div>
        </form>
      ) : null}
    </Panel>
  );
}
