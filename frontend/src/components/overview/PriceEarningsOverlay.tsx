import React, { useEffect, useId, useMemo, useState } from 'react';
import { ResponsiveContainer, ComposedChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine } from 'recharts';
import { getPrices, PriceEvent, PricesResponse } from '../../api';
import { useChartColors } from '../../lib/theme';
import { Skeleton } from '../ui/Skeleton';

interface PriceEarningsOverlayProps {
  ticker: string;
  className?: string;
}

/** Trading days after the filing-date close at which the reaction is measured. */
export const REACTION_HORIZON_DAYS = 5;

const UP = '#059669';
const DOWN = '#e11d48';

export type ReactionStatus = 'ok' | 'no_base' | 'no_horizon';

export interface FilingReaction {
  /** 0-based position in date order; the chart marker and the card share the number `index + 1`. */
  index: number;
  /** Filing date as reported by the backend. */
  date: string;
  label: string;
  /** First charted trading day on or after the filing date (where the marker sits). */
  at: string | null;
  /** Trading day whose close is the base: the close on or just before the filing date. */
  baseDate: string | null;
  /** Trading day `REACTION_HORIZON_DAYS` after the base. */
  endDate: string | null;
  /** Percent change base → end, or null when the reaction cannot be measured. */
  changePct: number | null;
  status: ReactionStatus;
  isBest: boolean;
  isWorst: boolean;
}

interface DatedClose {
  date: string;
  close: number;
}

const byDateThenLabel = (a: PriceEvent, b: PriceEvent): number =>
  a.date < b.date ? -1 : a.date > b.date ? 1 : a.label.localeCompare(b.label);

/** Largest index whose date is <= `date`, or -1 when every point is later. Assumes `sorted` is ascending. */
function lastIndexOnOrBefore(sorted: ReadonlyArray<DatedClose>, date: string): number {
  let lo = 0;
  let hi = sorted.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid].date <= date) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

/** Smallest index whose date is >= `date`, or -1 when every point is earlier. Assumes `sorted` is ascending. */
function firstIndexOnOrAfter(sorted: ReadonlyArray<DatedClose>, date: string): number {
  let lo = 0;
  let hi = sorted.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid].date >= date) {
      ans = mid;
      hi = mid - 1;
    } else {
      lo = mid + 1;
    }
  }
  return ans;
}

/**
 * Price reaction to each filing event. The base is the close on or just before the filing date (weekends and
 * holidays fall back to the prior trading day). The end is the close `horizon` trading days after the base.
 *
 * Status is `no_base` when the filing predates the series, and `no_horizon` when fewer than `horizon` trading
 * days follow the base (for example a filing at the end of the series). Both give `changePct: null` (shown as n/a).
 * Best and worst are only marked when at least two reactions are measurable and they differ.
 */
export function filingReactions(
  points: ReadonlyArray<DatedClose>,
  events: ReadonlyArray<PriceEvent>,
  horizon = REACTION_HORIZON_DAYS,
): FilingReaction[] {
  const pts = [...points]
    .filter((p) => Number.isFinite(p.close))
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  const ordered = [...events].sort(byDateThenLabel);

  const raw: FilingReaction[] = ordered.map((e, index): FilingReaction => {
    const at = firstIndexOnOrAfter(pts, e.date);
    const base = lastIndexOnOrBefore(pts, e.date);
    const shell = {
      index,
      date: e.date,
      label: e.label,
      at: at >= 0 ? pts[at].date : null,
      baseDate: null as string | null,
      endDate: null as string | null,
      changePct: null as number | null,
      isBest: false,
      isWorst: false,
    };
    if (base < 0 || !(pts[base].close > 0)) return { ...shell, status: 'no_base' };
    const end = base + horizon;
    if (end >= pts.length) return { ...shell, baseDate: pts[base].date, status: 'no_horizon' };
    return {
      ...shell,
      baseDate: pts[base].date,
      endDate: pts[end].date,
      changePct: (pts[end].close / pts[base].close - 1) * 100,
      status: 'ok',
    };
  });

  const measured = raw.map((r) => r.changePct).filter((v): v is number => v !== null);
  if (measured.length < 2) return raw;
  const max = Math.max(...measured);
  const min = Math.min(...measured);
  if (max === min) return raw;
  return raw.map((r) => ({
    ...r,
    isBest: r.changePct === max,
    isWorst: r.changePct === min,
  }));
}

