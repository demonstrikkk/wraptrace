import { isValidElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { CodeBlock } from "./CodeBlock";
import { cn } from "../../lib/utils";

function childrenText(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(childrenText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return childrenText(node.props.children);
  return "";
}

function languageFromClass(className: string | undefined): string | null {
  const match = /(?:^|\s)language-([\w+#.-]+)/.exec(className ?? "");
  return match?.[1] ?? null;
}

/**
 * Assistant prose.
 *
 * Markdown is rendered without `rehype-raw` and with `skipHtml` left false, so
 * raw HTML in untrusted model output is shown as literal text rather than
 * becoming markup (Req 9.3, 22.2). Links open externally, fenced code becomes a
 * labelled, copyable `CodeBlock`, and tables scroll horizontally. Incomplete
 * markdown (a reply still streaming) degrades to the nearest readable node
 * instead of throwing.
 */
export function MarkdownText({
  children,
  className,
}: {
  children: string;
  className?: string;
}) {
  const components: Components = {
    p: ({ children: value }) => <p className="my-3 first:mt-0 last:mb-0">{value}</p>,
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
    em: ({ children: value }) => <em className="italic">{value}</em>,
    ul: ({ children: value }) => (
      <ul className="my-3 list-disc space-y-1.5 pl-6 marker:text-ivory-600">{value}</ul>
    ),
    ol: ({ children: value }) => (
      <ol className="my-3 list-decimal space-y-1.5 pl-6 marker:text-ivory-600">{value}</ol>
    ),
    li: ({ children: value }) => <li className="pl-1">{value}</li>,
    // Headings are demoted so a message never adds an <h1>/<h2> to the page outline.
    h1: ({ children: value }) => (
      <h3 className="mt-6 mb-3 text-xl font-semibold tracking-tight text-ivory-50 first:mt-0">
        {value}
      </h3>
    ),
    h2: ({ children: value }) => (
      <h4 className="mt-5 mb-2.5 text-lg font-semibold tracking-tight text-ivory-50 first:mt-0">
        {value}
      </h4>
    ),
    h3: ({ children: value }) => (
      <h5 className="mt-4 mb-2 text-base font-semibold text-ivory-100 first:mt-0">{value}</h5>
    ),
    h4: ({ children: value }) => (
      <h6 className="mt-4 mb-2 text-sm font-semibold uppercase tracking-[0.06em] text-ivory-200 first:mt-0">
        {value}
      </h6>
    ),
    blockquote: ({ children: value }) => (
      <blockquote className="my-3 border-l-2 border-brass-500/40 pl-4 italic text-ivory-400">
        {value}
      </blockquote>
    ),
    hr: () => <hr className="my-5 border-graphite-700" />,
    table: ({ children: value }) => (
      <div className="scroll-area my-4 overflow-x-auto rounded-sm border border-graphite-700">
        <table className="w-full border-collapse text-left text-sm">{value}</table>
      </div>
    ),
    thead: ({ children: value }) => (
      <thead className="bg-graphite-850 text-xs uppercase tracking-[0.08em] text-ivory-500">
        {value}
      </thead>
    ),
    tbody: ({ children: value }) => <tbody>{value}</tbody>,
    tr: ({ children: value }) => <tr className="even:bg-graphite-900">{value}</tr>,
    th: ({ children: value, style }) => (
      <th style={style} className="border-b border-graphite-700 px-3 py-2 font-medium">
        {value}
      </th>
    ),
    td: ({ children: value, style }) => (
      <td
        style={style}
        className="border-b border-graphite-700 px-3 py-2 align-top text-ivory-300"
      >
        {value}
      </td>
    ),
    // Only inline code reaches this override with styling: fenced code is
    // unwrapped by the `pre` override below and handed to CodeBlock.
    code: ({ children: value }) => (
      <code className="mono rounded-[3px] border border-graphite-700 bg-graphite-950 px-1 py-[1px] text-[0.875em] text-brass-100">
        {value}
      </code>
    ),
    pre: ({ children: value }) => {
      if (isValidElement<{ className?: string; children?: ReactNode }>(value)) {
        const language = languageFromClass(value.props.className);
        return (
          <CodeBlock
            code={childrenText(value.props.children).replace(/\n$/, "")}
            language={language}
          >
            {value.props.children}
          </CodeBlock>
        );
      }
      return <CodeBlock code={childrenText(value)} />;
    },
  };

  return (
    <div
      className={cn(
        "markdown-body min-w-0 break-words text-base leading-relaxed text-ivory-200",
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: false }]]}
        components={components}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
