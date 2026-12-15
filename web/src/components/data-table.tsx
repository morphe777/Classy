import { ArrowDownIcon, ArrowUpIcon } from 'lucide-react';
import { type CSSProperties, type ReactNode, useState } from 'react';
import { cn } from '@/lib/utils';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/table.tsx';

type SortValue = string | number | null | undefined;

export interface Column<T> {
  head: string;
  cell: (row: T) => ReactNode;
  // The real value behind the cell (number, ISO date), not its text. Absent: nothing to sort (buttons).
  sort?: (row: T) => SortValue;
  num?: boolean;
  width?: string; // share of the width, for a table that must fit its card
  className?: string;
}

export interface Sort {
  head: string;
  desc: boolean;
}

// Empty values always come last, whatever the direction.
function compare(a: SortValue, b: SortValue, desc: boolean): number {
  const none = (v: SortValue) => v === null || v === undefined || v === '';
  if (none(a) || none(b)) return Number(none(a)) - Number(none(b));
  const order =
    typeof a === 'number' && typeof b === 'number'
      ? a - b
      : String(a).localeCompare(String(b), 'en', { numeric: true });
  return desc ? -order : order;
}

// Every table of the app: sorted by a click on a column name (ascending, then descending).
// `dense`: many columns, one line per row: smaller text, fixed widths, the arrow sits in the margin.
// `fit`: never wider than its card; below 1024 px, each row becomes a block with labelled values.
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  initial,
  fit = false,
  dense = false,
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  initial?: Sort;
  fit?: boolean;
  dense?: boolean;
}) {
  const [sort, setSort] = useState<Sort | undefined>(initial);
  const value = columns.find((c) => c.head === sort?.head)?.sort;
  const sorted = sort && value ? [...rows].sort((a, b) => compare(value(a), value(b), sort.desc)) : rows;
  const edge = 'first:pl-5 last:pr-5';
  return (
    <Table
      className={cn(fit && 'max-lg:block lg:table-fixed', dense && 'min-w-[1020px] table-fixed text-[13px]')}
    >
      <TableHeader className={cn(fit && 'max-lg:block')}>
        <TableRow className={cn(fit && 'max-lg:flex max-lg:flex-wrap max-lg:gap-x-4 max-lg:px-5')}>
          {columns.map((c) => {
            const active = sort?.head === c.head;
            const Arrow = active && sort.desc ? ArrowDownIcon : ArrowUpIcon;
            return (
              <TableHead
                key={c.head}
                style={c.width ? ({ '--w': c.width } as CSSProperties) : undefined}
                aria-sort={active ? (sort.desc ? 'descending' : 'ascending') : undefined}
                className={cn(
                  edge,
                  c.num && 'text-right',
                  c.width && (dense ? 'w-(--w)' : 'lg:w-(--w)'),
                  dense && 'px-1.5',
                  fit && 'max-lg:flex max-lg:h-auto max-lg:items-center max-lg:px-0!',
                  fit && !c.sort && 'max-lg:hidden',
                )}
              >
                {c.sort ? (
                  <button
                    type="button"
                    className="relative inline-flex min-h-10 cursor-pointer items-center gap-1 rounded-sm outline-none hover:text-primary focus-visible:ring-3 focus-visible:ring-ring/50 pointer-coarse:min-h-11"
                    onClick={() => setSort({ head: c.head, desc: active && !sort.desc })}
                  >
                    {c.head}
                    {/* Only the sorted column shows its arrow. */}
                    {active && (
                      <Arrow
                        className={cn(
                          'text-primary',
                          dense ? cn('absolute size-3', c.num ? '-left-3' : '-right-3') : 'size-3.5',
                        )}
                        aria-hidden="true"
                      />
                    )}
                  </button>
                ) : (
                  c.head
                )}
              </TableHead>
            );
          })}
        </TableRow>
      </TableHeader>
      <TableBody className={cn(fit && 'max-lg:block')}>
        {sorted.map((row) => (
          <TableRow key={rowKey(row)} className={cn(fit && 'align-top max-lg:block max-lg:px-5 max-lg:py-3')}>
            {columns.map((c) => (
              <TableCell
                key={c.head}
                data-label={c.head}
                className={cn(
                  edge,
                  c.num && 'text-right tabular-nums',
                  dense && 'px-1.5',
                  fit &&
                    'align-top wrap-anywhere whitespace-normal max-lg:grid max-lg:grid-cols-[6rem_minmax(0,1fr)] max-lg:gap-2 max-lg:px-0! max-lg:py-1 max-lg:text-left max-lg:before:text-muted-foreground max-lg:before:content-[attr(data-label)]',
                  c.className,
                )}
              >
                {fit ? <div className="min-w-0">{c.cell(row)}</div> : c.cell(row)}
              </TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
