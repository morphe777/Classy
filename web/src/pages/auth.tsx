import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from '@tanstack/react-router';
import { type FormEvent, type ReactNode, useState } from 'react';
import { ThemeToggle } from '../components/shell.tsx';
import { message, post } from '../lib/api.ts';
import type { Session } from '../lib/types.ts';

function AuthCard({ title, version, children }: { title: string; version: string; children: ReactNode }) {
  return (
    <>
      <div className="top-actions floating">
        <ThemeToggle />
      </div>
      <main id="main">
        <section className="card narrow auth">
          <div className="auth-brand">
            <img src="/images/icon.svg" alt="" width="40" height="40" />
            Classy
          </div>
          <h1>{title}</h1>
          {children}
        </section>
      </main>
      <footer>Classy {version}</footer>
    </>
  );
}

// After login: Home when Kura is set, Administration otherwise.
function useEnter() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return async (configured: boolean) => {
    await navigate({ to: configured ? '/' : '/admin', replace: true });
    qc.invalidateQueries();
  };
}

export function LoginPage({ session }: { session: Session }) {
  const enter = useEnter();
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await post<{ configured: boolean }>('/session/login', { password });
      enter(r.configured);
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  };
  return (
    <AuthCard title="Log in" version={session.version}>
      {error && (
        <p className="banner err" role="alert">
          {error}
        </p>
      )}
      <form className="form" onSubmit={submit}>
        <input
          type="text"
          name="username"
          value="classy"
          autoComplete="username"
          className="pm-only"
          tabIndex={-1}
          aria-hidden="true"
          readOnly
        />
        <label htmlFor="password">
          Password
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            // biome-ignore lint/a11y/noAutofocus: the only field of the page
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" className="block" disabled={busy}>
          Log in
        </button>
      </form>
      <p className="center meta">
        Forgotten password: in the container console, <code>classy set-password</code>.
      </p>
    </AuthCard>
  );
}

export function SetupPage({ session }: { session: Session }) {
  const enter = useEnter();
  const [form, setForm] = useState({ code: '', password: '', again: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await post<{ configured: boolean }>('/session/setup', form);
      enter(r.configured);
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  };
  const min = session.min_length;
  return (
    <AuthCard title="First launch" version={session.version}>
      <p className="meta">
        Choose the password of this interface. The setup code is in the container logs (Docker › Containers
        › classy › Logs, line “first launch”).
      </p>
      {error && (
        <p className="banner err" role="alert">
          {error}
        </p>
      )}
      <form className="form" onSubmit={submit}>
        <label htmlFor="code">
          Setup code
          <input
            id="code"
            className="mono"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            required
            // biome-ignore lint/a11y/noAutofocus: first field of the page
            autoFocus
            value={form.code}
            onChange={set('code')}
          />
        </label>
        <label htmlFor="password">
          Password ({min} characters or more)
          <input
            id="password"
            type="password"
            autoComplete="new-password"
            minLength={min}
            required
            value={form.password}
            onChange={set('password')}
          />
        </label>
        <label htmlFor="again">
          Password again
          <input
            id="again"
            type="password"
            autoComplete="new-password"
            minLength={min}
            required
            value={form.again}
            onChange={set('again')}
          />
        </label>
        <button type="submit" className="block" disabled={busy}>
          Set the password
        </button>
      </form>
    </AuthCard>
  );
}
