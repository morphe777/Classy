import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useFlash } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table.tsx';
import { Empty, Failed, Loading, PageHead, Panel, State } from '../components/ui.tsx';
import { get, message, post } from '../lib/api.ts';
import type { Runs } from '../lib/types.ts';

const TONE: Record<string, 'ok' | 'info' | 'warn'> = {
  success: 'ok',
  running: 'info',
  incomplete: 'warn',
  interrupted: 'warn',
};
const NUM = 'text-right tabular-nums';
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
  const two = (head: string, rows: [string, number][]) => (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="pl-5">{head}</TableHead>
          <TableHead className={`pr-5 ${NUM}`}>Notes</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length ? (
          rows.map(([name, count]) => (
            <TableRow key={name}>
              <TableCell className="pl-5">{name}</TableCell>
              <TableCell className={`pr-5 ${NUM}`}>{count}</TableCell>
            </TableRow>
          ))
        ) : (
          <TableRow>
            <TableCell colSpan={2} className="py-6 text-center text-muted-foreground">
              —
            </TableCell>
          </TableRow>
        )}
      </TableBody>
    </Table>
  );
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
          {two(
            'Status',
            STATUSES.map((s) => [s, d.counts[s] ?? 0]),
          )}
        </Panel>
        <Panel title="Notes by category in Kura">
          {two(
            'Category',
            Object.entries(d.categories).sort(([a], [b]) => a.localeCompare(b)),
          )}
        </Panel>
      </section>

      <Panel title="History">
        {d.runs.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className={`pl-5 ${NUM}`}>#</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead>Started</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Model</TableHead>
                <TableHead className={NUM}>Classified</TableHead>
                <TableHead className={NUM}>Written</TableHead>
                <TableHead className={NUM}>Review</TableHead>
                <TableHead className={NUM}>Errors</TableHead>
                <TableHead className={NUM}>Renamed</TableHead>
                <TableHead className={NUM}>Purged</TableHead>
                <TableHead className={NUM}>Duration</TableHead>
                <TableHead className="pr-5">Error</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.runs.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className={`pl-5 ${NUM}`}>{r.id}</TableCell>
                  <TableCell>{r.kind.replace('_', ' ')}</TableCell>
                  <TableCell>
                    <time>{r.started}</time>
                  </TableCell>
                  <TableCell>
                    <State tone={TONE[r.status] ?? 'err'}>{r.status}</State>
                  </TableCell>
                  <TableCell>{r.model}</TableCell>
                  <TableCell className={NUM}>
                    {n(r.stats.done)} / {n(r.stats.to_classify)}
                  </TableCell>
                  <TableCell className={NUM}>{n(r.stats.written)}</TableCell>
                  <TableCell className={NUM}>{n(r.stats.review) + n(r.stats.disagreement)}</TableCell>
                  <TableCell className={NUM}>{n(r.stats.errors)}</TableCell>
                  <TableCell className={NUM}>{n(r.stats.renamed)}</TableCell>
                  <TableCell className={NUM}>{n(r.stats.purged)}</TableCell>
                  <TableCell className={NUM}>
                    {r.stats.duration_s !== undefined ? `${r.stats.duration_s} s` : ''}
                  </TableCell>
                  <TableCell className="pr-5 whitespace-normal">{r.error ?? ''}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <Empty title="No run yet">Start one with “Run now”, or wait for the next scheduled run.</Empty>
        )}
      </Panel>
    </>
  );
}
