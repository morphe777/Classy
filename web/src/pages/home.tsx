import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { ArrowRightIcon, CircleAlertIcon } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { StatusIcon } from '../components/run-icons.tsx';
import { Failed, Info, Loading } from '../components/ui.tsx';
import { get } from '../lib/api.ts';
import { HELP, TILE_HELP } from '../lib/help.ts';
import type { Home } from '../lib/types.ts';

// Home redesign (2.3.0): the same figures, the one action (review) and the one abnormal state (no schedule) in sight.

const CARD = 'rounded-[14px] border bg-card';
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;
const pct = (part: number, whole: number) => `${((part * 100) / whole).toFixed(1)}%`;

// Sensitivity ramp: the more sensitive, the more it stands out. The level comes from Kura; above 4 = 4.
const LEVEL = ['bg-level-1', 'bg-level-2', 'bg-level-3', 'bg-level-4'];
const levelColour = (level: number | null) =>
  level === null ? 'bg-track' : LEVEL[Math.min(Math.max(level, 1), 4) - 1];

// A run with fewer notes than this carries fixed costs (index reading): its speed is drawn faded.
const FEW_NOTES = 5;

function Pill({
  tone,
  to,
  hash,
  children,
}: {
  tone: 'warn' | 'bad';
  to: string;
  hash?: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to}
      hash={hash}
      className={cn(
        'inline-flex min-h-[38px] items-center gap-1.5 rounded-full px-3.5 text-sm font-medium pointer-coarse:min-h-11 hover:underline',
        tone === 'warn' ? 'bg-warning-bg text-warning' : 'bg-destructive-bg text-destructive',
      )}
    >
      {children}
    </Link>
  );
}

function Head({ h }: { h: Home }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[28px] leading-tight font-[650] tracking-tight">Home</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Kura vault{h.last_check && ` · last check ${h.last_check}, Paris time`}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {!h.next_run && (
          <Pill tone="warn" to="/admin" hash="s-schedule">
            No schedule enabled · Set up <ArrowRightIcon className="size-3.5" aria-hidden="true" />
          </Pill>
        )}
        {h.last_run?.status === 'failed' && (
          <Pill tone="bad" to="/runs">
            Last run failed · See runs <ArrowRightIcon className="size-3.5" aria-hidden="true" />
          </Pill>
        )}
      </div>
    </div>
  );
}

// A tile: its label is the link and covers the whole card; the « i » sits above it, so it never follows it.
function Tile({
  name,
  label,
  help,
  to,
  hash,
  className,
  children,
}: {
  name: string;
  label: string;
  help: string;
  to: string;
  hash?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        CARD,
        'relative flex min-w-0 flex-col p-4 transition-colors hover:border-primary xl:p-5',
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <Link
          data-tile={name}
          to={to}
          hash={hash}
          className="text-[13px] text-muted-foreground before:absolute before:inset-0 before:rounded-[14px]"
        >
          {label}
        </Link>
        <span data-help className="relative z-10 flex">
          <Info text={help} />
        </span>
      </div>
      {children}
    </div>
  );
}

function Value({ figure, unit }: { figure: ReactNode; unit?: string }) {
  return (
    <span className="mt-2 flex flex-wrap items-baseline gap-x-1 text-[30px] leading-none font-semibold tabular-nums">
      {figure}
      {unit && <span className="text-sm font-medium whitespace-nowrap text-muted-foreground">{unit}</span>}
    </span>
  );
}

function Foot({ className, children }: { className?: string; children: ReactNode }) {
  return <span className={cn('mt-auto pt-2 text-xs text-muted-foreground', className)}>{children}</span>;
}

