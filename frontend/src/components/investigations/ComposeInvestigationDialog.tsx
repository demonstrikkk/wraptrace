import { ClipboardPaste, Play, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import type { CreateRunPayload, LayerMode, RunSnapshot } from "../../types/api";
import { useDataMode } from "../../data/DataModeProvider";
import { describeApiError } from "../../hooks/useAsync";
import { Button } from "../ui/Button";
import { Callout } from "../ui/Callout";
import { Dialog, DialogBody, DialogContent, DialogFooter, DialogHeader } from "../ui/Dialog";
import { Field, Input, Select, Textarea } from "../ui/Field";

interface FormState {
  incident_id: string;
  text: string;
  repo_root: string;
  existing_script_paths: string;
  base_sha: string;
  target_sha: string;
  training_command: string;
  log_path: string;
  log_dir: string;
  tools_mode: "" | LayerMode;
}

const EMPTY_FORM: FormState = {
  incident_id: "",
  text: "",
  repo_root: "",
  existing_script_paths: "",
  base_sha: "",
  target_sha: "",
  training_command: "",
  log_path: "",
  log_dir: "",
  tools_mode: "",
};

export function ComposeInvestigationDialog({
  open,
  onOpenChange,
  onCreated,
  seedText,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (snapshot: RunSnapshot, payload: CreateRunPayload) => void;
  seedText?: string;
}) {
  const { client, isDemo } = useDataMode();
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [loadingDemo, setLoadingDemo] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (seedText?.trim()) {
      setForm((current) => ({ ...current, text: seedText }));
    }
  }, [open, seedText]);

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function loadDemo() {
    setLoadingDemo(true);
    setError(null);
    try {
      const incident = await client.getDemoIncident();
      setForm({
        incident_id: incident.incident_id ?? "",
        text: incident.text,
        repo_root: incident.repo_root ?? "",
        existing_script_paths: (incident.existing_script_paths ?? []).join(", "),
        base_sha: incident.base_sha ?? "",
        target_sha: incident.target_sha ?? "",
        training_command: incident.training_command ?? "",
        log_path: incident.log_path ?? "",
        log_dir: incident.log_dir ?? "",
        tools_mode: "",
      });
    } catch (cause) {
      setError(describeApiError(cause));
    } finally {
      setLoadingDemo(false);
    }
  }

  async function submit() {
    if (!form.text.trim()) {
      setError("Describe the incident before starting an investigation.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const scripts = form.existing_script_paths
        .split(/[\n,]/)
        .map((item) => item.trim())
        .filter(Boolean);
      const payload: CreateRunPayload = {
        incident_id: form.incident_id.trim() || undefined,
        text: form.text.trim(),
        repo_root: form.repo_root.trim() || undefined,
        existing_script_paths: scripts.length > 0 ? scripts : undefined,
        base_sha: form.base_sha.trim() || undefined,
        target_sha: form.target_sha.trim() || undefined,
        training_command: form.training_command.trim() || undefined,
        log_path: form.log_path.trim() || undefined,
        log_dir: form.log_dir.trim() || undefined,
        tools_mode: form.tools_mode || undefined,
      };
      const snapshot = await client.createRun(payload);
      onCreated(snapshot, payload);
      setForm(EMPTY_FORM);
      onOpenChange(false);
    } catch (cause) {
      setError(describeApiError(cause));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!submitting ? onOpenChange(next) : undefined)}>
      <DialogContent className="max-w-2xl">
        <DialogHeader
          title="New investigation"
          description="Submit an incident to the backend graph. The run is only created after the API accepts the request."
        />
        <DialogBody className="space-y-4">
          {error ? <Callout tone="danger">{error}</Callout> : null}
          {isDemo ? (
            <Callout tone="warning" title="Demo mode">
              This form writes to an in-browser demo session. Nothing is sent to a real backend.
              Load the bundled incident to exercise the full flow.
            </Callout>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="label-caps">Incident</span>
            <Button
              type="button"
              variant="outline"
              size="xs"
              loading={loadingDemo}
              onClick={() => void loadDemo()}
            >
              <Sparkles className="h-3 w-3" />
              Load demo incident
            </Button>
          </div>

          <Field
            label="Incident description"
            htmlFor="incident-text"
            required
            description="State the observed symptom, the time window and any known change. The report will preserve the original text."
          >
            <Textarea
              id="incident-text"
              value={form.text}
              onChange={(event) => update("text", event.target.value)}
              placeholder="Training throughput dropped from 5,500 to 2,575 samples/sec after the latest configuration commit…"
              className="min-h-36"
            />
          </Field>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Incident ID" htmlFor="incident-id" hint="optional">
              <Input
                id="incident-id"
                value={form.incident_id}
                onChange={(event) => update("incident_id", event.target.value)}
                placeholder="WT-002"
                className="mono"
              />
            </Field>
            <Field label="Repository root" htmlFor="repo-root" hint="optional">
              <Input
                id="repo-root"
                value={form.repo_root}
                onChange={(event) => update("repo_root", event.target.value)}
                placeholder="/path/to/repository"
                className="mono"
              />
            </Field>
          </div>

          <Field
            label="Existing scripts"
            htmlFor="scripts"
            hint="comma separated"
            description="Optional existing scripts the code specialist may inspect."
          >
            <Input
              id="scripts"
              value={form.existing_script_paths}
              onChange={(event) => update("existing_script_paths", event.target.value)}
              placeholder="train.py, configs/train.yaml"
              className="mono"
            />
          </Field>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Base SHA" htmlFor="base-sha" hint="optional">
              <Input
                id="base-sha"
                value={form.base_sha}
                onChange={(event) => update("base_sha", event.target.value)}
                placeholder="411e60ab…"
                className="mono"
              />
            </Field>
            <Field label="Target SHA" htmlFor="target-sha" hint="optional">
              <Input
                id="target-sha"
                value={form.target_sha}
                onChange={(event) => update("target_sha", event.target.value)}
                placeholder="8ff9d941…"
                className="mono"
              />
            </Field>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Training command"
              htmlFor="training-command"
              hint="optional"
              description="Used by benchmark and reproduction tools when a live tool layer is available."
            >
              <Input
                id="training-command"
                value={form.training_command}
                onChange={(event) => update("training_command", event.target.value)}
                placeholder="python train.py --config configs/train.yaml"
                className="mono"
              />
            </Field>
            <Field
              label="Tool layer"
              htmlFor="tools-mode"
              hint="optional"
              description="Overrides WARPTRACE_TOOLS for this run only. The server default is used when unset."
            >
              <Select
                id="tools-mode"
                value={form.tools_mode}
                onChange={(event) =>
                  update("tools_mode", event.target.value as FormState["tools_mode"])
                }
              >
                <option value="">Use server default</option>
                <option value="fixture">Fixture tools</option>
                <option value="live">Live tools</option>
              </Select>
            </Field>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Log file" htmlFor="log-path" hint="optional">
              <Input
                id="log-path"
                value={form.log_path}
                onChange={(event) => update("log_path", event.target.value)}
                placeholder="logs/train.log"
                className="mono"
              />
            </Field>
            <Field label="Log directory" htmlFor="log-dir" hint="optional">
              <Input
                id="log-dir"
                value={form.log_dir}
                onChange={(event) => update("log_dir", event.target.value)}
                placeholder="fixtures/logs/WT-001"
                className="mono"
              />
            </Field>
          </div>

          <p className="flex items-start gap-2 text-2xs leading-relaxed text-ivory-600">
            <ClipboardPaste className="mt-0.5 h-3 w-3 shrink-0" />
            The backend validates and redacts incident text before the graph starts. Created runs
            appear in the queue immediately and stream events as nodes execute.
          </p>
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)} disabled={submitting}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            loading={submitting}
            disabled={!form.text.trim()}
            onClick={() => void submit()}
          >
            <Play className="h-3.5 w-3.5" />
            Start investigation
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
