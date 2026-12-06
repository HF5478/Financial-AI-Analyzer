import React from 'react';
import { AlertTriangle, CheckCircle2, MinusCircle } from 'lucide-react';
import type { AnalysisResponse } from '../../api';
import { FigureFrame } from './FigureFrame';
import { TONE_CHIP, formatValue, ratioValue, type Financials, type Tone } from './reportData';

export type ScorecardLabel = 'Strong' | 'OK' | 'Weak';

export interface ScorecardSpec {
  dimension: string;
  /** Ratio key used for the rating (and the peer metric, when peers are available). */
  metric: string;
  unit: string;
  /** Threshold for Strong. */
  strong: number;
  /** Threshold for OK. Below this is Weak. */
  ok: number;
  lowerIsBetter?: boolean;
}

/**
 * The six scorecard dimensions. Fixed thresholds follow the StrengthStrip rules of thumb
 * (current ratio, debt to equity) and simple cut-offs for the rest. Peer percentiles take
 * precedence when the analysis provides them.
 */
export const SCORECARD_SPECS: readonly ScorecardSpec[] = [
  { dimension: 'Profitability', metric: 'net_margin', unit: 'pct', strong: 15, ok: 5 },
  { dimension: 'Growth', metric: 'revenue_growth', unit: 'pct', strong: 10, ok: 0 },
  { dimension: 'Liquidity', metric: 'current_ratio', unit: 'x', strong: 1.5, ok: 1 },
  { dimension: 'Leverage', metric: 'debt_to_equity', unit: 'x', strong: 0.5, ok: 1.5, lowerIsBetter: true },
  { dimension: 'Efficiency', metric: 'asset_turnover', unit: 'x', strong: 1, ok: 0.5 },
  { dimension: 'Cash flow', metric: 'fcf_margin', unit: 'pct', strong: 10, ok: 0 },
];

export interface ScorecardRating {
  label: ScorecardLabel | null;
  basis: 'peers' | 'thresholds' | null;
}

const fromPercentile = (score: number): ScorecardLabel => {
  if (score >= 66) return 'Strong';
  if (score >= 33) return 'OK';
  return 'Weak';
};

/**
 * Rates one dimension.
 * - Negative debt to equity (negative equity) is always Weak, whatever the peers say.
 * - With a finite peer percentile, the rating is 66 / 33 on the percentile (inverted when lower is better).
 * - Otherwise the fixed thresholds apply.
 */
export function rateDimension(
  spec: ScorecardSpec,
  value: number | null,
  percentile?: number | null,
): ScorecardRating {
  if (value === null || !Number.isFinite(value)) return { label: null, basis: null };
  if (spec.lowerIsBetter && value < 0) return { label: 'Weak', basis: 'thresholds' };

  if (typeof percentile === 'number' && Number.isFinite(percentile)) {
    const p = Math.min(100, Math.max(0, percentile));
    const directed = spec.lowerIsBetter ? 100 - p : p;
    return { label: fromPercentile(directed), basis: 'peers' };
  }

  if (spec.lowerIsBetter) {
    if (value <= spec.strong) return { label: 'Strong', basis: 'thresholds' };
    if (value <= spec.ok) return { label: 'OK', basis: 'thresholds' };
    return { label: 'Weak', basis: 'thresholds' };
  }
  if (value >= spec.strong) return { label: 'Strong', basis: 'thresholds' };
  if (value >= spec.ok) return { label: 'OK', basis: 'thresholds' };
  return { label: 'Weak', basis: 'thresholds' };
}

const LABEL_STYLE: Record<ScorecardLabel, { tone: Tone; icon: React.ReactNode }> = {
  Strong: { tone: 'good', icon: <CheckCircle2 aria-hidden="true" className="h-4 w-4" /> },
  OK: { tone: 'neutral', icon: <MinusCircle aria-hidden="true" className="h-4 w-4" /> },
  Weak: { tone: 'bad', icon: <AlertTriangle aria-hidden="true" className="h-4 w-4" /> },
};

/**
 * Scorecard strip for the bottom line: six chips (profitability, growth, liquidity, leverage,
 * efficiency, cash flow), each with the value for the selected year and a Strong / OK / Weak
 * rating shown as icon plus text.
 */
export const ScorecardFigure: React.FC<{ fy: number; financials?: Financials; analysis?: AnalysisResponse | null }> = ({
  fy,
  financials,
  analysis,
}) => {
  if (!financials) return null;
  const items = SCORECARD_SPECS.map((spec) => {
    const value = ratioValue(financials, fy, spec.metric);
    const stat = analysis?.peers?.[spec.metric];
    const rating = rateDimension(spec, value, stat?.percentile ?? null);
    return { spec, value, rating };
  });
  if (!items.some((i) => i.value !== null)) return null;

  return (
    <FigureFrame
      title="Scorecard"
      caption="Source: SEC filings (XBRL) · computed ratios. Rated against peer percentiles when available, otherwise fixed thresholds."
    >
      <ul aria-label="Scorecard" className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        {items.map(({ spec, value, rating }) => {
          const style = rating.label ? LABEL_STYLE[rating.label] : null;
          const tone: Tone = style ? style.tone : 'neutral';
          return (
            <li
              key={spec.metric}
              data-testid={`scorecard-${spec.metric}`}
              className="min-w-0 rounded-xl border border-zinc-200 bg-zinc-50 p-3"
            >
              <p className="truncate text-xs font-medium text-zinc-600">{spec.dimension}</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-zinc-900">{formatValue(value, spec.unit)}</p>
              <span
                className={`mt-2 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${TONE_CHIP[tone]}`}
              >
                {style?.icon}
                {rating.label ?? 'Not rated'}
              </span>
              {rating.basis && (
                <p className="mt-1 text-[10px] text-zinc-500">{rating.basis === 'peers' ? 'vs peers' : 'vs thresholds'}</p>
              )}
            </li>
          );
        })}
      </ul>
    </FigureFrame>
  );
};

export default ScorecardFigure;
