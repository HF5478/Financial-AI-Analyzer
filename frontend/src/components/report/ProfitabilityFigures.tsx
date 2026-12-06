import React from 'react';
import { MarginLadder } from '../overview/MarginLadder';
import { FigureFrame } from './FigureFrame';
import { ReportTable, type ReportTableRow } from './ReportTable';
import { anyRatioValue, ratioSeries, recentYears, type Financials } from './reportData';

export interface ProfitabilityFiguresProps {
  fy: number;
  financials?: Financials;
}

export const PROFITABILITY_RATIO_KEYS = ['gross_margin', 'operating_margin', 'net_margin', 'roa', 'roe'] as const;

/**
 * Profitability figures: the existing MarginLadder (gross, operating and net margin lines)
 * followed by a table of margins plus ROA and ROE for the trailing years.
 */
export const ProfitabilityFigures: React.FC<ProfitabilityFiguresProps> = ({ fy, financials }) => {
  if (!financials) return null;
  const years = recentYears(financials, fy);
  if (years.length === 0 || !anyRatioValue(financials, years, PROFITABILITY_RATIO_KEYS)) return null;

  const rows: ReportTableRow[] = [
    { key: 'gross_margin', label: 'Gross margin', unit: 'pct', values: ratioSeries(financials, years, 'gross_margin'), goodWhen: 'higher' },
    { key: 'operating_margin', label: 'Operating margin', unit: 'pct', values: ratioSeries(financials, years, 'operating_margin'), goodWhen: 'higher' },
    { key: 'net_margin', label: 'Net margin', unit: 'pct', values: ratioSeries(financials, years, 'net_margin'), goodWhen: 'higher' },
    { key: 'roa', label: 'Return on assets', unit: 'pct', values: ratioSeries(financials, years, 'roa'), goodWhen: 'higher' },
    { key: 'roe', label: 'Return on equity', unit: 'pct', values: ratioSeries(financials, years, 'roe'), goodWhen: 'higher' },
  ];

  return (
    <>
      <FigureFrame title="Margin ladder" bare>
        <MarginLadder fiscalYears={years} ratios={financials.ratios} />
      </FigureFrame>
      <FigureFrame title="Profitability by year">
        <ReportTable caption="Profitability by year" years={years} rows={rows} />
      </FigureFrame>
    </>
  );
};

export default ProfitabilityFigures;
