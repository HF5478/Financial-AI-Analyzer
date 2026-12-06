import React, { useEffect, useId, useMemo, useState } from 'react';
import { Percent } from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { RatioValueResponse } from '../../api';
import { useChartColors, useThemeMode } from '../../lib/theme';
import { Skeleton } from '../ui/Skeleton';

export interface MarginLadderProps {
  fiscalYears: number[];
  ratios: Record<number, Record<string, RatioValueResponse>>;
  loading?: boolean;
  className?: string;
}

export interface MarginRow {
  fy: number;
  /** Display label, e.g. "FY2024". */
  label: string;
  /** Percent units (42.5 means 42.5%). Null when the ratio is missing or not `ok`. */
  gross: number | null;
  operating: number | null;
  net: number | null;
}

type SeriesKey = 'gross' | 'operating' | 'net';

const SERIES: readonly SeriesKey[] = ['gross', 'operating', 'net'];

const RATIO_KEY: Record<SeriesKey, string> = {
  gross: 'gross_margin',
  operating: 'operating_margin',
  net: 'net_margin',
};

const SERIES_LABEL: Record<SeriesKey, string> = {
  gross: 'Gross',
  operating: 'Operating',
  net: 'Net',
};

// Line colours chosen to keep >= 3:1 against both surfaces (non-text graphics).
const LIGHT_COLORS: Record<SeriesKey, string> = { gross: '#0284c7', operating: '#7c3aed', net: '#059669' };
const DARK_COLORS: Record<SeriesKey, string> = { gross: '#38bdf8', operating: '#a78bfa', net: '#34d399' };

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

/** Percent string for display; ratios from the API are already in percent units. */
export const formatPercent = (v: number | null | undefined): string =>
  v === null || v === undefined || !Number.isFinite(v) ? '—' : `${v.toFixed(1)}%`;

/** Value of an `ok` ratio, or null. Margins are stored as percent (unit "pct"), so no rescaling. */
export function readPercentValue(rv: RatioValueResponse | undefined): number | null {
  if (!rv || rv.status !== 'ok') return null;
  return typeof rv.value === 'number' && Number.isFinite(rv.value) ? rv.value : null;
}

/** One row per fiscal year (ascending), with gross, operating and net margin in percent units. */
export function buildMarginRows(
  fiscalYears: number[],
  ratios: Record<number, Record<string, RatioValueResponse>>,
): MarginRow[] {
  const years = Array.from(new Set(fiscalYears)).sort((a, b) => a - b);
  return years.map((fy) => {
    const fyRatios = ratios[fy];
    return {
      fy,
      label: `FY${fy}`,
      gross: readPercentValue(fyRatios?.[RATIO_KEY.gross]),
      operating: readPercentValue(fyRatios?.[RATIO_KEY.operating]),
      net: readPercentValue(fyRatios?.[RATIO_KEY.net]),
    };
  });
}

const hasAnyValue = (row: MarginRow): boolean =>
  row.gross !== null || row.operating !== null || row.net !== null;

/** Most recent year that has at least one margin value. */
export function latestMarginRow(rows: MarginRow[]): MarginRow | null {
  for (let i = rows.length - 1; i >= 0; i -= 1) {
    const row = rows[i];
    if (row && hasAnyValue(row)) return row;
  }
  return null;
}

/** Drop-off summary for one year, e.g. "Gross 68.8% → Operating 45.6% → Net 36.1%". */
export function formatMarginDropOff(row: MarginRow | null): string | null {
  if (!row) return null;
  return `Gross ${formatPercent(row.gross)} → Operating ${formatPercent(row.operating)} → Net ${formatPercent(row.net)}`;
}

