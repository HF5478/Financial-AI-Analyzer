import React from 'react';
import { ArrowDown, ArrowUp, Minus } from 'lucide-react';
import {
  TONE_CHIP,
  deltaInfo,
  factSeries,
  factValue,
  formatValue,
  fyLabel,
  hasAnyValue,
  ratioValue,
  recentYears,
  toneFor,
  type Direction,
  type Financials,
  type GoodWhen,
  type Tone,
} from './reportData';
import { FigureFrame } from './FigureFrame';
import { SeriesChart } from './SeriesChart';

export interface SummaryFiguresProps {
  fy: number;
  financials?: Financials;
}

interface KpiSpec {
  key: string;
  label: string;
  unit: string;
  goodWhen: GoodWhen;
  read: (f: Financials, year: number) => number | null;
}

const KPI_SPECS: readonly KpiSpec[] = [
  { key: 'revenue', label: 'Revenue', unit: 'usd', goodWhen: 'higher', read: (f, y) => factValue(f, y, 'revenue') },
  { key: 'net_income', label: 'Net income', unit: 'usd', goodWhen: 'higher', read: (f, y) => factValue(f, y, 'net_income') },
  { key: 'gross_margin', label: 'Gross margin', unit: 'pct', goodWhen: 'higher', read: (f, y) => ratioValue(f, y, 'gross_margin') },
  { key: 'current_ratio', label: 'Current ratio', unit: 'x', goodWhen: 'higher', read: (f, y) => ratioValue(f, y, 'current_ratio') },
];

const DIRECTION_ICON: Record<Direction, React.ReactNode> = {
  up: <ArrowUp aria-hidden="true" className="h-3 w-3" />,
  down: <ArrowDown aria-hidden="true" className="h-3 w-3" />,
  flat: <Minus aria-hidden="true" className="h-3 w-3" />,
};

/**
 * Summary figures: four headline KPI tiles for the selected year with a year-over-year chip,
 * and a revenue and net income bar chart across the trailing years.
 */
export const SummaryFigures: React.FC<SummaryFiguresProps> = ({ fy, financials }) => {
  if (!financials) return null;

  const tiles = KPI_SPECS.map((spec) => ({
    spec,
    cur: spec.read(financials, fy),
    prev: spec.read(financials, fy - 1),
  }));
  if (!tiles.some((t) => t.cur !== null)) return null;

  const years = recentYears(financials, fy);
  const revenue = factSeries(financials, years, 'revenue');
  const netIncome = factSeries(financials, years, 'net_income');

  return (
    <>
      <FigureFrame title={`Headline KPIs, ${fyLabel(fy)}`}>
        <ul aria-label={`Headline KPIs, ${fyLabel(fy)}`} className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {tiles.map(({ spec, cur, prev }) => {
            const delta = deltaInfo(cur, prev, spec.unit);
            const tone: Tone = delta ? toneFor(delta.direction, spec.goodWhen) : 'neutral';
            return (
              <li
                key={spec.key}
                data-testid="kpi-tile"
                className="min-w-0 rounded-xl border border-zinc-200 bg-zinc-50 p-3"
              >
                <p className="truncate text-xs font-medium text-zinc-600">{spec.label}</p>
                <p className="mt-1 text-xl font-semibold tabular-nums text-zinc-900">{formatValue(cur, spec.unit)}</p>
                {delta ? (
                  <span
                    className={`mt-2 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums ring-1 ring-inset ${TONE_CHIP[tone]}`}
                  >
                    {DIRECTION_ICON[delta.direction]}
                    {delta.text}
                  </span>
                ) : (
                  <span className="mt-2 block text-[11px] text-zinc-500">No prior year</span>
                )}
              </li>
            );
          })}
        </ul>
      </FigureFrame>

      {(hasAnyValue(revenue) || hasAnyValue(netIncome)) && (
        <FigureFrame title="Revenue and net income by year">
          <SeriesChart
            kind="bar"
            years={years}
            unit="usd"
            caption="Revenue and net income by fiscal year"
            series={[
              { key: 'revenue', label: 'Revenue', values: revenue },
              { key: 'net_income', label: 'Net income', values: netIncome },
            ]}
          />
        </FigureFrame>
      )}
    </>
  );
};

export default SummaryFigures;
