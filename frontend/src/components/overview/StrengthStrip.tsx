import React, { useId } from 'react';
import { ShieldCheck } from 'lucide-react';
import type { PeerStat, RatioValueResponse } from '../../api';
import { Skeleton } from '../ui/Skeleton';

export interface StrengthStripProps {
  ratios?: Record<string, RatioValueResponse>;
  peers?: Record<string, PeerStat>;
  loading?: boolean;
  className?: string;
}

export type StrengthLabel = 'Strong' | 'OK' | 'Weak';

export interface RatioStatusResult {
  /** Null when the ratio cannot be rated (missing value, or no peer data and no threshold). */
  label: StrengthLabel | null;
  /** Which rule produced the label. */
  basis: 'peers' | 'thresholds' | null;
}

interface StripItem {
  key: string;
  label: string;
}

export const STRENGTH_RATIOS: readonly StripItem[] = [
  { key: 'current_ratio', label: 'Current ratio' },
  { key: 'debt_to_equity', label: 'Debt to equity' },
  { key: 'interest_coverage', label: 'Interest coverage' },
  { key: 'cash_ratio', label: 'Cash ratio' },
];

/** Ratios where a smaller value is better. */
const LOWER_IS_BETTER = new Set<string>(['debt_to_equity']);

/**
 * Fallback rule-of-thumb cut-offs, used only when peer percentiles are unavailable.
 * `strong` and `ok` are the boundaries for the Strong and OK labels.
 */
const THRESHOLDS: Partial<Record<string, { strong: number; ok: number }>> = {
  current_ratio: { strong: 1.5, ok: 1 },
  cash_ratio: { strong: 0.5, ok: 0.2 },
  interest_coverage: { strong: 5, ok: 2 },
  debt_to_equity: { strong: 0.5, ok: 1.5 },
};

const labelFromScore = (score: number): StrengthLabel => {
  if (score >= 66) return 'Strong';
  if (score >= 33) return 'OK';
  return 'Weak';
};

/**
 * Status for a ratio. With a peer percentile, the score is direction-aware
 * (debt_to_equity is inverted: a low leverage percentile is good). Without it,
 * simple thresholds apply, and negative leverage (negative equity) is always Weak.
 */
export function ratioStatus(
  key: string,
  value: number | null | undefined,
  stat?: PeerStat | null,
): RatioStatusResult {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return { label: null, basis: null };
  }

  const lowerIsBetter = LOWER_IS_BETTER.has(key);
  const percentile = stat?.percentile;
  if (typeof percentile === 'number' && Number.isFinite(percentile)) {
    const clamped = Math.min(100, Math.max(0, percentile));
    const directed = lowerIsBetter ? 100 - clamped : clamped;
    return { label: labelFromScore(directed), basis: 'peers' };
  }

  const threshold = THRESHOLDS[key];
  if (!threshold) return { label: null, basis: null };

  if (lowerIsBetter) {
    if (value < 0) return { label: 'Weak', basis: 'thresholds' };
    if (value <= threshold.strong) return { label: 'Strong', basis: 'thresholds' };
    if (value <= threshold.ok) return { label: 'OK', basis: 'thresholds' };
    return { label: 'Weak', basis: 'thresholds' };
  }

  if (value >= threshold.strong) return { label: 'Strong', basis: 'thresholds' };
  if (value >= threshold.ok) return { label: 'OK', basis: 'thresholds' };
  return { label: 'Weak', basis: 'thresholds' };
}

const STATUS_STYLE: Record<StrengthLabel, { text: string; dot: string }> = {
  Strong: { text: 'text-emerald-700 dark:text-emerald-300', dot: 'bg-emerald-500' },
  OK: { text: 'text-amber-800 dark:text-amber-300', dot: 'bg-amber-500' },
  Weak: { text: 'text-rose-700 dark:text-rose-300', dot: 'bg-rose-500' },
};

/** Fixed two-decimal multiple, e.g. "1.25x". */
export const formatMultiple = (v: number | null | undefined): string =>
  v === null || v === undefined || !Number.isFinite(v) ? '—' : `${v.toFixed(2)}x`;

const readRatio = (rv: RatioValueResponse | undefined): number | null => {
  if (!rv || rv.status !== 'ok') return null;
  return typeof rv.value === 'number' && Number.isFinite(rv.value) ? rv.value : null;
};

export const StrengthStrip: React.FC<StrengthStripProps> = ({
  ratios,
  peers,
  loading = false,
  className = '',
}) => {
  const headingId = useId();
  const shellClass = `rounded-2xl border border-zinc-200 bg-surface shadow-card p-5 ${className}`;

  const header = (
    <header className="flex items-start gap-3">
      <span
        aria-hidden="true"
        className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-action-gradient text-white shadow-glow-sm"
      >
        <ShieldCheck className="h-4 w-4" />
      </span>
      <div className="min-w-0">
        <h3 id={headingId} className="text-sm font-semibold text-zinc-900">
          Financial Strength
        </h3>
        <p className="text-xs text-zinc-500">Liquidity and solvency for the selected fiscal year</p>
      </div>
    </header>
  );

  if (loading) {
    return (
      <section className={shellClass} aria-busy="true" aria-labelledby={headingId} data-testid="strength-strip">
        {header}
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {STRENGTH_RATIOS.map((item) => (
            <Skeleton key={item.key} className="h-28 w-full" />
          ))}
        </div>
        <span className="sr-only">Loading…</span>
      </section>
    );
  }

  const values = STRENGTH_RATIOS.map((item) => readRatio(ratios?.[item.key]));
  const hasAny = values.some((v) => v !== null);

  if (!hasAny) {
    return (
      <section className={shellClass} aria-labelledby={headingId} data-testid="strength-strip">
        {header}
        <div
          role="status"
          className="mt-5 flex h-28 items-center justify-center rounded-xl border border-dashed border-zinc-300 text-sm text-zinc-500"
        >
          Not enough data
        </div>
      </section>
    );
  }

  const showPeers = peers !== undefined;

  return (
    <section className={shellClass} aria-labelledby={headingId} data-testid="strength-strip">
      {header}

      <ul className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {STRENGTH_RATIOS.map((item, idx) => {
          const value = values[idx] ?? null;
          const stat = peers?.[item.key];
          const status = ratioStatus(item.key, value, stat);
          const style = status.label ? STATUS_STYLE[status.label] : null;
          const median = showPeers ? formatMultiple(stat?.peer_median ?? null) : null;

          return (
            <li
              key={item.key}
              data-testid={`strength-${item.key}`}
              className="min-w-0 rounded-xl border border-zinc-200 bg-zinc-50 p-3"
            >
              <p className="truncate text-xs font-medium text-zinc-600">{item.label}</p>
              <p className="mt-1 text-xl font-semibold text-zinc-900 tabular-nums">{formatMultiple(value)}</p>
              {median !== null && (
                <p className="mt-0.5 text-[11px] text-zinc-500 tabular-nums">Peer median {median}</p>
              )}
              <p className={`mt-2 flex items-center gap-1.5 text-xs font-semibold ${style ? style.text : 'text-zinc-500'}`}>
                <span
                  aria-hidden="true"
                  className={`h-2 w-2 shrink-0 rounded-full ${style ? style.dot : 'bg-zinc-400'}`}
                />
                <span>{status.label ?? 'Not rated'}</span>
              </p>
              {status.basis && (
                <p className="text-[10px] text-zinc-500">
                  {status.basis === 'peers' ? 'vs peers' : 'vs thresholds'}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
};

export default StrengthStrip;
