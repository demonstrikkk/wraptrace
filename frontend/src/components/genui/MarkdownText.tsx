import { isValidElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { CopyButton } from "../ui/CopyButton";
import { cn } from "../../lib/utils";

function childrenText(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(childrenText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return childrenText(node.props.children);
  return "";
}

function codeLanguage(children: ReactNode): string | null {
  if (!isValidElement<{ className?: string }>(children)) return null;
  const match = /language-([\w+#-]+)/.exec(children.props.className ?? "");
  return match?.[1] ?? null;
}

/**
 * Assistant prose.
 *
 * Markdown is rendered, not sanitised by hand: react-markdown ignores raw HTML
 * unless a rehype plugin is added, so untrusted model output cannot inject
 * markup. Links are forced to external targets and code fences become labelled,
 * copyable blocks. Incomplete markdown (a reply still streaming) degrades to
 * the nearest readable node instead of throwing.
 */
export function MarkdownText({
  children,
  className,
}: {
  children: string;
  className?: string;
}) {
  const components: Components = {
    p: ({ children: value }) => (
      <p className="my-2 text-[13px] leading-[1.65] text-ivory-200 first:mt-0 last:mb-0">
        {value}
      </p>
    ),
    a: ({ children: value, href }) => (
      <a
        href={href}
        target="_blank"
        rel="noreferrer noopener"
        className="text-brass-200 underline decoration-brass-500/40 underline-offset-2 transition-colors hover:text-brass-100 hover:decoration-brass-400"
      >
        {value}
      </a>
    ),
    strong: ({ children: value }) => (
      <strong className="font-semibold text-ivory-100">{value}</strong>
    ),
    em: ({ children: value }) => <em className="italic text-ivory-200">{value}</em>,
    ul: ({ children: value }) => (
      <ul className="my-2 list-disc space-y-1 pl-5 text-[13px] leading-[1.6] text-ivory-200 marker:text-ivory-600">
        {value}
      </ul>
    ),
    ol: ({ children: value }) => (
      <ol className="my-2 list-decimal space-y-1 pl-5 text-[13px] leading-[1.6] text-ivory-200 marker:text-ivory-600">
        {value}
      </ol>
    ),
    li: ({ children: value }) => <li className="pl-0.5">{value}</li>,
    h1: ({ children: value }) => (
      <h3 className="mt-4 mb-2 text-sm font-semibold tracking-tight text-ivory-50 first:mt-0">
        {value}
      </h3>
    ),
    h2: ({ children: value }) => (
      <h4 className="mt-4 mb-2 text-[13px] font-semibold tracking-tight text-ivory-50 first:mt-0">
        {value}
      </h4>
    ),
    h3: ({ children: value }) => (
      <h5 className="mt-3 mb-1.5 text-[12px] font-semibold uppercase tracking-[0.06em] text-ivory-100 first:mt-0">
        {value}
      </h5>
    ),
    blockquote: ({ children: value }) => (
      <blockquote className="my-2 border-l-2 border-brass-500/40 pl-3 text-[12.5px] italic text-ivory-400">
        {value}
      </blockquote>
    ),
    hr: () => <hr className="my-4 border-graphite-700/70" />,
    table: ({ children: value }) => (
      <div className="my-3 overflow-x-auto rounded-sm border border-graphite-700/70">
        <table className="w-full border-collapse text-left text-[12px]">{value}</table>
      </div>
    ),
    thead: ({ children: value }) => (
      <thead className="bg-graphite-850/80 text-[10px] uppercase tracking-[0.08em] text-ivory-500">
        {value}
      </thead>
    ),
    th: ({ children: value }) => (
      <th className="border-b border-graphite-700/70 px-2.5 py-1.5 font-medium">{value}</th>
    ),
    td: ({ children: value }) => (
      <td className="border-b border-graphite-700/40 px-2.5 py-1.5 align-top text-ivory-300">
        {value}
      </td>
    ),
    code: ({ children: value, className: codeClass }) => {
      const isBlock = typeof codeClass === "string" && /(?:^|\s)(?:hljs|language-)/.test(codeClass);
      if (isBlock) return <code className={codeClass}>{value}</code>;
      return (
        <code className="mono rounded-[3px] border border-graphite-700/80 bg-graphite-950/80 px-1 py-[1px] text-[11.5px] text-brass-100">
          {value}
        </code>
      );
    },
    pre: ({ children: value }) => {
      const text = childrenText(value);
      const language = codeLanguage(value);
      return (
        <div className="my-3 overflow-hidden rounded-sm border border-graphite-700/80 bg-graphite-950/70">
          <div className="flex items-center gap-2 border-b border-graphite-700/60 bg-graphite-900/70 px-2.5 py-1.5">
            <span className="mono text-[9px] uppercase tracking-[0.12em] text-ivory-600">
              {language ?? "code"}
            </span>
            <CopyButton value={text} className="ml-auto h-6 px-1.5 text-[10px]" />
          </div>
          <pre className="scroll-area overflow-x-auto px-3 py-2.5 text-[11.5px] leading-[1.6]">
            {value}
          </pre>
        </div>
      );
    },
  };

  return (
    <div className={cn("markdown-body break-words", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        components={components}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
