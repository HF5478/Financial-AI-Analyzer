import React from 'react';
import { RedFlag } from '../api';
import {
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  Info,
} from 'lucide-react';

export interface RedFlagsProps {
  flags?: RedFlag[];
  loading?: boolean;
  error?: string | null;
  fy?: number;
  className?: string;
}

export const RedFlags: React.FC<RedFlagsProps> = ({
  flags = [],
  loading = false,
  error = null,
  fy,
  className = '',
}) => {
  if (loading) {
    return (
      <div
        className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-12 text-center ${className}`}
        data-testid="redflags-loading"
      >
        <RefreshCw className="w-8 h-8 text-indigo-600 animate-spin motion-reduce:animate-none mx-auto mb-3" />
        <h3 className="text-base font-semibold tracking-tight text-zinc-900">Scanning Forensic Indicators</h3>
        <p className="text-sm text-zinc-500 mt-1">
          Evaluating financial statement divergences, margin compression, and health distress signals...
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div
        className={`bg-rose-50 border border-rose-200 rounded-xl p-6 text-rose-800 ${className}`}
        data-testid="redflags-error"
      >
        <div className="flex items-start gap-3">
          <AlertCircle className="w-6 h-6 text-rose-600 shrink-0 mt-0.5" />
          <div>
            <h3 className="text-base font-semibold text-rose-900">Failed to Load Red Flags</h3>
            <p className="text-sm text-rose-700 mt-1">{error}</p>
          </div>
        </div>
      </div>
    );
  }

  if (!flags || flags.length === 0) {
    return (
      <div
        className={`bg-surface rounded-2xl border border-zinc-200 shadow-card p-8 text-center ${className}`}
        data-testid="redflags-empty"
      >
        <div className="w-12 h-12 bg-gradient-to-br from-emerald-100 to-teal-100 dark:from-emerald-500/20 dark:to-teal-500/20 ring-1 ring-emerald-200 rounded-full flex items-center justify-center mx-auto mb-3 text-emerald-600 shadow-sm">
          <ShieldCheck className="w-6 h-6" />
        </div>
        <h3 className="text-lg font-semibold text-zinc-900">No Red Flags Detected</h3>
        <p className="text-sm text-zinc-500 max-w-md mx-auto mt-2">
          No accounting divergences, inventory buildups, margin compression streaks, or distress signals were detected
          {fy ? ` for FY ${fy}` : ''}. Financial metrics align within healthy operational bounds.
        </p>
        <div className="mt-4 inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200 text-xs font-semibold">
          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          Healthy Forensic Profile
        </div>
      </div>
    );
  }

  const highCount = flags.filter((f) => f.severity === 'high').length;
  const warningCount = flags.filter((f) => f.severity === 'warning').length;
  const infoCount = flags.filter((f) => f.severity === 'info').length;

  const renderBadge = (severity: 'info' | 'warning' | 'high') => {
    switch (severity) {
      case 'high':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800 border border-rose-200 shadow-sm">
            <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
            High Severity
          </span>
        );
      case 'warning':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 border border-amber-200 shadow-sm">
            <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
            Warning
          </span>
        );
      case 'info':
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-100 text-blue-800 border border-blue-200 shadow-sm">
            <Info className="w-3.5 h-3.5 text-blue-600" />
            Info
          </span>
        );
    }
  };

  return (
    <div className={`space-y-6 ${className}`} data-testid="redflags-container">
      {/* Header and Summary Bar */}
      <div className="bg-surface rounded-2xl border border-zinc-200 shadow-card p-5 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <ShieldAlert className="w-5 h-5 text-rose-600" />
              <h3 className="text-lg font-semibold text-zinc-900">
                Red Flags & Risk Signals {fy ? `(FY ${fy})` : ''}
              </h3>
            </div>
            <p className="text-xs text-zinc-500 mt-1">
              Automated rule-based detection of accounting anomalies, growth imbalances, and solvency distress signals.
            </p>
          </div>

          <div className="flex items-center gap-2">
            {highCount > 0 && (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
                <span className="w-2 h-2 rounded-full bg-rose-500" />
                {highCount} High
              </span>
            )}
            {warningCount > 0 && (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                <span className="w-2 h-2 rounded-full bg-amber-500" />
                {warningCount} Warning
              </span>
            )}
            {infoCount > 0 && (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-blue-50 text-blue-700 border border-blue-200">
                <span className="w-2 h-2 rounded-full bg-blue-500" />
                {infoCount} Info
              </span>
            )}
            <span className="text-xs font-medium text-zinc-500 pl-1">
              ({flags.length} total)
            </span>
          </div>
        </div>
      </div>

      {/* Flag Cards Grid */}
      <div className="space-y-4">
        {flags.map((flag) => {
          const borderClass =
            flag.severity === 'high'
              ? 'border-rose-200 border-l-rose-500 bg-gradient-to-r from-rose-50/70 to-surface dark:from-rose-500/15'
              : flag.severity === 'warning'
              ? 'border-amber-200 border-l-amber-500 bg-gradient-to-r from-amber-50/70 to-surface dark:from-amber-500/15'
              : 'border-blue-200 border-l-blue-500 bg-gradient-to-r from-blue-50/70 to-surface dark:from-blue-500/15';

          return (
            <div
              key={flag.id}
              className={`bg-surface rounded-2xl border border-l-4 p-6 shadow-card hover:shadow-pop transition-shadow duration-200 ${borderClass}`}
              data-testid={`flag-card-${flag.id}`}
            >
              <div className="flex items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2.5">
                    {renderBadge(flag.severity)}
                    <h4 className="text-base font-semibold tracking-tight text-zinc-900">{flag.title}</h4>
                  </div>
                  <p className="text-sm text-zinc-600 mt-2 leading-relaxed">
                    {flag.description}
                  </p>
                </div>
              </div>

              {flag.evidence_ids && flag.evidence_ids.length > 0 && (
                <div className="mt-4 pt-3 border-t border-zinc-100 flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-zinc-500">Supporting Evidence:</span>
                  {flag.evidence_ids.map((evId) => (
                    <span
                      key={evId}
                      className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-mono bg-zinc-100 text-zinc-700 border border-zinc-200"
                      data-testid="evidence-chip"
                    >
                      {evId}
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};

export default RedFlags;
