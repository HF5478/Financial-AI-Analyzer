import React, { useId, useState } from 'react';
import { AlertCircle, ChevronDown, RefreshCw, TrendingUp } from 'lucide-react';
import { EarningsDriver, EarningsModel, ModelsResponse } from '../api';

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
  if (n > 0) return { arrow: '↑', text: `+${n.toFixed(2)}`, className: 'text-emerald-700' };
  if (n < 0) return { arrow: '↓', text: n.toFixed(2), className: 'text-rose-700' };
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

const TONE_SURFACE: Record<ProbTone, string> = {
  up: 'from-emerald-500/10 via-surface to-surface',
  down: 'from-rose-500/10 via-surface to-surface',
  neutral: 'from-indigo-500/10 via-surface to-surface',
};

const TONE_SUMMARY: Record<ProbTone, { headline: string; body: string }> = {
  up: {
    headline: 'The model leans toward earnings growth',
    body: 'Historical patterns in this company’s financial profile have more often been followed by a rise in EPS than not. Treat it as a tilt in the odds, not a certainty.',
  },
  down: {
    headline: 'The model leans toward weaker earnings',
    body: 'The current financial profile resembles cases where EPS fell more often than it rose. Check the drivers below to see which signals are weighing on the outlook.',
  },
  neutral: {
    headline: 'The model sees no clear direction',
    body: 'The signals are mixed, so the estimate sits close to a coin flip. The drivers below show which factors pull each way.',
  },
};

/** Format an ISO timestamp as a short date, or null when it is missing or unparseable. */
const formatTrainedAt = (iso: string | null | undefined): string | null => {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? null
    : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
};

const FRACTION_METRIC_KEYS = new Set(['accuracy', 'baseline_accuracy', 'precision', 'recall', 'f1']);
const humanizeKey = (k: string): string => k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

interface DetailTile {
  label: string;
  value: string;
}

const metricTiles = (model: EarningsModel): DetailTile[] => {
  const m = (model.metrics && typeof model.metrics === 'object' ? model.metrics : {}) as Record<string, unknown>;
  const tiles: DetailTile[] = [];
  const acc = finite(m.accuracy);
  const base = finite(m.baseline_accuracy);
  const auc = finite(m.auc);
  if (acc !== null) tiles.push({ label: 'Test accuracy', value: formatFraction(acc) as string });
  if (base !== null) tiles.push({ label: 'Baseline accuracy', value: formatFraction(base) as string });
  if (acc !== null && base !== null) {
    const edge = (acc - base) * 100;
    tiles.push({ label: 'Edge over baseline', value: `${edge >= 0 ? '+' : ''}${edge.toFixed(1)} pp` });
  }
  if (auc !== null) tiles.push({ label: 'AUC', value: auc.toFixed(2) });
  for (const [k, v] of Object.entries(m)) {
    if (['accuracy', 'baseline_accuracy', 'auc'].includes(k)) continue;
    const n = finite(v);
    if (n === null) continue;
    tiles.push({
      label: humanizeKey(k),
      value: FRACTION_METRIC_KEYS.has(k) ? (formatFraction(n) as string) : String(Number.isInteger(n) ? n : n.toFixed(2)),
    });
  }
  return tiles;
};

const DriverBars: React.FC<{ drivers: EarningsDriver[] }> = ({ drivers }) => {
  const max = Math.max(0.0001, ...drivers.map((d) => Math.abs(finite(d.contribution) ?? 0)));
  return (
    <ul data-testid="earnings-driver-bars" className="space-y-2.5">
      {drivers.map((d, i) => {
        const c = finite(d.contribution) ?? 0;
        const pct = Math.min(100, (Math.abs(c) / max) * 100);
        const positive = c >= 0;
        const f = formatContribution(d.contribution);
        return (
          <li key={`${d.feature}-${i}`} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 text-sm">
            <span className="truncate text-zinc-800">{d.label || d.feature}</span>
            {f && <span className={`font-mono text-xs font-semibold ${f.className}`}>{f.arrow} {f.text}</span>}
            <div aria-hidden="true" className="relative col-span-2 h-2 rounded-full bg-zinc-100 ring-1 ring-inset ring-zinc-200/70">
              <span className="absolute inset-y-0 left-1/2 w-px bg-zinc-300" />
              <span
                className={`absolute inset-y-0 rounded-full ${
                  positive ? 'left-1/2 bg-gradient-to-r from-emerald-400 to-emerald-600' : 'right-1/2 bg-gradient-to-l from-rose-400 to-rose-600'
                }`}
                style={{ width: `${pct / 2}%` }}
              />
            </div>
          </li>
        );
      })}
    </ul>
  );
};

