import React from 'react';
import { AlertCircle, RefreshCw, TrendingUp } from 'lucide-react';
import { EarningsModel, ModelsResponse } from '../api';

export const EXPERIMENTAL_CAPTION = 'Experimental model — not investment advice.';
export const WALK_FORWARD_NOTE = 'Walk-forward tested on FY2016–2024';
export const PROB_UP_HIGH = 0.6;
export const PROB_UP_LOW = 0.4;

const finite = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/** Format a 0–1 fraction as a percent string, or null when the value is not a finite number. */
export const formatFraction = (v: unknown, digits = 1): string | null => {
  const n = finite(v);
  return n === null ? null : `${(n * 100).toFixed(digits)}%`;
};

export type ProbTone = 'up' | 'down' | 'neutral';

/** Colour band for the probability that EPS rises: >= 60% green, <= 40% red, otherwise neutral. */
export const probTone = (p: number): ProbTone => {
  if (p >= PROB_UP_HIGH) return 'up';
  if (p <= PROB_UP_LOW) return 'down';
  return 'neutral';
};

const PROB_TEXT_CLASS: Record<ProbTone, string> = {
  up: 'text-emerald-600',
  down: 'text-rose-600',
  neutral: 'text-zinc-700',
};

/** Signed driver contribution with an arrow: ↑ for a push toward "up", ↓ for a push away. */
export const formatContribution = (c: number | null | undefined): { arrow: string; text: string; className: string } | null => {
  const n = finite(c);
  if (n === null) return null;
  if (n > 0) return { arrow: '↑', text: `+${n.toFixed(2)}`, className: 'text-emerald-600' };
  if (n < 0) return { arrow: '↓', text: n.toFixed(2), className: 'text-rose-600' };
  return { arrow: '', text: '0.00', className: 'text-zinc-500' };
};

const earningsFooterParts = (metrics: unknown): string[] => {
  const m = (metrics && typeof metrics === 'object' ? metrics : {}) as Record<string, unknown>;
  const parts: string[] = [];
  const acc = formatFraction(m.accuracy);
  if (acc) parts.push(`Test accuracy ${acc}`);
  const auc = finite(m.auc);
  if (auc !== null) parts.push(`AUC ${auc.toFixed(2)}`);
  const base = formatFraction(m.baseline_accuracy);
  if (base) parts.push(`vs baseline ${base}`);
  return parts;
};

const NotTrained: React.FC = () => (
  <p data-testid="model-not-trained" className="text-sm text-zinc-500">
    Model not trained yet
  </p>
);

const NoPrediction: React.FC<{ testId: string }> = ({ testId }) => (
  <p data-testid={testId} className="text-sm text-zinc-500">
    No prediction for this company
  </p>
);

const CardShell: React.FC<{
  testId: string;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  version?: string | null;
  children: React.ReactNode;
  footer?: React.ReactNode;
}> = ({ testId, title, icon: Icon, version, children, footer }) => (
  <section data-testid={testId} className="bg-surface rounded-xl border border-zinc-200 shadow-card p-5 sm:p-6 flex flex-col">
    <div className="flex items-center justify-between gap-2 pb-4 border-b border-zinc-100">
      <div className="flex items-center gap-2">
        <div className="p-1.5 rounded-lg bg-indigo-50 text-indigo-600">
          <Icon className="w-5 h-5" />
        </div>
        <h3 className="text-base font-semibold tracking-tight text-zinc-900">{title}</h3>
      </div>
      {version && <span className="text-[11px] font-mono text-zinc-500">{version}</span>}
    </div>

    <div className="flex-1 py-4 space-y-3">{children}</div>

    {footer}

    <p className="mt-3 pt-3 border-t border-zinc-100 text-[11px] text-amber-700">{EXPERIMENTAL_CAPTION}</p>
  </section>
);

const EarningsCard: React.FC<{ model: EarningsModel | null }> = ({ model }) => {
  const prediction = model?.prediction ?? null;
  const footerParts = model ? earningsFooterParts(model.metrics) : [];
  const footer = model ? (
    <div data-testid="earnings-footer" className="mt-2 text-xs text-zinc-500 space-y-0.5">
      {footerParts.length > 0 && <p>{footerParts.join(' · ')}</p>}
      <p>{WALK_FORWARD_NOTE}</p>
    </div>
  ) : null;

  let body: React.ReactNode;
  if (!model) {
    body = <NotTrained />;
  } else if (!prediction) {
    body = <NoPrediction testId="earnings-no-prediction" />;
  } else {
    const tone = probTone(prediction.prob_up);
    const fy = finite(prediction.fy);
    const drivers = Array.isArray(prediction.drivers) ? prediction.drivers : [];
    body = (
      <>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Probability EPS rises</p>
          <p
            data-testid="earnings-probability"
            data-tone={tone}
            className={`text-5xl font-semibold tracking-tight tabular-nums ${PROB_TEXT_CLASS[tone]}`}
          >
            {formatFraction(prediction.prob_up, 0) ?? '—'}
          </p>
          <p className="text-xs text-zinc-500 mt-1">
            {fy !== null ? `for FY${fy + 1}` : 'for the next fiscal year'}
          </p>
        </div>

        {drivers.length > 0 && (
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500 mb-1">Top drivers</p>
            <ul data-testid="earnings-drivers" className="space-y-1">
              {drivers.map((d, i) => {
                const c = formatContribution(d.contribution);
                return (
                  <li key={`${d.feature}-${i}`} className="flex items-center justify-between gap-3 text-sm">
                    <span className="text-zinc-700 truncate">{d.label || d.feature}</span>
                    {c && (
                      <span className={`font-mono text-xs font-semibold whitespace-nowrap ${c.className}`}>
                        {c.arrow} {c.text}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </>
    );
  }

  return (
    <CardShell
      testId="model-earnings"
      title="Earnings outlook"
      icon={TrendingUp}
      version={model?.model_version ?? null}
      footer={footer}
    >
      {body}
    </CardShell>
  );
};

export interface ModelSignalsProps {
  models?: ModelsResponse | null;
  loading?: boolean;
  error?: string | null;
  className?: string;
}

export const ModelSignals: React.FC<ModelSignalsProps> = ({
  models,
  loading = false,
  error = null,
  className = '',
}) => {
  if (loading) {
    return (
      <div
        data-testid="models-loading"
        className={`bg-surface rounded-xl border border-zinc-200 shadow-card p-5 sm:p-6 text-center ${className}`}
      >
        <RefreshCw className="w-6 h-6 animate-spin text-indigo-600 mx-auto mb-2" />
        <p className="text-sm font-medium text-zinc-600">Loading model signals...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div
        data-testid="models-error"
        className={`bg-rose-50 border border-rose-200 rounded-xl p-5 text-rose-800 ${className}`}
      >
        <div className="flex items-center gap-2 font-semibold text-sm">
          <AlertCircle className="w-4 h-4 text-rose-600" />
          <span>Failed to load model signals</span>
        </div>
        <p className="mt-1 text-xs text-rose-700">{error}</p>
      </div>
    );
  }

  return (
    <div data-testid="model-signals" className={`w-full max-w-2xl ${className}`}>
      <EarningsCard model={models?.earnings ?? null} />
    </div>
  );
};

export default ModelSignals;
