import React, { useEffect, useMemo, useState } from 'react';
import {
  ResponsiveContainer,
  ComposedChart,
  Area,
  Line,
  Bar,
  BarChart,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
} from 'recharts';
import { getPrices, PriceEvent, PriceRange, PricesResponse } from '../api';
import { Skeleton } from './ui/Skeleton';

interface PriceChartProps {
  ticker: string;
  className?: string;
}

const RANGES: Array<{ key: PriceRange; label: string }> = [
  { key: '1m', label: '1M' },
  { key: '6m', label: '6M' },
  { key: '1y', label: '1Y' },
  { key: '5y', label: '5Y' },
  { key: 'max', label: 'Max' },
];

export interface ChartRow {
  date: string;
  close: number;
  volume: number | null;
  /** Percent change from the first point of the range. */
  pct: number;
  /** Price series shown: raw close, or rebased to 100 in compare mode. */
  stock: number;
  /** S&P 500 rebased to 100 at range start (compare mode only). */
  bench: number | null;
}

/** Build chart rows; in compare mode both series are rebased to 100 at the first point. */
export const buildChartRows = (data: PricesResponse, compare: boolean): ChartRow[] => {
  const pts = data.points;
  if (pts.length === 0) return [];
  const base = pts[0].close;
  const benchByDate = new Map(data.benchmark.map((b) => [b.date, b.close]));
  const firstBench = data.benchmark.length > 0 ? data.benchmark[0].close : null;
  return pts.map((p) => {
    const b = benchByDate.get(p.date);
    return {
      date: p.date,
      close: p.close,
      volume: p.volume,
      pct: base ? (p.close / base - 1) * 100 : 0,
      stock: compare && base ? (p.close / base) * 100 : p.close,
      bench: compare && firstBench && b !== undefined ? (b / firstBench) * 100 : null,
    };
  });
};

/** Snap each event to the first charted date on or after it (filing dates are often non-trading days). */
export const snapEvents = (
  events: PriceEvent[],
  dates: string[],
): Array<PriceEvent & { at: string }> => {
  const out: Array<PriceEvent & { at: string }> = [];
  for (const e of events) {
    const at = dates.find((d) => d >= e.date);
    if (at) out.push({ ...e, at });
  }
  return out;
};

const fmtPrice = (v: number): string => `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const fmtSigned = (v: number, digits = 2): string => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(digits)}`;
const fmtVol = (v: number): string =>
  v >= 1e9 ? `${(v / 1e9).toFixed(2)}B` : v >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : v >= 1e3 ? `${(v / 1e3).toFixed(0)}K` : `${v}`;

const UP = '#059669';
const DOWN = '#e11d48';

