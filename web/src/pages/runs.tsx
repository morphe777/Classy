import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useFlash } from '../components/shell.tsx';
import { Empty, Failed, Loading, PageHead } from '../components/ui.tsx';
import { get, message, post } from '../lib/api.ts';
import type { Runs } from '../lib/types.ts';

const TONE: Record<string, string> = {
  success: 'ok',
  running: 'info',
  incomplete: 'warn',
  interrupted: 'warn',
};
const STATUSES = ['ok', 'review', 'disagreement', 'error'];

export function RunsPage() {
  const qc = useQueryClient();
  const flash = useFlash();
  const q = useQuery({
    queryKey: ['runs'],
    queryFn: () => get<Runs>('/runs'),
    refetchInterval: (s) => (s.state.data?.busy ? 2000 : false),
  });
  const start = useMutation({
    mutationFn: (kind: string) => post<{ message: string }>('/runs', { kind }),
    onSuccess: (r) => flash({ kind: 'ok', text: r.message }),
    onError: (e) => flash({ kind: 'err', text: message(e) }),
    onSettled: () => qc.invalidateQueries(),
  });
  if (q.isError) return <Failed error={q.error} />;
  if (!q.data) return <Loading />;
  const d = q.data;
  const busy = d.busy || start.isPending;
  const n = (v: number | undefined) => v ?? 0;
  return (
    <>
      <PageHead title="Runs" meta={`Next scheduled run: ${d.next_run ?? 'none (no schedule enabled)'}`}>
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={() => start.mutate('reclassify_all')}
        >
          Reclassify all
        </button>
        <button type="button" disabled={busy} onClick={() => start.mutate('manual')}>
          Run now
        </button>
      </PageHead>

      <section className="grid">
        <div className="card flush">
          <div className="card-head">
            <h2>Notes by status</h2>
          </div>
          <table>
            <thead>
              <tr>
                <th>Status</th>
                <th className="num">Notes</th>
              </tr>
            </thead>
            <tbody>
              {STATUSES.map((s) => (
                <tr key={s}>
                  <td>{s}</td>
                  <td className="num">{d.counts[s] ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card flush">
          <div className="card-head">
            <h2>Notes by category in Kura</h2>
          </div>
          <table>
            <thead>
              <tr>
                <th>Category</th>
                <th className="num">Notes</th>
              </tr>
            </thead>
            <tbody>
              {Object.keys(d.categories).length ? (
                Object.entries(d.categories)
                  .sort(([a], [b]) => a.localeCompare(b))
                  .map(([name, count]) => (
                    <tr key={name}>
                      <td>{name}</td>
                      <td className="num">{count}</td>
                    </tr>
                  ))
              ) : (
                <tr>
                  <td className="empty" colSpan={2}>
                    —
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card flush">
        <div className="card-head">
          <h2>History</h2>
        </div>
        {d.runs.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th className="num">#</th>
                  <th>Kind</th>
                  <th>Started</th>
                  <th>Status</th>
                  <th>Model</th>
                  <th className="num">Classified</th>
                  <th className="num">Written</th>
                  <th className="num">Review</th>
                  <th className="num">Errors</th>
                  <th className="num opt">Renamed</th>
                  <th className="num opt">Purged</th>
                  <th className="num">Duration</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {d.runs.map((r) => (
                  <tr key={r.id}>
                    <td className="num">{r.id}</td>
                    <td className="nowrap">{r.kind.replace('_', ' ')}</td>
                    <td>
                      <time>{r.started}</time>
                    </td>
                    <td>
                      <span className={`tag ${TONE[r.status] ?? 'err'}`}>{r.status}</span>
                    </td>
                    <td className="nowrap">{r.model}</td>
                    <td className="num">
                      {n(r.stats.done)} / {n(r.stats.to_classify)}
                    </td>
                    <td className="num">{n(r.stats.written)}</td>
                    <td className="num">{n(r.stats.review) + n(r.stats.disagreement)}</td>
                    <td className="num">{n(r.stats.errors)}</td>
                    <td className="num opt">{n(r.stats.renamed)}</td>
                    <td className="num opt">{n(r.stats.purged)}</td>
                    <td className="num">
                      {r.stats.duration_s !== undefined ? `${r.stats.duration_s} s` : ''}
                    </td>
                    <td>{r.error ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No run yet">Start one with “Run now”, or wait for the next scheduled run.</Empty>
        )}
      </section>
    </>
  );
}
