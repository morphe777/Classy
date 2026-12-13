import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useRouterState } from '@tanstack/react-router';
import { createContext, type ReactNode, useContext, useEffect, useRef, useState } from 'react';
import { get, post } from '../lib/api.ts';
import { currentTheme, GLYPH, nextTheme, type Theme } from '../lib/theme.ts';
import type { Overview } from '../lib/types.ts';
import { AppFooter } from './footer.tsx';

export interface Flash {
  kind: 'ok' | 'err' | 'info';
  text: string;
}
const FlashContext = createContext<(f: Flash | null) => void>(() => {});
export const useFlash = () => useContext(FlashContext);

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  const [glyph, label] = GLYPH[theme];
  return (
    <button
      type="button"
      className="theme-toggle"
      title={`Theme: ${label} (click to change)`}
      aria-label={`Theme: ${label}, click to change`}
      onClick={() => setTheme(nextTheme())}
    >
      {glyph}
    </button>
  );
}

export function useOverview() {
  return useQuery({
    queryKey: ['overview'],
    queryFn: () => get<Overview>('/overview'),
    // While a run is in progress, its progress and the counts follow it.
    refetchInterval: (q) => (q.state.data?.busy ? 2000 : 30000),
  });
}

const NAV: [string, string, (c: Record<string, number>) => number | null][] = [
  ['/', 'Home', () => null],
  ['/review', 'Review', (c) => (c.review ?? 0) + (c.error ?? 0)],
  ['/disagreements', 'Disagreements', (c) => c.disagreement ?? 0],
  ['/runs', 'Runs', () => null],
  ['/admin', 'Administration', () => null],
];

export function AppShell({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const overview = useOverview();
  const [flash, setFlash] = useState<Flash | null>(null);
  const path = useRouterState({ select: (s) => s.location.pathname });
  const wasBusy = useRef(false);

  // A message belongs to the page where it was shown.
  // biome-ignore lint/correctness/useExhaustiveDependencies: reset on navigation only
  useEffect(() => setFlash(null), [path]);
  // When a run ends, every page shows its new figures.
  useEffect(() => {
    const busy = overview.data?.busy ?? false;
    if (wasBusy.current && !busy) qc.invalidateQueries();
    wasBusy.current = busy;
  }, [overview.data?.busy, qc]);

  const counts = overview.data?.counts ?? {};
  const run = overview.data?.run;
  const logout = async () => {
    await post('/session/logout');
    qc.setQueryData(['session'], (s: object | undefined) => (s ? { ...s, authenticated: false } : s));
  };
  return (
    <FlashContext.Provider value={setFlash}>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="top">
        <Link className="brand" to="/">
          <img src="/images/icon.svg" alt="" width="26" height="26" />
          Classy
        </Link>
        <nav aria-label="Main">
          {NAV.map(([to, label, badge]) => {
            const n = badge(counts);
            return (
              <Link key={to} to={to} aria-current={path === to ? 'page' : undefined}>
                {label} {n !== null && <span className="badge">{n}</span>}
              </Link>
            );
          })}
        </nav>
        <div className="top-actions">
          <ThemeToggle />
          <button type="button" className="link" onClick={logout}>
            Log out
          </button>
        </div>
      </header>
      <main id="main">
        {overview.data && !overview.data.configured && path !== '/admin' && (
          <p className="banner info">
            Classy is not configured yet: set Kura in <Link to="/admin">Administration</Link>.
          </p>
        )}
        {run && (
          <p className="banner info">
            Run #{run.id} in progress: {run.done ?? 0} / {run.to_classify ?? '…'} notes.
          </p>
        )}
        {flash && (
          <p className={`banner ${flash.kind}`} role="status">
            {flash.text}
          </p>
        )}
        {children}
      </main>
      <AppFooter overview={overview.data} />
    </FlashContext.Provider>
  );
}
