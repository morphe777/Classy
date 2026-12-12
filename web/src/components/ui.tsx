import { type ReactNode, useRef } from 'react';

// « i » help bubble (Kura's model): opens on hover or focus, never a TAB stop; the text comes from the
// API, already escaped and formatted by the server (classy/web/help.py).
export function Info({ html }: { html: string }) {
  const tip = useRef<HTMLSpanElement>(null);
  const place = () => {
    const el = tip.current;
    if (!el) return;
    el.classList.remove('left', 'right');
    requestAnimationFrame(() => {
      const r = el.getBoundingClientRect();
      if (r.right > document.documentElement.clientWidth - 8) el.classList.add('left');
      else if (r.left < 8) el.classList.add('right');
    });
  };
  return (
    <>
      <button
        type="button"
        className="info"
        tabIndex={-1}
        aria-label="Help"
        onMouseEnter={place}
        onFocus={place}
      >
        i
      </button>
      {/* biome-ignore lint/security/noDangerouslySetInnerHtml: server text, escaped before formatting */}
      <span className="tip" role="tooltip" ref={tip} dangerouslySetInnerHTML={{ __html: html }} />
    </>
  );
}

export function Lbl({ text, help }: { text: string; help: string }) {
  return (
    <span className="lbl">
      {text}
      <Info html={help} />
    </span>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      {children}
    </div>
  );
}

export function Loading() {
  return <p className="muted">Loading…</p>;
}

export function Failed({ error }: { error: unknown }) {
  return <p className="banner err">{error instanceof Error ? error.message : 'Unexpected error.'}</p>;
}

export function PageHead({
  title,
  meta,
  children,
}: {
  title: string;
  meta?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {meta && <p className="meta">{meta}</p>}
      </div>
      {children && <div className="btn-row">{children}</div>}
    </div>
  );
}
