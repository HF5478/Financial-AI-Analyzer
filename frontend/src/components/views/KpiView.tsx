import React from 'react';
import type { KpiData } from '../../api';
import { changeClass, formatChangePct, formatValue } from './format';
import { EmptyNote, RendererProps } from './ViewShell';

export const KpiView: React.FC<RendererProps<KpiData>> = ({ data }) => {
  if (data.items.length === 0) return <EmptyNote>No figures available.</EmptyNote>;
  return (
    <div className="grid grid-cols-2 gap-3">
      {data.items.map((item) => (
        <div key={item.label} className="rounded-lg bg-zinc-50 border border-zinc-100 p-3">
          <div className="text-2xs uppercase tracking-wide text-zinc-500">{item.label}</div>
          <div className="text-xl font-semibold tracking-tight num text-zinc-900 tabular-nums">{formatValue(item.value, item.unit)}</div>
          {item.change_pct !== null && item.change_pct !== undefined && (
            <div className={`text-xs font-mono ${changeClass(item.change_pct)}`}>{formatChangePct(item.change_pct)}</div>
          )}
        </div>
      ))}
    </div>
  );
};

export default KpiView;
