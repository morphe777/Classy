import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useEffect, useRef, useState } from 'react';
import { get } from '../lib/api.ts';
import type { About, Changelog, Overview } from '../lib/types.ts';

// Footer of the web admins (dev skill): "<App> <version> · <commit>", then the app's own state.
// Classy's state: last run (a soft check or cross) and next run. Anything wrong is a link to the page that explains it.

const POLL_MS = 5 * 60_000;

function Mark({ ok, label }: { ok: boolean; label: string }) {
  return (
    <svg
      className={`mark ${ok ? 'good' : 'bad'}`}
      viewBox="0 0 16 16"
      width="14"
      height="14"
      role="img"
      aria-label={label}
    >
      <title>{label}</title>
      {ok ? <path d="M3.5 8.5l3 3 6-7" /> : <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" />}
    </svg>
  );
}

function RunState({ overview }: { overview: Overview | undefined }) {
  if (!overview) return null;
  if (!overview.configured)
    return (
      <Link to="/admin" className="alert">
        Not configured
      </Link>
    );
  const { last_run: last, next_run: next } = overview.footer;
  const parts = [];
  if (overview.busy) parts.push(<span key="busy">Run in progress</span>);
  else if (last) {
    const ok = last.status === 'success';
    parts.push(
      ok ? (
        <span key="last" className="state">
          Last run {last.when} <Mark ok label="success" />
        </span>
      ) : (
        <Link key="last" to="/runs" className="state alert">
          Last run {last.when} <Mark ok={false} label={last.status} /> {last.status}
        </Link>
      ),
    );
  }
  parts.push(
    next ? (
      <span key="next">Next run {next}</span>
    ) : (
      <Link key="next" to="/admin" hash="s-schedule" className="alert">
        No schedule
      </Link>
    ),
  );
  return (
    <>
      {parts.map((p) => (
        <span key={p.key} className="part">
          {p}
        </span>
      ))}
    </>
  );
}

function WhatsNew({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const notes = useQuery({
    queryKey: ['changelog'],
    queryFn: () => get<Changelog>('/changelog'),
    enabled: open,
  });
  useEffect(() => {
    const d = ref.current;
    if (open && d && !d.open) d.showModal();
  }, [open]);
  return (
    <dialog ref={ref} className="whats-new" aria-labelledby="whats-new-title" onClose={onClose}>
      <div className="card-head">
        <h2 id="whats-new-title">What's new</h2>
        <button type="button" className="secondary" onClick={() => ref.current?.close()}>
          Close
        </button>
      </div>
      <div className="whats-new-body">
        {notes.isError && <p className="banner err">The release notes could not be read.</p>}
        {!notes.data && !notes.isError && <p className="muted">Loading…</p>}
        {notes.data?.versions.map((v) => (
          <section key={v.version}>
            <h3>
              {v.version} {v.date && <span className="meta">{v.date}</span>}
            </h3>
            {/* biome-ignore lint/security/noDangerouslySetInnerHtml: server text, escaped before formatting */}
            <div dangerouslySetInnerHTML={{ __html: v.html }} />
          </section>
        ))}
        {notes.data?.history_url && (
          <p>
            <a href={notes.data.history_url} target="_blank" rel="noopener noreferrer">
              Full history
            </a>
          </p>
        )}
      </div>
    </dialog>
  );
}

export function AppFooter({ overview }: { overview: Overview | undefined }) {
  // Polled every 5 min and when the tab comes back (window focus): a new server version offers a reload.
  const about = useQuery({
    queryKey: ['about'],
    queryFn: () => get<About>('/about'),
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: 'always',
  });
  const loaded = useRef<string | null>(null);
  const [open, setOpen] = useState(false);
  const id = about.data ? `${about.data.version} ${about.data.commit}` : null;
  if (id && loaded.current === null) loaded.current = id;
  const updated = id !== null && loaded.current !== null && id !== loaded.current;

  return (
    <footer className="app-footer">
      <span className="part">
        Classy{' '}
        {about.data && (
          <>
            <button type="button" className="link version" onClick={() => setOpen(true)} title="What's new">
              {about.data.version}
            </button>
            <span className="sep">·</span>
            <span className="commit">{about.data.commit}</span>
          </>
        )}
      </span>
      <RunState overview={overview} />
      {updated && (
        <button type="button" className="pill" onClick={() => window.location.reload()}>
          New version: reload
        </button>
      )}
      <WhatsNew open={open} onClose={() => setOpen(false)} />
    </footer>
  );
}
