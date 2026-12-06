import React from 'react';
import { FactValueResponse, RatioValueResponse } from '../api';
import { DollarSign, PieChart, Percent, Activity, TrendingUp, TrendingDown } from 'lucide-react';

interface KpiCardsProps {
  fy: number;
  facts?: Record<string, FactValueResponse>;
  ratios?: Record<string, RatioValueResponse>;
  prevFacts?: Record<string, FactValueResponse>;
  className?: string;
}

export function formatCompactCurrency(val: number | null | undefined): string {
  if (val === null || val === undefined || isNaN(val)) return '—';
  const abs = Math.abs(val);
  const sign = val < 0 ? '-' : '';
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(1)}K`;
  return `${sign}$${abs.toFixed(0)}`;
}

export const KpiCards: React.FC<KpiCardsProps> = ({
  fy,
  facts = {},
  ratios = {},
  prevFacts = {},
  className = '',
}) => {
  // Revenue
  const revenueVal = facts['revenue']?.value ?? null;
  const prevRevenueVal = prevFacts['revenue']?.value ?? null;
  const revenueGrowth =
    revenueVal !== null && prevRevenueVal !== null && prevRevenueVal !== 0
      ? ((revenueVal - prevRevenueVal) / Math.abs(prevRevenueVal)) * 100
      : null;

  // Net Income
  const netIncomeVal = facts['net_income']?.value ?? null;
  const prevNetIncomeVal = prevFacts['net_income']?.value ?? null;
  const netIncomeGrowth =
    netIncomeVal !== null && prevNetIncomeVal !== null && prevNetIncomeVal !== 0
      ? ((netIncomeVal - prevNetIncomeVal) / Math.abs(prevNetIncomeVal)) * 100
      : null;

  // Gross Margin
  const grossMarginVal = ratios['gross_margin']?.value ?? null;
  const grossMarginStatus = ratios['gross_margin']?.status ?? 'missing_input';

  // Current Ratio
  const currentRatioVal = ratios['current_ratio']?.value ?? null;
  const currentRatioStatus = ratios['current_ratio']?.status ?? 'missing_input';

  const cards = [
    {
      id: 'revenue',
      title: 'Revenue',
      value: formatCompactCurrency(revenueVal),
      rawVal: revenueVal,
      badge:
        revenueGrowth !== null ? (
          <span
            className={`inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full ${
              revenueGrowth >= 0 ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
            }`}
          >
            {revenueGrowth >= 0 ? (
              <TrendingUp className="w-3 h-3 mr-1" />
            ) : (
              <TrendingDown className="w-3 h-3 mr-1" />
            )}
            {revenueGrowth >= 0 ? '+' : ''}
            {revenueGrowth.toFixed(1)}% YoY
          </span>
        ) : null,
      icon: DollarSign,
      iconColor: 'text-blue-600 bg-blue-50',
    },
    {
      id: 'net_income',
      title: 'Net Income',
      value: formatCompactCurrency(netIncomeVal),
      rawVal: netIncomeVal,
      badge:
        netIncomeGrowth !== null ? (
          <span
            className={`inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full ${
              netIncomeGrowth >= 0 ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
            }`}
          >
            {netIncomeGrowth >= 0 ? (
              <TrendingUp className="w-3 h-3 mr-1" />
            ) : (
              <TrendingDown className="w-3 h-3 mr-1" />
            )}
            {netIncomeGrowth >= 0 ? '+' : ''}
            {netIncomeGrowth.toFixed(1)}% YoY
          </span>
        ) : null,
      icon: PieChart,
      iconColor: 'text-indigo-600 bg-indigo-50',
    },
    {
      id: 'gross_margin',
      title: 'Gross Margin',
      value:
        grossMarginStatus === 'ok' && grossMarginVal !== null
          ? `${grossMarginVal.toFixed(1)}%`
          : '—',
      badge:
        grossMarginStatus === 'missing_input' ? (
          <span className="inline-flex items-center text-xs font-medium px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-700">
            missing input
          </span>
        ) : (
          null
        ),
      icon: Percent,
      iconColor: 'text-emerald-600 bg-emerald-50',
    },
    {
      id: 'current_ratio',
      title: 'Current Ratio',
      value:
        currentRatioStatus === 'ok' && currentRatioVal !== null
          ? `${currentRatioVal.toFixed(2)}x`
          : '—',
      badge:
        currentRatioStatus === 'missing_input' ? (
          <span className="inline-flex items-center text-xs font-medium px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-700">
            missing input
          </span>
        ) : (
          null
        ),
      icon: Activity,
      iconColor: 'text-purple-600 bg-purple-50',
    },
  ];

  return (
    <div className={`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 ${className}`}>
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div
            key={card.id}
            className="rounded-xl border border-zinc-200 bg-surface p-5 shadow-card transition-shadow duration-200 hover:shadow-pop"
          >
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
                {card.title}
              </span>
              <div className={`p-2 rounded-lg ${card.iconColor}`}>
                <Icon className="w-4 h-4" />
              </div>
            </div>

            <div className="flex items-baseline justify-between">
              <div className="num text-2xl font-semibold tracking-tight text-zinc-900">
                {card.value}
              </div>
              <div>{card.badge}</div>
            </div>

            <div className="mt-2 text-xs text-zinc-500">
              Fiscal Year {fy}
            </div>
          </div>
        );
      })}
    </div>
  );
};

export default KpiCards;
