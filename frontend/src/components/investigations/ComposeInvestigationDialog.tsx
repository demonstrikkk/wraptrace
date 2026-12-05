import { ClipboardPaste, FileCode2, FolderOpen, Play, Sparkles } from "lucide-react";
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
  const [picking, setPicking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (seedText?.trim()) {
      const mentionsCuda = /vector_add_3d\.cu/i.test(seedText);
      setForm((current) => ({
        ...current,
        text: seedText,
        repo_root:
          current.repo_root || (mentionsCuda ? "fixtures/cuda/vector_add_3d" : ""),
        existing_script_paths:
          current.existing_script_paths || (mentionsCuda ? "vector_add_3D.cu" : ""),
        training_command:
          current.training_command || (mentionsCuda ? "vector_add_3D.cu" : ""),
        tools_mode: current.tools_mode || (mentionsCuda ? "live" : ""),
      }));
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
        tools_mode: "fixture",
      });
    } catch (cause) {
      setError(describeApiError(cause));
    } finally {
      setLoadingDemo(false);
    }
  }

  function loadCuda() {
    setError(null);
    setForm({
      ...EMPTY_FORM,
      text: "Analyze vector_add_3D.cu using nsys/ncu, identify 3D indexing or memory bottlenecks vs 1D, propose an optimization patch on an isolated copy, benchmark the improvement, and ask before editing the real file.",
      repo_root: "fixtures/cuda/vector_add_3d",
      existing_script_paths: "vector_add_3D.cu",
      training_command: "vector_add_3D.cu",
      tools_mode: "live",
    });
  }

  async function pickPath(
    field: "repo_root" | "existing_script_paths" | "log_path" | "log_dir",
    kind: "file" | "folder",
  ) {
    setPicking(field);
    setError(null);
    try {
      const initial = form.repo_root.trim() || undefined;
      const result = await client.pickLocalPath(kind, initial);
      if (result.cancelled || !result.path) {
        if (result.reason) setError(result.reason);
        return;
      }
      const chosen = result.path.replace(/\\/g, "/");
      setForm((current) => {
        if (field === "existing_script_paths") {
          const existing = current.existing_script_paths.trim();
          const nextScripts = existing ? `${existing}, ${chosen}` : chosen;
          const isCuda = chosen.toLowerCase().endsWith(".cu");
          return {
            ...current,
            existing_script_paths: nextScripts,
            tools_mode: current.tools_mode || (isCuda ? "live" : ""),
          };
        }
        return { ...current, [field]: chosen };
      });
    } catch (cause) {
      setError(describeApiError(cause));
    } finally {
      setPicking(null);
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
      const targetsCuda =
        scripts.some((s) => s.toLowerCase().endsWith(".cu")) ||
        /\.cu\b/i.test(form.training_command);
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
        tools_mode: form.tools_mode || (targetsCuda ? "live" : undefined),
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
            <div className="flex flex-wrap items-center gap-2">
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
              <Button
                type="button"
                variant="outline"
                size="xs"
                onClick={loadCuda}
              >
                <Sparkles className="h-3 w-3" />
                Load vector_add_3D (CUDA)
              </Button>
            </div>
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
            <Field
              label="Repository root"
              htmlFor="repo-root"
              hint="optional"
            >
              <div className="flex gap-1.5">
                <Input
                  id="repo-root"
                  value={form.repo_root}
                  onChange={(event) => update("repo_root", event.target.value)}
                  placeholder="/path/to/repo or C:/path/main.cu"
                  className="mono"
                />
                {!isDemo ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    loading={picking === "repo_root"}
                    onClick={() => void pickPath("repo_root", "folder")}
                    title="Browse for a local repository folder"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
              </div>
            </Field>
          </div>

          <Field
            label="Existing scripts"
            htmlFor="scripts"
            hint="comma separated"
            description="Relative path(s) inside repo (or a full local .cu / .py file path when Repository root is blank)."
          >
            <div className="flex gap-1.5">
              <Input
                id="scripts"
                value={form.existing_script_paths}
                onChange={(event) => update("existing_script_paths", event.target.value)}
                placeholder="train.py, configs/train.yaml or C:/Users/.../main.cu"
                className="mono"
              />
              {!isDemo ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  loading={picking === "existing_script_paths"}
                  onClick={() => void pickPath("existing_script_paths", "file")}
                  title="Browse for a local .cu or .py file"
                >
                  <FileCode2 className="h-3.5 w-3.5" />
                  Browse
                </Button>
              ) : null}
            </div>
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
              <div className="flex gap-1.5">
                <Input
                  id="log-path"
                  value={form.log_path}
                  onChange={(event) => update("log_path", event.target.value)}
                  placeholder="logs/train.log"
                  className="mono"
                />
                {!isDemo ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    loading={picking === "log_path"}
                    onClick={() => void pickPath("log_path", "file")}
                    title="Browse for a local log file"
                  >
                    <FileCode2 className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
              </div>
            </Field>
            <Field label="Log directory" htmlFor="log-dir" hint="optional">
              <div className="flex gap-1.5">
                <Input
                  id="log-dir"
                  value={form.log_dir}
                  onChange={(event) => update("log_dir", event.target.value)}
                  placeholder="fixtures/logs/WT-001"
                  className="mono"
                />
                {!isDemo ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    loading={picking === "log_dir"}
                    onClick={() => void pickPath("log_dir", "folder")}
                    title="Browse for a local log folder"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
              </div>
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
