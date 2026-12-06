import { Brain, FolderGit2, Pencil, RefreshCw, Search, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { useDataMode } from "../data/DataModeProvider";
import { describeApiError, useAsync } from "../hooks/useAsync";
import { useMemory } from "../hooks/useMemory";
import { formatDateTime, humanize, type Tone } from "../lib/utils";
import type {
  MemoryCategory,
  MemoryEntry,
  MemoryVerificationStatus,
} from "../types/api";
import { PageHeader } from "../components/layout/PageHeader";
import { RunSettingsForm } from "../components/memory/RunSettingsForm";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Callout } from "../components/ui/Callout";
import { CommandPage } from "../components/ui/CommandKit";
import { Input, Select, Textarea } from "../components/ui/Field";
import { EmptyState, Panel } from "../components/ui/Panel";
import { SkeletonRows } from "../components/ui/Skeleton";
import "./MemoryIntelligencePage.css";

const CATEGORIES: { value: MemoryCategory | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "user", label: "User" },
  { value: "project", label: "Project" },
  { value: "engineering", label: "Engineering" },
  { value: "investigation_history", label: "Investigation history" },
];

const STATUSES: MemoryVerificationStatus[] = ["verified", "failed", "observed", "user_approved"];

const STATUS_TONE: Record<MemoryVerificationStatus, Tone> = {
  verified: "sage",
  failed: "rust",
  observed: "steel",
  user_approved: "brass",
};

function text(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(text).filter(Boolean) : [];
}

function sortedEntries(record: Record<string, unknown> | null | undefined): [string, unknown][] {
  return Object.entries(record ?? {}).sort(([a], [b]) => a.localeCompare(b));
}

interface EntryCardProps {
  entry: MemoryEntry;
  saving: boolean;
  onSave: (id: string, content: string, status: MemoryVerificationStatus) => Promise<boolean>;
  onDelete: (id: string) => Promise<boolean>;
}

