import React, { useEffect, useId, useMemo, useState } from 'react';
import { TrendingUp } from 'lucide-react';
import {
  Bar,
  BarChart,
  Cell,
  CartesianGrid,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { FactValueResponse, RatioValueResponse } from '../../api';
import { useChartColors, useThemeMode } from '../../lib/theme';
import { Skeleton } from '../ui/Skeleton';

export interface GrowthChartProps {
  fiscalYears: number[];
  facts: Record<number, Record<string, FactValueResponse>>;
  ratios: Record<number, Record<string, RatioValueResponse>>;
  loading?: boolean;
  className?: string;
}

export interface GrowthRow {
  fy: number;
  /** Display label, e.g. "FY2024". */
  label: string;
  /** Year-over-year revenue growth in percent units, or null. */
  revenue: number | null;
  /** Year-over-year net income growth in percent units, or null. */
  netIncome: number | null;
}

export interface PositiveYearsSummary {
  positive: number;
  total: number;
}

const REVENUE_RATIO = 'revenue_growth';
const NET_INCOME_RATIO = 'net_income_growth';
const REVENUE_FACT = 'revenue';
const NET_INCOME_FACT = 'net_income';

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

/** Signed percent string, e.g. "+12.3%", "-4.1%". */
export const formatGrowth = (v: number | null | undefined): string => {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  const sign = v > 0 ? '+' : '';
  return `${sign}${v.toFixed(1)}%`;
};

const finiteOrNull = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

const ratioValue = (
  ratios: Record<number, Record<string, RatioValueResponse>>,
  fy: number,
  key: string,
): number | null => {
  const rv = ratios[fy]?.[key];
  if (!rv || rv.status !== 'ok') return null;
  return finiteOrNull(rv.value);
};

const factValue = (
  facts: Record<number, Record<string, FactValueResponse>>,
  fy: number,
  key: string,
): number | null => finiteOrNull(facts[fy]?.[key]?.value);

/**
 * Growth for one year. Prefers the backend ratio; otherwise derives it from the
 * prior fiscal year's fact using |prev| in the denominator (same convention as ratios.py).
 */
function resolveGrowth(
  fy: number,
  ratioKey: string,
  factKey: string,
  facts: Record<number, Record<string, FactValueResponse>>,
  ratios: Record<number, Record<string, RatioValueResponse>>,
): number | null {
  const fromRatio = ratioValue(ratios, fy, ratioKey);
  if (fromRatio !== null) return fromRatio;

  const current = factValue(facts, fy, factKey);
  const previous = factValue(facts, fy - 1, factKey);
  if (current === null || previous === null || previous === 0) return null;
  return ((current - previous) / Math.abs(previous)) * 100;
}

/** One row per fiscal year (ascending) with YoY revenue and net income growth in percent units. */
export function buildGrowthRows(
  fiscalYears: number[],
  facts: Record<number, Record<string, FactValueResponse>>,
  ratios: Record<number, Record<string, RatioValueResponse>>,
): GrowthRow[] {
  const years = Array.from(new Set(fiscalYears)).sort((a, b) => a - b);
  return years.map((fy) => ({
    fy,
    label: `FY${fy}`,
    revenue: resolveGrowth(fy, REVENUE_RATIO, REVENUE_FACT, facts, ratios),
    netIncome: resolveGrowth(fy, NET_INCOME_RATIO, NET_INCOME_FACT, facts, ratios),
  }));
}

/** Count of years with positive revenue growth, out of years where revenue growth is known. */
export function countPositiveYears(rows: GrowthRow[]): PositiveYearsSummary {
  let positive = 0;
  let total = 0;
  for (const row of rows) {
    if (row.revenue === null) continue;
    total += 1;
    if (row.revenue > 0) positive += 1;
  }
  return { positive, total };
}

/** Text alternative for the chart (used as the role="img" label). */
export function describeGrowthChart(rows: GrowthRow[]): string {
  const years = rows.filter((r) => r.revenue !== null || r.netIncome !== null);
  const first = years[0];
  const last = years[years.length - 1];
  if (!first || !last) return 'Year-over-year growth: no data available.';
  return `Grouped bars of year-over-year revenue and net income growth, ${first.label} to ${last.label}.`;
}

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() =>
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia(REDUCED_MOTION_QUERY).matches,
  );
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mql = window.matchMedia(REDUCED_MOTION_QUERY);
    const onChange = () => setReduced(mql.matches);
    mql.addEventListener?.('change', onChange);
    return () => mql.removeEventListener?.('change', onChange);
  }, []);
  return reduced;
}

