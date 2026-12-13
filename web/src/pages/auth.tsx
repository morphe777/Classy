import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from '@tanstack/react-router';
import { type FormEvent, type ReactNode, useState } from 'react';
import { ThemeToggle } from '../components/shell.tsx';
import { Button } from '../components/ui/button.tsx';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card.tsx';
import { Input } from '../components/ui/input.tsx';
import { Label } from '../components/ui/label.tsx';
import { Banner } from '../components/ui.tsx';
import { message, post } from '../lib/api.ts';
import type { Session } from '../lib/types.ts';

// Before login, the footer names the app only: no version, commit or state (dev skill).
function AuthCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <>
      <div className="fixed top-3 right-4">
        <ThemeToggle />
      </div>
      <main id="main" className="flex flex-1 items-start justify-center px-4 pt-[12vh]">
        <Card className="w-full max-w-sm">
          <CardHeader className="items-center text-center">
            <div className="flex flex-col items-center gap-2 text-lg font-bold">
              <img src="/images/icon.svg" alt="" width="40" height="40" />
              Classy
            </div>
            <CardTitle>
              <h1 className="text-xl font-semibold">{title}</h1>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">{children}</CardContent>
        </Card>
      </main>
      <footer className="px-4 py-6 text-center text-xs text-muted-foreground">Classy</footer>
    </>
  );
}

function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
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

export function LoginPage() {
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
    <AuthCard title="Log in">
      {error && (
        <Banner tone="err" role="alert">
          {error}
        </Banner>
      )}
      <form className="grid gap-4" onSubmit={submit}>
        <input
          type="text"
          name="username"
          value="classy"
          autoComplete="username"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          readOnly
        />
        <Field id="password" label="Password">
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Button type="submit" className="w-full" disabled={busy}>
          Log in
        </Button>
      </form>
      <p className="text-center text-sm text-muted-foreground">
        Forgotten password: in the container console, <code className="font-mono">classy set-password</code>.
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
    <AuthCard title="First launch">
      <p className="text-sm text-muted-foreground">
        Choose the password of this interface. The setup code is in the container logs (line “first launch”).
      </p>
      {error && (
        <Banner tone="err" role="alert">
          {error}
        </Banner>
      )}
      <form className="grid gap-4" onSubmit={submit}>
        <Field id="code" label="Setup code">
          <Input
            id="code"
            className="font-mono"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            required
            autoFocus
            value={form.code}
            onChange={set('code')}
          />
        </Field>
        <Field id="password" label={`Password (${min} characters or more)`}>
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            minLength={min}
            required
            value={form.password}
            onChange={set('password')}
          />
        </Field>
        <Field id="again" label="Password again">
          <Input
            id="again"
            type="password"
            autoComplete="new-password"
            minLength={min}
            required
            value={form.again}
            onChange={set('again')}
          />
        </Field>
        <Button type="submit" className="w-full" disabled={busy}>
          Set the password
        </Button>
      </form>
    </AuthCard>
  );
}
