import React from 'react';
import { RatioValueResponse } from '../api';

export interface RatioRow {
  key?: string;
  label?: string;
  value?: number | null;
  unit?: string;
  status?: string;
  inputs?: Record<string, number>;
  category?: string;
}

export interface RatioTableProps {
  ratios: Record<string, RatioValueResponse> | RatioRow[];
  title?: string;
  className?: string;
}

export const formatRatioKey = (key: string): string => {
  const customLabels: Record<string, string> = {
    gross_margin: 'Gross Margin',
    operating_margin: 'Operating Margin',
    net_margin: 'Net Margin',
    roa: 'Return on Assets',
    roe: 'Return on Equity',
    current_ratio: 'Current Ratio',
    quick_ratio: 'Quick Ratio',
    cash_ratio: 'Cash Ratio',
    debt_to_equity: 'Debt to Equity',
    liabilities_to_assets: 'Liabilities to Assets',
    interest_coverage: 'Interest Coverage',
    asset_turnover: 'Asset Turnover',
    inventory_turnover: 'Inventory Turnover',
    receivables_turnover: 'Receivables Turnover',
    dso: 'Days Sales Outstanding',
    operating_cash_flow_margin: 'Operating Cash Flow Margin',
    free_cash_flow: 'Free Cash Flow',
    fcf_margin: 'FCF Margin',
    cash_conversion: 'Cash Conversion',
    revenue_growth: 'Revenue Growth',
    net_income_growth: 'Net Income Growth',
  };

  if (customLabels[key]) {
    return customLabels[key];
  }

  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
};

export const formatRatioValue = (value?: number | null, unit?: string): string => {
  if (value === null || value === undefined || isNaN(value)) {
    return '—';
  }
  const u = (unit || '').toLowerCase();
  if (u === 'pct' || u === '%') {
    return `${value.toFixed(1)}%`;
  }
  if (u === 'x') {
    return `${value.toFixed(2)}x`;
  }
  if (u === 'days') {
    return `${value.toFixed(1)} days`;
  }
  if (u === 'usd' || u === '$') {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      maximumFractionDigits: 1,
    }).format(value);
  }
  return `${value.toFixed(2)} ${unit || ''}`.trim();
};

export const RatioTable: React.FC<RatioTableProps> = ({
  ratios,
  title = 'Financial Ratios',
  className = '',
}) => {
  // Normalize ratios into array
  const rows: RatioRow[] = !ratios
    ? []
    : Array.isArray(ratios)
    ? ratios
    : Object.entries(ratios).map(([key, val]) => ({
        key,
        label: formatRatioKey(key),
        value: val?.value,
        unit: val?.unit || '',
        status: val?.status || '',
        inputs: val?.inputs,
      }));

  return (
    <div className={`overflow-hidden rounded-2xl border border-zinc-200 bg-surface shadow-card ${className}`}>
      {title && (
        <div className="flex items-center justify-between border-b border-zinc-100 bg-gradient-to-r from-indigo-50/60 via-transparent to-transparent px-5 py-4 dark:from-indigo-950/30">
          <h3 className="text-base font-semibold tracking-tight text-zinc-900">{title}</h3>
          <span className="text-xs font-medium text-zinc-500">
            {rows.length} {rows.length === 1 ? 'ratio' : 'ratios'}
          </span>
        </div>
      )}

      {rows.length === 0 ? (
        <div className="p-6 text-center text-sm text-zinc-500">
          No ratios available for this period.
        </div>
      ) : (
        <div className="max-h-[28rem] overflow-auto">
          <table className="w-full text-left text-sm" role="table">
            <thead className="sticky top-0 z-10 bg-zinc-50 text-xs font-semibold uppercase tracking-wider text-zinc-500 shadow-[inset_0_-1px_0_0_rgb(228_228_231)]">
              <tr>
                <th scope="col" className="px-5 py-3">Ratio</th>
                <th scope="col" className="px-5 py-3 text-right">Value</th>
                <th scope="col" className="px-5 py-3">Unit</th>
                <th scope="col" className="px-5 py-3 text-center">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {rows.map((row, idx) => {
                const label = row.label || (row.key ? formatRatioKey(row.key) : `Ratio ${idx + 1}`);
                const isMissing = row.status === 'missing_input';
                const isUndefined = row.status === 'undefined';
                const isOk = row.status === 'ok';

                return (
                  <tr key={row.key || idx} className="even:bg-zinc-50/60 transition-colors hover:bg-indigo-50/50">
                    <td className="px-5 py-3 font-medium text-zinc-900">
                      <div>{label}</div>
                      {row.key && (
                        <span className="num text-xs text-zinc-500">{row.key}</span>
                      )}
                    </td>
                    <td className="px-5 py-3 num text-right font-medium text-zinc-900">
                      {isMissing || isUndefined ? '—' : formatRatioValue(row.value, row.unit)}
                    </td>
                    <td className="px-5 py-3 num text-xs text-zinc-500">
                      {row.unit}
                    </td>
                    <td className="px-5 py-3 text-center">
                      {isMissing && (
                        <span
                          data-testid="missing-input-badge"
                          className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800 ring-1 ring-inset ring-amber-200"
                        >
                          missing input
                        </span>
                      )}
                      {isUndefined && (
                        <span
                          data-testid="undefined-badge"
                          className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-zinc-100 text-zinc-600"
                        >
                          undefined
                        </span>
                      )}
                      {isOk && (
                        <span
                          data-testid="ok-badge"
                          className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800 ring-1 ring-inset ring-emerald-200"
                        >
                          ok
                        </span>
                      )}
                      {!isMissing && !isUndefined && !isOk && (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-zinc-100 text-zinc-700">
                          {row.status}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export default RatioTable;
