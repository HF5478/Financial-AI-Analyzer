import React, { useEffect, useId, useMemo, useState } from 'react';
import { Radar as RadarIcon, AlertCircle } from 'lucide-react';
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import type { PeerStat } from '../../api';
import { useChartColors } from '../../lib/theme';
import { Badge, type BadgeTone } from '../ui/Badge';
import { Skeleton } from '../ui/Skeleton';

export interface PeerRadarProps {
  peers?: Record<string, PeerStat>;
  loading?: boolean;
  error?: string | null;
  className?: string;
}

export type PercentileTier = 'Strong' | 'Average' | 'Weak';

export interface RadarAxisSpec {
  axis: string;
  metric: string;
  label: string;
  /** Lower raw values are better, so the percentile is flipped (100 - p). */
  invert?: boolean;
}

export interface RadarDatum {
  axis: string;
  metric: string;
  /** Percentile on the displayed scale (0-100, higher is better). */
  percentile: number;
  /** Percentile as reported by the peer endpoint (before any inversion). */
  rawPercentile: number;
  inverted: boolean;
  /** Constant 50th-percentile reference for the dashed "Peer median" polygon. */
  median: number;
  tier: PercentileTier;
}

export const PEER_MEDIAN_PERCENTILE = 50;
export const MIN_RADAR_AXES = 3;

export const RADAR_AXES: readonly RadarAxisSpec[] = [
  { axis: 'Profitability', metric: 'net_margin', label: 'Net margin' },
  { axis: 'Returns', metric: 'roe', label: 'Return on equity' },
  { axis: 'Growth', metric: 'revenue_growth', label: 'Revenue growth' },
  { axis: 'Liquidity', metric: 'current_ratio', label: 'Current ratio' },
  { axis: 'Leverage', metric: 'debt_to_equity', label: 'Debt to equity (lower is better)', invert: true },
  { axis: 'Efficiency', metric: 'asset_turnover', label: 'Asset turnover' },
];

const TIER_TONE: Record<PercentileTier, BadgeTone> = {
  Strong: 'emerald',
  Average: 'amber',
  Weak: 'rose',
};

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

/** >= 66 Strong, 33 to 66 Average, below 33 Weak. */
export function percentileTier(p: number): PercentileTier {
  if (p >= 66) return 'Strong';
  if (p >= 33) return 'Average';
  return 'Weak';
}

const round1 = (v: number): number => Math.round(v * 10) / 10;

/**
 * One datum per axis that has a finite percentile. Axes with missing data are skipped.
 * Leverage is inverted so that a low debt-to-equity percentile reads as a strong score.
 */
export function buildRadarData(peers?: Record<string, PeerStat>): RadarDatum[] {
  if (!peers) return [];
  const data: RadarDatum[] = [];
  for (const spec of RADAR_AXES) {
    const raw = peers[spec.metric]?.percentile;
    if (typeof raw !== 'number' || !Number.isFinite(raw)) continue;
    const clamped = Math.min(100, Math.max(0, raw));
    const shown = round1(spec.invert ? 100 - clamped : clamped);
    data.push({
      axis: spec.axis,
      metric: spec.metric,
      percentile: shown,
      rawPercentile: round1(clamped),
      inverted: spec.invert === true,
      median: PEER_MEDIAN_PERCENTILE,
      tier: percentileTier(shown),
    });
  }
  return data;
}

