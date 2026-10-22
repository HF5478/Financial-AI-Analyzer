import React, { useState } from 'react';
import { ScoreResult } from '../api';
import {
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  CheckCircle2,
  XCircle,
  HelpCircle,
} from 'lucide-react';

interface HealthScoresProps {
  scores?: Record<string, ScoreResult>;
  loading?: boolean;
  error?: string | null;
  fy?: number;
  className?: string;
}

export const HealthScores: React.FC<HealthScoresProps> = ({
  scores = {},
  loading = false,
  error = null,
  fy,
  className = '',
}) => {
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>({
    altman: false,
    piotroski: false,
    beneish: false,
  });

  const toggleExpand = (card: string) => {
    setExpandedCards((prev) => ({ ...prev, [card]: !prev[card] }));
  };

  const altman = scores['altman_z2'];
  const piotroski = scores['piotroski_f'];
  const beneish = scores['beneish_m'];

  // --------------------------------------------------------------------------
  // Altman Z'' Helpers
  // --------------------------------------------------------------------------
  const getAltmanBadge = (result?: ScoreResult) => {
    if (!result || result.status !== 'ok' || result.value === null) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-700">
          {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
        </span>
      );
    }
    if (result.label === 'safe') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
          Safe Zone (&gt; 2.60)
        </span>
      );
    }
    if (result.label === 'grey') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
          Grey Zone (1.10 – 2.60)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800">
        <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
        Distress Zone (&lt; 1.10)
      </span>
    );
  };

  // --------------------------------------------------------------------------
  // Piotroski F Helpers
  // --------------------------------------------------------------------------
  const getPiotroskiBadge = (result?: ScoreResult) => {
    if (!result || result.status !== 'ok' || result.value === null) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-700">
          {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
        </span>
      );
    }
    if (result.label === 'strong') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
          Strong (7–9)
        </span>
      );
    }
    if (result.label === 'moderate') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
          Moderate (4–6)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800">
        <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
        Weak (0–3)
      </span>
    );
  };

  // --------------------------------------------------------------------------
  // Beneish M Helpers
  // --------------------------------------------------------------------------
  const getBeneishBadge = (result?: ScoreResult) => {
    if (!result || result.status !== 'ok' || result.value === null) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-700">
          {result?.status === 'undefined' ? 'Undefined' : 'Missing Data'}
        </span>
      );
    }
    if (result.label === 'possible_manipulator') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800">
          <AlertTriangle className="w-3.5 h-3.5 text-rose-600" />
          Possible Manipulator (&gt; −1.78)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800">
        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
        Unlikely Manipulator (≤ −1.78)
      </span>
    );
  };

  const piotroskiSignalLabels: Record<string, { label: string; desc: string; category: string }> = {
    roa: {
      category: 'Profitability',
      label: 'Positive ROA',
      desc: 'Return on Assets (Net Income / Total Assets) > 0',
    },
    cfo: {
      category: 'Profitability',
      label: 'Positive CFO',
      desc: 'Operating Cash Flow > 0',
    },
    delta_roa: {
      category: 'Profitability',
      label: 'ROA YoY Growth',
      desc: 'Current year ROA > Prior year ROA',
    },
    accrual: {
      category: 'Profitability',
      label: 'Quality of Earnings',
      desc: 'Cash Flow from Operations > Net Income',
    },
    delta_leverage: {
      category: 'Leverage & Liquidity',
      label: 'Decreasing Leverage',
      desc: 'Long-term Debt / Assets <= Prior year ratio',
    },
    delta_current_ratio: {
      category: 'Leverage & Liquidity',
      label: 'Improving Liquidity',
      desc: 'Current Ratio > Prior year Current Ratio',
    },
    no_dilution: {
      category: 'Leverage & Liquidity',
      label: 'No Share Dilution',
      desc: 'Shares Outstanding <= Prior year shares',
    },
    delta_gross_margin: {
      category: 'Efficiency',
      label: 'Gross Margin Expansion',
      desc: 'Gross Margin > Prior year Gross Margin',
    },
    delta_asset_turnover: {
      category: 'Efficiency',
      label: 'Asset Turnover Expansion',
      desc: 'Asset Turnover (Revenue / Assets) > Prior year',
    },
  };

  const beneishVarLabels: Record<string, { name: string; desc: string; weight: string }> = {
    DSRI: {
      name: 'Days Sales in Receivables Index',
      desc: 'Ratio of receivables-to-sales YoY',
      weight: '+0.920',
    },
    GMI: {
      name: 'Gross Margin Index',
      desc: 'Prior gross margin / Current gross margin',
      weight: '+0.528',
    },
    AQI: {
      name: 'Asset Quality Index',
      desc: 'Non-current, non-PPE asset proportion YoY',
      weight: '+0.404',
    },
    SGI: {
      name: 'Sales Growth Index',
      desc: 'Revenue growth YoY',
      weight: '+0.892',
    },
    DEPI: {
      name: 'Depreciation Index',
      desc: 'Prior depreciation rate / Current depreciation rate',
      weight: '+0.115',
    },
    SGAI: {
      name: 'SGA Expenses Index',
      desc: 'Sales, General & Admin expense ratio YoY',
      weight: '−0.172',
    },
    LVGI: {
      name: 'Leverage Index',
      desc: 'Total liabilities / Total assets YoY',
      weight: '−0.327',
    },
    TATA: {
      name: 'Total Accruals to Total Assets',
      desc: '(Net Income − Operating Cash Flow) / Total Assets',
      weight: '+4.679',
    },
  };

  return (
    <div className={`space-y-6 ${className}`}>
      {/* Header Banner */}
      <div className="flex items-center justify-between pb-2 border-b border-gray-100">
        <div>
          <h2 className="text-xl font-bold text-gray-900">Health Scores</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Composite indicators for bankruptcy risk, fundamental strength, and earnings manipulation.
          </p>
        </div>
        {fy && (
          <span className="text-xs font-semibold px-2.5 py-1 rounded-md bg-indigo-50 text-indigo-700">
            FY {fy}
          </span>
        )}
      </div>

      {error && (
        <div className="bg-rose-50 border border-rose-200 rounded-xl p-4 text-rose-800">
          <div className="flex items-center gap-2 font-semibold text-sm mb-1">
            <AlertTriangle className="w-4 h-4 text-rose-600" />
            <span>Error loading health scores</span>
          </div>
          <p className="text-xs text-rose-600">{error}</p>
        </div>
      )}

      {/* Cards Row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* CARD 1: Altman Z''-Score */}
        <div className={`bg-white rounded-xl border border-gray-200 shadow-sm p-6 flex flex-col justify-between ${loading ? 'animate-pulse' : ''}`}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold tracking-wider text-gray-500 uppercase">
                Bankruptcy Risk
              </span>
              {getAltmanBadge(altman)}
            </div>

            <h3 className="text-xl font-bold text-gray-900 mb-1">Altman Z''-Score</h3>
            <p className="text-xs text-gray-500 mb-4">
              Book-equity non-manufacturer model
            </p>

            <div className="flex items-baseline gap-2 mb-2">
              <span className="text-3xl font-extrabold font-mono text-gray-900">
                {altman?.value !== null && altman?.value !== undefined ? altman.value.toFixed(2) : '—'}
              </span>
              {altman?.value !== null && altman?.value !== undefined && (
                <span className="text-xs text-gray-500 font-medium">
                  {altman.label === 'safe'
                    ? 'Safe Zone'
                    : altman.label === 'grey'
                    ? 'Grey Zone'
                    : 'Distress Zone'}
                </span>
              )}
            </div>
          </div>

          <div className="pt-4 border-t border-gray-100">
            <button
              type="button"
              onClick={() => toggleExpand('altman')}
              className="w-full inline-flex items-center justify-between text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors"
            >
              <span>{expandedCards.altman ? 'Hide Components' : 'View Components & Formula'}</span>
              {expandedCards.altman ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        {/* CARD 2: Piotroski F-Score */}
        <div className={`bg-white rounded-xl border border-gray-200 shadow-sm p-6 flex flex-col justify-between ${loading ? 'animate-pulse' : ''}`}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold tracking-wider text-gray-500 uppercase">
                Financial Strength
              </span>
              {getPiotroskiBadge(piotroski)}
            </div>

            <h3 className="text-xl font-bold text-gray-900 mb-1">Piotroski F-Score</h3>
            <p className="text-xs text-gray-500 mb-4">
              Fundamental strength across 9 binary signals
            </p>

            <div className="flex items-baseline gap-2 mb-2">
              <span className="text-3xl font-extrabold font-mono text-gray-900">
                {piotroski?.value !== null && piotroski?.value !== undefined
                  ? `${Math.round(piotroski.value)} / 9`
                  : '—'}
              </span>
              {piotroski?.value !== null && piotroski?.value !== undefined && (
                <span className="text-xs text-gray-500 font-medium capitalize">
                  {piotroski.label || 'Score'}
                </span>
              )}
            </div>
          </div>

          <div className="pt-4 border-t border-gray-100">
            <button
              type="button"
              onClick={() => toggleExpand('piotroski')}
              className="w-full inline-flex items-center justify-between text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors"
            >
              <span>{expandedCards.piotroski ? 'Hide 9 Signals' : 'View All 9 Signals'}</span>
              {expandedCards.piotroski ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        {/* CARD 3: Beneish M-Score */}
        <div className={`bg-white rounded-xl border border-gray-200 shadow-sm p-6 flex flex-col justify-between ${loading ? 'animate-pulse' : ''}`}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold tracking-wider text-gray-500 uppercase">
                Forensic Forewarning
              </span>
              {getBeneishBadge(beneish)}
            </div>

            <h3 className="text-xl font-bold text-gray-900 mb-1">Beneish M-Score</h3>
            <p className="text-xs text-gray-500 mb-4">
              Earnings manipulation detection (8 variables)
            </p>

            <div className="flex items-baseline gap-2 mb-2">
              <span className="text-3xl font-extrabold font-mono text-gray-900">
                {beneish?.value !== null && beneish?.value !== undefined ? beneish.value.toFixed(2) : '—'}
              </span>
              {beneish?.value !== null && beneish?.value !== undefined && (
                <span className="text-xs text-gray-500 font-medium">
                  {beneish.label === 'possible_manipulator' ? 'Anomaly Flagged' : 'Low Manipulation Risk'}
                </span>
              )}
            </div>
          </div>

          <div className="pt-4 border-t border-gray-100">
            <button
              type="button"
              onClick={() => toggleExpand('beneish')}
              className="w-full inline-flex items-center justify-between text-xs font-medium text-indigo-600 hover:text-indigo-800 transition-colors"
            >
              <span>{expandedCards.beneish ? 'Hide 8 Variables' : 'View 8 Forensic Variables'}</span>
              {expandedCards.beneish ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Expanded Breakdown Section 1: Altman Z'' */}
      {expandedCards.altman && (
        <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6">
          <div className="flex items-center justify-between mb-4 pb-3 border-b border-gray-100">
            <div>
              <h4 className="text-base font-bold text-gray-900">Altman Z″ Component Breakdown</h4>
              <p className="text-xs text-gray-500">
                Formula: <span className="font-mono font-medium">Z″ = 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4</span>
              </p>
            </div>
            <span className="text-xs font-semibold px-2 py-0.5 rounded bg-gray-100 text-gray-700">
              FY {fy ?? ''}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="p-4 rounded-lg bg-gray-50 border border-gray-100">
              <div className="text-xs font-semibold text-gray-500 mb-1">X1: Working Capital / Assets</div>
              <div className="text-lg font-mono font-bold text-gray-900 mb-1">
                {altman?.components?.['X1'] !== null && altman?.components?.['X1'] !== undefined
                  ? altman.components['X1'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-gray-500">(Current Assets − Current Liab.) / Total Assets</p>
            </div>

            <div className="p-4 rounded-lg bg-gray-50 border border-gray-100">
              <div className="text-xs font-semibold text-gray-500 mb-1">X2: Retained Earnings / Assets</div>
              <div className="text-lg font-mono font-bold text-gray-900 mb-1">
                {altman?.components?.['X2'] !== null && altman?.components?.['X2'] !== undefined
                  ? altman.components['X2'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-gray-500">Cumulative profitability proxy</p>
            </div>

            <div className="p-4 rounded-lg bg-gray-50 border border-gray-100">
              <div className="text-xs font-semibold text-gray-500 mb-1">X3: EBIT / Assets</div>
              <div className="text-lg font-mono font-bold text-gray-900 mb-1">
                {altman?.components?.['X3'] !== null && altman?.components?.['X3'] !== undefined
                  ? altman.components['X3'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-gray-500">Operating productivity of capital</p>
            </div>

            <div className="p-4 rounded-lg bg-gray-50 border border-gray-100">
              <div className="text-xs font-semibold text-gray-500 mb-1">X4: Book Equity / Liabilities</div>
              <div className="text-lg font-mono font-bold text-gray-900 mb-1">
                {altman?.components?.['X4'] !== null && altman?.components?.['X4'] !== undefined
                  ? altman.components['X4'].toFixed(4)
                  : '—'}
              </div>
              <p className="text-2xs text-gray-500">Solvency buffer prior to insolvency</p>
            </div>
          </div>
        </div>
      )}

      {/* Expanded Breakdown Section 2: Piotroski F */}
      {expandedCards.piotroski && (
        <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6">
          <div className="flex items-center justify-between mb-4 pb-3 border-b border-gray-100">
            <div>
              <h4 className="text-base font-bold text-gray-900">Piotroski F 9-Signal Scorecard</h4>
              <p className="text-xs text-gray-500">
                Composite sum of binary indicators (0 or 1). Score ≥ 7 indicates high financial resilience.
              </p>
            </div>
            <span className="text-xs font-semibold px-2 py-0.5 rounded bg-gray-100 text-gray-700">
              Score: {piotroski?.value !== null && piotroski?.value !== undefined ? Math.round(piotroski.value) : 0} / 9
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {['Profitability', 'Leverage & Liquidity', 'Efficiency'].map((cat) => {
              const catSignals = Object.entries(piotroskiSignalLabels).filter(
                ([_, meta]) => meta.category === cat
              );
              return (
                <div key={cat} className="space-y-3">
                  <h5 className="text-xs font-bold text-gray-700 tracking-wider uppercase">{cat}</h5>
                  <div className="space-y-2">
                    {catSignals.map(([sigKey, meta]) => {
                      const sigVal = piotroski?.components?.[sigKey];
                      const passed = sigVal === 1.0;
                      return (
                        <div
                          key={sigKey}
                          className={`p-3 rounded-lg border flex items-start gap-3 ${
                            passed
                              ? 'bg-emerald-50/50 border-emerald-200'
                              : sigVal === 0.0
                              ? 'bg-rose-50/50 border-rose-200'
                              : 'bg-gray-50 border-gray-200'
                          }`}
                        >
                          <div className="mt-0.5">
                            {passed ? (
                              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                            ) : sigVal === 0.0 ? (
                              <XCircle className="w-4 h-4 text-rose-500" />
                            ) : (
                              <HelpCircle className="w-4 h-4 text-gray-400" />
                            )}
                          </div>
                          <div>
                            <div className="text-xs font-semibold text-gray-900">{meta.label}</div>
                            <div className="text-2xs text-gray-500">{meta.desc}</div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Expanded Breakdown Section 3: Beneish M */}
      {expandedCards.beneish && (
        <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6">
          <div className="flex items-center justify-between mb-4 pb-3 border-b border-gray-100">
            <div>
              <h4 className="text-base font-bold text-gray-900">Beneish M-Score Variables</h4>
              <p className="text-xs text-gray-500 font-mono">
                M = −4.84 + 0.920·DSRI + 0.528·GMI + 0.404·AQI + 0.892·SGI + 0.115·DEPI − 0.172·SGAI + 4.679·TATA − 0.327·LVGI
              </p>
            </div>
            <span className="text-xs font-semibold px-2 py-0.5 rounded bg-gray-100 text-gray-700">
              Threshold: &gt; −1.78
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {Object.entries(beneishVarLabels).map(([varKey, meta]) => {
              const val = beneish?.components?.[varKey];
              return (
                <div key={varKey} className="p-4 rounded-lg bg-gray-50 border border-gray-100">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs font-bold text-gray-900">{varKey}</span>
                    <span className="text-2xs font-mono font-medium text-gray-500">
                      Weight: {meta.weight}
                    </span>
                  </div>
                  <div className="text-lg font-mono font-bold text-gray-900 mb-1">
                    {val !== null && val !== undefined ? val.toFixed(4) : '—'}
                  </div>
                  <div className="text-xs font-medium text-gray-700">{meta.name}</div>
                  <div className="text-2xs text-gray-500 mt-0.5">{meta.desc}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};

export default HealthScores;
