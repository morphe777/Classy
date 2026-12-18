import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { CheckIcon, XIcon } from 'lucide-react';
import { type ReactNode, useRef, useState } from 'react';
import { get } from '../lib/api.ts';
import type { About, Changelog, Overview } from '../lib/types.ts';
import { Markdown } from './markdown.tsx';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from './ui/dialog.tsx';

// Footer of the web admins (dev skill): "<App> <version> · <commit>", then the app's own state.
// Classy's state: last run (a soft check or cross), last scheduled check (D-44) and next run. Anything wrong links to the page that explains it.

const POLL_MS = 5 * 60_000;
const alert = 'font-medium text-danger-text hover:underline';

function runState(overview: Overview | undefined): [string, ReactNode][] {
  if (!overview) return [];
  if (!overview.configured)
    return [
      [
        'cfg',
        <Link key="cfg" to="/admin" className={alert}>
          Not configured
        </Link>,
      ],
    ];
  const { last_run: last, last_check: check, next_run: next } = overview.footer;
  const parts: [string, ReactNode][] = [];
  if (overview.busy) parts.push(['busy', <span key="busy">Run in progress</span>]);
  else if (last?.status === 'success')
    parts.push([
      'last',
      <span key="last" className="inline-flex items-center gap-1">
        Last run {last.when}
        <CheckIcon className="size-3.5 stroke-3 text-success-soft" role="img" aria-label="success" />
      </span>,
    ]);
  else if (last)
    parts.push([
      'last',
      <Link key="last" to="/runs" className={`inline-flex items-center gap-1 ${alert}`}>
        Last run {last.when}
        <XIcon className="size-3.5 stroke-3 text-danger-soft" role="img" aria-label={last.status} />
        {last.status}
      </Link>,
    ]);
  if (check) parts.push(['check', <span key="check">Checked {check}</span>]);
  parts.push([
    'next',
    next ? (
      <span key="next">Next run {next}</span>
    ) : (
      <Link key="next" to="/admin" hash="s-schedule" className={alert}>
        No schedule
      </Link>
    ),
  ]);
  return parts;
}

function WhatsNew({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const notes = useQuery({
    queryKey: ['changelog'],
    queryFn: () => get<Changelog>('/changelog'),
    enabled: open,
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[80vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>What's new</DialogTitle>
        </DialogHeader>
        {notes.isError && <p className="text-destructive">The release notes could not be read.</p>}
        {!notes.data && !notes.isError && <p className="text-muted-foreground">Loading…</p>}
        <div className="divide-y text-sm">
          {notes.data?.versions.map((v) => (
            <section key={v.version} className="py-4 first:pt-0">
              <h3 className="text-base font-semibold">
                {v.version}
                {v.date && <span className="ml-2 text-sm font-normal text-muted-foreground">{v.date}</span>}
              </h3>
              <Markdown text={v.text} />
            </section>
          ))}
        </div>
        {notes.data?.history_url && (
          <a
            href={notes.data.history_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm text-primary underline"
          >
            Full history
          </a>
        )}
      </DialogContent>
    </Dialog>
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

  const parts: [string, ReactNode][] = [
    [
      'app',
      <span key="app">
        Classy{' '}
        {about.data && (
          <>
            <button
              type="button"
              title="What's new"
              onClick={() => setOpen(true)}
              className="cursor-pointer underline decoration-dotted underline-offset-3 hover:text-primary"
            >
              {about.data.version}
            </button>
            <span className="whitespace-pre text-border">{' · '}</span>
            <span className="font-mono">{about.data.commit}</span>
          </>
        )}
      </span>,
    ],
    ...runState(overview),
  ];
  return (
    <footer className="flex flex-wrap items-center justify-center gap-y-1 px-4 py-6 text-xs text-muted-foreground">
      {parts.map(([key, node], i) => (
        <span key={key} className="inline-flex items-center">
          {i > 0 && <span className="whitespace-pre text-border">{'  ·  '}</span>}
          {node}
        </span>
      ))}
      {updated && (
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="ml-3 cursor-pointer rounded-full border border-primary bg-primary/10 px-2.5 py-0.5 font-semibold text-primary"
        >
          New version: reload
        </button>
      )}
      <WhatsNew open={open} onOpenChange={setOpen} />
    </footer>
  );
}