function EntryCard({ entry, saving, onSave, onDelete }: EntryCardProps) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [content, setContent] = useState(entry.content);
  const [status, setStatus] = useState<MemoryVerificationStatus>(entry.verification_status);
  const id = entry.id ?? "";
  const conditions = sortedEntries(entry.conditions);
  const runIds = stringList(entry.provenance?.run_ids);
  const evidence = stringList(entry.provenance?.evidence_refs);
  const source = text(entry.provenance?.source);
  const failed = entry.verification_status === "failed";
  const headingId = `memory-entry-${id}`;

  const startEdit = () => {
    setContent(entry.content);
    setStatus(entry.verification_status);
    setEditing(true);
  };

  return (
    <article className="memory-page__card rounded-sm border border-graphite-700 p-4" aria-labelledby={headingId}>
      <header className="flex flex-wrap items-center gap-2">
        <Badge tone="neutral">{humanize(entry.category)}</Badge>
        <Badge tone={STATUS_TONE[entry.verification_status] ?? "neutral"} dot>
          {humanize(entry.verification_status)}
        </Badge>
        <span id={headingId} className="mono text-[10px] text-ivory-500">
          {id || "unsaved"}
        </span>
        {entry.project_id ? (
          <span className="mono text-[10px] text-ivory-600">project {entry.project_id}</span>
        ) : null}
        {id && !editing ? (
          <div className="ml-auto flex items-center gap-1">
            <Button size="xs" variant="ghost" onClick={startEdit} aria-label={`Edit memory ${id}`}>
              <Pencil className="h-3 w-3" />
              Edit
            </Button>
            {confirming ? (
              <>
                <Button
                  size="xs"
                  variant="danger"
                  loading={saving}
                  onClick={async () => {
                    if (await onDelete(id)) setConfirming(false);
                  }}
                  aria-label={`Confirm delete memory ${id}`}
                >
                  Confirm delete
                </Button>
                <Button size="xs" variant="ghost" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
              </>
            ) : (
              <Button
                size="xs"
                variant="ghost"
                onClick={() => setConfirming(true)}
                aria-label={`Delete memory ${id}`}
              >
                <Trash2 className="h-3 w-3" />
                Delete
              </Button>
            )}
          </div>
        ) : null}
      </header>

      {editing ? (
        <form
          className="mt-3 space-y-2"
          aria-label={`Edit memory ${id}`}
          onSubmit={async (event) => {
            event.preventDefault();
            if (await onSave(id, content, status)) setEditing(false);
          }}
        >
          <label className="sr-only" htmlFor={`${headingId}-content`}>
            Memory content
          </label>
          <Textarea
            id={`${headingId}-content`}
            value={content}
            onChange={(event) => setContent(event.target.value)}
            className="min-h-20 text-xs"
          />
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-2xs text-ivory-500" htmlFor={`${headingId}-status`}>
              Verification status
            </label>
            <Select
              id={`${headingId}-status`}
              value={status}
              onChange={(event) => setStatus(event.target.value as MemoryVerificationStatus)}
              className="h-8 w-44 text-xs"
            >
              {STATUSES.map((value) => (
                <option key={value} value={value}>
                  {humanize(value)}
                </option>
              ))}
            </Select>
            <Button type="submit" size="xs" variant="primary" loading={saving} disabled={!content.trim()}>
              Save
            </Button>
            <Button type="button" size="xs" variant="ghost" onClick={() => setEditing(false)}>
              <X className="h-3 w-3" />
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-ivory-200">{entry.content}</p>
      )}

      {conditions.length > 0 ? (
        <div className={failed ? "memory-page__conditions memory-page__conditions--failed" : "memory-page__conditions"}>
          <span className="label-caps">{failed ? "Failed under" : "Conditions"}</span>
          <dl className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5">
            {conditions.map(([key, value]) => (
              <div key={key} className="flex gap-1.5 text-[11px]">
                <dt className="text-ivory-600">{humanize(key)}:</dt>
                <dd className="mono text-ivory-400">{text(value)}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : failed ? (
        <p className="mt-2 text-[11px] text-ivory-600">Failed; no conditions recorded.</p>
      ) : null}

      <dl className="mt-3 grid gap-x-4 gap-y-1 text-[10px] text-ivory-600 sm:grid-cols-2">
        <div className="flex gap-1.5">
          <dt>Source</dt>
          <dd className="mono text-ivory-500">{source || "—"}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt>Runs</dt>
          <dd className="mono text-ivory-500">{runIds.length ? runIds.join(", ") : "—"}</dd>
        </div>
        <div className="flex gap-1.5 sm:col-span-2">
          <dt>Evidence</dt>
          <dd className="mono break-all text-ivory-500">{evidence.length ? evidence.join(", ") : "—"}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt>Created</dt>
          <dd>{formatDateTime(entry.created_at)}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt>Updated</dt>
          <dd>{formatDateTime(entry.updated_at)}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt>Last used</dt>
          <dd>{formatDateTime(entry.last_used_at)}</dd>
        </div>
      </dl>
    </article>
  );
}

export default function MemoryIntelligencePage() {
  const { client, isDemo } = useDataMode();
  const projects = useAsync((signal) => client.listProjects(signal), [client]);
  const [category, setCategory] = useState<MemoryCategory | "all">("all");
  const [query, setQuery] = useState("");
  const [projectError, setProjectError] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);
  const activeProject = projects.data?.active_project ?? null;

  const memory = useMemory({ q: query.trim(), project_id: activeProject, limit: 500 });
  const entries = memory.data?.entries ?? [];

  const counts = useMemo(() => {
    const result: Record<MemoryCategory, number> = {
      user: 0,
      project: 0,
      engineering: 0,
      investigation_history: 0,
    };
    for (const entry of entries) if (entry.category in result) result[entry.category] += 1;
    return result;
  }, [entries]);

  const visible = useMemo(
    () => (category === "all" ? entries : entries.filter((entry) => entry.category === category)),
    [category, entries],
  );

  const switchProject = async (projectId: string) => {
    setSwitching(true);
    setProjectError(null);
    try {
      await client.selectProject(projectId || null);
      projects.reload();
    } catch (cause) {
      setProjectError(describeApiError(cause));
    } finally {
      setSwitching(false);
    }
  };

  const projectList = [...(projects.data?.projects ?? [])].sort((a, b) => a.name.localeCompare(b.name));
  const activeName = projectList.find((project) => project.id === activeProject)?.name ?? null;

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        eyebrow="Memory intelligence"
        title="What WarpTrace remembers"
        description="User preferences, project facts, engineering lessons and investigation history. Each entry keeps its verification status, the conditions it holds under and the runs and evidence it came from."
        actions={
          <Button size="sm" variant="secondary" onClick={memory.reload} loading={memory.loading}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        }
        meta={
          <>
            <Badge tone={isDemo ? "brass" : "sage"} dot>
              {isDemo ? "Demo memory" : "Live memory"}
            </Badge>
            <span className="text-2xs text-ivory-600" aria-label="Entry counts">
              {memory.data?.total ?? entries.length} entries · {counts.user} user · {counts.project} project ·{" "}
              {counts.engineering} engineering · {counts.investigation_history} investigation history
            </span>
          </>
        }
      />

      <Panel>
        <div className="flex flex-col gap-3 border-b border-graphite-700 p-3 lg:flex-row lg:items-center">
          <div className="flex items-center gap-2">
            <FolderGit2 className="h-4 w-4 text-ivory-500" aria-hidden />
            <label className="label-caps" htmlFor="memory-project">
              Project
            </label>
          </div>
          <Select
            id="memory-project"
            value={activeProject ?? ""}
            disabled={switching || projects.loading}
            onChange={(event) => void switchProject(event.target.value)}
            className="h-8 max-w-xs text-xs"
          >
            <option value="">No project (global memory)</option>
            {projectList.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </Select>
          <span className="text-2xs text-ivory-600" role="status">
            Active: {activeName ?? activeProject ?? "none"}
          </span>
          <div className="relative w-full lg:ml-auto lg:w-72">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ivory-600"
              aria-hidden
            />
            <Input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search memory"
              className="h-8 pl-8 text-xs"
              aria-label="Search memory"
            />
          </div>
        </div>

        <div role="tablist" aria-label="Memory category" className="flex flex-wrap gap-1 border-b border-graphite-700 px-3 py-2">
          {CATEGORIES.map((item) => {
            const selected = category === item.value;
            const count = item.value === "all" ? entries.length : counts[item.value];
            return (
              <button
                key={item.value}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setCategory(item.value)}
                className={
                  selected
                    ? "memory-page__tab memory-page__tab--active focus-ring"
                    : "memory-page__tab focus-ring"
                }
              >
                {item.label}
                <span className="mono ml-1.5 text-[10px] opacity-70">{count}</span>
              </button>
            );
          })}
        </div>

        <div className="space-y-3 p-4" role="tabpanel" aria-label={`${CATEGORIES.find((c) => c.value === category)?.label} memory`}>
          {projects.error ? <Callout tone="danger" title="Projects could not be loaded">{projects.error}</Callout> : null}
          {projectError ? (
            <Callout tone="danger" title="Project switch failed">
              <span role="alert">{projectError}</span>
            </Callout>
          ) : null}
          {memory.error ? (
            <Callout tone="danger" title="Search failed">
              <span role="alert">{memory.error}</span>
            </Callout>
          ) : null}
          {memory.actionError ? (
            <Callout
              tone="danger"
              title="Change not saved"
              actions={
                <Button size="xs" variant="ghost" onClick={memory.clearActionError} aria-label="Dismiss error">
                  <X className="h-3 w-3" />
                </Button>
              }
            >
              <span role="alert">{memory.actionError}</span>
            </Callout>
          ) : null}

          {memory.loading && !memory.data ? (
            <SkeletonRows rows={6} />
          ) : visible.length === 0 ? (
            <EmptyState
              icon={<Brain className="h-5 w-5" />}
              title={query.trim() ? "No memory matches this search" : "No memory in this category"}
              description="Entries are written as investigations finish, or when you record a preference."
            />
          ) : (
            <div className="space-y-2">
              {visible.map((entry, index) => (
                <EntryCard
                  key={entry.id ?? `entry-${index}`}
                  entry={entry}
                  saving={memory.saving}
                  onSave={async (id, content, status) =>
                    (await memory.update(id, { content, verification_status: status })) !== null
                  }
                  onDelete={memory.remove}
                />
              ))}
            </div>
          )}
        </div>
      </Panel>

      <RunSettingsForm />
    </CommandPage>
  );
}
