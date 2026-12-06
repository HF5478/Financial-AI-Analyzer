import React from 'react';
import type { AnalysisResponse, ScoreResult } from '../../api';
import { Badge, type BadgeTone } from '../ui/Badge';
import { FigureFrame } from './FigureFrame';
import { fyLabel } from './reportData';

export interface HealthScoresFigureProps {
  fy: number;
  analysis?: AnalysisResponse | null;
}

export interface ZoneInfo {
  text: string;
  tone: BadgeTone;
  /** One-line plain-language reading of the zone. */
  meaning: string;
}

/** Zone labels and cut-offs as documented in the backend scores module. */
const ZONES: Record<string, Record<string, ZoneInfo>> = {
  altman_z2: {
    safe: { text: 'Safe', tone: 'emerald', meaning: "Z'' above 2.60: low near-term distress risk." },
    grey: { text: 'Grey zone', tone: 'amber', meaning: "Z'' from 1.10 to 2.60: monitor leverage and cash burn." },
    distress: { text: 'Distress', tone: 'rose', meaning: "Z'' below 1.10: elevated distress signal." },
    not_meaningful: {
      text: 'Not meaningful',
      tone: 'neutral',
      meaning: 'Book equity is zero or negative, so the zone is unreliable.',
    },
  },
  piotroski_f: {
    strong: { text: 'Strong', tone: 'emerald', meaning: '7 to 9 of the nine quality signals are positive.' },
    moderate: { text: 'Moderate', tone: 'amber', meaning: '4 to 6 signals are positive: mixed quality.' },
    weak: { text: 'Weak', tone: 'rose', meaning: '0 to 3 signals are positive: weak quality.' },
  },
  beneish_m: {
    non_manipulator: {
      text: 'Low risk',
      tone: 'emerald',
      meaning: 'M-score at or below -1.78: no manipulation flag.',
    },
    possible_manipulator: {
      text: 'Possible manipulator',
      tone: 'rose',
      meaning: 'M-score above -1.78: accounting indices warrant a closer look.',
    },
  },
  dechow_f: {
    normal: { text: 'Normal', tone: 'emerald', meaning: 'F-score below 1.00: low misstatement risk.' },
    above_normal: { text: 'Above normal', tone: 'amber', meaning: 'F-score from 1.00 to 1.85.' },
    substantial: { text: 'Substantial', tone: 'orange', meaning: 'F-score from 1.85 to 2.45.' },
    high: { text: 'High', tone: 'rose', meaning: 'F-score of 2.45 or more.' },
  },
  chs: {
    low: { text: 'Low', tone: 'emerald', meaning: 'Failure probability below the 50th percentile.' },
    moderate: { text: 'Moderate', tone: 'amber', meaning: 'Between the 50th and 90th percentile.' },
    elevated: { text: 'Elevated', tone: 'orange', meaning: 'Between the 90th and 97.5th percentile.' },
    high: { text: 'High', tone: 'rose', meaning: 'At or above the 97.5th percentile.' },
  },
};

export interface HealthScoreRowSpec {
  key: 'altman_z2' | 'piotroski_f' | 'beneish_m' | 'dechow_f' | 'chs';
  name: string;
}

export const HEALTH_SCORE_ROWS: readonly HealthScoreRowSpec[] = [
  { key: 'altman_z2', name: "Altman Z'' score" },
  { key: 'piotroski_f', name: 'Piotroski F-score' },
  { key: 'beneish_m', name: 'Beneish M-score' },
  { key: 'dechow_f', name: 'Dechow F-score' },
  { key: 'chs', name: 'CHS failure probability' },
];

/** Zone chip content for a score. Unknown labels fall back to the raw label text. */
export function zoneFor(key: string, result: ScoreResult | undefined): ZoneInfo {
  const label = result?.label ?? null;
  if (!label) {
    return { text: 'Not rated', tone: 'neutral', meaning: 'Inputs are missing or the score is undefined.' };
  }
  const known = ZONES[key]?.[label];
  if (known) return known;
  return { text: label.replace(/_/g, ' '), tone: 'neutral', meaning: 'Zone reported by the scoring model.' };
}

/** Display string for a score value. Piotroski is out of nine, CHS is a probability. */
export function formatScoreValue(key: string, value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  if (key === 'piotroski_f') return `${Math.round(value)} / 9`;
  if (key === 'chs') {
    const pct = value * 100;
    const digits = pct >= 10 ? 1 : pct >= 1 ? 2 : 4;
    return `${pct.toFixed(digits)}%`;
  }
  return value.toFixed(2);
}

/**
 * Table of the five distress and quality scores for the selected year, each with its value,
 * zone chip (from the score label) and a short interpretation.
 */
export const HealthScoresFigure: React.FC<HealthScoresFigureProps> = ({ fy, analysis }) => {
  if (!analysis?.scores) return null;
  const scores = analysis.scores;
  const hasAny = HEALTH_SCORE_ROWS.some((r) => {
    const s = scores[r.key];
    return s !== undefined && (s.value !== null || s.label !== null);
  });
  if (!hasAny) return null;

  return (
    <FigureFrame title={`Health and distress scores, ${fyLabel(fy)}`}>
      <div className="-mx-1 overflow-x-auto px-1" role="region" aria-label="Health and distress scores" tabIndex={0}>
        <table className="w-full min-w-[32rem] text-sm">
          <caption className="sr-only">Financial health and distress scores for {fyLabel(fy)}</caption>
          <thead>
            <tr className="border-b border-zinc-200 text-xs font-semibold text-zinc-600">
              <th scope="col" className="py-2 pr-3 text-left">Score</th>
              <th scope="col" className="px-2 py-2 text-right">Value</th>
              <th scope="col" className="px-2 py-2 text-left">Zone</th>
              <th scope="col" className="py-2 pl-3 text-left">What it means</th>
            </tr>
          </thead>
          <tbody>
            {HEALTH_SCORE_ROWS.map((row) => {
              const result = scores[row.key];
              const ok = result?.status === 'ok';
              const value = ok && typeof result?.value === 'number' ? result.value : null;
              const zone = zoneFor(row.key, result);
              return (
                <tr key={row.key} className="border-b border-zinc-100 last:border-0">
                  <th scope="row" className="py-2 pr-3 text-left font-medium text-zinc-900">
                    {row.name}
                  </th>
                  <td className="px-2 py-2 text-right font-medium tabular-nums text-zinc-900">
                    {formatScoreValue(row.key, value)}
                  </td>
                  <td className="px-2 py-2">
                    <Badge tone={zone.tone}>{zone.text}</Badge>
                  </td>
                  <td className="py-2 pl-3 text-xs leading-relaxed text-zinc-600">{zone.meaning}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </FigureFrame>
  );
};

export default HealthScoresFigure;
