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
    <div className={`bg-white rounded-lg border border-gray-200 shadow-sm overflow-hidden ${className}`}>
      {title && (
        <div className="px-5 py-4 border-b border-gray-100 flex items-center justify-between">
          <h3 className="font-semibold text-gray-900 text-base">{title}</h3>
          <span className="text-xs text-gray-500 font-medium">
            {rows.length} {rows.length === 1 ? 'ratio' : 'ratios'}
          </span>
        </div>
      )}

      {rows.length === 0 ? (
        <div className="p-6 text-center text-sm text-gray-500">
          No ratios available for this period.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" role="table">
            <thead className="bg-gray-50 text-xs font-semibold text-gray-600 uppercase tracking-wider border-b border-gray-200">
              <tr>
                <th scope="col" className="px-5 py-3">Ratio</th>
                <th scope="col" className="px-5 py-3 text-right">Value</th>
                <th scope="col" className="px-5 py-3">Unit</th>
                <th scope="col" className="px-5 py-3 text-center">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {rows.map((row, idx) => {
                const label = row.label || (row.key ? formatRatioKey(row.key) : `Ratio ${idx + 1}`);
                const isMissing = row.status === 'missing_input';
                const isUndefined = row.status === 'undefined';
                const isOk = row.status === 'ok';

                return (
                  <tr key={row.key || idx} className="hover:bg-gray-50/75 transition-colors">
                    <td className="px-5 py-3 font-medium text-gray-900">
                      <div>{label}</div>
                      {row.key && (
                        <span className="text-xs text-gray-400 font-mono">{row.key}</span>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right font-mono font-medium text-gray-800">
                      {isMissing || isUndefined ? '—' : formatRatioValue(row.value, row.unit)}
                    </td>
                    <td className="px-5 py-3 text-xs text-gray-500 font-mono">
                      {row.unit}
                    </td>
                    <td className="px-5 py-3 text-center">
                      {isMissing && (
                        <span
                          data-testid="missing-input-badge"
                          className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800"
                        >
                          missing input
                        </span>
                      )}
                      {isUndefined && (
                        <span
                          data-testid="undefined-badge"
                          className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-600"
                        >
                          undefined
                        </span>
                      )}
                      {isOk && (
                        <span
                          data-testid="ok-badge"
                          className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800"
                        >
                          ok
                        </span>
                      )}
                      {!isMissing && !isUndefined && !isOk && (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-700">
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
