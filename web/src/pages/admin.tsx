import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import cronstrue from 'cronstrue';
import { type FormEvent, useEffect, useState } from 'react';
import { useFlash } from '../components/shell.tsx';
import { Empty, Failed, Info, Lbl, Loading, PageHead } from '../components/ui.tsx';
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
  if (cron.split(/\s+/).length !== 5) return <span className="bad">Not a 5-field cron</span>;
  try {
    const text = cronstrue.toString(cron, { use24HourTimeFormat: true, verbose: true });
    return x.enabled ? text : `${text} (off)`;
  } catch {
    return <span className="bad">Not a valid cron</span>;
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
  const tone = ok === null ? 'warn' : ok ? 'ok' : 'err';
  return (
    <>
      <span className={`tag ${tone} dot`}>{label}</span>
      {meta && <span className="meta">{meta}</span>}
    </>
  );
}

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
        <div className="field wide" key={f.name}>
          <Lbl text={f.label} help={f.help} />
          <table className="schedules">
            <thead>
              <tr>
                <th className="on">On</th>
                <th className="cron">Cron</th>
                <th>Meaning</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((x, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: rows are positional, like the cron list
                <tr key={i} className={x.enabled ? undefined : 'off'}>
                  <td className="on">
                    <input
                      type="checkbox"
                      aria-label={x.cron ? `Enabled: ${x.cron}` : 'Enabled: new schedule'}
                      checked={x.enabled}
                      onChange={(e) => setRow(i, { enabled: e.target.checked })}
                    />
                  </td>
                  <td className="cron">
                    <input
                      aria-label={x.cron ? 'Cron' : 'New cron'}
                      placeholder="Add: e.g. 0 13 * * 1-5"
                      spellCheck={false}
                      value={x.cron}
                      onChange={(e) => setRow(i, { cron: e.target.value })}
                    />
                  </td>
                  <td className="meaning">{meaning(x)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    if (f.kind === 'bool')
      return (
        <div className="field" key={f.name}>
          <span className="lbl">&nbsp;</span>
          <label className="check">
            <input
              type="checkbox"
              name={f.name}
              checked={Boolean(v)}
              onChange={(e) => set(f.name, e.target.checked)}
            />{' '}
            {f.label}
            <Info html={f.help} />
          </label>
        </div>
      );
    if (f.kind === 'secret')
      return (
        <div className="field" key={f.name}>
          <label htmlFor={f.name}>
            <Lbl text={f.label} help={f.help} />
            <input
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
          </label>
          {data.secrets_set[f.name] && (
            <label className="check">
              <input
                type="checkbox"
                checked={Boolean(clear[f.name])}
                onChange={(e) => {
                  setClear({ ...clear, [f.name]: e.target.checked });
                  setDirty(true);
                }}
              />{' '}
              Remove
            </label>
          )}
        </div>
      );
    const str = String(v ?? '');
    const onChange = (e: { target: { value: string } }) => set(f.name, e.target.value);
    let control: React.ReactNode;
    if (f.kind === 'pem')
      control = (
        <textarea
          id={f.name}
          rows={6}
          spellCheck={false}
          placeholder="-----BEGIN CERTIFICATE-----"
          value={str}
          onChange={onChange}
        />
      );
    else if (f.kind === 'model' && data.ollama.models.length) {
      const known = data.ollama.models.some((m) => m.name === str);
      control = (
        <select id={f.name} value={str} onChange={onChange}>
          {!known && <option value={str}>{str} — not installed</option>}
          {data.ollama.models.map((m) => (
            <option key={m.name} value={m.name}>
              {m.label}
            </option>
          ))}
        </select>
      );
    } else if (f.kind === 'category' && data.active_categories.length)
      control = (
        <select id={f.name} value={str} onChange={onChange}>
          <option value="">(most sensitive)</option>
          {data.active_categories.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      );
    else if (f.kind === 'choice')
      control = (
        <select id={f.name} value={str} onChange={onChange}>
          {f.choices.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      );
    else
      control = (
        <input
          id={f.name}
          value={str}
          onChange={onChange}
          inputMode={f.kind === 'int' || f.kind === 'float' ? 'decimal' : undefined}
          placeholder={f.kind === 'model' ? 'Ollama unreachable: type the name' : undefined}
        />
      );
    const max = f.name === 'num_ctx' ? ctx.data?.max_context : null;
    return (
      <label htmlFor={f.name} key={f.name} className={f.kind === 'pem' ? 'wide' : undefined}>
        <Lbl text={f.label} help={f.help} />
        {control}
        {max ? <span className="hint">Model maximum: {fmt(max)}</span> : null}
      </label>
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

  return (
    <>
      <PageHead title="Administration" meta="Applies from the next run; schedules and logs at once." />
      {error && (
        <p className="banner err" role="alert">
          Not saved. {error}
        </p>
      )}
      <div className="settings-layout">
        <nav className="settings-nav" aria-label="Sections">
          {data.groups.map((g) => (
            <a key={g.name} href={`#s-${g.name.toLowerCase()}`}>
              {g.name}
            </a>
          ))}
          <a href="#s-categories">Kura categories</a>
        </nav>
        <div>
          <form className="form settings-form" onSubmit={submit}>
            {data.groups.map((g) => {
              const id = g.name.toLowerCase();
              const grid = (
                <div className="form-grid settings">
                  {data.fields.filter((f) => f.group === g.name).map(input)}
                  {g.name === 'Alerts' && (
                    <div className="action">
                      <button
                        type="button"
                        className="secondary"
                        disabled={testAlert.isPending}
                        onClick={() => testAlert.mutate()}
                      >
                        Send a test alert
                      </button>
                    </div>
                  )}
                </div>
              );
              return (
                <section className="card set" id={`s-${id}`} key={g.name} aria-labelledby={`t-${id}`}>
                  <div className="set-head">
                    <h2 id={`t-${id}`} className="lbl">
                      {g.name}
                      <Info html={g.help} />
                      {head(g.name)}
                    </h2>
                    <p className="meta">{g.intro}</p>
                    {g.name === 'Kura' && data.kura.cause && <p className="cause">{data.kura.cause}</p>}
                  </div>
                  {g.name === 'Kura' ? (
                    // U4: Kura's settings fold once Kura answers.
                    <details className="fold" open={!data.kura.version}>
                      <summary>{data.kura.version ? 'Kura settings' : 'Kura settings (to fix)'}</summary>
                      {grid}
                    </details>
                  ) : (
                    grid
                  )}
                </section>
              );
            })}
            <section className="card flush" id="s-categories">
              <div className="card-head">
                <div>
                  <h2>Kura categories</h2>
                  <p className="meta">As of the last run.</p>
                </div>
              </div>
              {data.categories.length ? (
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Label</th>
                        <th className="num">Level</th>
                        <th>Replaced by</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.categories.map((c) => (
                        <tr key={c.name}>
                          <td className="cell-main">{c.name}</td>
                          <td>{c.label}</td>
                          <td className="num">
                            {c.level} · {c.level_label}
                          </td>
                          <td>{c.replaced_by ?? ''}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Empty title="No run yet">Categories are read from Kura at each run.</Empty>
              )}
            </section>
            <div className={`savebar${dirty ? ' dirty' : ''}`}>
              <span className="meta">{dirty ? 'Unsaved changes.' : 'No change.'}</span>
              <button type="submit" disabled={save.isPending}>
                Save
              </button>
            </div>
          </form>
        </div>
      </div>
    </>
  );
}
