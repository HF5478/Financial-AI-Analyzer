import React, { useState } from 'react';
import { PeerStat } from '../api';
import {
  Users,
  RefreshCw,
  AlertCircle,
  BarChart2,
} from 'lucide-react';

export interface PeerBenchmarkingProps {
  peers?: Record<string, PeerStat>;
  loading?: boolean;
  error?: string | null;
  fy?: number;
  ticker?: string;
  className?: string;
}

interface RatioMeta {
  label: string;
  unit: string;
  category: string;
  description: string;
}

export const RATIO_METADATA: Record<string, RatioMeta> = {
  gross_margin: {
    label: 'Gross Margin',
    unit: 'pct',
    category: 'Profitability',
    description: 'Gross profit as a percentage of total revenue.',
  },
  operating_margin: {
    label: 'Operating Margin',
    unit: 'pct',
    category: 'Profitability',
    description: 'Operating income (EBIT) relative to revenue.',
  },
  net_margin: {
    label: 'Net Margin',
    unit: 'pct',
    category: 'Profitability',
    description: 'Bottom-line net income relative to revenue.',
  },
  roa: {
    label: 'Return on Assets (ROA)',
    unit: 'pct',
    category: 'Profitability',
    description: 'Net income generated per dollar of total assets.',
  },
  roe: {
    label: 'Return on Equity (ROE)',
    unit: 'pct',
    category: 'Profitability',
    description: 'Net income generated per dollar of stockholders equity.',
  },
  current_ratio: {
    label: 'Current Ratio',
    unit: 'x',
    category: 'Liquidity',
    description: 'Current assets divided by current liabilities.',
  },
  quick_ratio: {
    label: 'Quick Ratio',
    unit: 'x',
    category: 'Liquidity',
    description: 'Liquid assets (cash + marketable securities + receivables) over current liabilities.',
  },
  cash_ratio: {
    label: 'Cash Ratio',
    unit: 'x',
    category: 'Liquidity',
    description: 'Cash reserves relative to current liabilities.',
  },
  debt_to_equity: {
    label: 'Debt to Equity',
    unit: 'x',
    category: 'Solvency',
    description: 'Total long-term and short-term debt divided by stockholders equity.',
  },
  liabilities_to_assets: {
    label: 'Liabilities to Assets',
    unit: 'x',
    category: 'Solvency',
    description: 'Total obligations relative to total asset base.',
  },
  interest_coverage: {
    label: 'Interest Coverage',
    unit: 'x',
    category: 'Solvency',
    description: 'Operating income divided by interest expense.',
  },
  asset_turnover: {
    label: 'Asset Turnover',
    unit: 'x',
    category: 'Efficiency',
    description: 'Revenue generated per dollar of average total assets.',
  },
  inventory_turnover: {
    label: 'Inventory Turnover',
    unit: 'x',
    category: 'Efficiency',
    description: 'Cost of goods sold divided by inventory.',
  },
  receivables_turnover: {
    label: 'Receivables Turnover',
    unit: 'x',
    category: 'Efficiency',
    description: 'Revenue divided by accounts receivable.',
  },
  dso: {
    label: 'Days Sales Outstanding (DSO)',
    unit: 'days',
    category: 'Efficiency',
    description: 'Average collection period for receivables.',
  },
  operating_cash_flow_margin: {
    label: 'Operating Cash Flow Margin',
    unit: 'pct',
    category: 'Cash Flow',
    description: 'Cash from operations divided by total revenue.',
  },
  free_cash_flow: {
    label: 'Free Cash Flow',
    unit: 'USD',
    category: 'Cash Flow',
    description: 'Operating cash flow minus capital expenditures.',
  },
  fcf_margin: {
    label: 'FCF Margin',
    unit: 'pct',
    category: 'Cash Flow',
    description: 'Free cash flow as a proportion of total revenue.',
  },
  cash_conversion: {
    label: 'Cash Conversion Ratio',
    unit: 'x',
    category: 'Cash Flow',
    description: 'Operating cash flow divided by net income.',
  },
  revenue_growth: {
    label: 'Revenue Growth',
    unit: 'pct',
    category: 'Growth',
    description: 'Year-over-year revenue growth rate.',
  },
  net_income_growth: {
    label: 'Net Income Growth',
    unit: 'pct',
    category: 'Growth',
    description: 'Year-over-year net income expansion rate.',
  },
};

