import React, { useEffect, useMemo, useState } from 'react';
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts';
import {
  getPrices,
  getSectors,
  CompanyResponse,
  PriceRange,
  PricesResponse,
  SectorGroup,
} from '../../api';
import { useChartColors } from '../../lib/theme';
import { Skeleton } from '../ui/Skeleton';

interface PeerPriceChartProps {
  ticker: string;
  /** SIC code of the company; peers share it (falls back to the same major group, then to the sector). */
  sic?: number;
  className?: string;
}

export const MAX_PEER_CANDIDATES = 8;
export const MAX_PEERS_SELECTED = 4;
export const DEFAULT_PEERS_SELECTED = 3;

const RANGES: Array<{ key: PriceRange; label: string; phrase: string }> = [
  { key: '6m', label: '6M', phrase: 'the last 6 months' },
  { key: '1y', label: '1Y', phrase: 'the last year' },
  { key: '5y', label: '5Y', phrase: 'the last 5 years' },
];

/** A dated numeric value (a price, or a value rebased to 100). */
export interface DatedValue {
  date: string;
  value: number;
}

/** One chart row: `date` plus one numeric column per series key (null before a series starts). */
export type MergedRow = Record<string, string | number | null>;

const sortByDate = <T extends { date: string }>(points: ReadonlyArray<T>): T[] =>
  [...points].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));

/**
 * Rebase a price series so its first finite value is 100. Non-finite closes are dropped.
 * Returns [] when the series is empty or its first value is not positive (no valid base).
 */
export function rebase(points: ReadonlyArray<{ date: string; close: number }>): DatedValue[] {
  const finite = sortByDate(points).filter((p) => Number.isFinite(p.close));
  if (finite.length === 0) return [];
  const base = finite[0].close;
  if (!(base > 0)) return [];
  return finite.map((p) => ({ date: p.date, value: (p.close / base) * 100 }));
}

/**
 * Align several dated series on the union of their dates, sorted ascending. A series with no point
 * on a date carries its last value forward. Before a series' first point its column is null.
 */
export function mergeSeries(series: Record<string, ReadonlyArray<DatedValue>>): MergedRow[] {
  const keys = Object.keys(series);
  const lookup = new Map<string, Map<string, number>>();
  const dates = new Set<string>();
  for (const key of keys) {
    const byDate = new Map<string, number>();
    for (const p of series[key]) {
      if (!Number.isFinite(p.value)) continue;
      byDate.set(p.date, p.value);
      dates.add(p.date);
    }
    lookup.set(key, byDate);
  }
  const last = new Map<string, number>();
  return [...dates].sort().map((date) => {
    const row: MergedRow = { date };
    for (const key of keys) {
      const v = lookup.get(key)?.get(date);
      if (v !== undefined) last.set(key, v);
      row[key] = last.get(key) ?? null;
    }
    return row;
  });
}

/** Percent change from the first to the last finite point, or null with fewer than two points. */
export function totalReturn(points: ReadonlyArray<DatedValue>): number | null {
  const finite = sortByDate(points).filter((p) => Number.isFinite(p.value));
  if (finite.length < 2) return null;
  const first = finite[0].value;
  if (!(first > 0)) return null;
  return (finite[finite.length - 1].value / first - 1) * 100;
}

/** "Outperformed S&P 500 by 4.2 pts" / "Lagged S&P 500 by 4.2 pts" (null when either return is missing). */
export function relativeSummary(
  companyReturnPct: number | null,
  benchReturnPct: number | null,
  benchName = 'S&P 500',
): string | null {
  if (companyReturnPct === null || benchReturnPct === null) return null;
  const diff = companyReturnPct - benchReturnPct;
  const pts = Math.abs(diff).toFixed(1);
  if (pts === '0.0') return `Matched ${benchName}`;
  return diff > 0 ? `Outperformed ${benchName} by ${pts} pts` : `Lagged ${benchName} by ${pts} pts`;
}