// Settled share as a ring: track, arc in the accent colour, the share in the middle.
function Ring({ share }: { share: number }) {
  const r = 44;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 104 104" className="size-[104px] shrink-0 -rotate-90" aria-hidden="true">
      <circle cx="52" cy="52" r={r} fill="none" strokeWidth="10" className="stroke-track" />
      {share > 0 && (
        <circle
          cx="52"
          cy="52"
          r={r}
          fill="none"
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${(share * c).toFixed(2)} ${c.toFixed(2)}`}
          className="stroke-primary"
        />
      )}
      <text
        x="52"
        y="52"
        transform="rotate(90 52 52)"
        textAnchor="middle"
        dominantBaseline="central"
        className="fill-foreground text-[17px] font-semibold tabular-nums"
      >
        {Math.round(share * 100)}%
      </text>
    </svg>
  );
}

function ToReview({ h }: { h: Home }) {
  const n = h.counts.review;
  const share = h.total ? h.settled / h.total : 0;
  return (
    <Tile name="To review" label="To review" help={TILE_HELP.review} to="/review" className="col-span-2">
      <div className="mt-2 flex flex-1 items-center gap-5">
        <Ring share={share} />
        <div className="flex min-w-0 flex-col gap-1">
          <span className="text-[40px] leading-none font-semibold tabular-nums">
            {n}
            <span className="ml-1.5 text-sm font-medium text-muted-foreground">
              {n === 1 ? 'note' : 'notes'}
            </span>
          </span>
          <span className="text-xs text-muted-foreground tabular-nums">
            {h.total ? `${h.settled} of ${h.total} settled` : 'no run yet'}
          </span>
          {n > 0 ? (
            // Inside the tile's link: the whole card leads to Review, this is its visible call.
            <span className="mt-2 inline-flex h-[38px] w-fit items-center gap-1.5 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground pointer-coarse:h-11">
              Start review <ArrowRightIcon className="size-4" aria-hidden="true" />
            </span>
          ) : (
            <span className="mt-2 text-sm font-medium text-success">Nothing to review</span>
          )}
        </div>
      </div>
    </Tile>
  );
}

function Count({
  name,
  help,
  to,
  hash,
  n,
  todo,
  tone,
}: {
  name: string;
  help: string;
  to: string;
  hash?: string;
  n: number;
  todo: string;
  tone: 'text-warning' | 'text-destructive';
}) {
  return (
    <Tile name={name} label={name} help={help} to={to} hash={hash}>
      <Value figure={n} />
      {n ? (
        <Foot className={cn('font-medium', tone)}>{todo} →</Foot>
      ) : (
        <Foot className="font-medium text-success">✓ none</Foot>
      )}
    </Tile>
  );
}

function Runs({ h }: { h: Home }) {
  const line =
    'flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm font-semibold whitespace-nowrap tabular-nums';
  return (
    <Tile name="Runs" label="Runs" help={TILE_HELP.runs} to="/runs">
      <div className="mt-2 flex flex-col gap-2">
        <span className={line}>
          {h.last_run ? (
            <>
              <StatusIcon status={h.last_run.status} className="size-[22px]" />
              {h.last_run.when}
            </>
          ) : (
            '—'
          )}
          <span className="text-xs font-normal text-muted-foreground">last</span>
        </span>
        <span className={line}>
          {h.next_run ?? (
            <>
              <CircleAlertIcon className="size-[22px] text-warning" role="img" aria-label="No schedule" />
              none
            </>
          )}
          <span className="text-xs font-normal text-muted-foreground">next</span>
        </span>
      </div>
    </Tile>
  );
}

function Tiles({ h }: { h: Home }) {
  return (
    <section aria-label="Indicators" className="grid grid-cols-2 gap-3.5 lg:grid-cols-6">
      <ToReview h={h} />
      <Count
        name="Disagreements"
        help={TILE_HELP.disagreements}
        to="/disagreements"
        n={h.counts.disagreement}
        todo="to settle"
        tone="text-warning"
      />
      <Count
        name="Errors"
        help={TILE_HELP.errors}
        to="/review"
        hash="errors"
        n={h.counts.error}
        todo="listed under Review"
        tone="text-destructive"
      />
      <Tile name="Speed" label="Speed" help={TILE_HELP.speed} to="/runs">
        {h.speed ? (
          <>
            <Value figure={h.speed.s_per_note} unit="s/note" />
            <Foot>
              {Math.round(3600 / h.speed.s_per_note)} notes/hour · run #{h.speed.run_id}
            </Foot>
          </>
        ) : (
          <>
            <Value figure="—" />
            <Foot>after a first run</Foot>
          </>
        )}
      </Tile>
      <Runs h={h} />
    </section>
  );
}

function Card({
  title,
  help,
  meta,
  actions,
  className,
  children,
}: {
  title: string;
  help: string;
  meta?: ReactNode;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={cn(CARD, 'p-5', className)}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold">{title}</h2>
            <Info text={help} />
          </div>
          {meta && <p className="mt-0.5 text-[13px] text-muted-foreground">{meta}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

// Parts of a whole, side by side, 2 px apart.
function Stacked({ parts }: { parts: { key: string; n: number; colour: string; title: string }[] }) {
  return (
    <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" aria-hidden="true">
      {parts
        .filter((p) => p.n > 0)
        .map((p) => (
          <span key={p.key} title={p.title} className={p.colour} style={{ flexGrow: p.n }} />
        ))}
    </div>
  );
}

function Categories({ h }: { h: Home }) {
  const sum = h.categories.reduce((a, c) => a + c.count, 0);
  const top = Math.max(...h.categories.map((c) => c.count), 1);
  return (
    <Card
      title="Notes by category in Kura"
      help={HELP.chartCategories}
      meta="by sensitivity, highest first"
      className="min-[900px]:col-span-3"
    >
      {sum ? (
        <>
          <Stacked
            parts={h.categories.map((c) => ({
              key: c.name,
              n: c.count,
              colour: levelColour(c.level),
              title: `${c.name}: ${plural(c.count, 'note')}`,
            }))}
          />
          <ul className="mt-4 space-y-2.5">
            {h.categories.map((c) => (
              <li
                key={c.name}
                data-category={c.name}
                className="grid grid-cols-[2.25rem_minmax(0,9rem)_minmax(0,1fr)_3rem_3.25rem] items-center gap-3 text-sm"
              >
                <span className="w-fit rounded-md bg-accent px-1.5 py-0.5 font-mono text-[11px] text-primary">
                  {c.level === null ? '—' : `L${c.level}`}
                </span>
                <span className="truncate">{c.name}</span>
                <span className="h-2 overflow-hidden rounded-full bg-track" aria-hidden="true">
                  <span
                    className={cn('block h-full rounded-full', levelColour(c.level))}
                    style={{ width: `${Math.max((c.count / top) * 100, 1).toFixed(2)}%` }}
                  />
                </span>
                <span className="text-right font-semibold tabular-nums">{c.count}</span>
                <span className="text-right text-xs text-muted-foreground tabular-nums">
                  {pct(c.count, sum)}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-muted-foreground">No note classified yet.</p>
      )}
    </Card>
  );
}

function AgreementCard({ h }: { h: Home }) {
  const a = h.agreement;
  const rows = a
    ? [
        { key: 'All passes agree', n: a.all, colour: 'bg-primary' },
        { key: 'Majority', n: a.majority, colour: 'bg-warning' },
        { key: 'No majority', n: a.none, colour: 'bg-destructive' },
      ]
    : [];
  const voted = rows.reduce((s, r) => s + r.n, 0);
  return (
    <Card title="Agreement of the passes" help={HELP.chartAgreement} className="min-[900px]:col-span-2">
      {a && voted ? (
        <>
          <p className="mb-4">
            <span className="text-[30px] leading-none font-semibold tabular-nums">{pct(a.all, voted)}</span>
            <span className="ml-2 text-sm text-muted-foreground">unanimous</span>
          </p>
          <Stacked parts={rows.map((r) => ({ ...r, title: `${r.key}: ${plural(r.n, 'note')}` }))} />
          <ul className="mt-4 space-y-2.5 text-sm">
            {rows.map((r) => (
              <li key={r.key} className="flex items-center gap-2.5">
                <span className={cn('size-2.5 rounded-[3px]', r.colour)} aria-hidden="true" />
                <span className="flex-1">{r.key}</span>
                <span className="font-semibold tabular-nums">{r.n}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-muted-foreground">No vote yet.</p>
      )}
    </Card>
  );
}

// Y scale from 0 to the max rounded up to the next ten (10 at least), in 5 steps: 6 grid lines.
function scale(runs: Home['runs']) {
  const top = Math.max(10, Math.ceil(Math.max(0, ...runs.map((r) => r.s_per_note ?? 0)) / 10) * 10);
  return { top, ticks: [0, 1, 2, 3, 4, 5].map((i) => (top / 5) * i) };
}

function LastRuns({ h }: { h: Home }) {
  const runs = h.runs;
  const { top, ticks } = scale(runs);
  const last = runs.at(-1);
  const summary = last
    ? `${plural(runs.length, 'run')}; last run #${last.id}: ${last.s_per_note === null ? 'no note classified' : `${last.s_per_note} s/note`}`
    : 'No run yet';
  return (
    <Card
      title="Last runs"
      help={HELP.lastRuns}
      meta={
        <span className="inline-flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-[3px] bg-primary" aria-hidden="true" />
            seconds per note
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-[3px] bg-primary opacity-40" aria-hidden="true" />
            fewer than {FEW_NOTES} notes, less reliable
          </span>
        </span>
      }
      actions={
        <Link
          to="/runs"
          className="inline-flex min-h-[38px] items-center text-sm text-primary hover:underline pointer-coarse:min-h-11"
        >
          All runs →
        </Link>
      }
    >
      {runs.length ? (
        <figure aria-label={summary} className="m-0">
          <div className="overflow-x-auto pt-2">
            <div
              className="grid grid-cols-[2.5rem_minmax(0,1fr)]"
              style={{ minWidth: `${2.5 * 16 + runs.length * 44}px` }}
            >
              <div
                className="relative h-[180px] font-mono text-[11px] text-muted-foreground"
                aria-hidden="true"
              >
                {ticks.map((t) => (
                  <span
                    key={t}
                    className="absolute right-2 translate-y-1/2 tabular-nums"
                    style={{ bottom: `${(t / top) * 100}%` }}
                  >
                    {t}
                  </span>
                ))}
              </div>
              <div className="relative h-[180px]">
                {ticks.map((t) => (
                  <span
                    key={t}
                    aria-hidden="true"
                    className="absolute inset-x-0 border-t border-border"
                    style={{ bottom: `${(t / top) * 100}%` }}
                  />
                ))}
                <ol className="absolute inset-0 flex items-end gap-1.5 px-1">
                  {runs.map((r, i) => {
                    const s = r.s_per_note;
                    return (
                      <li
                        key={r.id}
                        data-run={r.id}
                        className="group relative flex h-full min-w-0 flex-1 flex-col items-center justify-end"
                      >
                        <span className="mb-1 text-[11px] text-muted-foreground tabular-nums">
                          {s ?? '–'}
                        </span>
                        {s !== null && (
                          <span
                            data-bar={r.done < FEW_NOTES ? 'faded' : 'full'}
                            className={cn(
                              'w-full max-w-9 rounded-t-[4px] bg-primary',
                              r.done < FEW_NOTES && 'opacity-40',
                            )}
                            style={{ height: `${(s / top) * 100}%` }}
                          />
                        )}
                        <span
                          role="tooltip"
                          className={cn(
                            'pointer-events-none absolute top-0 z-20 hidden w-max rounded-md border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground group-hover:block',
                            i < runs.length / 2 ? 'left-0' : 'right-0',
                          )}
                        >
                          #{r.id} · {plural(r.done, 'note')} · {s === null ? '–' : `${s} s/note`}
                          <span className="block text-muted-foreground">{r.when}</span>
                        </span>
                      </li>
                    );
                  })}
                </ol>
              </div>
              <span />
              <ol className="mt-2 flex gap-1.5 px-1" aria-hidden="true">
                {runs.map((r) => (
                  <li key={r.id} className="flex min-w-0 flex-1 flex-col items-center gap-1">
                    <span className="font-mono text-[11px] text-muted-foreground">#{r.id}</span>
                    <span className="rounded-md bg-track px-1.5 text-[11px] font-medium tabular-nums">
                      {r.done}
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
          <figcaption className="mt-2 text-right text-xs text-muted-foreground">
            bottom: notes classified per run
          </figcaption>
        </figure>
      ) : (
        <p className="text-muted-foreground">No run yet.</p>
      )}
    </Card>
  );
}

export function HomePage() {
  const q = useQuery({ queryKey: ['home'], queryFn: () => get<Home>('/home') });
  if (q.isError) return <Failed error={q.error} />;
  if (!q.data) return <Loading />;
  const h = q.data;
  return (
    <div className="flex flex-col gap-5">
      <Head h={h} />
      <Tiles h={h} />
      <div className="grid gap-3.5 min-[900px]:grid-cols-5">
        <Categories h={h} />
        <AgreementCard h={h} />
      </div>
      <LastRuns h={h} />
    </div>
  );
}