export const PriceChart: React.FC<PriceChartProps> = ({ ticker, className = '' }) => {
  const [range, setRange] = useState<PriceRange>('1y');
  const [compare, setCompare] = useState<boolean>(false);
  const [data, setData] = useState<PricesResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [unavailable, setUnavailable] = useState<boolean>(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setUnavailable(false);
    getPrices(ticker, range)
      .then((res) => {
        if (!alive) return;
        if (!res || !res.points || res.points.length === 0) {
          setData(null);
          setUnavailable(true);
        } else {
          setData(res);
        }
      })
      .catch(() => {
        if (!alive) return;
        setData(null);
        setUnavailable(true);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [ticker, range]);

  const rows = useMemo(() => (data ? buildChartRows(data, compare) : []), [data, compare]);
  const events = useMemo(
    () => (data ? snapEvents(data.events, rows.map((r) => r.date)) : []),
    [data, rows],
  );
  const hasBenchmark = !!data && data.benchmark.length > 1;
  const hasVolume = rows.some((r) => r.volume !== null && r.volume > 0);

  const summary = data?.summary;
  const up = (summary?.change_abs ?? 0) >= 0;
  const color = up ? UP : DOWN;
  const showCompare = compare && hasBenchmark;

  const tooltipContent = ({ active, payload }: { active?: boolean; payload?: Array<{ payload: ChartRow }> }) => {
    if (!active || !payload || payload.length === 0) return null;
    const row = payload[0].payload;
    const evs = events.filter((e) => e.at === row.date);
    return (
      <div className="bg-surface border border-zinc-200 rounded-lg shadow-pop p-2.5 text-xs" data-testid="price-tooltip">
        <div className="font-semibold text-zinc-900 mb-1">{row.date}</div>
        <div className="text-zinc-700">Close: <span className="font-mono font-semibold">{fmtPrice(row.close)}</span></div>
        <div className={row.pct >= 0 ? 'text-emerald-700' : 'text-rose-700'}>
          From range start: <span className="font-mono">{fmtSigned(row.pct)}%</span>
        </div>
        {showCompare && row.bench !== null && (
          <div className="text-zinc-500">S&amp;P 500 (rebased): <span className="font-mono">{row.bench.toFixed(1)}</span></div>
        )}
        {row.volume ? <div className="text-zinc-500">Volume: {fmtVol(row.volume)}</div> : null}
        {evs.map((e) => (
          <div key={e.label + e.date} className="text-indigo-700 mt-1">{e.label} ({e.date})</div>
        ))}
      </div>
    );
  };

  return (
    <div className={`rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 sm:p-6 transition-shadow duration-200 hover:shadow-pop ${className}`} data-testid="price-chart">
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-3 mb-4">
        <div>
          <h3 className="font-semibold text-zinc-900 text-base">Stock Price — {ticker.toUpperCase()}</h3>
          {summary && data ? (
            <div className="mt-1" data-testid="price-summary">
              <div className="flex items-baseline flex-wrap gap-x-3 gap-y-1">
                <span className="text-2xl font-semibold tracking-tight num text-zinc-900" data-testid="price-last">
                  {fmtPrice(summary.last)}
                </span>
                <span
                  className={`text-sm font-semibold font-mono ${up ? 'text-emerald-700' : 'text-rose-600'}`}
                  data-testid="price-change"
                >
                  {fmtSigned(summary.change_abs)}
                  {summary.change_pct !== null ? ` (${fmtSigned(summary.change_pct)}%)` : ''}
                </span>
              </div>
              <div className="text-xs text-zinc-500 mt-1" data-testid="price-hilo">
                High {fmtPrice(summary.high)} · Low {fmtPrice(summary.low)} · as of {data.as_of}
              </div>
              {showCompare && summary.benchmark_return_pct !== null && summary.period_return_pct !== null && (
                <div className="text-xs text-zinc-600 mt-0.5" data-testid="price-compare-summary">
                  {ticker.toUpperCase()} {fmtSigned(summary.period_return_pct)}% vs S&amp;P 500{' '}
                  {fmtSigned(summary.benchmark_return_pct)}% over the range
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-zinc-500">Daily closing price</p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex rounded-lg bg-zinc-100 p-0.5 text-xs font-medium" role="group" aria-label="Price range">
            {RANGES.map((r) => (
              <button
                key={r.key}
                type="button"
                onClick={() => setRange(r.key)}
                aria-pressed={range === r.key}
                data-testid={`range-${r.key}`}
                className={`rounded-md px-2.5 py-1 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
                  range === r.key
                    ? 'bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm font-semibold'
                    : 'text-zinc-600 hover:text-zinc-900 hover:bg-surface/70'
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
          <label className="inline-flex items-center gap-1.5 text-xs text-zinc-700 cursor-pointer">
            <input
              type="checkbox"
              checked={compare}
              onChange={(e) => setCompare(e.target.checked)}
              data-testid="compare-sp500"
              className="h-3.5 w-3.5 rounded border-zinc-300 accent-indigo-600 focus-visible:ring-2 focus-visible:ring-indigo-500"
            />
            Compare to S&amp;P 500
          </label>
        </div>
      </div>

      {loading && !data && (
        <div className="animate-pulse" data-testid="price-skeleton">
          <Skeleton className="h-56 w-full" />
          <Skeleton className="mt-2 h-12 w-full" />
        </div>
      )}

      {!loading && unavailable && (
        <div className="h-56 flex flex-col items-center justify-center text-center bg-zinc-50 rounded-lg border border-dashed border-zinc-200" data-testid="price-unavailable">
          <p className="text-sm font-semibold text-zinc-700">Price data unavailable</p>
          <p className="text-xs text-zinc-500 mt-1">Yahoo Finance could not be reached. Try again in a moment.</p>
        </div>
      )}

      {data && !unavailable && (
        <div className={loading ? 'opacity-60' : ''}>
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={rows} syncId="price" margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={color} stopOpacity={0.25} />
                    <stop offset="100%" stopColor={color} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" vertical={false} />
                <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#6b7280' }} minTickGap={48} />
                <YAxis
                  domain={['auto', 'auto']}
                  tick={{ fontSize: 11, fill: '#6b7280' }}
                  width={56}
                  tickFormatter={(v: number) => (showCompare ? v.toFixed(0) : `$${v.toFixed(0)}`)}
                />
                <Tooltip
                  content={tooltipContent as never}
                  cursor={{ stroke: '#a5b4fc', strokeWidth: 1, strokeDasharray: '3 3' }}
                />
                <Area
                  type="monotone"
                  dataKey="stock"
                  stroke={color}
                  strokeWidth={2}
                  fill="url(#priceFill)"
                  dot={false}
                  isAnimationActive={false}
                  activeDot={{ r: 4, strokeWidth: 2, stroke: '#ffffff' }}
                  name={ticker.toUpperCase()}
                />
                {showCompare && (
                  <Line type="monotone" dataKey="bench" stroke="#f59e0b" strokeWidth={1.75} strokeDasharray="5 3" dot={false} isAnimationActive={false} name="S&P 500" />
                )}
                {events.map((e) => (
                  <ReferenceLine
                    key={`${e.label}-${e.date}`}
                    x={e.at}
                    stroke="#6366f1"
                    strokeDasharray="4 3"
                    strokeOpacity={0.7}
                  />
                ))}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          {hasVolume && (
            <div style={{ width: '100%', height: 70 }} data-testid="price-volume">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rows} syncId="price" margin={{ top: 0, right: 12, left: 0, bottom: 0 }}>
                  <XAxis dataKey="date" hide />
                  <YAxis hide width={56} />
                  <Bar dataKey="volume" fill="#a5b4fc" radius={[2, 2, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          {events.length > 0 && (
            <p className="text-2xs text-zinc-500 mt-1" data-testid="price-events-legend">
              <span className="inline-block w-3 border-t-2 border-dashed border-indigo-500 align-middle mr-1" />
              Dashed lines mark 10-K filing dates and fiscal year ends ({events.length}).
            </p>
          )}
        </div>
      )}

      <p className="text-2xs text-zinc-500 mt-3" data-testid="price-caption">
        Prices: Yahoo Finance, delayed; not investment advice
      </p>
    </div>
  );
};

export default PriceChart;
