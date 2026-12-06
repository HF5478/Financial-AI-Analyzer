import React from 'react';
import type { ScoresPanelData, ScoreEntry } from '../../api';
import { Caption, EmptyNote, RendererProps } from './ViewShell';

type Tone = 'green' | 'amber' | 'orange' | 'red' | 'gray';

/** Mirrors the badge colours used by HealthScores (DECHOW_LABELS / CHS_LABELS / Altman and Piotroski bands). */
const LABEL_TONE: Record<string, Tone> = {
  safe: 'green',
  strong: 'green',
  normal: 'green',
  low: 'green',
  not_manipulator: 'green',
  grey: 'amber',
  moderate: 'amber',
  above_normal: 'amber',
  elevated: 'orange',
  substantial: 'orange',
  distress: 'red',
  weak: 'red',
  high: 'red',
  possible_manipulator: 'red',
};

const TONE_CLASSES: Record<Tone, string> = {
  green: 'bg-emerald-100 text-emerald-800',
  amber: 'bg-amber-100 text-amber-800',
  orange: 'bg-orange-100 text-orange-800',
  red: 'bg-rose-100 text-rose-800',
  gray: 'bg-zinc-100 text-zinc-700',
};

export const labelTone = (label: string | null | undefined): Tone =>
  label ? LABEL_TONE[label] ?? 'gray' : 'gray';

const SCORE_ROWS: Array<{ key: 'altman_z2' | 'piotroski_f' | 'beneish_m' | 'dechow_f' | 'chs'; label: string; digits: number; probability?: boolean }> = [
  { key: 'altman_z2', label: "Altman Z''", digits: 2 },
  { key: 'piotroski_f', label: 'Piotroski F', digits: 0 },
  { key: 'beneish_m', label: 'Beneish M', digits: 2 },
  { key: 'dechow_f', label: 'Dechow F', digits: 2 },
  { key: 'chs', label: 'CHS failure prob.', digits: 2, probability: true },
];

/** Probability in [0,1] shown as a percent with digits that stay readable for tiny values. */
const formatProbability = (p: number): string => {
  const pct = p * 100;
  const digits = pct >= 10 ? 1 : pct >= 1 ? 2 : 4;
  return `${pct.toFixed(digits)}%`;
};

const cellValue = (entry: ScoreEntry | undefined, digits: number, probability?: boolean): string => {
  if (!entry || entry.value === null || !Number.isFinite(entry.value)) return 'n/a';
  return probability ? formatProbability(entry.value) : entry.value.toFixed(digits);
};

export const ScoresPanelView: React.FC<RendererProps<ScoresPanelData>> = ({ data }) => {
  if (data.tickers.length === 0) return <EmptyNote>No scores to show.</EmptyNote>;
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-zinc-200">
      <table className="min-w-full text-sm" data-testid="scores-panel">
        <thead className="sticky top-0 z-10 bg-zinc-50 shadow-[inset_0_-1px_0_0_rgb(228_228_231)]">
          <tr className="text-left text-xs text-zinc-500 uppercase tracking-wide">
            <th className="py-2 pr-4 font-semibold">Score</th>
            {data.tickers.map((t) => (
              <th key={t} className="py-2 px-2 font-semibold text-right">{t}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {SCORE_ROWS.map(({ key, label, digits, probability }) => (
            <tr key={key} data-testid={`scores-row-${key}`} className="even:bg-zinc-50/60 hover:bg-indigo-50/50 transition-colors">
              <td className="py-2 pr-4 text-zinc-700">{label}</td>
              {data.tickers.map((t) => {
                const entry = data.scores[t]?.[key];
                const chs = key === 'chs' ? data.scores[t]?.chs : undefined;
                return (
                  <td key={t} className="py-2 px-2 text-right">
                    <div className="font-mono tabular-nums font-semibold text-zinc-900">{cellValue(entry, digits, probability)}</div>
                    {entry?.label && (
                      <span className={`inline-flex mt-1 px-2 py-0.5 rounded-full text-2xs font-semibold capitalize ${TONE_CLASSES[labelTone(entry.label)]}`}>
                        {entry.label.replace(/_/g, ' ')}
                      </span>
                    )}
                    {chs?.percentile !== null && chs?.percentile !== undefined && (
                      <div className="text-2xs text-zinc-500">{chs.percentile.toFixed(0)}th pct</div>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <Caption>Scores are computed deterministically from filed financials; labels follow the Health Scores panel.</Caption>
    </div>
  );
};

export default ScoresPanelView;
