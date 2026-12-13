import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import cronstrue from 'cronstrue';
import { ChevronRightIcon } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { cn } from '@/lib/utils';
import { useFlash } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { Checkbox } from '../components/ui/checkbox.tsx';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '../components/ui/collapsible.tsx';
import { Input } from '../components/ui/input.tsx';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select.tsx';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table.tsx';
import { Textarea } from '../components/ui/textarea.tsx';
import { Banner, Empty, Failed, Info, Lbl, Loading, PageHead, Panel, State } from '../components/ui.tsx';
import { get, message, post, put } from '../lib/api.ts';
import type { Field, Schedule, SettingsData, Value } from '../lib/types.ts';

type Values = Record<string, Value>;

const fmt = (n: number) => n.toLocaleString('en').replace(/,/g, ' ');

// Schedules: the saved ones, then one empty line to add another (the server skips empty crons).
// Plain-English reading of a cron, for checking at a glance; the server stays the judge of validity.
// Only 5-field crons are described: a 6th field means seconds-last here but seconds-first in the describer.
const meaning = (x: Schedule) => {
  const cron = x.cron.trim();
  if (!cron) return '';
  if (cron.split(/\s+/).length !== 5) return <span className="text-destructive">Not a 5-field cron</span>;
  try {
    const text = cronstrue.toString(cron, { use24HourTimeFormat: true, verbose: true });
    return x.enabled ? text : `${text} (off)`;
  } catch {
    return <span className="text-destructive">Not a valid cron</span>;
  }
};
// Empty lines at the end are folded into the single blank line; one emptied in the middle stays until saved.
const trimEnd = (s: Schedule[]) => {
  let n = s.length;
  while (n && !s[n - 1].cron.trim()) n--;
  return s.slice(0, n);
};
const withBlank = (s: Schedule[], max: number) => (s.length < max ? [...s, { cron: '', enabled: true }] : s);

function Status({ ok, label, meta }: { ok: boolean | null; label: string; meta?: string | null }) {
  return (
    <>
      <State tone={ok === null ? 'warn' : ok ? 'ok' : 'err'}>{label}</State>
      {meta && <span className="text-sm font-normal text-muted-foreground">{meta}</span>}
    </>
  );
}

// One field: label with its help, the control, an optional hint. Every control of a row has the same height.
function Cell({ children, wide }: { children: React.ReactNode; wide?: boolean }) {
  return <div className={cn('grid content-start gap-1.5', wide && 'col-span-full')}>{children}</div>;
}
// Keeps a control without label (checkbox, button) on the line of the other controls.
const Spacer = () => <span className="hidden h-5 sm:block" aria-hidden="true" />;
const ROW = 'flex min-h-11 items-center md:min-h-10';

export function AdminPage() {
  const q = useQuery({ queryKey: ['settings'], queryFn: () => get<SettingsData>('/settings') });
  if (q.isError) return <Failed error={q.error} />;
  if (!q.data) return <Loading />;
  return <AdminForm data={q.data} />;
}

