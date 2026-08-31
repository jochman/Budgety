'use client';

import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import { cn } from '@/lib/utils';

/**
 * Renders LLM-produced protocol markdown.
 *
 * `react-markdown` does not evaluate raw HTML unless a rehype plugin enables it,
 * so model output cannot inject markup.
 */
export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div className={cn('space-y-3 text-sm leading-relaxed', className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ node: _node, ...props }) => (
            <h1 className="mt-6 text-xl font-semibold tracking-tight first:mt-0" {...props} />
          ),
          h2: ({ node: _node, ...props }) => (
            <h2 className="mt-6 text-base font-semibold tracking-tight first:mt-0" {...props} />
          ),
          h3: ({ node: _node, ...props }) => (
            <h3 className="mt-4 text-sm font-semibold first:mt-0" {...props} />
          ),
          p: ({ node: _node, ...props }) => <p className="text-sm leading-relaxed" {...props} />,
          ul: ({ node: _node, ...props }) => (
            <ul className="ml-5 list-disc space-y-1.5" {...props} />
          ),
          ol: ({ node: _node, ...props }) => (
            <ol className="ml-5 list-decimal space-y-1.5" {...props} />
          ),
          li: ({ node: _node, ...props }) => <li className="text-sm leading-relaxed" {...props} />,
          a: ({ node: _node, ...props }) => (
            <a
              className="text-primary underline underline-offset-4"
              target="_blank"
              rel="noreferrer noopener"
              {...props}
            />
          ),
          strong: ({ node: _node, ...props }) => <strong className="font-semibold" {...props} />,
          code: ({ node: _node, ...props }) => (
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[0.8em]" {...props} />
          ),
          blockquote: ({ node: _node, ...props }) => (
            <blockquote
              className="border-l-2 border-border pl-3 text-muted-foreground"
              {...props}
            />
          ),
          table: ({ node: _node, ...props }) => (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-sm" {...props} />
            </div>
          ),
          th: ({ node: _node, ...props }) => (
            <th
              className="border border-border bg-muted/50 px-2.5 py-1.5 text-left text-xs font-semibold"
              {...props}
            />
          ),
          td: ({ node: _node, ...props }) => (
            <td className="border border-border px-2.5 py-1.5 align-top" {...props} />
          ),
          hr: ({ node: _node, ...props }) => <hr className="border-border" {...props} />,
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