export const GrowthChart: React.FC<GrowthChartProps> = ({
  fiscalYears,
  facts,
  ratios,
  loading = false,
  className = '',
}) => {
  const headingId = useId();
  const reduceMotion = usePrefersReducedMotion();
  const isDark = useThemeMode() === 'dark';
  const chart = useChartColors();
  // Positive = palette emerald, negative = palette rose (mirrors chart palette indices 2 and 4).
  const positiveColor = isDark ? '#34d399' : '#059669';
  const negativeColor = isDark ? '#f87171' : '#e11d48';

  const rows = useMemo(() => buildGrowthRows(fiscalYears, facts, ratios), [fiscalYears, facts, ratios]);
  const summary = useMemo(() => countPositiveYears(rows), [rows]);
  const hasData = rows.some((r) => r.revenue !== null || r.netIncome !== null);

  const shellClass = `rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 ${className}`;

  const signColor = (v: number | null): string => (v !== null && v < 0 ? negativeColor : positiveColor);

  const header = (
    <header className="flex items-start justify-between gap-3">
      <div className="flex min-w-0 items-start gap-3">
        <span
          aria-hidden="true"
          className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-action-gradient text-white shadow-glow-sm"
        >
          <TrendingUp className="h-4 w-4" />
        </span>
        <div className="min-w-0">
          <h3 id={headingId} className="text-sm font-semibold text-zinc-900">
            Growth
          </h3>
          <p className="text-xs text-zinc-500">Year-over-year revenue and net income growth</p>
        </div>
      </div>
      {summary.total > 0 && (
        <span className="shrink-0 whitespace-nowrap rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-xs font-semibold text-zinc-800 tabular-nums">
          +{summary.positive} of {summary.total} years positive
        </span>
      )}
    </header>
  );

  if (loading) {
    return (
      <section className={shellClass} aria-busy="true" aria-labelledby={headingId} data-testid="growth-chart">
        {header}
        <div className="mt-5 space-y-3">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </div>
        <span className="sr-only">Loading…</span>
      </section>
    );
  }

  if (!hasData) {
    return (
      <section className={shellClass} aria-labelledby={headingId} data-testid="growth-chart">
        {header}
        <div
          role="status"
          className="mt-5 flex h-48 items-center justify-center rounded-xl border border-dashed border-zinc-300 text-sm text-zinc-500"
        >
          Not enough data
        </div>
      </section>
    );
  }

  const chartData = rows.map((r) => ({
    label: r.label,
    revenue: r.revenue,
    netIncome: r.netIncome,
  }));

  const labelFormatter = (v: unknown) => (typeof v === 'number' ? formatGrowth(v) : '');

  return (
    <section className={shellClass} aria-labelledby={headingId} data-testid="growth-chart">
      {header}

      <div className="mt-5">
        <div role="img" aria-label={describeGrowthChart(rows)} className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 18, right: 8, left: 4, bottom: 4 }} barGap={4}>
              <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                width={52}
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={false}
                tickFormatter={(val: number) => `${val}%`}
              />
              <ReferenceLine y={0} stroke={chart.axis} strokeWidth={1.25} />
              <Tooltip
                cursor={{ fill: 'rgb(113 113 122 / 0.08)' }}
                formatter={(value: any, name: string) => [formatGrowth(typeof value === 'number' ? value : null), name]}
                contentStyle={{
                  backgroundColor: chart.tooltipBg,
                  borderRadius: '0.5rem',
                  border: `1px solid ${chart.tooltipBorder}`,
                  boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)',
                  fontSize: '12px',
                }}
              />
              <Bar
                dataKey="revenue"
                name="Revenue growth"
                radius={[4, 4, 0, 0]}
                isAnimationActive={!reduceMotion}
              >
                {chartData.map((d) => (
                  <Cell key={`rev-${d.label}`} fill={signColor(d.revenue)} />
                ))}
                <LabelList
                  dataKey="revenue"
                  position="top"
                  formatter={labelFormatter}
                  style={{ fontSize: 10, fill: chart.axis, fontVariantNumeric: 'tabular-nums' }}
                />
              </Bar>
              <Bar
                dataKey="netIncome"
                name="Net income growth"
                radius={[4, 4, 0, 0]}
                isAnimationActive={!reduceMotion}
              >
                {/* Faded fill distinguishes net income from revenue without relying on colour alone. */}
                {chartData.map((d) => (
                  <Cell key={`ni-${d.label}`} fill={signColor(d.netIncome)} fillOpacity={0.45} />
                ))}
                <LabelList
                  dataKey="netIncome"
                  position="top"
                  formatter={labelFormatter}
                  style={{ fontSize: 10, fill: chart.axis, fontVariantNumeric: 'tabular-nums' }}
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Screen-reader equivalent of the plotted values. */}
        <table className="sr-only">
          <caption>Year-over-year growth by fiscal year</caption>
          <thead>
            <tr>
              <th scope="col">Fiscal year</th>
              <th scope="col">Revenue growth</th>
              <th scope="col">Net income growth</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.fy}>
                <th scope="row">{r.label}</th>
                <td>{formatGrowth(r.revenue)}</td>
                <td>{formatGrowth(r.netIncome)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-700">
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: positiveColor }} />
            Revenue growth (solid)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="h-2.5 w-2.5 rounded-sm opacity-45"
              style={{ backgroundColor: positiveColor }}
            />
            Net income growth (faded)
          </span>
          <span className="text-zinc-500">Green = growth, red = decline; values are labelled.</span>
        </div>
      </div>
    </section>
  );
};

export default GrowthChart;
