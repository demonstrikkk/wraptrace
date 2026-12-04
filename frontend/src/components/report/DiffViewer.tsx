import { FileCode2, GitBranch } from "lucide-react";
import { useMemo } from "react";
import { parseDiff, type DiffLineKind } from "../../lib/diff";
import { cn } from "../../lib/utils";
import { CopyButton } from "../ui/CopyButton";
import { EmptyState } from "../ui/Panel";

const LINE_CLASSES: Record<DiffLineKind, string> = {
  add: "bg-sage-500/10 text-sage-100",
  remove: "bg-rust-500/10 text-rust-100",
  header: "bg-steel-400/10 text-steel-200",
  meta: "text-ivory-600",
  context: "text-ivory-400",
};

export function DiffViewer({
  diff,
  className,
  maxHeight = "26rem",
  showCopy = true,
}: {
  diff: string;
  className?: string;
  maxHeight?: string;
  showCopy?: boolean;
}) {
  const files = useMemo(() => parseDiff(diff), [diff]);
  const stats = useMemo(() => {
    return files.reduce(
      (acc, file) => ({
        additions: acc.additions + file.additions,
        removals: acc.removals + file.removals,
      }),
      { additions: 0, removals: 0 },
    );
  }, [files]);

  if (!diff.trim()) {
    return (
      <EmptyState
        icon={<GitBranch className="h-5 w-5" />}
        title="No diff"
        description="This investigation did not produce a candidate patch."
      />
    );
  }

  return (
    <div className={cn("overflow-hidden rounded-sm border border-graphite-700", className)}>
      <div className="flex flex-wrap items-center gap-3 border-b border-graphite-700 bg-graphite-925/80 px-3 py-2">
        <span className="inline-flex items-center gap-1.5 text-2xs font-medium text-ivory-300">
          <FileCode2 className="h-3.5 w-3.5 text-ivory-500" />
          {files.length} {files.length === 1 ? "file" : "files"}
        </span>
        <span className="mono text-2xs text-sage-300">+{stats.additions}</span>
        <span className="mono text-2xs text-rust-300">−{stats.removals}</span>
        {showCopy ? <CopyButton value={diff} label="Copy diff" className="ml-auto" /> : null}
      </div>
      <div className="overflow-auto scroll-area" style={{ maxHeight }}>
        {files.map((file) => (
          <div key={`${file.path}-${file.lines[0]?.lineNumber ?? 0}`} className="border-b border-graphite-700/60 last:border-b-0">
            <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-graphite-700/60 bg-graphite-850/95 px-3 py-1.5 backdrop-blur-sm">
              <FileCode2 className="h-3.5 w-3.5 text-ivory-500" />
              <span className="mono truncate text-[12px] text-ivory-200">{file.path}</span>
              <span className="mono ml-auto text-[11px] text-sage-300">+{file.additions}</span>
              <span className="mono text-[11px] text-rust-300">−{file.removals}</span>
            </div>
            <div className="min-w-[36rem]">
              {file.lines.map((line) => (
                <div
                  key={line.lineNumber}
                  className={cn("diff-line flex gap-3 px-3", LINE_CLASSES[line.kind])}
                >
                  <span className="w-8 shrink-0 select-none text-right text-ivory-700">
                    {line.lineNumber}
                  </span>
                  <span className="min-w-0 whitespace-pre-wrap break-all">{line.text || " "}</span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
