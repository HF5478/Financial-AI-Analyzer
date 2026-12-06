import React from 'react';
import { FigureFrame } from './FigureFrame';
import { ReportTable, type ReportTableRow } from './ReportTable';
import { anyRatioValue, ratioSeries, recentYears, type Financials } from './reportData';

export interface EfficiencyFiguresProps {
  fy: number;
  financials?: Financials;
}

/**
 * Operating efficiency: asset, inventory and receivables turnover plus DSO by year.
 * Each row carries sparkline-style mini bars so the trend reads at a glance; the exact
 * numbers are in the cells.
 */
export const EfficiencyFigures: React.FC<EfficiencyFiguresProps> = ({ fy, financials }) => {
  if (!financials) return null;
  const years = recentYears(financials, fy);
  const keys = ['asset_turnover', 'inventory_turnover', 'receivables_turnover', 'dso'];
  if (years.length === 0 || !anyRatioValue(financials, years, keys)) return null;

  const rows: ReportTableRow[] = [
    { key: 'asset_turnover', label: 'Asset turnover', unit: 'x', values: ratioSeries(financials, years, 'asset_turnover'), goodWhen: 'higher' },
    { key: 'inventory_turnover', label: 'Inventory turnover', unit: 'x', values: ratioSeries(financials, years, 'inventory_turnover'), goodWhen: 'higher' },
    { key: 'receivables_turnover', label: 'Receivables turnover', unit: 'x', values: ratioSeries(financials, years, 'receivables_turnover'), goodWhen: 'higher' },
    { key: 'dso', label: 'Days sales outstanding', unit: 'days', values: ratioSeries(financials, years, 'dso'), goodWhen: 'lower' },
  ];

  return (
    <FigureFrame title="Turnover and DSO by year">
      <ReportTable
        caption="Asset, inventory and receivables turnover and days sales outstanding by fiscal year"
        years={years}
        rows={rows}
        showBars
      />
    </FigureFrame>
  );
};

export default EfficiencyFigures;
