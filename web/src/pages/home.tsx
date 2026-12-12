import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { Failed, Loading, PageHead } from '../components/ui.tsx';
import { get } from '../lib/api.ts';
import type { Bar, Home } from '../lib/types.ts';

function Chart({ title, bars, unit, empty }: { title: string; bars: Bar[]; unit: string; empty: string }) {
  return (
    <div className="card">
      <h2>{title}</h2>
      {bars.length ? (
        <>
          <ul className="barlist">
            {bars.map((b) => (
              <li key={b.label} title={b.title}>
                <span className="label">{b.label}</span>
                <svg className="hbar" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">
                  <rect className="track" width="100" height="8" rx="2" />
                  <rect className="fill" width={Math.max(b.share * 100, 1).toFixed(2)} height="8" rx="2" />
                </svg>
                <span className="num">{b.text}</span>
              </li>
            ))}
          </ul>
          <p className="meta foot">{unit}</p>
        </>
      ) : (
        <p className="muted">{empty}</p>
      )}
    </div>
  );
}

const TONE = { '': '', ok: '', warn: ' kpi-warn', bad: ' kpi-alert' } as const;

export function HomePage() {
  const q = useQuery({ queryKey: ['home'], queryFn: () => get<Home>('/home') });
  if (q.isError) return <Failed error={q.error} />;
  if (!q.data) return <Loading />;
  const h = q.data;
  return (
    <>
      <PageHead title="Home" />
      <section className="kpis" aria-label="Indicators">
        {h.tiles.map((t) => (
          <Link
            key={t.label}
            className={`kpi${TONE[t.tone]}`}
            to={t.href.split('#')[0]}
            hash={t.href.split('#')[1]}
          >
            <span className="kpi-label">{t.label}</span>
            <span className="kpi-value">{t.value}</span>
            <span className="kpi-sub">{t.sub}</span>
          </Link>
        ))}
      </section>
      <section className="grid">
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
      <section className="grid">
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