/**
 * Peer candidates for a company, sorted by ticker and capped at MAX_PEER_CANDIDATES.
 * Prefers companies with the exact same SIC; if there are none, companies in the same two-digit
 * SIC major group. Without a SIC, uses the sector group that contains the ticker. Never includes the ticker itself.
 */
export function findPeerCandidates(
  groups: ReadonlyArray<SectorGroup>,
  ticker: string,
  sic?: number,
): CompanyResponse[] {
  const self = ticker.toUpperCase();
  const all = new Map<string, CompanyResponse>();
  for (const g of groups) {
    for (const c of g.companies) {
      const key = c.ticker.toUpperCase();
      if (key !== self && !all.has(key)) all.set(key, c);
    }
  }

  let pool: CompanyResponse[];
  if (sic !== undefined && Number.isFinite(sic)) {
    const exact = [...all.values()].filter((c) => c.sic === sic);
    pool =
      exact.length > 0
        ? exact
        : [...all.values()].filter((c) => Math.floor(c.sic / 100) === Math.floor(sic / 100));
  } else {
    const own = groups.find((g) => g.companies.some((c) => c.ticker.toUpperCase() === self));
    pool = own ? own.companies.filter((c) => c.ticker.toUpperCase() !== self) : [];
    pool = [...new Map(pool.map((c) => [c.ticker.toUpperCase(), c])).values()];
  }

  return pool
    .sort((a, b) => a.ticker.localeCompare(b.ticker))
    .slice(0, MAX_PEER_CANDIDATES);
}

const priceCache = new Map<string, Promise<PricesResponse | null>>();

const cacheKey = (ticker: string, range: PriceRange): string => `${ticker.toUpperCase()}|${range}`;

/**
 * Fetch prices once per ticker and range, shared across mounts. Failures and empty responses
 * resolve to null and are evicted so a later selection retries.
 */
export function loadPrices(ticker: string, range: PriceRange): Promise<PricesResponse | null> {
  const key = cacheKey(ticker, range);
  const hit = priceCache.get(key);
  if (hit) return hit;
  const request = new Promise<PricesResponse>((resolve) => resolve(getPrices(ticker, range)))
    .then((res) => (res && Array.isArray(res.points) && res.points.length > 0 ? res : null))
    .catch(() => null);
  priceCache.set(key, request);
  void request.then((res) => {
    if (res === null) priceCache.delete(key);
  });
  return request;
}

/** Test helper: drop every cached price response. */
export function clearPeerPriceCache(): void {
  priceCache.clear();
}

