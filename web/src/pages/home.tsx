import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { cn } from '@/lib/utils';
import { isRunStatus, StatusIcon } from '../components/run-icons.tsx';
import { Failed, Info, Loading, PageHead } from '../components/ui.tsx';
import { get } from '../lib/api.ts';
import { HELP, TILE_HELP } from '../lib/help.ts';
import type { Bar, Home } from '../lib/types.ts';

function Chart({ title, bars, help, empty }: { title: string; bars: Bar[]; help: string; empty: string }) {
  return (
    <div className="rounded-xl border bg-card p-5 shadow-xs">
      <div className="mb-3 flex items-center gap-2">
        <h2 className="text-base font-semibold">{title}</h2>
        <Info text={help} />
      </div>
      {bars.length ? (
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
      ) : (
        <p className="text-muted-foreground">{empty}</p>
      )}
    </div>
  );
}

// A run status as its icon, a unit in small text: the value always fits its tile.
function TileValue({ value }: { value: string }) {
  if (isRunStatus(value)) return <StatusIcon status={value} className="size-8" />;
  const [, figure, unit] = value.match(/^([\d.]+) (.+)$/) ?? [];
  if (!unit) return value;
  return (
    <span>
      {figure} <span className="text-sm font-semibold text-muted-foreground">{unit}</span>
    </span>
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
          // The « i » is beside the link, not inside: a button cannot live in a link.
          <div key={t.label} className="relative grid">
            <Link
              data-tile={t.label}
              className={cn(
                'flex flex-col rounded-xl border bg-card p-4 shadow-xs transition-colors hover:border-primary',
                TONE[t.tone],
              )}
              to={t.href.split('#')[0]}
              hash={t.href.split('#')[1]}
            >
              <span className="pr-3 text-xs font-semibold text-muted-foreground">{t.label}</span>
              <span className="mt-1 flex h-9 items-center text-2xl font-bold whitespace-nowrap tabular-nums">
                <TileValue value={t.value} />
              </span>
              <span className="mt-1 text-xs text-muted-foreground">{t.sub}</span>
            </Link>
            {TILE_HELP[t.label] && (
              <span className="absolute top-2 right-2 flex">
                <Info text={TILE_HELP[t.label]} />
              </span>
            )}
          </div>
        ))}
      </section>
      <section className="mb-6 grid gap-6 md:grid-cols-2">
        <Chart
          title="Notes by category in Kura"
          bars={h.categories}
          help={HELP.chartCategories}
          empty="No note classified yet."
        />
        <Chart
          title="Agreement of the passes"
          bars={h.agreement}
          help={HELP.chartAgreement}
          empty="No vote yet."
        />
      </section>
      <section className="grid gap-6 md:grid-cols-2">
        <Chart
          title="Speed of the last runs"
          bars={h.speed}
          help={HELP.chartSpeed}
          empty="No run measured yet."
        />
        <Chart title="Notes classified per run" bars={h.volume} help={HELP.chartVolume} empty="No run yet." />
      </section>
    </>
  );
}
