import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useFlash } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select.tsx';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table.tsx';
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
    <div className="flex flex-wrap items-center justify-end gap-2">
      {n.proposed && n.proposed !== n.current && (
        <Button size="sm" disabled={m.isPending} onClick={() => m.mutate({ action: 'accept' })}>
          Accept {n.proposed}
        </Button>
      )}
      {n.current && (
        <Button
          size="sm"
          variant="outline"
          disabled={m.isPending}
          onClick={() => m.mutate({ action: 'keep' })}
        >
          Keep {n.current}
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
        <Button type="submit" size="sm" variant="outline" disabled={m.isPending}>
          Set
        </Button>
      </form>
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

const PATH = 'max-w-[28ch] font-medium break-words whitespace-normal';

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
      {!cats.length && <Banner tone="info">No run yet: categories are known after the first run.</Banner>}
      <Panel title="To review" count={review.data.rows.length}>
        {review.data.rows.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-5">Note</TableHead>
                <TableHead>Current</TableHead>
                <TableHead>Proposal</TableHead>
                <TableHead className="text-right">Confidence</TableHead>
                <TableHead>Why</TableHead>
                <TableHead className="pr-5 text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {review.data.rows.map((n) => (
                <TableRow key={n.path} className="align-top">
                  <TableCell className={`pl-5 ${PATH}`}>{n.path}</TableCell>
                  <TableCell>{n.current ?? '—'}</TableCell>
                  <TableCell>
                    <Proposal n={n} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    <Confidence n={n} />
                  </TableCell>
                  <TableCell className="min-w-[24ch]">
                    <Tags n={n} />
                    <Reason text={n.reason} />
                  </TableCell>
                  <TableCell className="pr-5">
                    <Actions n={n} categories={cats} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <Empty title="Nothing to review">Notes Classy is unsure about appear here.</Empty>
        )}
      </Panel>

      <Panel
        id="errors"
        title="Errors"
        count={errors.data.rows.length}
        meta="Retried automatically at each run. You can also classify them yourself."
      >
        {errors.data.rows.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-5">Note</TableHead>
                <TableHead>Current</TableHead>
                <TableHead>Error</TableHead>
                <TableHead>Since</TableHead>
                <TableHead className="pr-5 text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {errors.data.rows.map((n) => (
                <TableRow key={n.path} className="align-top">
                  <TableCell className={`pl-5 ${PATH}`}>{n.path}</TableCell>
                  <TableCell>{n.current ?? '—'}</TableCell>
                  <TableCell className="whitespace-normal">
                    {n.action} <Tags n={n} error />
                  </TableCell>
                  <TableCell>
                    <time>{n.since}</time>
                  </TableCell>
                  <TableCell className="pr-5">
                    <Actions n={n} categories={cats} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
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
        meta="Classy never overwrites your classification. Keep yours, or accept the proposal."
      />
      <Panel title="Disagreements" count={q.data.rows.length}>
        {q.data.rows.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-5">Note</TableHead>
                <TableHead>Yours</TableHead>
                <TableHead>Proposal</TableHead>
                <TableHead className="text-right">Confidence</TableHead>
                <TableHead>Why</TableHead>
                <TableHead className="pr-5 text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {q.data.rows.map((n) => (
                <TableRow key={n.path} className="align-top">
                  <TableCell className={`pl-5 ${PATH}`}>{n.path}</TableCell>
                  <TableCell>{n.current ?? '—'}</TableCell>
                  <TableCell>
                    <Proposal n={n} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    <Confidence n={n} />
                  </TableCell>
                  <TableCell className="min-w-[24ch]">
                    <Reason text={n.reason} />
                  </TableCell>
                  <TableCell className="pr-5">
                    <Actions n={n} categories={q.data.categories} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <Empty title="No disagreement">
            When Classy proposes another category than yours, it appears here.
          </Empty>
        )}
      </Panel>
    </>
  );
}
