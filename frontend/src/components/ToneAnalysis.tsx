import React from 'react';
import { ToneResult } from '../api';
import {
  FileText,
  TrendingUp,
  TrendingDown,
  Minus,
  HelpCircle,
  ShieldCheck,
  AlertCircle,
  RefreshCw,
} from 'lucide-react';

export interface ToneAnalysisProps {
  tone?: ToneResult | null;
  loading?: boolean;
  error?: string | null;
  fy?: number;
  className?: string;
}

export const ToneAnalysis: React.FC<ToneAnalysisProps> = ({
  tone,
  loading = false,
  error = null,
  fy,
  className = '',
}) => {
  if (loading) {
    return (
      <div
        data-testid="tone-loading"
        className={`bg-white rounded-xl border border-gray-200 shadow-sm p-6 text-center ${className}`}
      >
        <RefreshCw className="w-6 h-6 animate-spin text-indigo-600 mx-auto mb-2" />
        <p className="text-sm font-medium text-gray-600">Analyzing 10-K narrative sentiment &amp; tone...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div
        data-testid="tone-error"
        className={`bg-rose-50 border border-rose-200 rounded-xl p-5 text-rose-800 ${className}`}
      >
        <div className="flex items-center gap-2 font-semibold text-sm">
          <AlertCircle className="w-4 h-4 text-rose-600" />
          <span>Failed to load narrative tone analysis</span>
        </div>
        <p className="mt-1 text-xs text-rose-700">{error}</p>
      </div>
    );
  }

  if (!tone) {
    return (
      <div
        data-testid="tone-empty"
        className={`bg-white rounded-xl border border-gray-200 shadow-sm p-6 text-center text-gray-500 ${className}`}
      >
        <FileText className="w-8 h-8 text-gray-400 mx-auto mb-2" />
        <h4 className="text-sm font-semibold text-gray-700">No Tone Data Available</h4>
        <p className="text-xs text-gray-500 mt-1">
          10-K textual narrative tone analysis is unavailable for FY {fy || ''}.
        </p>
      </div>
    );
  }

  const { positive, negative, uncertainty, words, net_tone, uncertainty_share } = tone;
  const sentimentTotal = positive + negative + uncertainty;

  // Percentage shares among sentiment terms for the distribution bar
  const posPct = sentimentTotal > 0 ? (positive / sentimentTotal) * 100 : 0;
  const negPct = sentimentTotal > 0 ? (negative / sentimentTotal) * 100 : 0;
  const uncPct = sentimentTotal > 0 ? (uncertainty / sentimentTotal) * 100 : 0;

  // Badge classification
  const getNetToneBadge = () => {
    if (net_tone === null || net_tone === undefined) {
      return (
        <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold bg-gray-100 text-gray-700 border border-gray-300">
          <Minus className="w-3.5 h-3.5" />
          Neutral / No Tone Words
        </span>
      );
    }
    if (net_tone > 0.05) {
      return (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">
          <TrendingUp className="w-3.5 h-3.5 text-emerald-600" />
          Positive Tone ({net_tone >= 0 ? `+${net_tone.toFixed(2)}` : net_tone.toFixed(2)})
        </span>
      );
    }
    if (net_tone < -0.05) {
      return (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-rose-50 text-rose-800 border border-rose-200">
          <TrendingDown className="w-3.5 h-3.5 text-rose-600" />
          Negative Tone ({net_tone.toFixed(2)})
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-blue-50 text-blue-800 border border-blue-200">
        <Minus className="w-3.5 h-3.5 text-blue-600" />
        Balanced Tone ({net_tone >= 0 ? `+${net_tone.toFixed(2)}` : net_tone.toFixed(2)})
      </span>
    );
  };

  return (
    <div
      data-testid="tone-analysis"
      className={`bg-white rounded-xl border border-gray-200 shadow-sm p-6 ${className}`}
    >
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-5 border-b border-gray-100">
        <div>
          <div className="flex items-center gap-2">
            <div className="p-1.5 rounded-lg bg-indigo-50 text-indigo-600">
              <FileText className="w-5 h-5" />
            </div>
            <h3 className="text-base font-bold text-gray-900">
              Loughran–McDonald 10-K Narrative Tone
            </h3>
            {fy && (
              <span className="text-xs font-mono font-bold bg-gray-100 text-gray-700 px-2 py-0.5 rounded">
                FY {fy}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-gray-500">
            Standardized financial sentiment dictionary analysis applied to 10-K Item 1A (Risk Factors) and Item 7 (MD&amp;A).
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-auto">
          {getNetToneBadge()}
        </div>
      </div>

      {/* Metrics Row */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 my-5">
        <div className="p-3 bg-gray-50 rounded-lg border border-gray-100">
          <div className="text-xs font-medium text-gray-500">Total Words</div>
          <div className="text-lg font-bold text-gray-900 font-mono mt-0.5">
            {words.toLocaleString()}
          </div>
        </div>

        <div className="p-3 bg-emerald-50/50 rounded-lg border border-emerald-100">
          <div className="text-xs font-medium text-emerald-800">Positive Words</div>
          <div className="text-lg font-bold text-emerald-700 font-mono mt-0.5">
            {positive.toLocaleString()}
          </div>
        </div>

        <div className="p-3 bg-rose-50/50 rounded-lg border border-rose-100">
          <div className="text-xs font-medium text-rose-800">Negative Words</div>
          <div className="text-lg font-bold text-rose-700 font-mono mt-0.5">
            {negative.toLocaleString()}
          </div>
        </div>

        <div className="p-3 bg-amber-50/50 rounded-lg border border-amber-100">
          <div className="text-xs font-medium text-amber-800">Uncertainty Words</div>
          <div className="text-lg font-bold text-amber-700 font-mono mt-0.5">
            {uncertainty.toLocaleString()}
          </div>
        </div>

        <div className="p-3 bg-purple-50/50 rounded-lg border border-purple-100 col-span-2 sm:col-span-1">
          <div className="text-xs font-medium text-purple-800">Uncertainty Share</div>
          <div className="text-lg font-bold text-purple-700 font-mono mt-0.5">
            {uncertainty_share !== null && uncertainty_share !== undefined
              ? `${(uncertainty_share * 100).toFixed(1)}%`
              : 'N/A'}
          </div>
        </div>
      </div>

      {/* Sentiment Distribution Bar */}
      <div className="mt-4 pt-4 border-t border-gray-100">
        <div className="flex items-center justify-between text-xs font-semibold text-gray-700 mb-2">
          <span>Sentiment Distribution</span>
          <span className="text-gray-500 font-normal">
            {sentimentTotal.toLocaleString()} classified financial terms
          </span>
        </div>

        {sentimentTotal > 0 ? (
          <div className="space-y-2">
            {/* Multi-segment stacked bar */}
            <div className="h-3 w-full rounded-full bg-gray-100 flex overflow-hidden">
              <div
                style={{ width: `${posPct}%` }}
                title={`Positive: ${posPct.toFixed(1)}%`}
                className="bg-emerald-500 transition-all duration-300"
              />
              <div
                style={{ width: `${negPct}%` }}
                title={`Negative: ${negPct.toFixed(1)}%`}
                className="bg-rose-500 transition-all duration-300"
              />
              <div
                style={{ width: `${uncPct}%` }}
                title={`Uncertainty: ${uncPct.toFixed(1)}%`}
                className="bg-amber-500 transition-all duration-300"
              />
            </div>

            {/* Legend */}
            <div className="flex flex-wrap items-center justify-between text-xs text-gray-600 pt-1">
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
                <span>Positive: <strong>{posPct.toFixed(1)}%</strong> ({positive})</span>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-rose-500" />
                <span>Negative: <strong>{negPct.toFixed(1)}%</strong> ({negative})</span>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-amber-500" />
                <span>Uncertainty: <strong>{uncPct.toFixed(1)}%</strong> ({uncertainty})</span>
              </div>
            </div>
          </div>
        ) : (
          <p className="text-xs text-gray-400 italic">No sentiment terms detected in filing text.</p>
        )}
      </div>

      {/* Methodology & D13 Invariant Note */}
      <div className="mt-4 flex items-center gap-2 text-[11px] text-gray-500 bg-gray-50 rounded-lg px-3 py-2 border border-gray-100">
        <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
        <span>
          <strong>D13 Accounting Safeguard:</strong> Routine financial terms (e.g. <em>liability</em>, <em>debt</em>, <em>taxes</em>, <em>capital</em>) are strictly excluded from negative counts to prevent standard balance sheet citations from biasing tone scores.
        </span>
      </div>
    </div>
  );
};

export default ToneAnalysis;
