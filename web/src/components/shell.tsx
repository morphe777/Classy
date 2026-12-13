import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useRouterState } from '@tanstack/react-router';
import { MonitorIcon, MoonIcon, SunIcon } from 'lucide-react';
import { createContext, type ReactNode, useContext, useEffect, useRef, useState } from 'react';
import { cn } from '@/lib/utils';
import { get, post } from '../lib/api.ts';
import { currentTheme, LABEL, nextTheme, type Theme } from '../lib/theme.ts';
import type { Overview } from '../lib/types.ts';
import { AppFooter } from './footer.tsx';
import { Button } from './ui/button.tsx';
import { Banner, type Tone } from './ui.tsx';

export interface Flash {
  kind: Tone;
  text: string;
}
const FlashContext = createContext<(f: Flash | null) => void>(() => {});
export const useFlash = () => useContext(FlashContext);

const ICON: Record<Theme, ReactNode> = { auto: <MonitorIcon />, light: <SunIcon />, dark: <MoonIcon /> };

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  return (
    <Button
      variant="outline"
      size="icon"
      className="rounded-full"
      title={`Theme: ${LABEL[theme]} (click to change)`}
      aria-label={`Theme: ${LABEL[theme]}, click to change`}
      onClick={() => setTheme(nextTheme())}
    >
      {ICON[theme]}
    </Button>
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

export const PAGE = 'mx-auto w-full max-w-[1300px] px-4 sm:px-6';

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
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-40 border-b bg-bar">
        <div className="flex min-h-14 flex-wrap items-center gap-x-4 gap-y-1 px-4">
          <Link to="/" className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <img src="/images/icon.svg" alt="" width="26" height="26" />
            Classy
          </Link>
          <nav
            aria-label="Main"
            className="order-last -mx-1 flex w-full gap-1 overflow-x-auto md:order-none md:w-auto"
          >
            {NAV.map(([to, label, badge]) => {
              const n = badge(counts);
              const here = path === to;
              return (
                <Link
                  key={to}
                  to={to}
                  aria-current={here ? 'page' : undefined}
                  className={cn(
                    'flex min-h-11 shrink-0 items-center gap-1.5 rounded-lg border border-transparent px-3 text-sm whitespace-nowrap text-muted-foreground hover:text-foreground md:min-h-9',
                    here && 'border-border bg-background font-semibold text-primary shadow-xs',
                  )}
                >
                  {label}
                  {n !== null && <span className="text-xs font-semibold text-foreground">{n}</span>}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <ThemeToggle />
            <Button variant="link" onClick={logout}>
              Log out
            </Button>
          </div>
        </div>
      </header>
      <main id="main" className={cn(PAGE, 'flex-1 py-6')}>
        {overview.data && !overview.data.configured && path !== '/admin' && (
          <Banner tone="info">
            Classy is not configured yet: set Kura in{' '}
            <Link to="/admin" className="underline">
              Administration
            </Link>
            .
          </Banner>
        )}
        {run && (
          <Banner tone="info">
            Run #{run.id} in progress: {run.done ?? 0} / {run.to_classify ?? '…'} notes.
          </Banner>
        )}
        {flash && (
          <Banner tone={flash.kind} role="status">
            {flash.text}
          </Banner>
        )}
        {children}
      </main>
      <AppFooter overview={overview.data} />
    </FlashContext.Provider>
  );
}
