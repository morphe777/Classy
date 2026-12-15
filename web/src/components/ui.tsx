import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { Markdown } from './markdown.tsx';
import { Alert, AlertDescription } from './ui/alert.tsx';
import { Popover, PopoverContent, PopoverTrigger } from './ui/popover.tsx';

// « i » help: opens on hover, click or tap; never a TAB stop (dev skill, keyboard). Text from the API.
export function Info({ text }: { text: string }) {
  return (
    <Popover>
      <PopoverTrigger
        openOnHover
        delay={100}
        tabIndex={-1}
        aria-label="Help"
        className="relative inline-grid size-[18px] shrink-0 cursor-help place-items-center rounded-full border border-border bg-background font-serif text-[11px] font-bold text-muted-foreground italic after:absolute after:-inset-[13px] hover:border-primary hover:text-primary"
      >
        i
      </PopoverTrigger>
      <PopoverContent
        side="bottom"
        align="start"
        className="w-auto max-w-[min(340px,86vw)] text-[13px] leading-snug"
      >
        <Markdown text={text} />
      </PopoverContent>
    </Popover>
  );
}

export function Lbl({ text, help, htmlFor }: { text: string; help: string; htmlFor?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium">
      {htmlFor ? <label htmlFor={htmlFor}>{text}</label> : text}
      <Info text={help} />
    </span>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="px-4 py-10 text-center text-muted-foreground">
      <p className="font-semibold text-foreground">{title}</p>
      <p className="mt-1">{children}</p>
    </div>
  );
}

export function Loading() {
  return <p className="text-muted-foreground">Loading…</p>;
}

export type Tone = 'ok' | 'err' | 'info';
const TONE: Record<Tone, string> = {
  ok: 'border-success/40 text-success',
  err: 'border-destructive/40 text-destructive',
  info: 'border-primary/30 text-foreground',
};

export function Banner({
  tone,
  children,
  role,
}: {
  tone: Tone;
  children: ReactNode;
  role?: 'status' | 'alert';
}) {
  return (
    <Alert role={role} className={cn('mb-4', TONE[tone])}>
      <AlertDescription className="text-inherit">{children}</AlertDescription>
    </Alert>
  );
}

export function Failed({ error }: { error: unknown }) {
  return <Banner tone="err">{error instanceof Error ? error.message : 'Unexpected error.'}</Banner>;
}

// `help`: the « i » next to the title. `meta`: a state or a figure, never an explanation.
export function PageHead({
  title,
  help,
  meta,
  children,
}: {
  title: string;
  help?: string;
  meta?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {help && <Info text={help} />}
        </div>
        {meta && <p className="mt-1 text-sm text-muted-foreground">{meta}</p>}
      </div>
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </div>
  );
}

// A card with a head (title, meta, actions) and a body flush with its edges (tables).
export function Panel({
  title,
  help,
  meta,
  count,
  id,
  actions,
  children,
  className,
}: {
  title: ReactNode;
  help?: string;
  meta?: ReactNode;
  count?: number;
  id?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section id={id} className={cn('mb-6 overflow-hidden rounded-xl border bg-card shadow-xs', className)}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-5 py-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              {title}
              {count !== undefined && (
                <span className="rounded-full bg-muted px-2 text-xs font-semibold text-muted-foreground">
                  {count}
                </span>
              )}
            </h2>
            {help && <Info text={help} />}
          </div>
          {meta && <p className="mt-0.5 text-sm text-muted-foreground">{meta}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

// A state word with a dot; colour only when it means something.
export function State({
  tone,
  children,
}: {
  tone: 'ok' | 'warn' | 'err' | 'info' | 'none';
  children: ReactNode;
}) {
  const c = {
    ok: 'bg-success/10 text-success',
    warn: 'bg-warning/10 text-warning',
    err: 'bg-destructive/10 text-destructive',
    info: 'bg-primary/10 text-primary',
    none: 'bg-muted text-muted-foreground',
  }[tone];
  return (
    <span
      className={cn('inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-semibold', c)}
    >
      <span className="size-1.5 rounded-full bg-current" aria-hidden="true" />
      {children}
    </span>
  );
}
