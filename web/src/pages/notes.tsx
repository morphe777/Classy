import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { type Column, DataTable } from '../components/data-table.tsx';
import { useFlash } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select.tsx';
import { Banner, Empty, Failed, Loading, PageHead, Panel } from '../components/ui.tsx';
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

// The choice of the user, written to Kura at the click: no run and no LLM in between.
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
  const proposal = n.proposed && n.proposed !== n.current ? n.proposed : null;
  return (
    <div className="grid max-w-xs gap-2" aria-busy={m.isPending}>
      {proposal && (
        <Button
          size="sm"
          className="w-full"
          disabled={m.isPending}
          title={`Write ${proposal} to Kura now, as your classification`}
          onClick={() => m.mutate({ action: 'accept' })}
        >
          <span className="truncate">Accept {proposal}</span>
        </Button>
      )}
      {n.current && (
        <Button
          size="sm"
          variant="outline"
          className="w-full"
          disabled={m.isPending}
          title={`Confirm ${n.current} in Kura now, as your classification`}
          onClick={() => m.mutate({ action: 'keep' })}
        >
          <span className="truncate">Keep {n.current}</span>
        </Button>
      )}
      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (other) m.mutate({ action: 'choose', category: other });
        }}
      >
        <NativeSelect
          size="sm"
          className="w-auto min-w-0 flex-1"
          aria-label={`Other category for ${n.path}`}
          required
          value={other}
          onChange={(e) => setOther(e.target.value)}
        >
          <NativeSelectOption value="">Other…</NativeSelectOption>
          {categories.map((c) => (
            <NativeSelectOption key={c.name} value={c.name}>
              {c.name} ({c.level})
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <Button
          type="submit"
          size="sm"
          variant="outline"
          disabled={m.isPending}
          title="Write the chosen category to Kura now, as your classification"
        >
          Apply
        </Button>
      </form>
      {m.isError && (
        <span className="text-xs font-semibold text-destructive" title={message(m.error)}>
          Not applied: see the message above
        </span>
      )}
      {m.isPending && <span className="text-xs text-muted-foreground">Writing to Kura…</span>}
    </div>
  );
}

function Tags({ n, error = false }: { n: Note; error?: boolean }) {
  return (
    <div className="flex flex-wrap gap-1">
      {n.motives.map((m) => (
        <span
          key={m.code}
          className={`rounded-md px-1.5 py-0.5 text-xs ${error ? 'bg-destructive/10 text-destructive' : 'bg-muted'}`}
        >
          {m.text}
        </span>
      ))}
    </div>
  );
}

const Reason = ({ text }: { text: string | null }) =>
  text ? <p className="mt-1 text-sm whitespace-normal text-muted-foreground">{text}</p> : null;

function Proposal({ n }: { n: Note }) {
  return (
    <>
      {n.proposed ?? '—'}
      {n.mixed && <span className="ml-1 rounded-md bg-warning/10 px-1.5 text-xs text-warning">split</span>}
    </>
  );
}

// The same columns and widths on every list of notes, so that they line up.
const note: Column<Note> = {
  head: 'Note',
  width: '24%',
  className: 'font-medium',
  sort: (n) => n.path,
  cell: (n) => n.path,
};
const current = (head: string): Column<Note> => ({
  head,
  width: '12%',
  sort: (n) => n.current,
  cell: (n) => n.current ?? '—',
});
const proposal: Column<Note> = {
  head: 'Proposal',
  width: '12%',
  sort: (n) => n.proposed,
  cell: (n) => <Proposal n={n} />,
};
const confidence: Column<Note> = {
  head: 'Confidence',
  width: '10%',
  num: true,
  sort: (n) => n.confidence,
  cell: (n) => <Confidence n={n} />,
};
const why: Column<Note> = {
  head: 'Why',
  width: '22%',
  sort: (n) => [...n.motives.map((m) => m.text), n.reason ?? ''].join(' '),
  cell: (n) => (
    <>
      <Tags n={n} />
      <Reason text={n.reason} />
    </>
  ),
};
const actions = (categories: CategoryRef[]): Column<Note> => ({
  head: 'Your choice',
  width: '20%',
  cell: (n) => <Actions n={n} categories={categories} />,
});

function NotesTable({ columns, rows }: { columns: Column<Note>[]; rows: Note[] }) {
  return (
    <DataTable
      fit
      columns={columns}
      rows={rows}
      rowKey={(n) => n.path}
      initial={{ head: 'Note', desc: false }}
    />
  );
}

const EFFECT = 'A click writes your choice to Kura at once, without the LLM.';

export function ReviewPage() {
  const review = useNotes('review');
  const errors = useNotes('error');
  // The Errors tile of Home leads to #errors: scroll there once the list is shown.
  useEffect(() => {
    if (errors.data && window.location.hash === '#errors')
      document.getElementById('errors')?.scrollIntoView();
  }, [errors.data]);
  if (review.isError) return <Failed error={review.error} />;
  if (errors.isError) return <Failed error={errors.error} />;
  if (!review.data || !errors.data) return <Loading />;
  const cats = review.data.categories;
  return (
    <>
      <PageHead title="Review queue" meta={`${EFFECT} Classy will never change it.`} />
      {!cats.length && <Banner tone="info">No run yet: categories are known after the first run.</Banner>}
      <Panel title="To review" count={review.data.rows.length}>
        {review.data.rows.length ? (
          <NotesTable
            columns={[note, current('Current'), proposal, confidence, why, actions(cats)]}
            rows={review.data.rows}
          />
        ) : (
          <Empty title="Nothing to review">Notes Classy is unsure about appear here.</Empty>
        )}
      </Panel>

      <Panel
        id="errors"
        className="scroll-mt-28"
        title="Errors"
        count={errors.data.rows.length}
        meta="Retried automatically at each run. You can also classify them yourself."
      >
        {errors.data.rows.length ? (
          <NotesTable
            columns={[
              note,
              current('Current'),
              {
                head: 'Error',
                width: '30%',
                sort: (n) => [n.action ?? '', ...n.motives.map((m) => m.text)].join(' '),
                cell: (n) => (
                  <>
                    {n.action} <Tags n={n} error />
                  </>
                ),
              },
              { head: 'Since', width: '14%', sort: (n) => n.since, cell: (n) => <time>{n.since}</time> },
              actions(cats),
            ]}
            rows={errors.data.rows}
          />
        ) : (
          <Empty title="No error">Notes Classy could not classify appear here.</Empty>
        )}
      </Panel>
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
        meta={`Classy never overwrites your classification: keep yours, or accept the proposal. ${EFFECT}`}
      />
      <Panel title="Disagreements" count={q.data.rows.length}>
        {q.data.rows.length ? (
          <NotesTable
            columns={[note, current('Yours'), proposal, confidence, why, actions(q.data.categories)]}
            rows={q.data.rows}
          />
        ) : (
          <Empty title="No disagreement">
            When Classy proposes another category than yours, it appears here.
          </Empty>
        )}
      </Panel>
    </>
  );
}
