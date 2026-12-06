import React, { useId } from 'react';
import { FactValueResponse, PeerStat, RatioValueResponse } from '../api';
import { DollarSign, PieChart, Percent, Activity, TrendingUp, TrendingDown, Minus } from 'lucide-react';
import { useCountUp } from '../lib/useCountUp';

/** Oldest → newest values per metric. Each series is optional and only drawn when present. */
export interface KpiHistory {
  revenue?: number[];
  netIncome?: number[];
  grossMargin?: number[];
  currentRatio?: number[];
}

interface KpiCardsProps {
  fy: number;
  facts?: Record<string, FactValueResponse>;
  ratios?: Record<string, RatioValueResponse>;
  prevFacts?: Record<string, FactValueResponse>;
  /** Oldest → newest values per card; drives the inline sparklines. */
  history?: KpiHistory;
  /** Peer percentile stats keyed by ratio name (GET analysis `peers`); drives the rank bar. */
  peers?: Record<string, PeerStat>;
  className?: string;
}

export function formatCompactCurrency(val: number | null | undefined): string {
  if (val === null || val === undefined || isNaN(val)) return '—';
  const abs = Math.abs(val);
  const sign = val < 0 ? '-' : '';
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(1)}K`;
  return `${sign}$${abs.toFixed(0)}`;
}

export interface SparklineGeometry {
  /** SVG path data for the polyline through every finite value. */
  line: string;
  /** Position of the most recent point (drawn as the highlighted dot). */
  last: { x: number; y: number };
}

/**
 * Map a value series onto a `width` x `height` box (oldest on the left, newest on the right).
 * Non-finite values are dropped. Returns null when fewer than two points remain, since a single
 * point cannot draw a trend. A flat series is drawn along the vertical middle.
 */
export function sparklineGeometry(
  values: ReadonlyArray<number | null | undefined>,
  width = 96,
  height = 28,
  pad = 2.5,
): SparklineGeometry | null {
  const finite = values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  if (finite.length < 2) return null;
  const min = Math.min(...finite);
  const max = Math.max(...finite);
  const span = max - min;
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const pts = finite.map((v, i) => ({
    x: pad + (i / (finite.length - 1)) * innerW,
    y: span === 0 ? height / 2 : pad + (1 - (v - min) / span) * innerH,
  }));
  const line = pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(2)} ${p.y.toFixed(2)}`)
    .join(' ');
  return { line, last: pts[pts.length - 1] };
}

export type RankTone = 'top' | 'bottom' | 'mid';

export interface RankInfo {
  tone: RankTone;
  /** Human-readable position, e.g. "Top 18% of 53 peers". */
  text: string;
  /** Marker position on the 0–100 track (the percentile itself). */
  position: number;
}

/**
 * Describe a peer percentile (0–100, higher is better, median = 50) for the rank bar.
 * Thirds: >= 67 is top ("Top X%" where X = 100 - percentile), <= 33 is bottom ("Bottom X%" where X = percentile),
 * otherwise mid-pack. Returns null when there is no percentile or no peer cohort.
 */
export function describeRank(percentile: number | null | undefined, n: number): RankInfo | null {
  if (percentile === null || percentile === undefined || !Number.isFinite(percentile) || n <= 0) return null;
  const p = Math.min(100, Math.max(0, percentile));
  const cohort = `${n} ${n === 1 ? 'peer' : 'peers'}`;
  if (p >= 67) {
    return { tone: 'top', text: `Top ${Math.max(1, Math.round(100 - p))}% of ${cohort}`, position: p };
  }
  if (p <= 33) {
    return { tone: 'bottom', text: `Bottom ${Math.max(1, Math.round(p))}% of ${cohort}`, position: p };
  }
  return { tone: 'mid', text: `Mid-pack of ${cohort}`, position: p };
}

/** KPI figure that counts up from 0 on first view. The final text is produced by the same formatter. */
const KpiValue: React.FC<{ value: number | null | undefined; format: (v: number) => string }> = ({
  value,
  format,
}) => {
  const { ref, value: shown } = useCountUp<HTMLDivElement>(value);
  const text = shown === null || shown === undefined ? '—' : format(shown);
  return (
    <div ref={ref} className="num text-2xl font-semibold tracking-tight tabular-nums text-zinc-900">
      {text}
    </div>
  );
};

const SPARK_W = 96;
const SPARK_H = 28;

