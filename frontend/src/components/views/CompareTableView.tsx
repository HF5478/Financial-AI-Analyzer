import React from 'react';
import type { CompareTableData, CompareTableRow } from '../../api';
import { formatValue } from './format';
import { Caption, EmptyNote, RendererProps } from './ViewShell';

/** Tickers whose value is best for the row (ties all count). Empty when the row has no direction or no values. */
export const bestTickers = (row: CompareTableRow): Set<string> => {
  const entries = Object.entries(row.values).filter(
    (e): e is [string, number] => typeof e[1] === 'number' && Number.isFinite(e[1])
  );
  if (!row.better || entries.length === 0) return new Set();
  const target =
    row.better === 'higher' ? Math.max(...entries.map((e) => e[1])) : Math.min(...entries.map((e) => e[1]));
  return new Set(entries.filter((e) => e[1] === target).map((e) => e[0]));
};

export const CompareTableView: React.FC<RendererProps<CompareTableData>> = ({ data }) => {
  if (data.rows.length === 0) return <EmptyNote>No metrics to compare.</EmptyNote>;
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-zinc-200">
      <table className="min-w-full text-sm" data-testid="compare-table">
        <thead className="sticky top-0 z-10 bg-zinc-50 shadow-[inset_0_-1px_0_0_rgb(228_228_231)]">
          <tr className="text-left text-xs text-zinc-500 uppercase tracking-wide">
            <th className="py-2 pr-4 font-semibold">Metric</th>
            {data.tickers.map((t) => (
              <th key={t} className="py-2 px-2 font-semibold text-right">
                {t}
                {data.fy[t] !== undefined && <span className="block text-2xs normal-case font-normal text-zinc-500">FY{data.fy[t]}</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {data.rows.map((row) => {
            const best = bestTickers(row);
            return (
              <tr key={row.metric} data-testid={`compare-row-${row.metric}`} className="even:bg-zinc-50/60 hover:bg-indigo-50/50 transition-colors">
                <td className="py-2 pr-4 text-zinc-700">{row.label}</td>
                {data.tickers.map((t) => {
                  const isBest = best.has(t);
                  return (
                    <td
                      key={t}
                      data-best={isBest ? 'true' : 'false'}
                      className={`py-2 px-2 text-right tabular-nums font-mono ${
                        isBest ? 'bg-emerald-50 text-emerald-800 font-semibold ring-1 ring-inset ring-emerald-200' : 'text-zinc-800'
                      }`}
                    >
                      {formatValue(row.values[t], row.unit)}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      {data.rows.some((r) => r.better) && <Caption>Highlighted: best value per row (higher or lower is better).</Caption>}
    </div>
  );
};

export default CompareTableView;
