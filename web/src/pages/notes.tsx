import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useFlash } from '../components/shell.tsx';
import { Empty, Failed, Loading, PageHead } from '../components/ui.tsx';
import { get, message, post } from '../lib/api.ts';
import type { CategoryRef, Note, Notes } from '../lib/types.ts';

const useNotes = (status: string) =>
  useQuery({ queryKey: ['notes', status], queryFn: () => get<Notes>(`/notes?status=${status}`) });

function Confidence({ n }: { n: Note }) {
  if (n.confidence === null) return <>—</>;
  const total = Object.values(n.votes).reduce((a, b) => a + b, 0);
  if (!total) return <>{Math.round(n.confidence * 100)} %</>;
  const title = Object.entries(n.votes)
    .map(([k, v]) => `${k}: ${v}`)
    .join(' ');
  return (
    <span title={title}>
      {n.votes[n.proposed ?? ''] ?? 0}/{total}
    </span>
  );
}

// Accept the proposal, keep the current category, or set another one: written to Kura as « human ».
function Actions({ n, categories }: { n: Note; categories: CategoryRef[] }) {
  const qc = useQueryClient();
  const flash = useFlash();
  const [other, setOther] = useState('');
  const m = useMutation({
    mutationFn: (body: { action: string; category?: string }) =>
      post<{ message: string }>('/notes/classify', { path: n.path, ...body }),
    onSuccess: (r) => flash({ kind: 'ok', text: r.message }),
    onError: (e) => flash({ kind: 'err', text: message(e) }),
    onSettled: () => qc.invalidateQueries(),
  });
  return (
    <div className="row-actions">
      {n.proposed && n.proposed !== n.current && (
        <button
          type="button"
          className="small"
          disabled={m.isPending}
          onClick={() => m.mutate({ action: 'accept' })}
        >
          Accept {n.proposed}
        </button>
      )}
      {n.current && (
        <button
          type="button"
          className="secondary small"
          disabled={m.isPending}
          onClick={() => m.mutate({ action: 'keep' })}
        >
          Keep {n.current}
        </button>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (other) m.mutate({ action: 'choose', category: other });
        }}
      >
        <select
          aria-label={`Other category for ${n.path}`}
          required
          value={other}
          onChange={(e) => setOther(e.target.value)}
        >
          <option value="">Other…</option>
          {categories.map((c) => (
            <option key={c.name} value={c.name}>
              {c.name} ({c.level})
            </option>
          ))}
        </select>
        <button type="submit" className="secondary small" disabled={m.isPending}>
          Set
        </button>
      </form>
    </div>
  );
}

function Tags({ n, tone = '' }: { n: Note; tone?: string }) {
  return (
    <div className="tags">
      {n.motives.map((m) => (
        <span key={m.code} className={`tag ${tone}`}>
          {m.text}
        </span>
      ))}
    </div>
  );
}

function Proposal({ n }: { n: Note }) {
  return (
    <>
      {n.proposed ?? '—'}
      {n.mixed && <span className="tag warn"> split</span>}
    </>
  );
}

export function ReviewPage() {
  const review = useNotes('review');
  const errors = useNotes('error');
  // The Errors tile of Home leads to #errors: scroll there once the list is shown.
  useEffect(() => {
    if (errors.data && window.location.hash === '#errors')
      document.getElementById('errors')?.scrollIntoView();
  }, [errors.data]);
  if (review.isError) return <Failed error={review.error} />;
  if (!review.data || !errors.data) return <Loading />;
  const cats = review.data.categories;
  return (
    <>
      <PageHead
        title="Review queue"
        meta="Your choice is written to Kura as a human classification: Classy will never change it."
      />
      {!cats.length && <p className="banner info">No run yet: categories are known after the first run.</p>}
      <section className="card flush">
        <div className="card-head">
          <h2>
            To review <span className="badge">{review.data.rows.length}</span>
          </h2>
        </div>
        {review.data.rows.length ? (
          <div className="scroll">
            <table className="cards">
              <thead>
                <tr>
                  <th>Note</th>
                  <th>Current</th>
                  <th>Proposal</th>
                  <th className="num">Confidence</th>
                  <th>Why</th>
                  <th className="num">Actions</th>
                </tr>
              </thead>
              <tbody>
                {review.data.rows.map((n) => (
                  <tr key={n.path}>
                    <td className="path cell-main">{n.path}</td>
                    <td data-label="Current">{n.current ?? '—'}</td>
                    <td data-label="Proposal">
                      <Proposal n={n} />
                    </td>
                    <td data-label="Confidence" className="num">
                      <Confidence n={n} />
                    </td>
                    <td>
                      <Tags n={n} />
                      {n.reason && <div className="reason">{n.reason}</div>}
                    </td>
                    <td className="actions">
                      <Actions n={n} categories={cats} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="Nothing to review">Notes Classy is unsure about appear here.</Empty>
        )}
      </section>

      <section className="card flush" id="errors">
        <div className="card-head">
          <div>
            <h2>
              Errors <span className="badge">{errors.data.rows.length}</span>
            </h2>
            <p className="meta">Retried automatically at each run. You can also classify them yourself.</p>
          </div>
        </div>
        {errors.data.rows.length ? (
          <div className="scroll">
            <table className="cards">
              <thead>
                <tr>
                  <th>Note</th>
                  <th>Current</th>
                  <th>Error</th>
                  <th>Since</th>
                  <th className="num">Actions</th>
                </tr>
              </thead>
              <tbody>
                {errors.data.rows.map((n) => (
                  <tr key={n.path}>
                    <td className="path cell-main">{n.path}</td>
                    <td data-label="Current">{n.current ?? '—'}</td>
                    <td data-label="Error">
                      {n.action} <Tags n={n} tone="err" />
                    </td>
                    <td data-label="Since">
                      <time>{n.since}</time>
                    </td>
                    <td className="actions">
                      <Actions n={n} categories={cats} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No error">Notes Classy could not classify appear here.</Empty>
        )}
      </section>
    </>
  );
}

export function DisagreementsPage() {
  const q = useNotes('disagreement');
  if (q.isError) return <Failed error={q.error} />;
  if (!q.data) return <Loading />;
  return (
    <>
      <PageHead
        title="Disagreements with your classifications"
        meta="Classy never overwrites your classification. Keep yours, or accept the proposal."
      />
      <section className="card flush">
        {q.data.rows.length ? (
          <div className="scroll">
            <table className="cards">
              <thead>
                <tr>
                  <th>Note</th>
                  <th>Yours</th>
                  <th>Proposal</th>
                  <th className="num">Confidence</th>
                  <th>Why</th>
                  <th className="num">Actions</th>
                </tr>
              </thead>
              <tbody>
                {q.data.rows.map((n) => (
                  <tr key={n.path}>
                    <td className="path cell-main">{n.path}</td>
                    <td data-label="Yours">{n.current ?? '—'}</td>
                    <td data-label="Proposal">
                      <Proposal n={n} />
                    </td>
                    <td data-label="Confidence" className="num">
                      <Confidence n={n} />
                    </td>
                    <td>{n.reason && <div className="reason">{n.reason}</div>}</td>
                    <td className="actions">
                      <Actions n={n} categories={q.data.categories} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No disagreement">
            When Classy proposes another category than yours, it appears here.
          </Empty>
        )}
      </section>
    </>
  );
}