/** Text alternative for the radar (used as the role="img" label). */
export function describeRadar(data: RadarDatum[]): string {
  const parts = data.map((d) => `${d.axis} ${Math.round(d.percentile)}`);
  return (
    `Percentile rank against peers, 0 to 100, higher is better: ${parts.join(', ')}. ` +
    `Dashed line marks the peer median at ${PEER_MEDIAN_PERCENTILE}.`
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

const MIN_AXES_MESSAGE = 'Not enough data';

export const PeerRadar: React.FC<PeerRadarProps> = ({
  peers,
  loading = false,
  error = null,
  className = '',
}) => {
  const headingId = useId();
  const reduceMotion = usePrefersReducedMotion();
  const chart = useChartColors();

  const data = useMemo(() => buildRadarData(peers), [peers]);
  const hasEnoughAxes = data.length >= MIN_RADAR_AXES;

  const shellClass = `rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 ${className}`;

  const header = (
    <header className="flex items-start gap-3">
      <span
        aria-hidden="true"
        className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-action-gradient text-white shadow-glow-sm"
      >
        <RadarIcon className="h-4 w-4" />
      </span>
      <div className="min-w-0">
        <h3 id={headingId} className="text-sm font-semibold text-zinc-900">
          Peer Position
        </h3>
        <p className="text-xs text-zinc-500">Percentile rank versus the industry cohort, six dimensions</p>
      </div>
    </header>
  );

  if (loading) {
    return (
      <section className={shellClass} aria-busy="true" aria-labelledby={headingId} data-testid="peer-radar">
        {header}
        <div className="mt-5 space-y-3">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </div>
        <span className="sr-only">Loading…</span>
      </section>
    );
  }

  if (error) {
    return (
      <section className={shellClass} aria-labelledby={headingId} data-testid="peer-radar">
        {header}
        <div
          role="alert"
          className="mt-5 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Peer benchmarks unavailable: {error}</span>
        </div>
      </section>
    );
  }

  if (!hasEnoughAxes) {
    return (
      <section className={shellClass} aria-labelledby={headingId} data-testid="peer-radar">
        {header}
        <div
          role="status"
          className="mt-5 flex h-48 items-center justify-center rounded-xl border border-dashed border-zinc-300 text-sm text-zinc-500"
        >
          {MIN_AXES_MESSAGE}
        </div>
      </section>
    );
  }

  // Palette series 1 (indigo in light, indigo-400 in dark) for the company polygon.
  const companyColor = chart.series[0];

  return (
    <section className={shellClass} aria-labelledby={headingId} data-testid="peer-radar">
      {header}

      <div className="mt-5 grid items-center gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-10">
        <div role="img" aria-label={describeRadar(data)} className="h-72 w-full sm:h-80">
          <ResponsiveContainer width="100%" height="100%">
            <RadarChart data={data} outerRadius="72%" margin={{ top: 8, right: 24, bottom: 8, left: 24 }}>
              <PolarGrid stroke={chart.grid} />
              <PolarAngleAxis dataKey="axis" tick={{ fontSize: 11, fill: chart.axis }} />
              <PolarRadiusAxis
                domain={[0, 100]}
                tickCount={5}
                axisLine={false}
                tick={{ fontSize: 9, fill: chart.axis }}
              />
              <Radar
                name="Peer median"
                dataKey="median"
                stroke={chart.axis}
                strokeWidth={1.5}
                strokeDasharray="4 4"
                fill="none"
                isAnimationActive={!reduceMotion}
              />
              <Radar
                name="Company"
                dataKey="percentile"
                stroke={companyColor}
                strokeWidth={2}
                fill={companyColor}
                fillOpacity={0.25}
                isAnimationActive={!reduceMotion}
              />
              <Tooltip
                formatter={(value: any, name: string) => [`${Math.round(Number(value))}`, name]}
                contentStyle={{
                  backgroundColor: chart.tooltipBg,
                  borderRadius: '0.5rem',
                  border: `1px solid ${chart.tooltipBorder}`,
                  boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)',
                  fontSize: '12px',
                }}
              />
            </RadarChart>
          </ResponsiveContainer>
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between text-xs font-medium text-zinc-500">
            <span>Axis</span>
            <span>Percentile (0–100, higher is better)</span>
          </div>
          <ul className="divide-y divide-zinc-100" data-testid="peer-radar-legend">
            {data.map((d) => (
              <li key={d.axis} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-zinc-900">{d.axis}</p>
                  <p className="truncate text-xs text-zinc-500">
                    {RADAR_AXES.find((a) => a.axis === d.axis)?.label}
                    {d.inverted ? ' · scored inverted' : ''}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="text-sm font-semibold text-zinc-900 tabular-nums">{Math.round(d.percentile)}</span>
                  <Badge tone={TIER_TONE[d.tier]}>{d.tier}</Badge>
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-zinc-500">
            Dashed line: peer median at {PEER_MEDIAN_PERCENTILE}th percentile.
          </p>
        </div>
      </div>
    </section>
  );
};

export default PeerRadar;
