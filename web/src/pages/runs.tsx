import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type Column, DataTable } from '../components/data-table.tsx';
import { useFlash } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { Empty, Failed, Loading, PageHead, Panel, State } from '../components/ui.tsx';
import { get, message, post } from '../lib/api.ts';
import type { Run, Runs } from '../lib/types.ts';

const TONE: Record<string, 'ok' | 'info' | 'warn'> = {
  success: 'ok',
  running: 'info',
  incomplete: 'warn',
  interrupted: 'warn',
};
const STATUSES = ['ok', 'review', 'disagreement', 'error'];

const n = (v: number | undefined) => v ?? 0;
const stat = (head: string, value: (r: Run) => number): Column<Run> => ({
  head,
  num: true,
  sort: value,
  cell: value,
});
const HISTORY: Column<Run>[] = [
  { head: '#', num: true, sort: (r) => r.id, cell: (r) => r.id },
  {
    head: 'Kind',
    className: 'whitespace-normal',
    sort: (r) => r.kind,
    cell: (r) => r.kind.replace('_', ' '),
  },
  {
    head: 'Started',
    className: 'whitespace-normal',
    sort: (r) => r.started,
    cell: (r) => <time>{r.started}</time>,
  },
  {
    head: 'Status',
    sort: (r) => r.status,
    cell: (r) => <State tone={TONE[r.status] ?? 'err'}>{r.status}</State>,
  },
  { head: 'Model', className: 'wrap-anywhere whitespace-normal', sort: (r) => r.model, cell: (r) => r.model },
  {
    head: 'Classified',
    num: true,
    sort: (r) => n(r.stats.done),
    cell: (r) => `${n(r.stats.done)} / ${n(r.stats.to_classify)}`,
  },
  stat('Written', (r) => n(r.stats.written)),
  stat('Review', (r) => n(r.stats.review) + n(r.stats.disagreement)),
  stat('Errors', (r) => n(r.stats.errors)),
  stat('Renamed', (r) => n(r.stats.renamed)),
  stat('Purged', (r) => n(r.stats.purged)),
  {
    head: 'Duration',
    num: true,
    sort: (r) => r.stats.duration_s,
    cell: (r) => (r.stats.duration_s !== undefined ? `${r.stats.duration_s} s` : ''),
  },
  { head: 'Error', className: 'whitespace-normal', sort: (r) => r.error, cell: (r) => r.error ?? '' },
];

// Two small tables side by side: same widths, same columns.
function Counts({ head, rows, initial }: { head: string; rows: [string, number][]; initial?: boolean }) {
  if (!rows.length) return <p className="py-6 text-center text-muted-foreground">—</p>;
  return (
    <DataTable
      columns={[
        { head, sort: ([name]) => name, cell: ([name]) => name },
        { head: 'Notes', num: true, sort: ([, count]) => count, cell: ([, count]) => count },
      ]}
      rows={rows}
      rowKey={([name]) => name}
      initial={initial ? { head, desc: false } : undefined}
    />
  );
}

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
  return (
    <>
      <PageHead title="Runs" meta={`Next scheduled run: ${d.next_run ?? 'none (no schedule enabled)'}`}>
        <Button variant="outline" disabled={busy} onClick={() => start.mutate('reclassify_all')}>
          Reclassify all
        </Button>
        <Button disabled={busy} onClick={() => start.mutate('manual')}>
          Run now
        </Button>
      </PageHead>

      <section className="grid gap-6 md:grid-cols-2">
        <Panel title="Notes by status">
          <Counts head="Status" rows={STATUSES.map((s) => [s, d.counts[s] ?? 0])} />
        </Panel>
        <Panel title="Notes by category in Kura">
          <Counts head="Category" rows={Object.entries(d.categories)} initial />
        </Panel>
      </section>

      <Panel title="History" meta="The last 30 runs.">
        {d.runs.length ? (
          <DataTable
            columns={HISTORY}
            rows={d.runs}
            rowKey={(r) => r.id}
            initial={{ head: '#', desc: true }}
          />
        ) : (
          <Empty title="No run yet">Start one with “Run now”, or wait for the next scheduled run.</Empty>
        )}
      </Panel>
    </>
  );
}
