import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type Column, DataTable } from '../components/data-table.tsx';
import { RunStatus, RunType } from '../components/run-icons.tsx';
import { useFlash } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { Empty, Failed, Loading, PageHead, Panel } from '../components/ui.tsx';
import { get, message, post } from '../lib/api.ts';
import { HELP } from '../lib/help.ts';
import type { Run, Runs } from '../lib/types.ts';

const STATUSES = ['ok', 'review', 'disagreement', 'error'];

const n = (v: number | undefined) => v ?? 0;
// One line per run: a text too long for its column is cut, and shown in full on hover.
const Cut = ({ text }: { text: string }) => (
  <span className="block truncate" title={text}>
    {text}
  </span>
);

const stat = (head: string, width: string, value: (r: Run) => number): Column<Run> => ({
  head,
  width,
  num: true,
  sort: value,
  cell: value,
});
// Fixed widths, but for the model and the error, which share what is left.
const HISTORY: Column<Run>[] = [
  { head: '#', width: '48px', num: true, sort: (r) => r.id, cell: (r) => r.id },
  { head: 'Type', width: '48px', sort: (r) => r.kind, cell: (r) => <RunType kind={r.kind} /> },
  { head: 'Started', width: '124px', sort: (r) => r.started, cell: (r) => <time>{r.started}</time> },
  { head: 'Status', width: '56px', sort: (r) => r.status, cell: (r) => <RunStatus status={r.status} /> },
  { head: 'Model', sort: (r) => r.model, cell: (r) => <Cut text={r.model} /> },
  {
    head: 'Classified',
    width: '92px',
    num: true,
    sort: (r) => n(r.stats.done),
    cell: (r) => `${n(r.stats.done)} / ${n(r.stats.to_classify)}`,
  },
  stat('Written', '62px', (r) => n(r.stats.written)),
  stat('Review', '60px', (r) => n(r.stats.review) + n(r.stats.disagreement)),
  stat('Errors', '56px', (r) => n(r.stats.errors)),
  stat('Renamed', '70px', (r) => n(r.stats.renamed)),
  stat('Purged', '60px', (r) => n(r.stats.purged)),
  {
    head: 'Duration',
    width: '70px',
    num: true,
    sort: (r) => r.stats.duration_s,
    cell: (r) => (r.stats.duration_s !== undefined ? `${r.stats.duration_s} s` : ''),
  },
  { head: 'Error', width: '8%', sort: (r) => r.error, cell: (r) => <Cut text={r.error || '0'} /> },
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
      <PageHead
        title="Runs"
        help={HELP.runs}
        meta={`Next scheduled run: ${d.next_run ?? 'none (no schedule enabled)'}`}
      >
        <Button variant="outline" disabled={busy} onClick={() => start.mutate('reclassify_all')}>
          Reclassify all
        </Button>
        <Button disabled={busy} onClick={() => start.mutate('manual')}>
          Run now
        </Button>
      </PageHead>

      <section className="grid gap-6 md:grid-cols-2">
        <Panel title="Notes by status" help={HELP.byStatus}>
          <Counts head="Status" rows={STATUSES.map((s) => [s, d.counts[s] ?? 0])} />
        </Panel>
        <Panel title="Notes by category in Kura" help={HELP.byCategory}>
          <Counts head="Category" rows={Object.entries(d.categories)} initial />
        </Panel>
      </section>

      <Panel title="History" help={HELP.history}>
        {d.runs.length ? (
          <DataTable
            dense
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