const EarningsCard: React.FC<{ model: EarningsModel | null }> = ({ model }) => {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const prediction = model?.prediction ?? null;
  const footerParts = model ? earningsFooterParts(model.metrics) : [];
  const toggle = () => setOpen((v) => !v);

  const footer = model ? (
    <div data-testid="earnings-footer" className="mt-2 text-xs text-zinc-500 space-y-0.5">
      {footerParts.length > 0 && <p>{footerParts.join(' · ')}</p>}
      <p>{WALK_FORWARD_NOTE}</p>
    </div>
  ) : null;

  const tone: ProbTone = prediction ? probTone(prediction.prob_up) : 'neutral';
  const expandable = !!model && !!prediction;

  let body: React.ReactNode;
  if (!model) {
    body = <NotTrained />;
  } else if (!prediction) {
    body = <NoPrediction testId="earnings-no-prediction" />;
  } else {
    const fy = finite(prediction.fy);
    const drivers = Array.isArray(prediction.drivers) ? prediction.drivers : [];
    body = (
      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-10">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Probability EPS rises</p>
          <p
            data-testid="earnings-probability"
            data-tone={tone}
            className={`text-6xl font-semibold tracking-tight tabular-nums ${PROB_TEXT_CLASS[tone]}`}
          >
            {formatFraction(prediction.prob_up, 0) ?? '—'}
          </p>
          <p className="text-xs text-zinc-500 mt-1">
            {fy !== null ? `for FY${fy + 1}` : 'for the next fiscal year'}
          </p>
          <div
            aria-hidden="true"
            className="relative mt-4 h-3 w-full overflow-hidden rounded-full bg-zinc-100 ring-1 ring-inset ring-zinc-200/70"
          >
            <div
              className="h-full rounded-full bg-gradient-to-r from-rose-500 via-amber-400 to-emerald-500 transition-[width] duration-700 ease-out motion-reduce:transition-none"
              style={{ width: `${Math.min(100, Math.max(0, (finite(prediction.prob_up) ?? 0) * 100))}%` }}
            />
            <span className="absolute inset-y-0 left-[40%] w-px bg-zinc-400/70" />
            <span className="absolute inset-y-0 left-[60%] w-px bg-zinc-400/70" />
          </div>
          <div aria-hidden="true" className="mt-1 flex justify-between text-[10px] font-medium text-zinc-500">
            <span>Down</span>
            <span>Toss-up</span>
            <span>Up</span>
          </div>
        </div>

        {drivers.length > 0 && (
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500 mb-2">Top drivers</p>
            <ul data-testid="earnings-drivers" className="space-y-1.5">
              {drivers.map((d, i) => {
                const c = formatContribution(d.contribution);
                return (
                  <li
                    key={`${d.feature}-${i}`}
                    className="flex items-center justify-between gap-3 rounded-lg bg-zinc-50 px-3 py-2 text-sm ring-1 ring-inset ring-zinc-200/60"
                  >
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
      </div>
    );
  }

  const tiles = model ? metricTiles(model) : [];
  const trained = formatTrainedAt(model?.trained_at);
  const allDrivers = prediction && Array.isArray(prediction.drivers) ? prediction.drivers : [];

  return (
    <section
      data-testid="model-earnings"
      onClick={expandable ? toggle : undefined}
      className={`w-full rounded-3xl border border-zinc-200 bg-gradient-to-br ${TONE_SURFACE[tone]} p-6 sm:p-8 shadow-card transition-shadow duration-200 hover:shadow-pop ${
        expandable ? 'cursor-pointer' : ''
      }`}
    >
      <div className="flex items-center justify-between gap-3 pb-5 border-b border-zinc-200/70">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm">
            <TrendingUp className="w-5 h-5" />
          </div>
          <h3 className="text-lg font-semibold tracking-tight text-zinc-900">Earnings outlook</h3>
        </div>
        <div className="flex items-center gap-3">
          {model?.model_version && <span className="hidden sm:inline text-[11px] font-mono text-zinc-500">{model.model_version}</span>}
          {expandable && (
            <button
              type="button"
              aria-expanded={open}
              aria-controls={panelId}
              className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-3 py-1.5 text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200 transition-colors hover:bg-brand-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 dark:bg-brand-500/15 dark:text-brand-300 dark:ring-brand-500/30"
            >
              {open ? 'Hide details' : 'Show details'}
              <ChevronDown className={`h-3.5 w-3.5 transition-transform duration-200 motion-reduce:transition-none ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="py-6">{body}</div>

      {footer}

      {expandable && open && (
        <div
          id={panelId}
          data-testid="earnings-details"
          onClick={(e) => e.stopPropagation()}
          className="mt-5 cursor-default space-y-6 border-t border-zinc-200/70 pt-6 animate-fade-in motion-reduce:animate-none"
        >
          <div className="rounded-2xl bg-surface/70 p-4 ring-1 ring-inset ring-zinc-200/70">
            <p className="text-sm font-semibold text-zinc-900">{TONE_SUMMARY[tone].headline}</p>
            <p className="mt-1 text-sm leading-relaxed text-zinc-600">{TONE_SUMMARY[tone].body}</p>
          </div>

          {allDrivers.length > 0 && (
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Driver breakdown</h4>
              <p className="mt-1 mb-3 text-xs text-zinc-500">
                Bars to the right push the estimate toward higher EPS; bars to the left push it away.
              </p>
              <DriverBars drivers={allDrivers} />
            </div>
          )}

          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-zinc-500 mb-3">Model details</h4>
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {model?.model_version && <Tile label="Version" value={model.model_version} mono />}
              {trained && <Tile label="Trained" value={trained} />}
              {tiles.map((t) => (
                <Tile key={t.label} label={t.label} value={t.value} />
              ))}
              <Tile label="Validation" value="Walk-forward, FY2016–2024" />
            </dl>
          </div>

          <div className="rounded-2xl bg-amber-50 p-4 text-xs leading-relaxed text-amber-800 ring-1 ring-inset ring-amber-200">
            <span className="font-semibold">How to read this: </span>
            the probability is a statistical estimate from past patterns. Edge over baseline shows how much the model
            beats a naive guess on unseen years. Use it as one input among many, and read it next to the health scores
            and red flags.
          </div>
        </div>
      )}

      <p className="mt-4 pt-3 border-t border-zinc-200/70 text-[11px] text-amber-700">{EXPERIMENTAL_CAPTION}</p>
    </section>
  );
};

const Tile: React.FC<{ label: string; value: string; mono?: boolean }> = ({ label, value, mono = false }) => (
  <div className="rounded-xl bg-surface/70 px-3 py-2.5 ring-1 ring-inset ring-zinc-200/70">
    <dt className="text-[11px] font-medium uppercase tracking-wide text-zinc-500">{label}</dt>
    <dd className={`mt-0.5 truncate text-sm font-semibold text-zinc-900 ${mono ? 'font-mono text-xs' : ''}`}>{value}</dd>
  </div>
);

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
        <RefreshCw className="w-6 h-6 animate-spin motion-reduce:animate-none text-indigo-600 mx-auto mb-2" />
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
    <div data-testid="model-signals" className={`w-full ${className}`}>
      <EarningsCard model={models?.earnings ?? null} />
    </div>
  );
};

export default ModelSignals;
