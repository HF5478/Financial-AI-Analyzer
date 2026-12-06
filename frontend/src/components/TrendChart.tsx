import React, { useState } from 'react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { FactValueResponse, RatioValueResponse } from '../api';

interface TrendChartProps {
  fiscalYears: number[];
  facts: Record<number, Record<string, FactValueResponse>>;
  ratios: Record<number, Record<string, RatioValueResponse>>;
  className?: string;
}

export const TrendChart: React.FC<TrendChartProps> = ({
  fiscalYears,
  facts,
  ratios,
  className = '',
}) => {
  const [chartMode, setChartMode] = useState<'combined' | 'margins'>('combined');

  const sortedYears = [...fiscalYears].sort((a, b) => a - b);

  const data = sortedYears.map((fy) => {
    const fyFacts = facts[fy] || {};
    const fyRatios = ratios[fy] || {};

    const rev = fyFacts['revenue']?.value ?? null;
    const ni = fyFacts['net_income']?.value ?? null;
    const opInc = fyFacts['operating_income']?.value ?? null;

    const gm = fyRatios['gross_margin']?.status === 'ok' ? fyRatios['gross_margin']?.value : null;
    const om = fyRatios['operating_margin']?.status === 'ok' ? fyRatios['operating_margin']?.value : null;
    const nm = fyRatios['net_margin']?.status === 'ok' ? fyRatios['net_margin']?.value : null;

    return {
      year: `FY${fy}`,
      fy,
      // Converted to billions for cleaner chart scales
      revenue: rev !== null ? +(rev / 1e9).toFixed(2) : null,
      netIncome: ni !== null ? +(ni / 1e9).toFixed(2) : null,
      operatingIncome: opInc !== null ? +(opInc / 1e9).toFixed(2) : null,
      grossMargin: gm !== null ? +gm.toFixed(1) : null,
      operatingMargin: om !== null ? +om.toFixed(1) : null,
      netMargin: nm !== null ? +nm.toFixed(1) : null,
    };
  });

  if (sortedYears.length === 0) {
    return (
      <div className={`bg-surface p-6 rounded-lg border border-zinc-200 text-center text-zinc-500 text-sm ${className}`}>
        No historical financial trend data available.
      </div>
    );
  }

  return (
    <div className={`rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 sm:p-6 transition-shadow duration-200 hover:shadow-pop ${className}`}>
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 mb-6">
        <div>
          <h3 className="font-semibold text-zinc-900 text-base">Multi-Year Financial Trends</h3>
          <p className="text-xs text-zinc-500">Historical performance across {sortedYears.length} fiscal years</p>
        </div>

        <div className="flex rounded-md shadow-card border border-zinc-200 p-0.5 bg-zinc-50 text-xs font-medium">
          <button
            type="button"
            onClick={() => setChartMode('combined')}
            className={`rounded-md px-2.5 py-1 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
              chartMode === 'combined'
                ? 'bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm font-semibold'
                : 'text-zinc-600 hover:text-zinc-900'
            }`}
          >
            Revenue & Margins
          </button>
          <button
            type="button"
            onClick={() => setChartMode('margins')}
            className={`rounded-md px-2.5 py-1 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
              chartMode === 'margins'
                ? 'bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm font-semibold'
                : 'text-zinc-600 hover:text-zinc-900'
            }`}
          >
            Margins Only (%)
          </button>
        </div>
      </div>

      <div className="h-80 w-full">
        {chartMode === 'combined' ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 10, right: 20, left: 10, bottom: 5 }}>
              <defs>
                <linearGradient id="trendRevenueFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#0ea5e9" />
                  <stop offset="100%" stopColor="#38bdf8" stopOpacity={0.6} />
                </linearGradient>
                <linearGradient id="trendNetIncomeFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#10b981" />
                  <stop offset="100%" stopColor="#34d399" stopOpacity={0.6} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="year" tick={{ fontSize: 12, fill: '#64748b' }} />
              <YAxis
                yAxisId="left"
                orientation="left"
                tick={{ fontSize: 12, fill: '#64748b' }}
                tickFormatter={(val) => `$${val}B`}
              />
              <YAxis
                yAxisId="right"
                orientation="right"
                tick={{ fontSize: 12, fill: '#64748b' }}
                tickFormatter={(val) => `${val}%`}
              />
              <Tooltip
                formatter={(value: any, name: string) => {
                  if (name === 'Revenue ($B)' || name === 'Net Income ($B)') {
                    return [`$${value}B`, name];
                  }
                  return [`${value}%`, name];
                }}
                contentStyle={{
                  backgroundColor: 'rgb(var(--surface))',
                  borderRadius: '0.5rem',
                  border: '1px solid rgb(var(--zinc-200))',
                  boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)',
                  fontSize: '12px',
                }}
              />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '10px' }} />
              <Bar yAxisId="left" dataKey="revenue" name="Revenue ($B)" fill="url(#trendRevenueFill)" radius={[6, 6, 0, 0]} />
              <Bar yAxisId="left" dataKey="netIncome" name="Net Income ($B)" fill="url(#trendNetIncomeFill)" radius={[6, 6, 0, 0]} />
              <Line
                yAxisId="right"
                type="monotone"
                dataKey="grossMargin"
                name="Gross Margin (%)"
                stroke="#f59e0b"
                strokeWidth={2}
                dot={{ r: 3.5, strokeWidth: 2, fill: '#ffffff' }}
              />
              <Line
                yAxisId="right"
                type="monotone"
                dataKey="operatingMargin"
                name="Operating Margin (%)"
                stroke="#8b5cf6"
                strokeWidth={2}
                dot={{ r: 3.5, strokeWidth: 2, fill: '#ffffff' }}
              />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 10, right: 20, left: 10, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="year" tick={{ fontSize: 12, fill: '#64748b' }} />
              <YAxis
                tick={{ fontSize: 12, fill: '#64748b' }}
                tickFormatter={(val) => `${val}%`}
              />
              <Tooltip
                formatter={(value: any, name: string) => [`${value}%`, name]}
                contentStyle={{
                  backgroundColor: 'rgb(var(--surface))',
                  borderRadius: '0.5rem',
                  border: '1px solid rgb(var(--zinc-200))',
                  boxShadow: '0 4px 6px -1px rgb(0 0 0 / 0.1)',
                  fontSize: '12px',
                }}
              />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '10px' }} />
              <Line
                type="monotone"
                dataKey="grossMargin"
                name="Gross Margin"
                stroke="#f59e0b"
                strokeWidth={2.5}
                dot={{ r: 4.5, strokeWidth: 2, fill: '#ffffff' }}
              />
              <Line
                type="monotone"
                dataKey="operatingMargin"
                name="Operating Margin"
                stroke="#8b5cf6"
                strokeWidth={2.5}
                dot={{ r: 4.5, strokeWidth: 2, fill: '#ffffff' }}
              />
              <Line
                type="monotone"
                dataKey="netMargin"
                name="Net Margin"
                stroke="#06b6d4"
                strokeWidth={2.5}
                dot={{ r: 4.5, strokeWidth: 2, fill: '#ffffff' }}
              />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
};

export default TrendChart;
