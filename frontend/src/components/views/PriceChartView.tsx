import React, { useMemo, useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { PriceChartData } from '../../api';
import { changeClass, formatChangePct, formatValue } from './format';
import { Caption, EmptyNote, RendererProps } from './ViewShell';

export const SERIES_COLORS = ['#6366f1', '#10b981', '#f59e0b', '#f43f5e', '#0ea5e9', '#8b5cf6', '#14b8a6', '#f97316'];

export interface PriceChartRow {
  date: string;
  [ticker: string]: string | number | null;
}

/**
 * Merge all series onto one date axis. When `rebased`, each series is divided by its first point and scaled to 100
 * (idempotent for data the backend already rebased).
 */
export const buildPriceRows = (data: PriceChartData, rebased: boolean): PriceChartRow[] => {
  const byDate = new Map<string, PriceChartRow>();
  for (const s of data.series) {
    const base = s.points[0]?.value;
    for (const p of s.points) {
      const row = byDate.get(p.date) ?? { date: p.date };
      row[s.ticker] =
        rebased && base && Number.isFinite(base) && base !== 0 ? (p.value / base) * 100 : p.value;
      byDate.set(p.date, row);
    }
  }
  return [...byDate.values()].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
};

export const PriceChartView: React.FC<RendererProps<PriceChartData>> = ({ data }) => {
  const [rebased, setRebased] = useState<boolean>(data.rebased);
  const rows = useMemo(() => buildPriceRows(data, rebased), [data, rebased]);

  if (data.series.length === 0 || rows.length === 0) return <EmptyNote>No price history available.</EmptyNote>;

  const unit = rebased ? 'num' : 'usd';
  return (
    <div>
      <div className="flex items-center justify-between gap-2 mb-2">
        <span className="text-xs text-zinc-500">Range {data.range.toUpperCase()}</span>
        <button
          type="button"
          onClick={() => setRebased((r) => !r)}
          aria-pressed={rebased}
          className="text-xs px-2.5 py-1 rounded-md border border-zinc-200 bg-surface text-zinc-700 transition-colors hover:bg-zinc-50 aria-pressed:border-indigo-200 aria-pressed:bg-indigo-50 aria-pressed:font-semibold aria-pressed:text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
        >
          {rebased ? 'Rebased to 100' : 'Absolute price'}
        </button>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 mb-2 text-xs" data-testid="price-series-summary">
        {data.series.map((s, i) => (
          <li key={s.ticker} className="flex items-center gap-1.5">
            <span className="inline-block w-2.5 h-2.5 rounded-full" style={{ background: SERIES_COLORS[i % SERIES_COLORS.length] }} />
            <span className="font-semibold text-zinc-800">{s.ticker}</span>
            <span className="font-mono text-zinc-700">{formatValue(rebased ? (s.points[0]?.value ? (s.last / s.points[0].value) * 100 : null) : s.last, unit)}</span>
            <span className={`font-mono ${changeClass(s.change_pct)}`}>{formatChangePct(s.change_pct)}</span>
          </li>
        ))}
      </ul>
      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 8, right: 12, bottom: 4, left: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
            <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(d: string) => d.slice(0, 7)} minTickGap={24} />
            <YAxis tick={{ fontSize: 10 }} width={56} domain={['auto', 'auto']} tickFormatter={(v: number) => formatValue(v, unit)} />
            <Tooltip formatter={(v: number, name: string) => [formatValue(v, unit), name]} labelFormatter={(d: string) => d} />
            {data.series.map((s, i) => (
              <Line
                key={s.ticker}
                type="monotone"
                dataKey={s.ticker}
                name={s.ticker}
                stroke={SERIES_COLORS[i % SERIES_COLORS.length]}
                strokeWidth={2}
                dot={false}
                connectNulls
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <Caption>{rebased ? 'Each series rebased to 100 at the start of the range.' : 'Closing prices in USD.'}</Caption>
    </div>
  );
};

export default PriceChartView;