const dateFmt = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
const fmtDate = (iso: string): string => {
  const d = new Date(`${iso}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? iso : dateFmt.format(d);
};
const fmtPct = (v: number): string => `${v >= 0 ? '▲ +' : '▼ −'}${Math.abs(v).toFixed(1)}%`;

const prefersReducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export const PriceEarningsOverlay: React.FC<PriceEarningsOverlayProps> = ({ ticker, className = '' }) => {
  const symbol = ticker.toUpperCase();
  const colors = useChartColors();
  const reduced = prefersReducedMotion();
  const gradientId = `overlay-fill-${useId().replace(/:/g, '')}`;

  const [state, setState] = useState<{ key: string; data: PricesResponse | null } | null>(null);
  useEffect(() => {
    let alive = true;
    Promise.resolve()
      .then(() => getPrices(symbol, '5y'))
      .then((res) => {
        if (!alive) return;
        const ok = !!res && Array.isArray(res.points) && res.points.length > 0;
        setState({ key: symbol, data: ok ? res : null });
      })
      .catch(() => {
        if (alive) setState({ key: symbol, data: null });
      });
    return () => {
      alive = false;
    };
  }, [symbol]);

  const data = state && state.key === symbol ? state.data : undefined;
  const reactions = useMemo(
    () => (data ? filingReactions(data.points, data.events) : []),
    [data],
  );
  const measured = reactions.filter((r) => r.changePct !== null);
  const best = reactions.find((r) => r.isBest) ?? null;
  const worst = reactions.find((r) => r.isWorst) ?? null;

  const ariaSummary = data
    ? [
        `Daily close over five years with ${reactions.length} filing ${reactions.length === 1 ? 'marker' : 'markers'}.`,
        best && best.changePct !== null ? `Best reaction ${fmtPct(best.changePct)} after ${fmtDate(best.date)}.` : '',
        worst && worst.changePct !== null ? `Worst reaction ${fmtPct(worst.changePct)} after ${fmtDate(worst.date)}.` : '',
      ]
        .filter(Boolean)
        .join(' ')
    : 'Price chart unavailable.';

  const tooltipStyle = {
    background: colors.tooltipBg,
    border: `1px solid ${colors.tooltipBorder}`,
    borderRadius: 8,
    fontSize: 12,
  };

  return (
    <div
      className={`rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 sm:p-6 ${className}`}
      data-testid="price-earnings-overlay"
    >
      <div className="mb-4">
        <h3 className="font-semibold text-zinc-900 text-base">Price Around 10-K Filings</h3>
        <p className="text-xs text-zinc-500 mt-1">
          Five-year daily close with each filing marked, and the price reaction after each one.
        </p>
      </div>

      {data === undefined && (
        <div className="animate-pulse" data-testid="overlay-skeleton">
          <Skeleton className="h-64 w-full" />
        </div>
      )}

      {data === null && (
        <div
          className="h-64 flex flex-col items-center justify-center text-center bg-zinc-50 rounded-lg border border-dashed border-zinc-200"
          data-testid="overlay-unavailable"
        >
          <p className="text-sm font-semibold text-zinc-700">Price data unavailable</p>
          <p className="text-xs text-zinc-500 mt-1">Yahoo Finance could not be reached. Try again in a moment.</p>
        </div>
      )}

      {data && (
        <>
          <div role="img" aria-label={ariaSummary} data-testid="overlay-chart">
            <div style={{ width: '100%', height: 260 }}>
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={data.points} margin={{ top: 16, right: 12, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={colors.series[0]} stopOpacity={0.25} />
                      <stop offset="100%" stopColor={colors.series[0]} stopOpacity={0} />
                    </linearGradient>
                  </defs>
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
                    width={56}
                    tickFormatter={(v: number) => `$${v.toFixed(0)}`}
                  />
                  <Tooltip
                    labelFormatter={(d: unknown) => fmtDate(String(d))}
                    formatter={(v: unknown) => (typeof v === 'number' ? `$${v.toFixed(2)}` : String(v ?? '—'))}
                    contentStyle={tooltipStyle}
                  />
                  <Area
                    type="monotone"
                    dataKey="close"
                    name={symbol}
                    stroke={colors.series[0]}
                    strokeWidth={2}
                    fill={`url(#${gradientId})`}
                    dot={false}
                    isAnimationActive={!reduced}
                  />
                  {reactions.map((r) =>
                    r.at ? (
                      <ReferenceLine
                        key={`${r.label}-${r.date}`}
                        x={r.at}
                        stroke={r.isBest ? UP : r.isWorst ? DOWN : colors.series[0]}
                        strokeDasharray="4 3"
                        strokeOpacity={0.8}
                        label={{ value: String(r.index + 1), position: 'top', fill: colors.axis, fontSize: 10 }}
                      />
                    ) : null,
                  )}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {reactions.length === 0 ? (
            <p className="text-sm text-zinc-500 mt-4" data-testid="overlay-no-events">
              No filing dates in the last five years.
            </p>
          ) : (
            <>
              <p className="text-xs text-zinc-600 mt-3" data-testid="overlay-summary">
                {measured.length} of {reactions.length} filing reactions measured
                {best && best.changePct !== null && worst && worst.changePct !== null && best !== worst
                  ? `. Best ${fmtPct(best.changePct)}, worst ${fmtPct(worst.changePct)}.`
                  : '.'}
              </p>
              <ol className="mt-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3" data-testid="reaction-cards">
                {reactions.map((r) => {
                  const up = r.changePct !== null && r.changePct >= 0;
                  const highlight = r.isBest ? 'ring-1 ring-emerald-300 border-emerald-300' : r.isWorst ? 'ring-1 ring-rose-300 border-rose-300' : 'border-zinc-200';
                  return (
                    <li
                      key={`${r.label}-${r.date}`}
                      data-testid={`reaction-${r.index + 1}`}
                      className={`rounded-xl border bg-zinc-50/60 p-3 ${highlight}`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-zinc-700">
                          #{r.index + 1} · {r.label}
                        </span>
                        {r.isBest && (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-2xs font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200">
                            Best reaction
                          </span>
                        )}
                        {r.isWorst && (
                          <span className="rounded-full bg-rose-50 px-2 py-0.5 text-2xs font-semibold text-rose-700 ring-1 ring-inset ring-rose-200">
                            Worst reaction
                          </span>
                        )}
                      </div>
                      <div className="mt-1 text-xs text-zinc-500">{fmtDate(r.date)}</div>
                      <div className="mt-2 font-mono text-lg font-semibold tabular-nums">
                        {r.changePct !== null ? (
                          <span className={up ? 'text-emerald-700' : 'text-rose-700'}>{fmtPct(r.changePct)}</span>
                        ) : (
                          <span className="text-zinc-500">n/a</span>
                        )}
                      </div>
                      <div className="mt-1 text-2xs text-zinc-500">
                        {r.status === 'ok' && r.baseDate && r.endDate
                          ? `${fmtDate(r.baseDate)} close → ${fmtDate(r.endDate)} close (${REACTION_HORIZON_DAYS} trading days)`
                          : r.status === 'no_base'
                            ? 'No price before this filing in the series'
                            : 'Fewer than 5 trading days of prices after this filing'}
                      </div>
                    </li>
                  );
                })}
              </ol>
            </>
          )}
        </>
      )}

      <p className="text-2xs text-zinc-500 mt-3">
        Reaction = close on or just before the filing date to the close 5 trading days later. Dashed lines mark filing
        dates; numbers match the cards. Prices: Yahoo Finance, delayed; not investment advice.
      </p>
    </div>
  );
};

export default PriceEarningsOverlay;
