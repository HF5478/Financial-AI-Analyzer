import React from 'react';
import { FigureFrame } from './FigureFrame';
import { ReportTable, type ReportTableRow } from './ReportTable';
import { SeriesChart } from './SeriesChart';
import { anyRatioValue, hasAnyValue, ratioSeries, recentYears, type Financials } from './reportData';

export interface LeverageFiguresProps {
  fy: number;
  financials?: Financials;
}

/**
 * Solvency figures: debt to equity (multiple) and liabilities to assets (percent) as line charts.
 * The two units are plotted on separate axes (side by side) rather than one shared axis.
 * A table adds interest coverage, where higher is better.
 */
export const LeverageFigures: React.FC<LeverageFiguresProps> = ({ fy, financials }) => {
  if (!financials) return null;
  const years = recentYears(financials, fy);
  const keys = ['debt_to_equity', 'liabilities_to_assets', 'interest_coverage'];
  if (years.length === 0 || !anyRatioValue(financials, years, keys)) return null;

  const debtToEquity = ratioSeries(financials, years, 'debt_to_equity');
  const liabilitiesToAssets = ratioSeries(financials, years, 'liabilities_to_assets');
  const interestCoverage = ratioSeries(financials, years, 'interest_coverage');

  const rows: ReportTableRow[] = [
    { key: 'debt_to_equity', label: 'Debt to equity', unit: 'x', values: debtToEquity, goodWhen: 'lower' },
    { key: 'liabilities_to_assets', label: 'Liabilities to assets', unit: 'pct', values: liabilitiesToAssets, goodWhen: 'lower' },
    { key: 'interest_coverage', label: 'Interest coverage', unit: 'x', values: interestCoverage, goodWhen: 'higher' },
  ];

  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2">
        {hasAnyValue(debtToEquity) && (
          <FigureFrame title="Debt to equity by year">
            <SeriesChart
              kind="line"
              years={years}
              unit="x"
              caption="Debt to equity by fiscal year"
              series={[{ key: 'debt_to_equity', label: 'Debt to equity', values: debtToEquity }]}
            />
          </FigureFrame>
        )}
        {hasAnyValue(liabilitiesToAssets) && (
          <FigureFrame title="Liabilities to assets by year">
            <SeriesChart
              kind="line"
              years={years}
              unit="pct"
              caption="Liabilities to assets by fiscal year"
              series={[{ key: 'liabilities_to_assets', label: 'Liabilities to assets', values: liabilitiesToAssets }]}
            />
          </FigureFrame>
        )}
      </div>
      <FigureFrame title="Capital structure and coverage by year">
        <ReportTable caption="Debt, liabilities and interest coverage by fiscal year" years={years} rows={rows} />
      </FigureFrame>
    </>
  );
};

export default LeverageFigures;
