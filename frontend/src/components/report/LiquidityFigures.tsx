import React from 'react';
import { FigureFrame } from './FigureFrame';
import { ReportTable, type ReportTableRow } from './ReportTable';
import { SeriesChart, type SeriesSpec } from './SeriesChart';
import { anyRatioValue, hasAnyValue, ratioSeries, recentYears, type Financials } from './reportData';

export interface LiquidityFiguresProps {
  fy: number;
  financials?: Financials;
}

/**
 * Liquidity figures: grouped bars of current, quick and cash ratio by year, and a table
 * with the same ratios plus days sales outstanding (DSO, lower is better).
 */
export const LiquidityFigures: React.FC<LiquidityFiguresProps> = ({ fy, financials }) => {
  if (!financials) return null;
  const years = recentYears(financials, fy);
  if (years.length === 0 || !anyRatioValue(financials, years, ['current_ratio', 'quick_ratio', 'cash_ratio', 'dso'])) {
    return null;
  }

  const ratioSpecs: Array<{ key: string; label: string }> = [
    { key: 'current_ratio', label: 'Current ratio' },
    { key: 'quick_ratio', label: 'Quick ratio' },
    { key: 'cash_ratio', label: 'Cash ratio' },
  ];
  const series: SeriesSpec[] = ratioSpecs.map((s) => ({
    key: s.key,
    label: s.label,
    values: ratioSeries(financials, years, s.key),
  }));

  const rows: ReportTableRow[] = [
    ...ratioSpecs.map((s): ReportTableRow => ({
      key: s.key,
      label: s.label,
      unit: 'x',
      values: ratioSeries(financials, years, s.key),
      goodWhen: 'higher',
    })),
    {
      key: 'dso',
      label: 'Days sales outstanding',
      unit: 'days',
      values: ratioSeries(financials, years, 'dso'),
      goodWhen: 'lower',
    },
  ];

  const chartHasData = series.some((s) => hasAnyValue(s.values));

  return (
    <>
      {chartHasData && (
        <FigureFrame title="Liquidity ratios by year">
          <SeriesChart
            kind="bar"
            years={years}
            series={series}
            unit="x"
            caption="Current, quick and cash ratio by fiscal year"
          />
        </FigureFrame>
      )}
      <FigureFrame title="Liquidity and DSO by year">
        <ReportTable caption="Liquidity ratios and days sales outstanding by fiscal year" years={years} rows={rows} />
      </FigureFrame>
    </>
  );
};

export default LiquidityFigures;
