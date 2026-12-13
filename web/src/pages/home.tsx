import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { cn } from '@/lib/utils';
import { Failed, Loading, PageHead } from '../components/ui.tsx';
import { get } from '../lib/api.ts';
import type { Bar, Home } from '../lib/types.ts';

function Chart({ title, bars, unit, empty }: { title: string; bars: Bar[]; unit: string; empty: string }) {
  return (
    <div className="rounded-xl border bg-card p-5 shadow-xs">
      <h2 className="mb-3 text-base font-semibold">{title}</h2>
      {bars.length ? (
        <>
          <ul className="space-y-2">
            {bars.map((b) => (
              <li
                key={b.label}
                title={b.title}
                className="grid grid-cols-[minmax(0,2fr)_minmax(0,2fr)_3rem] items-center gap-3 text-sm"
              >
                <span className="truncate">{b.label}</span>
                <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                  <span
                    className="block h-full rounded-full bg-primary"
                    style={{ width: `${Math.max(b.share * 100, 1).toFixed(2)}%` }}
                  />
                </span>
                <span className="text-right tabular-nums">{b.text}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-sm text-muted-foreground">{unit}</p>
        </>
      ) : (
        <p className="text-muted-foreground">{empty}</p>
      )}
    </div>
  );
}

// Colour only when it means something: a tile that asks for action is outlined.
const TONE = { '': '', ok: '', warn: 'border-warning/50', bad: 'border-destructive/50' } as const;

export function HomePage() {
  const q = useQuery({ queryKey: ['home'], queryFn: () => get<Home>('/home') });
  if (q.isError) return <Failed error={q.error} />;
  if (!q.data) return <Loading />;
  const h = q.data;
  return (
    <>
      <PageHead title="Home" />
      <section
        aria-label="Indicators"
        className="mb-6 grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-4"
      >
        {h.tiles.map((t) => (
          <Link
            key={t.label}
            data-tile={t.label}
            className={cn(
              'flex flex-col rounded-xl border bg-card p-4 shadow-xs transition-colors hover:border-primary',
              TONE[t.tone],
            )}
            to={t.href.split('#')[0]}
            hash={t.href.split('#')[1]}
          >
            <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              {t.label}
            </span>
            <span className="mt-1 text-3xl font-bold tabular-nums">{t.value}</span>
            <span className="mt-1 text-xs text-muted-foreground">{t.sub}</span>
          </Link>
        ))}
      </section>
      <section className="mb-6 grid gap-6 md:grid-cols-2">
        <Chart
          title="Notes by category in Kura"
          bars={h.categories}
          unit="Notes · category and its level (higher = more sensitive)"
          empty="No note classified yet."
        />
        <Chart
          title="Agreement of the passes"
          bars={h.agreement}
          unit="Notes · how many passes chose the proposal"
          empty="No vote yet."
        />
      </section>
      <section className="grid gap-6 md:grid-cols-2">
        <Chart
          title="Speed of the last runs"
          bars={h.speed}
          unit="Seconds per note (lower is faster)"
          empty="No run measured yet."
        />
        <Chart title="Notes classified per run" bars={h.volume} unit="Notes classified" empty="No run yet." />
      </section>
    </>
  );
}