/** Text alternative for the chart (used as the role="img" label). */
export function describeMarginChart(rows: MarginRow[]): string {
  const withData = rows.filter(hasAnyValue);
  const first = withData[0];
  const last = withData[withData.length - 1];
  if (!first || !last) return 'Gross, operating and net margin: no data available.';
  return (
    `Gross, operating and net margin from ${first.label} to ${last.label}. ` +
    `Latest ${last.label}: gross ${formatPercent(last.gross)}, ` +
    `operating ${formatPercent(last.operating)}, net ${formatPercent(last.net)}.`
  );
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

export const MarginLadder: React.FC<MarginLadderProps> = ({
  fiscalYears,
  ratios,
  loading = false,
  className = '',
}) => {
  const headingId = useId();
  const reduceMotion = usePrefersReducedMotion();
  const isDark = useThemeMode() === 'dark';
  const chart = useChartColors();
  const colors = isDark ? DARK_COLORS : LIGHT_COLORS;

  const rows = useMemo(() => buildMarginRows(fiscalYears, ratios), [fiscalYears, ratios]);
  const latest = useMemo(() => latestMarginRow(rows), [rows]);
  const yearsWithData = rows.filter(hasAnyValue).length;

  const shellClass = `rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 ${className}`;

  const header = (
    <header className="flex items-start gap-3">
      <span
        aria-hidden="true"
        className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-action-gradient text-white shadow-glow-sm"
      >
        <Percent className="h-4 w-4" />
      </span>
      <div className="min-w-0">
        <h3 id={headingId} className="text-sm font-semibold text-zinc-900">
          Margin Ladder
        </h3>
        <p className="text-xs text-zinc-500">Gross, operating and net margin by fiscal year</p>
      </div>
    </header>
  );

  if (loading) {
    return (
      <section className={shellClass} aria-busy="true" aria-labelledby={headingId} data-testid="margin-ladder">
        {header}
        <div className="mt-5 space-y-3">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </div>
        <span className="sr-only">Loading…</span>
      </section>
    );
  }

  if (yearsWithData < 2 || !latest) {
    return (
      <section className={shellClass} aria-labelledby={headingId} data-testid="margin-ladder">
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

  const chartData = rows.map((r) => ({ label: r.label, gross: r.gross, operating: r.operating, net: r.net }));
  const lastIndex = chartData.length - 1;

  // End-point label: value shown only on the most recent year of each line.
  // Recharts requires an element return value, so non-terminal points render an empty group.
  const renderEndLabel = (key: SeriesKey) => (props: { index?: number; x?: number | string; y?: number | string }) => {
    const row = rows[lastIndex];
    if (props.index !== lastIndex || !row) return <g />;
    return (
      <text
        x={Number(props.x) + 8}
        y={Number(props.y)}
        dy={4}
        fontSize={11}
        fontWeight={600}
        fill={colors[key]}
        className="tabular-nums"
      >
        {formatPercent(row[key])}
      </text>
    );
  };

  return (
    <section className={shellClass} aria-labelledby={headingId} data-testid="margin-ladder">
      {header}

      <div className="mt-5">
        <div role="img" aria-label={describeMarginChart(rows)} className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 12, right: 56, left: 4, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={{ stroke: chart.grid }}
              />
              <YAxis
                width={48}
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={false}
                tickFormatter={(val: number) => `${val}%`}
              />
              <Tooltip
                formatter={(value: any, name: string) => [formatPercent(typeof value === 'number' ? value : null), name]}
                contentStyle={{
                  backgroundColor: chart.tooltipBg,
                  borderRadius: '0.5rem',
                  border: `1px solid ${chart.tooltipBorder}`,
                  boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)',
                  fontSize: '12px',
                }}
              />
              {SERIES.map((key) => (
                <Line
                  key={key}
                  type="monotone"
                  dataKey={key}
                  name={`${SERIES_LABEL[key]} margin`}
                  stroke={colors[key]}
                  strokeWidth={2.5}
                  dot={{ r: 3.5, strokeWidth: 2, fill: colors[key] }}
                  isAnimationActive={!reduceMotion}
                  label={renderEndLabel(key)}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>

        {/* Screen-reader equivalent of the plotted values. */}
        <table className="sr-only">
          <caption>Gross, operating and net margin by fiscal year</caption>
          <thead>
            <tr>
              <th scope="col">Fiscal year</th>
              <th scope="col">Gross margin</th>
              <th scope="col">Operating margin</th>
              <th scope="col">Net margin</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.fy}>
                <th scope="row">{r.label}</th>
                <td>{formatPercent(r.gross)}</td>
                <td>{formatPercent(r.operating)}</td>
                <td>{formatPercent(r.net)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-700" aria-label="Series key">
          {SERIES.map((key) => (
            <li key={key} className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="h-2 w-2 rounded-full" style={{ backgroundColor: colors[key] }} />
              {SERIES_LABEL[key]} margin
            </li>
          ))}
        </ul>

        <p
          className="mt-4 rounded-xl bg-zinc-50 px-3 py-2 text-sm text-zinc-800 tabular-nums"
          data-testid="margin-drop-off"
        >
          <span className="font-semibold text-zinc-900">{latest.label}</span>
          {' · '}
          {formatMarginDropOff(latest)}
        </p>
      </div>
    </section>
  );
};

export default MarginLadder;
