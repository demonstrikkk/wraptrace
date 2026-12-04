export type DiffLineKind = "add" | "remove" | "context" | "header" | "meta";

export interface DiffLine {
  kind: DiffLineKind;
  text: string;
  lineNumber: number;
}

export interface DiffFile {
  path: string;
  lines: DiffLine[];
  additions: number;
  removals: number;
}

export function parseDiff(diff: string): DiffFile[] {
  if (!diff.trim()) return [];
  const files: DiffFile[] = [];
  let current: DiffFile | null = null;

  diff.split("\n").forEach((text, index) => {
    if (text.startsWith("diff --git ")) {
      const match = text.match(/^diff --git a\/(.+?) b\/(.+)$/);
      current = {
        path: match?.[2] ?? text.replace("diff --git ", ""),
        lines: [],
        additions: 0,
        removals: 0,
      };
      files.push(current);
      return;
    }

    if (text.startsWith("--- ") || text.startsWith("+++ ")) {
      if (!current) {
        current = { path: "patch", lines: [], additions: 0, removals: 0 };
        files.push(current);
      }
      if (text.startsWith("+++ ")) {
        const target = text.match(/^\+\+\+ b\/(.+)$/);
        if (target?.[1]) current.path = target[1];
      }
      current.lines.push({ kind: "meta", text, lineNumber: index + 1 });
      return;
    }

    if (!current) {
      current = { path: "patch", lines: [], additions: 0, removals: 0 };
      files.push(current);
    }

    if (text.startsWith("@@")) {
      current.lines.push({ kind: "header", text, lineNumber: index + 1 });
    } else if (text.startsWith("+")) {
      current.lines.push({ kind: "add", text, lineNumber: index + 1 });
      current.additions += 1;
    } else if (text.startsWith("-")) {
      current.lines.push({ kind: "remove", text, lineNumber: index + 1 });
      current.removals += 1;
    } else {
      current.lines.push({ kind: "context", text, lineNumber: index + 1 });
    }
  });

  return files;
}

export function diffStats(diff: string): { additions: number; removals: number } {
  let additions = 0;
  let removals = 0;
  for (const line of diff.split("\n")) {
    if (line.startsWith("+++") || line.startsWith("---")) continue;
    if (line.startsWith("+")) additions += 1;
    if (line.startsWith("-")) removals += 1;
  }
  return { additions, removals };
}
