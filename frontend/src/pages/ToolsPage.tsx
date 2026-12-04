import {
  Cpu,
  FileCode2,
  Lock,
  Search,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useDataMode } from "../data/DataModeProvider";
import { TOOL_CATALOG, TOOL_POLICY } from "../data/toolCatalog";
import { useAsync } from "../hooks/useAsync";
import { agentLabel } from "../lib/constants";
import { humanize } from "../lib/utils";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { Callout } from "../components/ui/Callout";
import { CommandPage, CommandStat, Reveal } from "../components/ui/CommandKit";
import { Input } from "../components/ui/Field";
import { EmptyState, Panel, PanelHeader } from "../components/ui/Panel";
import { ModeBadge } from "../components/ui/StatusBadge";
import { Tabs } from "../components/ui/Tabs";

type GroupFilter = "all" | string;

const GROUP_ICONS: Record<string, React.ReactNode> = {
  repository: <FileCode2 className="h-3.5 w-3.5" />,
  gpu: <Cpu className="h-3.5 w-3.5" />,
  training: <Wrench className="h-3.5 w-3.5" />,
};

export function ToolsPage() {
  const { health, isDemo, client } = useDataMode();
  const catalog = useAsync((signal) => client.getTools(signal), [client]);
  const tools = catalog.data?.tools ?? TOOL_CATALOG;
  const groups = useMemo(() => [...new Set(tools.map((tool) => tool.group))].sort(), [tools]);
  const [group, setGroup] = useState<GroupFilter>("all");
  const [query, setQuery] = useState("");

  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const tool of tools) map.set(tool.group, (map.get(tool.group) ?? 0) + 1);
    return map;
  }, [tools]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return tools.filter((tool) => {
      if (group !== "all" && tool.group !== group) return false;
      if (!needle) return true;
      return [tool.name, tool.description, tool.source, ...tool.agents].join(" ").toLowerCase().includes(needle);
    });
  }, [group, query, tools]);

  const agents = useMemo(
    () => [...new Set(tools.flatMap((tool) => tool.agents))].sort(),
    [tools],
  );

  return (
    <CommandPage className="space-y-5">
      <PageHeader
        eyebrow="Tool registry"
        title="What the agents are allowed to call"
        description="The tool registry each specialist agent receives. Permission is enforced by construction: agents only receive their permitted tools."
        meta={
          <>
            <Badge tone="neutral" dot>
              {catalog.data ? "Backend registry" : "Bundled catalog"}
            </Badge>
            <Badge tone="neutral">{tools.length} built-in tools</Badge>
            <Badge tone="neutral">{agents.length} specialist agents</Badge>
            {health ? <ModeBadge mode={health.modes.tools} /> : null}
          </>
        }
      />

      {catalog.error ? (
        <Callout tone="danger" title="Tool registry unavailable">
          {catalog.error} The page is showing the bundled catalog until the backend is reachable.
        </Callout>
      ) : (
        <Callout tone="info" title="Registry source">
          This catalog is fetched from <span className="mono">/api/tools</span>, which builds the same
          registry the agents receive. Toolforge-generated tools are registered per run and appear in
          that run&apos;s evidence rather than this catalog.
        </Callout>
      )}

      <Reveal delay={0.04} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <CommandStat
          label="Built-in tools"
          value={tools.length}
          detail="registered per run"
          icon={<Wrench className="h-4 w-4" />}
          tone="steel"
          meter={tools.length}
          meterMax={Math.max(1, tools.length)}
        />
        <CommandStat
          label="Specialist agents"
          value={agents.length}
          detail="permitted tool sets"
          icon={<Cpu className="h-4 w-4" />}
          tone="brass"
          meter={agents.length}
          meterMax={Math.max(1, tools.length)}
        />
        <CommandStat
          label="Access ceiling"
          value="L1"
          detail="permission level cap"
          icon={<Lock className="h-4 w-4" />}
          tone="brass"
        />
        <CommandStat
          label="Execution mode"
          value={health ? humanize(health.modes.tools) : isDemo ? "Fixture" : "—"}
          detail="fixture or live tools"
          icon={<ShieldCheck className="h-4 w-4" />}
          tone={health?.modes.tools === "live" ? "sage" : "neutral"}
        />
      </Reveal>

      <Panel>
        <PanelHeader
          title="Tool catalog"
          description="Filter by category or search names, descriptions and agents."
          icon={<Wrench className="h-4 w-4" />}
          actions={
            <div className="relative w-64">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ivory-600" />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search tools"
                className="h-8 pl-8 text-xs"
                aria-label="Search tools"
              />
            </div>
          }
        />
        <div className="border-b border-graphite-700/60 p-3">
          <Tabs
            items={[
              { value: "all", label: "All", count: tools.length },
              ...groups.map((value) => ({
                value,
                label: humanize(value),
                count: counts.get(value) ?? 0,
              })),
            ]}
            value={group}
            onChange={setGroup}
            ariaLabel="Filter tools by category"
            className="border-0 bg-transparent p-0"
          />
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            icon={<Wrench className="h-5 w-5" />}
            title="No tools match"
            description="Try a different category or clear the search."
          />
        ) : (
          <ul className="divide-y divide-graphite-700/50">
            {filtered.map((tool) => (
              <li key={tool.name} className="p-4">
                <div className="flex flex-wrap items-start gap-3">
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border border-graphite-600 bg-graphite-850 text-ivory-400">
                    {GROUP_ICONS[tool.group] ?? <Wrench className="h-3.5 w-3.5" />}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="mono text-xs font-medium text-ivory-100">{tool.name}</span>
                      <Badge tone="neutral">{humanize(tool.group)}</Badge>
                      <Badge tone="steel" mono>
                        L{tool.permissionLevel}
                      </Badge>
                      <Badge tone={tool.available === "builtin" ? "sage" : "neutral"}>
                        {humanize(tool.available)}
                      </Badge>
                    </div>
                    <p className="mt-1.5 max-w-3xl text-xs leading-relaxed text-ivory-400">
                      {tool.description}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      {tool.agents.map((agent) => (
                        <Badge key={agent} tone="brass">
                          {agentLabel(agent)}
                        </Badge>
                      ))}
                      <span className="mono ml-auto text-[10px] text-ivory-600">{tool.source}</span>
                    </div>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel>
        <PanelHeader
          title="Policy notes"
          description="How tool access is constrained by the backend."
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <ul className="divide-y divide-graphite-700/50">
          {TOOL_POLICY.map((note, index) => (
            <li key={index} className="flex items-start gap-2.5 px-4 py-3 text-xs leading-relaxed text-ivory-400">
              <span className="mono mt-0.5 text-[10px] text-ivory-600">
                {String(index + 1).padStart(2, "0")}
              </span>
              {note}
            </li>
          ))}
        </ul>
      </Panel>
    </CommandPage>
  );
}