function AdminForm({ data }: { data: SettingsData }) {
  const qc = useQueryClient();
  const flash = useFlash();
  const [values, setValues] = useState<Values>(() => ({
    ...data.values,
    schedules: withBlank(data.values.schedules as Schedule[], data.max_schedules),
  }));
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [clear, setClear] = useState<Record<string, boolean>>({});
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');
  const model = String(values.model);
  const ctx = useQuery({
    queryKey: ['max-context', model],
    queryFn: () =>
      get<{ max_context: number | null }>(`/settings/max-context?model=${encodeURIComponent(model)}`),
    enabled: data.ollama.models.length > 0,
    initialData: model === data.values.model ? { max_context: data.max_context } : undefined,
  });

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const set = (name: string, v: Value) => {
    setValues((old) => ({ ...old, [name]: v }));
    setDirty(true);
  };
  const payload = () => ({
    values: { ...values, ...secrets },
    clear: Object.keys(clear).filter((k) => clear[k]),
  });
  const save = useMutation({
    mutationFn: () => put<{ message: string }>('/settings', payload()),
    onSuccess: async (r) => {
      setError('');
      setDirty(false);
      setSecrets({});
      setClear({});
      flash({ kind: 'ok', text: r.message });
      const fresh = await qc.fetchQuery({
        queryKey: ['settings'],
        queryFn: () => get<SettingsData>('/settings'),
      });
      setValues({
        ...fresh.values,
        schedules: withBlank(fresh.values.schedules as Schedule[], fresh.max_schedules),
      });
      qc.invalidateQueries({ queryKey: ['overview'] });
    },
    onError: (e) => {
      flash(null);
      setError(message(e));
    },
  });
  const testAlert = useMutation({
    mutationFn: () => post<{ message: string }>('/settings/test-alert', payload()),
    onSuccess: (r) => flash({ kind: 'ok', text: r.message }),
    onError: (e) => flash({ kind: 'err', text: `Test alert not sent. ${message(e)}` }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  const input = (f: Field) => {
    const v = values[f.name];
    if (f.kind === 'schedules') {
      const rows = v as Schedule[];
      const setRow = (i: number, patch: Partial<Schedule>) => {
        const next = rows.map((x, j) => (j === i ? { ...x, ...patch } : x));
        set(f.name, withBlank(trimEnd(next), data.max_schedules));
      };
      return (
        <Cell wide key={f.name}>
          <Lbl text={f.label} help={f.help} />
          <Table className="min-w-[480px] table-fixed" data-schedules>
            <TableHeader>
              <TableRow>
                <TableHead className="w-14 text-center">On</TableHead>
                <TableHead className="w-60">Cron</TableHead>
                <TableHead>Meaning</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((x, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: rows are positional, like the cron list
                <TableRow key={i} className={x.enabled ? undefined : 'text-muted-foreground'}>
                  <TableCell className="text-center">
                    <Checkbox
                      aria-label={x.cron ? `Enabled: ${x.cron}` : 'Enabled: new schedule'}
                      checked={x.enabled}
                      onCheckedChange={(c) => setRow(i, { enabled: c })}
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      aria-label={x.cron ? 'Cron' : 'New cron'}
                      placeholder="Add: e.g. 0 13 * * 1-5"
                      spellCheck={false}
                      className="font-mono"
                      value={x.cron}
                      onChange={(e) => setRow(i, { cron: e.target.value })}
                    />
                  </TableCell>
                  <TableCell data-meaning className="whitespace-normal">
                    {meaning(x)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Cell>
      );
    }
    if (f.kind === 'bool')
      return (
        <Cell key={f.name}>
          <Spacer />
          <div className={cn(ROW, 'gap-1.5')}>
            {/* biome-ignore lint/a11y/noLabelWithoutControl: the Checkbox inside renders the control */}
            <label className="flex cursor-pointer items-center gap-2 text-base">
              <Checkbox name={f.name} checked={Boolean(v)} onCheckedChange={(c) => set(f.name, c)} />
              {f.label}
            </label>
            <Info text={f.help} />
          </div>
        </Cell>
      );
    if (f.kind === 'secret')
      return (
        <Cell key={f.name}>
          <Lbl text={f.label} help={f.help} htmlFor={f.name} />
          <Input
            id={f.name}
            type="password"
            autoComplete="off"
            placeholder={data.secrets_set[f.name] ? 'Set: leave empty to keep' : 'Not set'}
            value={secrets[f.name] ?? ''}
            onChange={(e) => {
              setSecrets({ ...secrets, [f.name]: e.target.value });
              setDirty(true);
            }}
          />
          {data.secrets_set[f.name] && (
            // biome-ignore lint/a11y/noLabelWithoutControl: the Checkbox inside renders the control
            <label className="flex cursor-pointer items-center gap-2 py-1 text-sm">
              <Checkbox
                checked={Boolean(clear[f.name])}
                onCheckedChange={(c) => {
                  setClear({ ...clear, [f.name]: c });
                  setDirty(true);
                }}
              />
              Remove
            </label>
          )}
        </Cell>
      );
    const str = String(v ?? '');
    const onChange = (e: { target: { value: string } }) => set(f.name, e.target.value);
    const select = (options: React.ReactNode) => (
      <NativeSelect id={f.name} className="w-full" value={str} onChange={onChange}>
        {options}
      </NativeSelect>
    );
    let control: React.ReactNode;
    if (f.kind === 'pem')
      control = (
        <Textarea
          id={f.name}
          rows={6}
          spellCheck={false}
          className="font-mono"
          placeholder="-----BEGIN CERTIFICATE-----"
          value={str}
          onChange={onChange}
        />
      );
    else if (f.kind === 'model' && data.ollama.models.length) {
      const known = data.ollama.models.some((m) => m.name === str);
      control = select(
        <>
          {!known && <NativeSelectOption value={str}>{str} — not installed</NativeSelectOption>}
          {data.ollama.models.map((m) => (
            <NativeSelectOption key={m.name} value={m.name}>
              {m.label}
            </NativeSelectOption>
          ))}
        </>,
      );
    } else if (f.kind === 'category' && data.active_categories.length)
      control = select(
        <>
          <NativeSelectOption value="">(most sensitive)</NativeSelectOption>
          {data.active_categories.map((c) => (
            <NativeSelectOption key={c}>{c}</NativeSelectOption>
          ))}
        </>,
      );
    else if (f.kind === 'choice')
      control = select(f.choices.map((c) => <NativeSelectOption key={c}>{c}</NativeSelectOption>));
    else
      control = (
        <Input
          id={f.name}
          value={str}
          onChange={onChange}
          inputMode={f.kind === 'int' || f.kind === 'float' ? 'decimal' : undefined}
          placeholder={f.kind === 'model' ? 'Ollama unreachable: type the name' : undefined}
        />
      );
    const max = f.name === 'num_ctx' ? ctx.data?.max_context : null;
    return (
      <Cell key={f.name} wide={f.kind === 'pem'}>
        <Lbl text={f.label} help={f.help} htmlFor={f.name} />
        {control}
        {max ? <span className="text-xs text-muted-foreground">Model maximum: {fmt(max)}</span> : null}
      </Cell>
    );
  };

  const head = (group: string) => {
    if (group === 'Kura') {
      if (data.kura.version) return <Status ok label="reachable" meta={`version ${data.kura.version}`} />;
      return data.configured ? (
        <Status ok={false} label="unreachable" />
      ) : (
        <Status ok={null} label="not configured" />
      );
    }
    if (group === 'Ollama') {
      const n = data.ollama.models.length;
      return data.ollama.version ? (
        <Status
          ok
          label="reachable"
          meta={`version ${data.ollama.version} · ${n} model${n === 1 ? '' : 's'}`}
        />
      ) : (
        <Status ok={false} label="unreachable" />
      );
    }
    return null;
  };

  const sections = [
    ...data.groups.map((g) => [g.name.toLowerCase(), g.name]),
    ['categories', 'Kura categories'],
  ];
  return (
    <>
      <PageHead title="Administration" meta="Applies from the next run; schedules and logs at once." />
      {error && (
        <Banner tone="err" role="alert">
          Not saved. {error}
        </Banner>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[184px_minmax(0,1fr)]">
        <nav
          aria-label="Sections"
          className="flex gap-1 overflow-x-auto rounded-lg border bg-muted p-1 lg:sticky lg:top-20 lg:flex-col lg:border-0 lg:bg-transparent lg:p-0"
        >
          {sections.map(([id, name]) => (
            <a
              key={id}
              href={`#s-${id}`}
              className="flex min-h-11 shrink-0 items-center rounded-md px-3 text-sm whitespace-nowrap text-muted-foreground hover:bg-background hover:text-foreground lg:min-h-9"
            >
              {name}
            </a>
          ))}
        </nav>
        <form onSubmit={submit} className="min-w-0">
          {data.groups.map((g) => {
            const id = g.name.toLowerCase();
            const grid = (
              <div className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] items-start gap-4">
                {data.fields.filter((f) => f.group === g.name).map(input)}
                {g.name === 'Alerts' && (
                  <Cell>
                    <Spacer />
                    <Button
                      type="button"
                      variant="outline"
                      disabled={testAlert.isPending}
                      onClick={() => testAlert.mutate()}
                    >
                      Send a test alert
                    </Button>
                  </Cell>
                )}
              </div>
            );
            return (
              <section
                key={g.name}
                id={`s-${id}`}
                aria-labelledby={`t-${id}`}
                className="mb-6 scroll-mt-20 rounded-xl border bg-card p-5 shadow-xs"
              >
                <div className="mb-4">
                  <h2 id={`t-${id}`} className="flex flex-wrap items-center gap-2 text-lg font-semibold">
                    {g.name}
                    <Info text={g.help} />
                    {head(g.name)}
                  </h2>
                  <p className="mt-0.5 text-sm text-muted-foreground">{g.intro}</p>
                  {g.name === 'Kura' && data.kura.cause && (
                    <p className="mt-1 text-sm text-destructive">{data.kura.cause}</p>
                  )}
                </div>
                {g.name === 'Kura' ? (
                  // U4: Kura's settings fold once Kura answers.
                  <Collapsible defaultOpen={!data.kura.version}>
                    <CollapsibleTrigger className="group mb-3 flex min-h-11 cursor-pointer items-center gap-1 text-base md:min-h-9">
                      <ChevronRightIcon className="size-4 transition-transform group-data-[panel-open]:rotate-90" />
                      {data.kura.version ? 'Kura settings' : 'Kura settings (to fix)'}
                    </CollapsibleTrigger>
                    <CollapsibleContent>{grid}</CollapsibleContent>
                  </Collapsible>
                ) : (
                  grid
                )}
              </section>
            );
          })}
          <Panel
            id="s-categories"
            title="Kura categories"
            meta="As of the last run."
            className="scroll-mt-20"
          >
            {data.categories.length ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Name</TableHead>
                    <TableHead>Label</TableHead>
                    <TableHead className="text-right">Level</TableHead>
                    <TableHead className="pr-5">Replaced by</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.categories.map((c) => (
                    <TableRow key={c.name}>
                      <TableCell className="pl-5 font-medium">{c.name}</TableCell>
                      <TableCell>{c.label}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {c.level} · {c.level_label}
                      </TableCell>
                      <TableCell className="pr-5">{c.replaced_by ?? ''}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <Empty title="No run yet">Categories are read from Kura at each run.</Empty>
            )}
          </Panel>
          {/* The save bar comes last, and stays at the bottom of the screen while the page scrolls. */}
          <div
            data-savebar
            data-dirty={dirty || undefined}
            className={cn(
              'sticky bottom-0 z-10 mt-6 flex items-center justify-end gap-4 rounded-xl border bg-card px-5 py-3 shadow-[0_-4px_16px_rgb(0_0_0/0.08)]',
              dirty && 'border-primary',
            )}
          >
            <span className={cn('text-sm', dirty ? 'font-semibold text-primary' : 'text-muted-foreground')}>
              {dirty ? 'Unsaved changes.' : 'No change.'}
            </span>
            <Button type="submit" className="min-w-40 max-sm:flex-1" disabled={save.isPending}>
              Save
            </Button>
          </div>
        </form>
      </div>
    </>
  );
}
