import {
  CalendarClockIcon,
  CircleAlertIcon,
  CircleCheckIcon,
  CircleHelpIcon,
  CirclePauseIcon,
  CircleXIcon,
  LoaderCircleIcon,
  type LucideIcon,
  PlayIcon,
  RefreshCwIcon,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { Popover, PopoverContent, PopoverTrigger } from './ui/popover.tsx';

// The same icons wherever a run is shown. Each status has its own shape: colour is never the only clue.
const GREEN = 'text-green-600 dark:text-green-400';
const ORANGE = 'text-orange-600 dark:text-orange-400';
const RED = 'text-red-600 dark:text-red-400';
const STATUS: Record<string, [string, LucideIcon, string]> = {
  success: ['Success', CircleCheckIcon, GREEN],
  incomplete: ['Incomplete: the next run does the rest', CircleAlertIcon, ORANGE],
  interrupted: ['Interrupted: the next run does the rest', CirclePauseIcon, ORANGE],
  failed: ['Failed', CircleXIcon, RED],
  running: ['Running', LoaderCircleIcon, 'text-primary motion-safe:animate-spin'],
};
const TYPE: Record<string, [string, LucideIcon]> = {
  scheduled: ['Scheduled', CalendarClockIcon],
  manual: ['Manual (Run now)', PlayIcon],
  reclassify_all: ['Reclassify all', RefreshCwIcon],
};

export const isRunStatus = (status: string) => status in STATUS;

export function StatusIcon({ status, className }: { status: string; className?: string }) {
  const [label, Icon, tone] = STATUS[status] ?? [status, CircleHelpIcon, 'text-muted-foreground'];
  return (
    <span role="img" aria-label={label} title={label} className="inline-block">
      <Icon className={cn(tone, className)} aria-hidden="true" />
    </span>
  );
}

// An icon named on hover or tap; never a TAB stop, like the « i » help.
function Named({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Popover>
      <PopoverTrigger
        openOnHover
        delay={100}
        tabIndex={-1}
        aria-label={label}
        className="relative grid cursor-help place-items-center text-muted-foreground after:absolute after:-inset-2.5 hover:text-primary"
      >
        {children}
      </PopoverTrigger>
      <PopoverContent side="top" align="start" className="w-auto px-3 py-1.5 text-[13px]">
        {label}
      </PopoverContent>
    </Popover>
  );
}

export function RunType({ kind }: { kind: string }) {
  const [label, Icon] = TYPE[kind] ?? [kind, CircleHelpIcon];
  return (
    <Named label={label}>
      <Icon className="size-4" aria-hidden="true" />
    </Named>
  );
}

export function RunStatus({ status }: { status: string }) {
  const [label, Icon, tone] = STATUS[status] ?? [status, CircleHelpIcon, ''];
  return (
    <Named label={label}>
      <Icon className={cn('size-[18px]', tone)} aria-hidden="true" />
    </Named>
  );
}
