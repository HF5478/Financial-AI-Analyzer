import React from 'react';
import type { ScreenResultsData } from '../../api';
import { formatValue } from './format';
import { EmptyNote, RendererProps } from './ViewShell';

/** Screen values carry no unit metadata, so they are shown as plain numbers. */
export const ScreenResultsView: React.FC<RendererProps<ScreenResultsData>> = ({ data }) => {
  if (data.rows.length === 0) return <EmptyNote>No companies match “{data.criteria}”.</EmptyNote>;
  const metrics = Array.from(new Set(data.rows.flatMap((r) => Object.keys(r.values))));
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-zinc-200">
      <p className="text-xs text-zinc-500 mb-2">Criteria: <span className="font-mono">{data.criteria}</span></p>
      <table className="min-w-full text-sm" data-testid="screen-table">
        <thead className="sticky top-0 z-10 bg-zinc-50 shadow-[inset_0_-1px_0_0_rgb(228_228_231)]">
          <tr className="text-left text-xs text-zinc-500 uppercase tracking-wide">
            <th className="py-2 pr-3 font-semibold">Ticker</th>
            <th className="py-2 pr-3 font-semibold">Name</th>
            {metrics.map((m) => (
              <th key={m} className="py-2 px-2 font-semibold text-right">{m.replace(/_/g, ' ')}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {data.rows.map((row) => (
            <tr key={row.ticker} className="even:bg-zinc-50/60 hover:bg-indigo-50/50 transition-colors">
              <td className="py-2 pr-3 font-semibold text-zinc-900">{row.ticker}</td>
              <td className="py-2 pr-3 text-zinc-600 truncate max-w-[10rem]">{row.name}</td>
              {metrics.map((m) => (
                <td key={m} className="py-2 px-2 num text-right tabular-nums">{formatValue(row.values[m], 'num')}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

export default ScreenResultsView;
