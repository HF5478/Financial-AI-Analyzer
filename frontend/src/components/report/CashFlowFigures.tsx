import React from 'react';
import { FigureFrame } from './FigureFrame';
import { ReportTable, type ReportTableRow } from './ReportTable';
import { SeriesChart } from './SeriesChart';
import {
  anyRatioValue,
  factSeries,
  hasAnyValue,
  ratioSeries,
  recentYears,
  type Financials,
} from './reportData';

export interface CashFlowFiguresProps {
  fy: number;
  financials?: Financials;
}

/**
 * Cash flow figures. Bars compare operating cash flow (statement fact) with free cash flow
 * (ratio, USD). When no operating cash flow fact exists, the chart falls back to the
 * operating and free cash flow margins as lines (percent).
 */
export const CashFlowFigures: React.FC<CashFlowFiguresProps> = ({ fy, financials }) => {
  if (!financials) return null;
  const years = recentYears(financials, fy);
  const keys = ['free_cash_flow', 'operating_cash_flow_margin', 'fcf_margin', 'cash_conversion'];
  const ocf = factSeries(financials, years, 'operating_cash_flow');
  if (years.length === 0 || (!hasAnyValue(ocf) && !anyRatioValue(financials, years, keys))) return null;

  const fcf = ratioSeries(financials, years, 'free_cash_flow');
  const ocfMargin = ratioSeries(financials, years, 'operating_cash_flow_margin');
  const fcfMargin = ratioSeries(financials, years, 'fcf_margin');

  const rows: ReportTableRow[] = [
    { key: 'operating_cash_flow', label: 'Operating cash flow', unit: 'usd', values: ocf, goodWhen: 'higher' },
    { key: 'free_cash_flow', label: 'Free cash flow', unit: 'usd', values: fcf, goodWhen: 'higher' },
    { key: 'operating_cash_flow_margin', label: 'Operating cash flow margin', unit: 'pct', values: ocfMargin, goodWhen: 'higher' },
    { key: 'fcf_margin', label: 'Free cash flow margin', unit: 'pct', values: fcfMargin, goodWhen: 'higher' },
    { key: 'cash_conversion', label: 'Cash conversion', unit: 'x', values: ratioSeries(financials, years, 'cash_conversion'), goodWhen: 'higher' },
  ];

  // Dollar bars need the operating cash flow fact; without it, plot the margins instead.
  const useDollars = hasAnyValue(ocf);
  const useMargins = !useDollars && (hasAnyValue(ocfMargin) || hasAnyValue(fcfMargin));

  return (
    <>
      {useDollars && (
        <FigureFrame title="Operating and free cash flow by year">
          <SeriesChart
            kind="bar"
            years={years}
            unit="usd"
            caption="Operating cash flow and free cash flow by fiscal year"
            series={[
              { key: 'operating_cash_flow', label: 'Operating cash flow', values: ocf },
              { key: 'free_cash_flow', label: 'Free cash flow', values: fcf },
            ]}
          />
        </FigureFrame>
      )}
      {useMargins && (
        <FigureFrame title="Cash flow margins by year">
          <SeriesChart
            kind="line"
            years={years}
            unit="pct"
            caption="Operating and free cash flow margin by fiscal year"
            series={[
              { key: 'operating_cash_flow_margin', label: 'Operating cash flow margin', values: ocfMargin },
              { key: 'fcf_margin', label: 'Free cash flow margin', values: fcfMargin },
            ]}
          />
        </FigureFrame>
      )}
      <FigureFrame title="Cash flow by year">
        <ReportTable caption="Cash flow, free cash flow and cash conversion by fiscal year" years={years} rows={rows} />
      </FigureFrame>
    </>
  );
};

export default CashFlowFigures;
