import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { formatCompactCurrency } from '../KpiCards';
import { useChartColors } from '../../lib/theme';
import { finiteOrNull, fyLabel, formatValue, hasAnyValue } from './reportData';
import { usePrefersReducedMotion } from './usePrefersReducedMotion';

export interface SeriesSpec {
  key: string;
  label: string;
  /** Aligned with the chart's `years`. */
  values: ReadonlyArray<number | null>;
}

export interface SeriesChartProps {
  kind: 'bar' | 'line';
  years: readonly number[];
  series: readonly SeriesSpec[];
  /** Shared unit for every series (usd, pct, x, days, num). */
  unit: string;
  /** Used as the sr-only table caption and the start of the chart's accessible name. */
  caption: string;
  height?: number;
  className?: string;
}

/** Axis tick text: compact dollars, or a short number with its unit suffix. */
export function axisTick(value: number, unit: string): string {
  const u = unit.toLowerCase();
  if (u === 'usd' || u === '$') return formatCompactCurrency(value);
  if (u === 'pct') return `${value}%`;
  if (u === 'x') return `${value}x`;
  return `${value}`;
}

/** Text alternative for the chart: range covered plus the latest value of each series. */
export function describeSeriesChart(
  caption: string,
  years: readonly number[],
  series: readonly SeriesSpec[],
  unit: string,
): string {
  const hasValueAt = (i: number): boolean => series.some((s) => finiteOrNull(s.values[i]) !== null);
  let first = -1;
  let last = -1;
  years.forEach((_, i) => {
    if (hasValueAt(i)) {
      if (first < 0) first = i;
      last = i;
    }
  });
  if (last < 0) return `${caption}: no data available.`;
  const latestYear = fyLabel(years[last] ?? 0);
  const latest = series
    .map((s) => `${s.label} ${formatValue(finiteOrNull(s.values[last]), unit)}`)
    .join(', ');
  return `${caption}, ${fyLabel(years[first] ?? 0)} to ${latestYear}. Latest ${latestYear}: ${latest}.`;
}

/**
 * Grouped bar or line chart of one or more series over fiscal years.
 * Accessible: the plot is role="img" with a data summary, and the same values live in an
 * sr-only table. Animation is disabled under prefers-reduced-motion. Renders nothing when empty.
 */
export const SeriesChart: React.FC<SeriesChartProps> = ({
  kind,
  years,
  series,
  unit,
  caption,
  height = 220,
  className = '',
}) => {
  const chart = useChartColors();
  const reduceMotion = usePrefersReducedMotion();

  const hasData = years.length > 0 && series.some((s) => hasAnyValue(s.values));
  if (!hasData) return null;

  const colorFor = (i: number): string => chart.series[i % chart.series.length] ?? chart.series[0] ?? '#4f46e5';

  const data = years.map((fy, i) => {
    const row: Record<string, string | number | null> = { label: fyLabel(fy) };
    for (const s of series) row[s.key] = finiteOrNull(s.values[i]);
    return row;
  });

  const tooltipStyle = {
    backgroundColor: chart.tooltipBg,
    borderRadius: '0.5rem',
    border: `1px solid ${chart.tooltipBorder}`,
    fontSize: '12px',
  };

  return (
    <div className={className}>
      <div role="img" aria-label={describeSeriesChart(caption, years, series, unit)} style={{ height }} className="w-full">
        <ResponsiveContainer width="100%" height="100%">
          {kind === 'bar' ? (
            <BarChart data={data} margin={{ top: 8, right: 8, left: 4, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={{ stroke: chart.grid }}
              />
              <YAxis
                width={56}
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={false}
                tickFormatter={(v: number) => axisTick(v, unit)}
              />
              <Tooltip
                formatter={(value: any, name: string) => [formatValue(finiteOrNull(value), unit), name]}
                contentStyle={tooltipStyle}
              />
              {series.map((s, i) => (
                <Bar
                  key={s.key}
                  dataKey={s.key}
                  name={s.label}
                  fill={colorFor(i)}
                  radius={[3, 3, 0, 0]}
                  maxBarSize={28}
                  isAnimationActive={!reduceMotion}
                />
              ))}
            </BarChart>
          ) : (
            <LineChart data={data} margin={{ top: 8, right: 16, left: 4, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={{ stroke: chart.grid }}
              />
              <YAxis
                width={56}
                tick={{ fontSize: 12, fill: chart.axis }}
                tickLine={false}
                axisLine={false}
                tickFormatter={(v: number) => axisTick(v, unit)}
              />
              <Tooltip
                formatter={(value: any, name: string) => [formatValue(finiteOrNull(value), unit), name]}
                contentStyle={tooltipStyle}
              />
              {series.map((s, i) => (
                <Line
                  key={s.key}
                  type="monotone"
                  dataKey={s.key}
                  name={s.label}
                  stroke={colorFor(i)}
                  strokeWidth={2.5}
                  dot={{ r: 3.5, strokeWidth: 2, fill: colorFor(i) }}
                  connectNulls
                  isAnimationActive={!reduceMotion}
                />
              ))}
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>

      {/* Screen-reader equivalent of the plotted values. Kept outside the role="img" node. */}
      <table className="sr-only">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Fiscal year</th>
            {series.map((s) => (
              <th key={s.key} scope="col">
                {s.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {years.map((fy, i) => (
            <tr key={fy}>
              <th scope="row">{fyLabel(fy)}</th>
              {series.map((s) => (
                <td key={s.key}>{formatValue(finiteOrNull(s.values[i]), unit)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>

      {series.length > 1 && (
        <ul aria-label="Series key" className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-700">
          {series.map((s, i) => (
            <li key={s.key} className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="h-2 w-2 rounded-full" style={{ backgroundColor: colorFor(i) }} />
              {s.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

export default SeriesChart;
