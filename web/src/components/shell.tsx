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
      className="md:size-[38px] pointer-coarse:size-11"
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

// The menu in groups (Home | the notes to settle | runs and settings), split by a thin line.
type NavItem = [string, string, (c: Record<string, number>) => number];
const NONE = () => 0;
const NAV: NavItem[][] = [
  [['/', 'Home', NONE]],
  [
    // Errors are listed under Review (D-20): its count includes them.
    ['/review', 'Review', (c) => (c.review ?? 0) + (c.error ?? 0)],
    ['/disagreements', 'Disagreements', (c) => c.disagreement ?? 0],
  ],
  [
    ['/runs', 'Runs', NONE],
    ['/admin', 'Administration', NONE],
  ],
];

// The content and the menu share this box (1180 px of content at most), so their left edges always line up.
// From 1440 px, its side margins leave room in the bar for the icon (left) and the theme and log out buttons (right).
export const PAGE = 'mx-auto w-full max-w-[1228px] px-4 sm:px-6';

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
      <header className="sticky top-0 z-40 border-b bg-card">
        <div className="relative flex flex-wrap items-center justify-between min-[1440px]:min-h-14">
          <Link
            to="/"
            className="flex min-h-14 items-center gap-2 pl-4 text-[17px] font-[650] tracking-tight sm:pl-6 min-[1440px]:absolute min-[1440px]:inset-y-0 min-[1440px]:left-0 min-[1440px]:pl-4"
          >
            <img src="/images/icon.svg" alt="" width="26" height="26" />
            Classy
          </Link>
          <nav
            aria-label="Main"
            className={cn(PAGE, 'order-last flex flex-wrap items-center gap-1 max-[1439px]:pb-2')}
          >
            {NAV.map((group, g) => (
              <div key={group[0][0]} className="flex flex-wrap items-center gap-1">
                {g > 0 && <span aria-hidden="true" className="mx-1.5 h-5 w-px bg-border" />}
                {group.map(([to, label, badge]) => {
                  const n = badge(counts);
                  const here = path === to;
                  return (
                    <Link
                      key={to}
                      to={to}
                      aria-current={here ? 'page' : undefined}
                      className={cn(
                        'flex min-h-11 shrink-0 items-center gap-1.5 rounded-lg px-3 text-sm whitespace-nowrap text-muted-foreground hover:bg-muted hover:text-foreground md:min-h-[38px] pointer-coarse:min-h-11',
                        here && 'bg-accent font-semibold text-primary hover:bg-accent hover:text-primary',
                      )}
                    >
                      {label}
                      {n > 0 && (
                        <span className="min-w-5 rounded-full bg-warning px-1.5 text-center text-xs font-semibold text-on-warning tabular-nums">
                          {n}
                        </span>
                      )}
                    </Link>
                  );
                })}
              </div>
            ))}
          </nav>
          <div className="flex items-center gap-2 pr-4 sm:pr-6 min-[1440px]:absolute min-[1440px]:inset-y-0 min-[1440px]:right-0 min-[1440px]:pr-4">
            <ThemeToggle />
            <Button variant="outline" className="md:h-[38px] pointer-coarse:h-11" onClick={logout}>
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
          // Stays in sight while the page scrolls: the result of a click far down a list must be seen.
          <div className="sticky top-28 z-30 min-[1440px]:top-16">
            <Banner tone={flash.kind} role="status">
              {flash.text}
            </Banner>
          </div>
        )}
        {children}
      </main>
      <AppFooter overview={overview.data} />
    </FlashContext.Provider>
  );
}
