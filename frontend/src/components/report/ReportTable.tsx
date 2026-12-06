import React from 'react';
import { ArrowDown, ArrowUp } from 'lucide-react';
import {
  TONE_TEXT,
  barHeights,
  directionOf,
  fyLabel,
  formatValue,
  toneFor,
  type GoodWhen,
} from './reportData';

export interface ReportTableRow {
  key: string;
  label: string;
  /** Unit for display formatting: pct, x, days, usd or num. */
  unit: string;
  /** Aligned with the table's `years`. */
  values: ReadonlyArray<number | null>;
  /** Which direction is favourable; drives the colour of the change arrow. Defaults to 'higher'. */
  goodWhen?: GoodWhen;
}

export interface ReportTableProps {
  caption: string;
  years: readonly number[];
  rows: readonly ReportTableRow[];
  /** Adds a sparkline-style mini bar column per row (decorative, scaled per row). */
  showBars?: boolean;
  className?: string;
}

/**
 * Metric-by-year table. Real <table> with a sr-only caption and scope attributes.
 * The latest year is emphasised with a "Latest" tag and bold values. Changes versus the
 * prior year get an arrow plus sr-only text, so direction is never shown by colour alone.
 * Scrolls horizontally on narrow screens inside a keyboard-focusable region.
 */
export const ReportTable: React.FC<ReportTableProps> = ({
  caption,
  years,
  rows,
  showBars = false,
  className = '',
}) => {
  const latest = years.length - 1;

  return (
    <div
      role="region"
      aria-label={caption}
      tabIndex={0}
      className={`-mx-1 overflow-x-auto px-1 focus-visible:rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${className}`}
    >
      <table className="w-full min-w-[26rem] text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-zinc-200 text-xs font-semibold text-zinc-600">
            <th scope="col" className="py-2 pr-3 text-left">
              Metric
            </th>
            {years.map((fy, i) => {
              const isLatest = i === latest;
              return (
                <th
                  key={fy}
                  scope="col"
                  data-latest={isLatest || undefined}
                  className={`whitespace-nowrap px-2 py-2 text-right ${isLatest ? 'text-zinc-900' : ''}`}
                >
                  <span className="block">{fyLabel(fy)}</span>
                  {isLatest && (
                    <span className="mt-0.5 inline-block rounded bg-indigo-100 px-1 text-[10px] font-semibold uppercase tracking-wide text-indigo-800 dark:bg-indigo-500/20 dark:text-indigo-200">
                      Latest
                    </span>
                  )}
                </th>
              );
            })}
            {showBars && (
              <th scope="col" className="py-2 pl-3 text-left">
                Trend
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const heights = showBars ? barHeights(row.values) : [];
            return (
              <tr key={row.key} className="border-b border-zinc-100 last:border-0">
                <th scope="row" className="whitespace-nowrap py-2 pr-3 text-left font-medium text-zinc-900">
                  {row.label}
                </th>
                {years.map((fy, i) => {
                  const value = row.values[i] ?? null;
                  const prev = i > 0 ? row.values[i - 1] ?? null : null;
                  const isLatest = i === latest;
                  const direction = i > 0 ? directionOf(value, prev) : null;
                  const shown = direction === 'up' || direction === 'down' ? direction : null;
                  const tone = shown ? toneFor(shown, row.goodWhen ?? 'higher') : 'neutral';
                  return (
                    <td
                      key={fy}
                      data-latest={isLatest || undefined}
                      className={`whitespace-nowrap px-2 py-2 text-right tabular-nums ${
                        isLatest ? 'bg-indigo-50/70 font-semibold text-zinc-900 dark:bg-indigo-500/10' : 'text-zinc-700'
                      }`}
                    >
                      <span>{formatValue(value, row.unit)}</span>
                      {shown && (
                        <>
                          <span aria-hidden="true" className={`ml-1 inline-block align-middle ${TONE_TEXT[tone]}`}>
                            {shown === 'up' ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />}
                          </span>
                          <span className="sr-only">{shown === 'up' ? ' up' : ' down'} from prior year</span>
                        </>
                      )}
                      {value === null && <span className="sr-only">Not available</span>}
                    </td>
                  );
                })}
                {showBars && (
                  <td aria-hidden="true" className="py-2 pl-3">
                    <div className="flex h-5 items-end gap-0.5">
                      {years.map((fy, i) => {
                        const h = heights[i];
                        return (
                          <span
                            key={fy}
                            className="w-1.5 rounded-sm bg-brand-500"
                            style={{ height: `${h ?? 0}%` }}
                          />
                        );
                      })}
                    </div>
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

export default ReportTable;
