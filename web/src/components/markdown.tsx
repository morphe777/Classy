import type { ReactNode } from 'react';

// The API's light markup (help texts, release notes): paragraphs, "- " bullets, "### " headings, **bold**,
// *italic* and `code`. Rendered as React elements: nothing is injected as HTML.
// Keys count the pieces in order: the text is static, never reordered.
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let k = 0;
  text.split('`').forEach((piece, i) => {
    if (i % 2) {
      out.push(<code key={k++}>{piece}</code>);
      return;
    }
    piece.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/).forEach((part) => {
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
        out.push(<strong key={k++}>{part.slice(2, -2)}</strong>);
      else if (part.startsWith('*') && part.endsWith('*') && part.length > 2)
        out.push(<em key={k++}>{part.slice(1, -1)}</em>);
      else if (part) out.push(part);
    });
  });
  return out;
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  const blocks: ReactNode[] = [];
  let items: ReactNode[] = [];
  let k = 0;
  const flush = () => {
    if (items.length)
      blocks.push(
        <ul key={k++} className="ml-4 list-disc space-y-0.5">
          {items}
        </ul>,
      );
    items = [];
  };
  text.split('\n').forEach((raw) => {
    const line = raw.trim();
    if (line.startsWith('- ')) {
      items.push(<li key={k++}>{inline(line.slice(2))}</li>);
      return;
    }
    flush();
    if (line.startsWith('### '))
      blocks.push(
        <h4 key={k++} className="mt-3 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
          {inline(line.slice(4))}
        </h4>,
      );
    else if (line) blocks.push(<p key={k++}>{inline(line)}</p>);
  });
  flush();
  return <div className={`prose-help space-y-1.5 ${className ?? ''}`}>{blocks}</div>;
}
