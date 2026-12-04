export interface ToolCatalogEntry {
  name: string;
  description: string;
  agents: string[];
  permissionLevel: 1;
  origin: "builtin" | "mcp" | "toolforge" | string;
  group: "repository" | "gpu" | "training" | "mcp" | "generated" | string;
  source: string;
  available: "builtin" | "optional" | "runtime" | string;
  artifact_path?: string | null;
  source_sha256?: string | null;
  notes?: string;
}

export interface ToolCatalog {
  generatedAt: string;
  note: string;
  tools: ToolCatalogEntry[];
  mcp_configured?: boolean;
}