export const formatValueWithUnit = (val: number | null | undefined, unit: string): string => {
  if (val === null || val === undefined || isNaN(val)) {
    return '—';
  }
  const u = (unit || '').toLowerCase();
  if (u === 'pct' || u === '%') {
    return `${val.toFixed(1)}%`;
  }
  if (u === 'x') {
    return `${val.toFixed(2)}x`;
  }
  if (u === 'days') {
    return `${val.toFixed(1)} days`;
  }
  if (u === 'usd' || u === '$') {
    const absVal = Math.abs(val);
    const sign = val < 0 ? '−$' : '$';
    if (absVal >= 1e12) return `${sign}${(absVal / 1e12).toFixed(1)}T`;
    if (absVal >= 1e9) return `${sign}${(absVal / 1e9).toFixed(1)}B`;
    if (absVal >= 1e6) return `${sign}${(absVal / 1e6).toFixed(1)}M`;
    if (absVal >= 1e3) return `${sign}${(absVal / 1e3).toFixed(1)}K`;
    return `${sign}${absVal.toFixed(1)}`;
  }
  return val.toFixed(2);
};

export const PeerBenchmarking: React.FC<PeerBenchmarkingProps> = ({
  peers,
  loading = false,
  error = null,
  fy,
  ticker,
  className = '',
}) => {
  const [selectedCategory, setSelectedCategory] = useState<string>('all');
  const [searchTerm, setSearchTerm] = useState<string>('');

  if (loading) {
    return (
      <div
        data-testid="peers-loading"
        className="p-12 text-center bg-surface rounded-2xl border border-zinc-200 shadow-card"
      >
        <RefreshCw className="w-8 h-8 animate-spin motion-reduce:animate-none text-indigo-600 mx-auto mb-3" />
        <p className="text-sm font-semibold text-zinc-800">Calculating Peer Benchmarking &amp; Percentiles...</p>
        <p className="text-xs text-zinc-500 mt-1">Cross-referencing industry cohort SIC group and distributions</p>
      </div>
    );
  }

  if (error) {
    return (
      <div
        data-testid="peers-error"
        className="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-700 text-sm"
      >
        <div className="flex items-center gap-2 font-semibold">
          <AlertCircle className="w-5 h-5 text-rose-600" />
          <span>Failed to Load Peer Benchmarking</span>
        </div>
        <p className="mt-1">{error}</p>
      </div>
    );
  }

  const peerKeys = peers ? Object.keys(peers) : [];
  if (!peers || peerKeys.length === 0) {
    return (
      <div
        data-testid="peers-empty"
        className="bg-surface rounded-2xl border border-zinc-200 shadow-card p-12 text-center"
      >
        <Users className="w-12 h-12 text-zinc-500 mx-auto mb-3" />
        <h3 className="text-lg font-semibold text-zinc-900">No Peer Benchmarking Available</h3>
        <p className="text-sm text-zinc-500 max-w-md mx-auto mt-2">
          No peer benchmarking or cohort percentile data was found for this company and period.
        </p>
      </div>
    );
  }

  // Derive categories
  const categories = ['all', ...Array.from(new Set(
    peerKeys.map((k) => RATIO_METADATA[k]?.category || 'Other')
  ))];

  // Filter keys
  const filteredKeys = peerKeys.filter((key) => {
    const meta = RATIO_METADATA[key] || {
      label: key.replace(/_/g, ' '),
      unit: '',
      category: 'Other',
      description: '',
    };
    const matchesCat = selectedCategory === 'all' || meta.category.toLowerCase() === selectedCategory.toLowerCase();
    const matchesSearch = !searchTerm || meta.label.toLowerCase().includes(searchTerm.toLowerCase()) || key.toLowerCase().includes(searchTerm.toLowerCase());
    return matchesCat && matchesSearch;
  });

  const getPercentileColor = (pct: number | null) => {
    if (pct === null || isNaN(pct)) return { bg: 'bg-zinc-200', text: 'text-zinc-500', bar: 'bg-zinc-400' };
    if (pct >= 75) return { bg: 'bg-emerald-50 text-emerald-800 border-emerald-200', text: 'text-emerald-700', bar: 'bg-gradient-to-r from-emerald-400 to-teal-500' };
    if (pct >= 50) return { bg: 'bg-indigo-50 text-indigo-800 border-indigo-200', text: 'text-indigo-700', bar: 'bg-gradient-to-r from-indigo-400 to-violet-500' };
    if (pct >= 25) return { bg: 'bg-amber-50 text-amber-800 border-amber-200', text: 'text-amber-700', bar: 'bg-gradient-to-r from-amber-300 to-orange-400' };
    return { bg: 'bg-rose-50 text-rose-800 border-rose-200', text: 'text-rose-700', bar: 'bg-gradient-to-r from-rose-400 to-red-500' };
  };

  const getPercentileTier = (pct: number | null) => {
    if (pct === null || isNaN(pct)) return 'N/A';
    if (pct >= 75) return 'Top Quartile (≥ 75th)';
    if (pct >= 50) return 'Above Median (50–74th)';
    if (pct >= 25) return 'Below Median (25–49th)';
    return 'Bottom Quartile (< 25th)';
  };

  return (
    <div className={`space-y-6 ${className}`}>
      {/* Header Banner */}
      <div className="bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Users className="w-5 h-5 text-indigo-600" />
              <h2 className="text-lg font-semibold text-zinc-900">
                Industry Peer Benchmarking {fy ? `(FY ${fy})` : ''}
              </h2>
            </div>
            <p className="text-sm text-zinc-500 mt-1">
              Cross-sectional percentile ranking and median comparisons across peer companies sharing the same SIC industry group.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-50 border border-indigo-100 text-indigo-700 text-xs font-semibold">
              <BarChart2 className="w-3.5 h-3.5" />
              {peerKeys.length} Ratios Benchmarked
            </span>
          </div>
        </div>

        {/* Filters */}
        <div className="mt-6 flex flex-col sm:flex-row gap-3 pt-4 border-t border-zinc-100">
          <div className="flex items-center gap-1.5 overflow-x-auto pb-1 sm:pb-0">
            {categories.map((cat) => (
              <button
                key={cat}
                onClick={() => setSelectedCategory(cat)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-1 ${
                  selectedCategory.toLowerCase() === cat.toLowerCase()
                    ? 'bg-gradient-to-r from-indigo-600 to-violet-600 text-white font-semibold shadow-sm'
                    : 'bg-zinc-100 text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
          <div className="sm:ml-auto">
            <input
              type="text"
              placeholder="Search ratios..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="text-xs px-3 py-1.5 border border-zinc-200 rounded-lg bg-surface focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/30 w-full sm:w-48 transition-shadow"
            />
          </div>
        </div>
      </div>

      {/* Benchmarking Table */}
      <div className="bg-surface rounded-2xl border border-zinc-200 shadow-card overflow-hidden">
        <div className="max-h-[34rem] overflow-auto">
          <table
            data-testid="peer-benchmarking-table"
            className="w-full text-left border-collapse"
          >
            <thead className="sticky top-0 z-10 bg-zinc-50 shadow-[inset_0_-1px_0_0_rgb(228_228_231)]">
              <tr className="text-xs font-semibold text-zinc-600 uppercase tracking-wider">
                <th className="py-3.5 px-4">Financial Ratio</th>
                <th className="py-3.5 px-4 text-right">
                  {ticker ? `${ticker.toUpperCase()} Value` : 'Company Value'}
                </th>
                <th className="py-3.5 px-4 text-right">Peer Median</th>
                <th className="py-3.5 px-4 w-72">Percentile Rank (0–100%)</th>
                <th className="py-3.5 px-4 text-center">Cohort (n)</th>
                <th className="py-3.5 px-4 text-right">Position</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 text-sm">
              {filteredKeys.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-zinc-500 text-sm">
                    No ratios match the selected filter.
                  </td>
                </tr>
              ) : (
                filteredKeys.map((key) => {
                  const stat = peers[key];
                  const meta = RATIO_METADATA[key] || {
                    label: key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
                    unit: '',
                    category: 'Other',
                    description: '',
                  };
                  const colors = getPercentileColor(stat.percentile);
                  const tier = getPercentileTier(stat.percentile);
                  const pctVal = stat.percentile !== null && !isNaN(stat.percentile) ? stat.percentile : null;

                  return (
                    <tr
                      key={key}
                      data-testid={`peer-stat-${key}`}
                      className="even:bg-zinc-50/60 hover:bg-indigo-50/50 transition-colors"
                    >
                      {/* Ratio Name & Category */}
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-zinc-900">{meta.label}</div>
                        <div className="text-xs text-zinc-500 flex items-center gap-2 mt-0.5">
                          <span className="inline-block px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 font-medium text-[10px] uppercase tracking-wide">
                            {meta.category}
                          </span>
                          {meta.description && (
                            <span className="truncate max-w-xs">{meta.description}</span>
                          )}
                        </div>
                      </td>

                      {/* Target Company Value */}
                      <td className="py-3.5 px-4 text-right font-semibold text-zinc-900">
                        {formatValueWithUnit(stat.value, meta.unit)}
                      </td>

                      {/* Peer Median */}
                      <td className="py-3.5 px-4 text-right text-zinc-700">
                        {formatValueWithUnit(stat.peer_median, meta.unit)}
                      </td>

                      {/* Percentile Progress Bar */}
                      <td className="py-3.5 px-4">
                        <div className="space-y-1.5">
                          <div className="flex items-center justify-between text-xs font-semibold">
                            <span className={colors.text}>
                              {pctVal !== null ? `${pctVal.toFixed(1)}th percentile` : 'N/A'}
                            </span>
                            <span className="text-zinc-500 font-normal text-[11px]">
                              Median = 50%
                            </span>
                          </div>
                          {/* Progress Bar Container */}
                          <div
                            data-testid={`percentile-bar-${key}`}
                            className="relative w-full h-2.5 bg-zinc-100 rounded-full overflow-hidden"
                          >
                            {/* Median tick line */}
                            <div className="absolute top-0 bottom-0 left-1/2 w-0.5 bg-zinc-300 z-10" />
                            {/* Filled Bar */}
                            {pctVal !== null && (
                              <div
                                data-testid={`percentile-fill-${key}`}
                                className={`h-full rounded-full transition-[width] duration-500 ease-out motion-reduce:transition-none ${colors.bar}`}
                                style={{ width: `${Math.min(100, Math.max(0, pctVal))}%` }}
                              />
                            )}
                          </div>
                        </div>
                      </td>

                      {/* Cohort Size n */}
                      <td className="py-3.5 px-4 text-center">
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-zinc-100 text-zinc-700">
                          n = {stat.n}
                        </span>
                      </td>

                      {/* Position / Tier Badge */}
                      <td className="py-3.5 px-4 text-right">
                        <span
                          className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium border ${colors.bg}`}
                        >
                          {tier}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export default PeerBenchmarking;