const dateFmt = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
const fmtDate = (iso: string): string => {
  const d = new Date(`${iso}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? iso : dateFmt.format(d);
};
const fmtSigned = (v: number, digits = 1): string => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(digits)}`;
const fmtReturn = (v: number): string => `${v >= 0 ? '▲' : '▼'} ${fmtSigned(v)}%`;
const returnClass = (v: number): string => (v >= 0 ? 'text-emerald-700' : 'text-rose-700');

const prefersReducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

type SeriesStatus = 'ok' | 'loading' | 'unavailable';

interface SeriesView {
  key: string;
  name: string;
  color: string;
  status: SeriesStatus;
  ending: number | null;
  returnPct: number | null;
  dash?: string;
  width: number;
}

const statusOf = (data: PricesResponse | null | undefined, rebased: DatedValue[]): SeriesStatus => {
  if (data === undefined) return 'loading';
  if (data === null || rebased.length === 0) return 'unavailable';
  return 'ok';
};

const lastValue = (series: DatedValue[]): number | null => (series.length ? series[series.length - 1].value : null);

export const PeerPriceChart: React.FC<PeerPriceChartProps> = ({ ticker, sic, className = '' }) => {
  const symbol = ticker.toUpperCase();
  const colors = useChartColors();
  const reduced = prefersReducedMotion();
  const [range, setRange] = useState<PriceRange>('1y');
  const rangeLabel = RANGES.find((r) => r.key === range)?.phrase ?? 'the selected range';

  // Company prices (also the source of the S&P 500 benchmark).
  const [companyState, setCompanyState] = useState<{ key: string; data: PricesResponse | null } | null>(null);
  const companyKey = cacheKey(symbol, range);
  useEffect(() => {
    let alive = true;
    loadPrices(symbol, range).then((res) => {
      if (alive) setCompanyState({ key: companyKey, data: res });
    });
    return () => {
      alive = false;
    };
  }, [symbol, range, companyKey]);
  const company: PricesResponse | null | undefined =
    companyState && companyState.key === companyKey ? companyState.data : undefined;

  // Peer candidates from the sector map.
  const peerIdentity = `${symbol}|${sic ?? ''}`;
  const [candState, setCandState] = useState<{ id: string; list: CompanyResponse[] } | null>(null);
  useEffect(() => {
    let alive = true;
    Promise.resolve()
      .then(() => getSectors())
      .then((groups) => {
        if (alive) setCandState({ id: peerIdentity, list: findPeerCandidates(groups, symbol, sic) });
      })
      .catch(() => {
        if (alive) setCandState({ id: peerIdentity, list: [] });
      });
    return () => {
      alive = false;
    };
  }, [symbol, sic, peerIdentity]);
  const candidates = candState && candState.id === peerIdentity ? candState.list : null;
  const candidateTickers = useMemo(() => candidates?.map((c) => c.ticker) ?? [], [candidates]);

  // Selected peers: defaults to the first three candidates until the user toggles chips.
  const [picked, setPicked] = useState<{ id: string; tickers: string[] } | null>(null);
  const selected = useMemo<string[]>(() => {
    if (picked && picked.id === peerIdentity) {
      return picked.tickers.filter((t) => candidateTickers.includes(t));
    }
    return candidateTickers.slice(0, DEFAULT_PEERS_SELECTED);
  }, [picked, peerIdentity, candidateTickers]);
  const selectedKey = selected.join(',');

  // Lazily fetch each selected peer; failures stay as `null` and show as unavailable.
  const [peerState, setPeerState] = useState<Record<string, PricesResponse | null | undefined>>({});
  useEffect(() => {
    let alive = true;
    const tickers = selectedKey ? selectedKey.split(',') : [];
    for (const t of tickers) {
      const k = cacheKey(t, range);
      loadPrices(t, range).then((res) => {
        if (alive) setPeerState((prev) => ({ ...prev, [k]: res }));
      });
    }
    return () => {
      alive = false;
    };
  }, [selectedKey, range]);

  const toggle = (t: string) => {
    if (selected.includes(t)) {
      setPicked({ id: peerIdentity, tickers: selected.filter((x) => x !== t) });
    } else if (selected.length < MAX_PEERS_SELECTED) {
      setPicked({ id: peerIdentity, tickers: [...selected, t] });
    }
  };

  const series = useMemo<{ views: SeriesView[]; rows: MergedRow[] }>(() => {
    const companyRebased = company ? rebase(company.points) : [];
    const benchRebased = company ? rebase(company.benchmark) : [];
    const views: SeriesView[] = [];
    const data: Record<string, DatedValue[]> = { company: companyRebased, bench: benchRebased };

    const companyStatus = statusOf(company, companyRebased);
    views.push({
      key: 'company',
      name: symbol,
      color: colors.series[0],
      status: companyStatus,
      ending: lastValue(companyRebased),
      returnPct: totalReturn(companyRebased),
      width: 3,
    });
    const benchStatus: SeriesStatus =
      company === undefined ? 'loading' : company === null || benchRebased.length === 0 ? 'unavailable' : 'ok';
    views.push({
      key: 'bench',
      name: 'S&P 500',
      color: colors.axis,
      status: benchStatus,
      ending: lastValue(benchRebased),
      returnPct: totalReturn(benchRebased),
      dash: '5 3',
      width: 1.5,
    });

    selected.forEach((t, i) => {
      const res = peerState[cacheKey(t, range)];
      const rebased = res ? rebase(res.points) : [];
      const key = `peer_${i}`;
      data[key] = rebased;
      views.push({
        key,
        name: t,
        // Palette slots 1..4 (slot 0 belongs to the company).
        color: colors.series[(i + 1) % colors.series.length],
        status: statusOf(res, rebased),
        ending: lastValue(rebased),
        returnPct: totalReturn(rebased),
        width: 2,
      });
    });

    return { views, rows: mergeSeries(data) };
  }, [company, peerState, selected, range, colors, symbol]);

  const companyView = series.views[0];
  const benchView = series.views[1];
  const relative = relativeSummary(companyView.returnPct, benchView.returnPct);
  const chartOk = companyView.status === 'ok';

  const endingParts = series.views.flatMap((v) =>
    v.status === 'ok' && v.ending !== null ? [`${v.name} ends at ${v.ending.toFixed(1)}`] : [],
  );
  const ariaSummary = chartOk
    ? `Performance rebased to 100 over ${rangeLabel}. ${endingParts.join('; ')}.`
    : 'Performance chart unavailable.';

  const statusLabel = (s: SeriesStatus): string =>
    s === 'loading' ? 'Loading…' : s === 'unavailable' ? 'Unavailable' : '';

  return (
    <div
      className={`rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 sm:p-6 ${className}`}
      data-testid="peer-price-chart"
    >
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-3 mb-4">
        <div>
          <h3 className="font-semibold text-zinc-900 text-base">Performance vs Peers &amp; the Market</h3>
          <p className="text-xs text-zinc-500 mt-1">
            Every line is rebased to 100 at the start of {rangeLabel}.
          </p>
        </div>
        <div className="flex rounded-lg bg-zinc-100 p-0.5 text-xs font-medium self-start" role="group" aria-label="Price range">
          {RANGES.map((r) => (
            <button
              key={r.key}
              type="button"
              onClick={() => setRange(r.key)}
              aria-pressed={range === r.key}
              data-testid={`peer-range-${r.key}`}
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
      </div>

      {company === undefined && (
        <div className="animate-pulse" data-testid="peer-price-skeleton">
          <Skeleton className="h-64 w-full" />
        </div>
      )}

      {company === null && (
        <div
          className="h-64 flex flex-col items-center justify-center text-center bg-zinc-50 rounded-lg border border-dashed border-zinc-200"
          data-testid="peer-price-unavailable"
        >
          <p className="text-sm font-semibold text-zinc-700">Price data unavailable</p>
          <p className="text-xs text-zinc-500 mt-1">Yahoo Finance could not be reached. Try again in a moment.</p>
        </div>
      )}

      {chartOk && (
        <div role="img" aria-label={ariaSummary} data-testid="peer-chart">
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={series.rows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={colors.grid} vertical={false} />
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 11, fill: colors.axis }}
                  minTickGap={48}
                  tickFormatter={(d: string) => fmtDate(d)}
                />
                <YAxis
                  domain={['auto', 'auto']}
                  tick={{ fontSize: 11, fill: colors.axis }}
                  width={48}
                  tickFormatter={(v: number) => v.toFixed(0)}
                />
                <Tooltip
                  labelFormatter={(d: unknown) => fmtDate(String(d))}
                  formatter={(v: unknown) => (typeof v === 'number' ? v.toFixed(1) : String(v ?? '—'))}
                  contentStyle={{
                    background: colors.tooltipBg,
                    border: `1px solid ${colors.tooltipBorder}`,
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                />
                {series.views
                  .filter((v) => v.status === 'ok')
                  .map((v) => (
                    <Line
                      key={v.key}
                      type="monotone"
                      dataKey={v.key}
                      name={v.name}
                      stroke={v.color}
                      strokeWidth={v.width}
                      strokeDasharray={v.dash}
                      dot={false}
                      connectNulls
                      isAnimationActive={!reduced}
                    />
                  ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Peer chips */}
      <div className="mt-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-zinc-600">Compare with peers</h4>
          {candidates && candidates.length > 0 && (
            <span className="text-xs text-zinc-500" data-testid="peer-count">
              {selected.length} of {MAX_PEERS_SELECTED} selected
            </span>
          )}
        </div>

        {candidates === null && <p className="text-xs text-zinc-500" data-testid="peers-loading">Loading peers…</p>}
        {candidates && candidates.length === 0 && (
          <p className="text-xs text-zinc-500" data-testid="peers-empty">
            No peer companies found for this industry.
          </p>
        )}
        {candidates && candidates.length > 0 && (
          <div role="group" aria-label="Peer companies" className="flex flex-wrap gap-2">
            {candidateTickers.map((t) => {
              const idx = selected.indexOf(t);
              const on = idx >= 0;
              const disabled = !on && selected.length >= MAX_PEERS_SELECTED;
              const status: SeriesStatus | null = on
                ? (series.views.find((v) => v.name === t)?.status ?? 'loading')
                : null;
              return (
                <button
                  key={t}
                  type="button"
                  onClick={() => toggle(t)}
                  disabled={disabled}
                  aria-pressed={on}
                  data-testid={`peer-chip-${t}`}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed ${
                    on
                      ? 'border-indigo-300 bg-indigo-50 text-indigo-800'
                      : 'border-zinc-200 bg-surface text-zinc-700 hover:bg-zinc-50'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="inline-block h-2.5 w-2.5 rounded-full border border-zinc-300"
                    style={on ? { backgroundColor: series.views.find((v) => v.name === t)?.color, borderColor: 'transparent' } : undefined}
                  />
                  <span>{t}</span>
                  {status === 'loading' && <span className="text-zinc-500"> · loading…</span>}
                  {status === 'unavailable' && <span className="text-zinc-500"> · unavailable</span>}
                </button>
              );
            })}
          </div>
        )}
        {candidates && candidates.length > 0 && selected.length >= MAX_PEERS_SELECTED && (
          <p className="text-2xs text-zinc-500 mt-2">Up to {MAX_PEERS_SELECTED} peers. Remove one to add another.</p>
        )}
      </div>

      {/* Legend table */}
      <div className="mt-5 overflow-x-auto">
        <table className="w-full text-sm" data-testid="peer-legend">
          <caption className="sr-only">Ending value and total return for each series over the selected range</caption>
          <thead>
            <tr className="text-xs font-semibold uppercase tracking-wider text-zinc-600 border-b border-zinc-200">
              <th scope="col" className="py-2 pr-3 text-left">Series</th>
              <th scope="col" className="py-2 px-3 text-right">Ending (base 100)</th>
              <th scope="col" className="py-2 pl-3 text-right">Total return</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {series.views.map((v) => (
              <tr key={v.key} data-testid={`peer-legend-${v.key}`}>
                <th scope="row" className="py-2 pr-3 text-left font-medium text-zinc-900">
                  <span className="inline-flex items-center gap-2">
                    <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: v.color }} />
                    {v.name}
                  </span>
                </th>
                <td className="py-2 px-3 text-right font-mono tabular-nums text-zinc-800">
                  {v.status === 'ok' && v.ending !== null ? v.ending.toFixed(1) : '—'}
                </td>
                <td className="py-2 pl-3 text-right font-mono tabular-nums">
                  {v.status !== 'ok' || v.returnPct === null ? (
                    <span className="text-zinc-500">{statusLabel(v.status) || 'n/a'}</span>
                  ) : (
                    <span className={`font-semibold ${returnClass(v.returnPct)}`}>{fmtReturn(v.returnPct)}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {relative && (
          <p
            className={`mt-2 text-sm font-semibold ${
              companyView.returnPct !== null && companyView.returnPct - (benchView.returnPct ?? 0) >= 0
                ? 'text-emerald-700'
                : 'text-rose-700'
            }`}
            data-testid="peer-relative-summary"
          >
            {relative}
          </p>
        )}
      </div>

      <p className="text-2xs text-zinc-500 mt-3">
        Series with no price on a given date carry their last value forward. Prices: Yahoo Finance, delayed; not investment advice.
      </p>
    </div>
  );
};

export default PeerPriceChart;
