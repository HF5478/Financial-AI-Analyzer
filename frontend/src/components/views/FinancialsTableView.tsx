import React from 'react';
import type { FinancialsTableData } from '../../api';
import { formatValue } from './format';
import { EmptyNote, RendererProps } from './ViewShell';

export const FinancialsTableView: React.FC<RendererProps<FinancialsTableData>> = ({ data }) => {
  if (data.rows.length === 0 || data.years.length === 0) return <EmptyNote>No financials available.</EmptyNote>;
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-zinc-200">
      <table className="min-w-full text-sm" data-testid="financials-table">
        <thead className="sticky top-0 z-10 bg-zinc-50 shadow-[inset_0_-1px_0_0_rgb(228_228_231)]">
          <tr className="text-left text-xs text-zinc-500 uppercase tracking-wide">
            <th className="py-2 pr-4 font-semibold">{data.ticker}</th>
            {data.years.map((y) => (
              <th key={y} className="py-2 px-2 font-semibold text-right">FY{y}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {data.rows.map((row) => (
            <tr key={row.label} className="even:bg-zinc-50/60 hover:bg-indigo-50/50 transition-colors">
              <td className="py-2 pr-4 text-zinc-700">{row.label}</td>
              {data.years.map((y) => (
                <td key={y} className="py-2 px-2 num text-right tabular-nums text-zinc-800">
                  {formatValue(row.values[String(y)], row.unit)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

export default FinancialsTableView;