/** Static inline trend line. It has no animation, so there is nothing to disable under reduced motion. */
const Sparkline: React.FC<{ values: number[]; gradientId: string; from: string; to: string; testId: string }> = ({
  values,
  gradientId,
  from,
  to,
  testId,
}) => {
  const geo = sparklineGeometry(values, SPARK_W, SPARK_H);
  if (!geo) return null;
  return (
    <svg
      data-testid={testId}
      aria-hidden="true"
      focusable="false"
      width={SPARK_W}
      height={SPARK_H}
      viewBox={`0 0 ${SPARK_W} ${SPARK_H}`}
      className="shrink-0 overflow-visible"
    >
      <defs>
        <linearGradient id={gradientId} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2={SPARK_W} y2="0">
          <stop offset="0%" stopColor={from} />
          <stop offset="100%" stopColor={to} />
        </linearGradient>
      </defs>
      <path
        d={geo.line}
        fill="none"
        stroke={`url(#${gradientId})`}
        strokeWidth={1.75}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx={geo.last.x} cy={geo.last.y} r={2.5} fill={to} />
    </svg>
  );
};

/** Slim percentile track: marker at the percentile, median tick at 50, label carries the meaning. */
const RankBar: React.FC<{ info: RankInfo; testId: string }> = ({ info, testId }) => {
  const textClass =
    info.tone === 'top' ? 'text-emerald-700' : info.tone === 'bottom' ? 'text-rose-700' : 'text-zinc-700';
  const markerClass =
    info.tone === 'top' ? 'bg-emerald-500' : info.tone === 'bottom' ? 'bg-rose-500' : 'bg-zinc-500';
  const Icon = info.tone === 'top' ? TrendingUp : info.tone === 'bottom' ? TrendingDown : Minus;
  return (
    <div className="mt-3" data-testid={testId}>
      <div aria-hidden="true" className="relative h-1.5 rounded-full bg-zinc-200/80">
        <div className="absolute inset-y-0 left-1/2 w-px bg-zinc-400" />
        <div
          className={`absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface shadow-sm ${markerClass}`}
          style={{ left: `${info.position}%` }}
        />
      </div>
      <p className={`mt-1.5 flex items-center gap-1 text-xs font-semibold tabular-nums ${textClass}`}>
        <Icon aria-hidden="true" className="w-3 h-3 shrink-0" />
        <span>{info.text}</span>
      </p>
    </div>
  );
};

