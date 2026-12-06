import React from 'react';
import type { EarningsOutlookData } from '../../api';
import { EXPERIMENTAL_CAPTION, formatContribution, formatFraction, probTone } from '../ModelSignals';
import { Caption, EmptyNote, RendererProps } from './ViewShell';

const TONE_TEXT: Record<'up' | 'down' | 'neutral', string> = {
  up: 'text-emerald-700 bg-emerald-50 ring-1 ring-inset ring-emerald-200',
  down: 'text-rose-700 bg-rose-50 ring-1 ring-inset ring-rose-200',
  neutral: 'text-zinc-700 bg-zinc-100 ring-1 ring-inset ring-zinc-200',
};

/** Flatten primitive metric values for display; nested objects are shown as compact JSON. */
const metricText = (v: unknown): string => {
  if (typeof v === 'number') return Number.isFinite(v) ? v.toFixed(3) : 'n/a';
  if (v === null || v === undefined) return 'n/a';
  if (typeof v === 'string' || typeof v === 'boolean') return String(v);
  return JSON.stringify(v);
};

export const EarningsOutlookView: React.FC<RendererProps<EarningsOutlookData>> = ({ data }) => {
  if (data.items.length === 0) return <EmptyNote>No earnings outlook available.</EmptyNote>;
  const metricEntries = Object.entries(data.metrics ?? {});
  return (
    <div className="space-y-4">
      {data.items.map((item) => {
        const tone = probTone(item.prob_up);
        return (
          <div key={item.ticker} className="rounded-xl border border-zinc-200 bg-gradient-to-br from-white to-zinc-50 p-3 shadow-card" data-testid={`earnings-${item.ticker}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-zinc-900">
                {item.ticker}
                {item.fy !== null && <span className="ml-2 text-xs font-normal text-zinc-500">FY{item.fy}</span>}
              </span>
              <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold font-mono ${TONE_TEXT[tone]}`}>
                P(EPS up) {formatFraction(item.prob_up, 0) ?? '—'}
              </span>
            </div>
            {item.drivers.length > 0 && (
              <ul className="mt-2 space-y-1">
                {item.drivers.map((d, i) => {
                  const c = formatContribution(d.contribution);
                  return (
                    <li key={`${d.label}-${i}`} className="flex justify-between gap-2 text-xs text-zinc-700">
                      <span>{d.label}</span>
                      {c ? <span className={`font-mono ${c.className}`}>{c.arrow} {c.text}</span> : <span className="font-mono text-zinc-500">n/a</span>}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        );
      })}
      {metricEntries.length > 0 && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-2xs text-zinc-600">
          {metricEntries.map(([k, v]) => (
            <React.Fragment key={k}>
              <dt className="truncate">{k.replace(/_/g, ' ')}</dt>
              <dd className="font-mono text-right truncate">{metricText(v)}</dd>
            </React.Fragment>
          ))}
        </dl>
      )}
      <Caption>{EXPERIMENTAL_CAPTION}</Caption>
    </div>
  );
};

export default EarningsOutlookView;