export const KpiCards: React.FC<KpiCardsProps> = ({
  fy,
  facts = {},
  ratios = {},
  prevFacts = {},
  history,
  peers,
  className = '',
}) => {
  const uid = useId().replace(/:/g, '');

  // Revenue
  const revenueVal = facts['revenue']?.value ?? null;
  const prevRevenueVal = prevFacts['revenue']?.value ?? null;
  const revenueGrowth =
    revenueVal !== null && prevRevenueVal !== null && prevRevenueVal !== 0
      ? ((revenueVal - prevRevenueVal) / Math.abs(prevRevenueVal)) * 100
      : null;

  // Net Income
  const netIncomeVal = facts['net_income']?.value ?? null;
  const prevNetIncomeVal = prevFacts['net_income']?.value ?? null;
  const netIncomeGrowth =
    netIncomeVal !== null && prevNetIncomeVal !== null && prevNetIncomeVal !== 0
      ? ((netIncomeVal - prevNetIncomeVal) / Math.abs(prevNetIncomeVal)) * 100
      : null;

  // Gross Margin
  const grossMarginVal = ratios['gross_margin']?.value ?? null;
  const grossMarginStatus = ratios['gross_margin']?.status ?? 'missing_input';

  // Current Ratio
  const currentRatioVal = ratios['current_ratio']?.value ?? null;
  const currentRatioStatus = ratios['current_ratio']?.status ?? 'missing_input';

  const cards = [
    {
      id: 'revenue',
      title: 'Revenue',
      rawVal: revenueVal,
      format: formatCompactCurrency,
      badge:
        revenueGrowth !== null ? (
          <span
            className={`inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full ring-1 ring-inset ${
              revenueGrowth >= 0 ? 'bg-emerald-50 text-emerald-700 ring-emerald-200' : 'bg-rose-50 text-rose-700 ring-rose-200'
            }`}
          >
            {revenueGrowth >= 0 ? (
              <TrendingUp className="w-3 h-3 mr-1" />
            ) : (
              <TrendingDown className="w-3 h-3 mr-1" />
            )}
            {revenueGrowth >= 0 ? '+' : ''}
            {revenueGrowth.toFixed(1)}% YoY
          </span>
        ) : null,
      icon: DollarSign,
      surface: 'from-sky-50 to-surface dark:from-sky-950/40',
      accent: 'from-sky-400 to-blue-600',
      iconBg: 'from-sky-500 to-blue-600',
      historyKey: 'revenue' as const,
      peerKey: 'revenue_growth',
      spark: ['#0ea5e9', '#2563eb'],
    },
    {
      id: 'net_income',
      title: 'Net Income',
      rawVal: netIncomeVal,
      format: formatCompactCurrency,
      badge:
        netIncomeGrowth !== null ? (
          <span
            className={`inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full ring-1 ring-inset ${
              netIncomeGrowth >= 0 ? 'bg-emerald-50 text-emerald-700 ring-emerald-200' : 'bg-rose-50 text-rose-700 ring-rose-200'
            }`}
          >
            {netIncomeGrowth >= 0 ? (
              <TrendingUp className="w-3 h-3 mr-1" />
            ) : (
              <TrendingDown className="w-3 h-3 mr-1" />
            )}
            {netIncomeGrowth >= 0 ? '+' : ''}
            {netIncomeGrowth.toFixed(1)}% YoY
          </span>
        ) : null,
      icon: PieChart,
      surface: 'from-indigo-50 to-surface dark:from-indigo-950/40',
      accent: 'from-indigo-500 to-violet-500',
      iconBg: 'from-indigo-500 to-violet-600',
      historyKey: 'netIncome' as const,
      // Rank uses net margin: the peer cohort is compared on profitability, not absolute dollars.
      peerKey: 'net_margin',
      spark: ['#6366f1', '#8b5cf6'],
    },
    {
      id: 'gross_margin',
      title: 'Gross Margin',
      rawVal: grossMarginStatus === 'ok' ? grossMarginVal : null,
      format: (v: number) => `${v.toFixed(1)}%`,
      badge:
        grossMarginStatus === 'missing_input' ? (
          <span className="inline-flex items-center text-xs font-medium px-2.5 py-0.5 rounded-full ring-1 ring-inset bg-amber-50 text-amber-700 ring-amber-200">
            missing input
          </span>
        ) : (
          null
        ),
      icon: Percent,
      surface: 'from-emerald-50 to-surface dark:from-emerald-950/40',
      accent: 'from-emerald-400 to-teal-500',
      iconBg: 'from-emerald-500 to-teal-600',
      historyKey: 'grossMargin' as const,
      peerKey: 'gross_margin',
      spark: ['#10b981', '#14b8a6'],
    },
    {
      id: 'current_ratio',
      title: 'Current Ratio',
      rawVal: currentRatioStatus === 'ok' ? currentRatioVal : null,
      format: (v: number) => `${v.toFixed(2)}x`,
      badge:
        currentRatioStatus === 'missing_input' ? (
          <span className="inline-flex items-center text-xs font-medium px-2.5 py-0.5 rounded-full ring-1 ring-inset bg-amber-50 text-amber-700 ring-amber-200">
            missing input
          </span>
        ) : (
          null
        ),
      icon: Activity,
      surface: 'from-fuchsia-50 to-surface dark:from-fuchsia-950/40',
      accent: 'from-fuchsia-500 to-pink-500',
      iconBg: 'from-fuchsia-500 to-pink-600',
      historyKey: 'currentRatio' as const,
      peerKey: 'current_ratio',
      spark: ['#d946ef', '#ec4899'],
    },
  ];

  return (
    <div className={`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 ${className}`}>
      {cards.map((card) => {
        const Icon = card.icon;
        const series = history?.[card.historyKey];
        const rank = describeRank(peers?.[card.peerKey]?.percentile, peers?.[card.peerKey]?.n ?? 0);
        return (
          <div
            key={card.id}
            className={`relative overflow-hidden rounded-2xl border border-zinc-200 bg-gradient-to-br ${card.surface} p-5 shadow-card transition-[transform,box-shadow] duration-200 hover:-translate-y-0.5 hover:shadow-pop motion-reduce:transition-none motion-reduce:hover:translate-y-0`}
          >
            <div aria-hidden="true" className={`absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${card.accent}`} />

            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-zinc-600">
                {card.title}
              </span>
              <div className={`p-2 rounded-xl bg-gradient-to-br ${card.iconBg} text-white shadow-sm`}>
                <Icon className="w-4 h-4" />
              </div>
            </div>

            <div className="flex items-baseline justify-between gap-2">
              <KpiValue value={card.rawVal} format={card.format} />
              <div>{card.badge}</div>
            </div>

            {rank && <RankBar info={rank} testId={`kpi-rank-${card.id}`} />}

            <div className="mt-2 flex items-end justify-between gap-2">
              <div className="text-xs text-zinc-500">
                Fiscal Year {fy}
              </div>
              {series && (
                <Sparkline
                  values={series}
                  gradientId={`kpi-spark-${uid}-${card.id}`}
                  from={card.spark[0]}
                  to={card.spark[1]}
                  testId={`kpi-sparkline-${card.id}`}
                />
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
};

export default KpiCards;
