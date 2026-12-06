import React from 'react';
import type { PeerStat } from '../../api';
import { PeerRadar } from '../overview/PeerRadar';
import { RATIO_METADATA } from '../PeerBenchmarking';
import { formatRatioKey } from '../RatioTable';
import { FigureFrame } from './FigureFrame';
import { formatValue } from './reportData';

export interface PeersFigureProps {
  peers?: Record<string, PeerStat> | null;
}

/** Metrics where a smaller raw value is better. Shown as a hint beside the metric name. */
export const LOWER_IS_BETTER: ReadonlySet<string> = new Set(['debt_to_equity', 'liabilities_to_assets', 'dso']);

/** Peer metric keys in display order: known metrics first (in metadata order), then the rest. */
export function orderedPeerKeys(peers: Record<string, PeerStat>): string[] {
  const known = Object.keys(RATIO_METADATA).filter((k) => Object.prototype.hasOwnProperty.call(peers, k));
  const rest = Object.keys(peers)
    .filter((k) => !Object.prototype.hasOwnProperty.call(RATIO_METADATA, k))
    .sort();
  return [...known, ...rest];
}

/** Percentile clamped to 0 to 100, or null when not finite. */
export function clampPercentile(p: number | null | undefined): number | null {
  if (typeof p !== 'number' || !Number.isFinite(p)) return null;
  return Math.min(100, Math.max(0, p));
}

/**
 * Peer position: the existing PeerRadar, then a table of company value, peer median and
 * percentile rank per metric. The percentile is the company's rank on the raw metric.
 */
export const PeersFigure: React.FC<PeersFigureProps> = ({ peers }) => {
  if (!peers || Object.keys(peers).length === 0) return null;
  const keys = orderedPeerKeys(peers);

  return (
    <>
      <FigureFrame title="Peer position" bare caption="Source: SEC filings (XBRL) · peer cohort percentiles from computed ratios">
        <PeerRadar peers={peers} />
      </FigureFrame>
      <FigureFrame
        title="Percentile by metric"
        caption="Source: SEC filings (XBRL) · peer cohort percentiles from computed ratios. Percentile is the company's rank on the raw metric."
      >
        <div className="-mx-1 overflow-x-auto px-1" role="region" aria-label="Percentile by metric" tabIndex={0}>
          <table className="w-full min-w-[28rem] text-sm">
            <caption className="sr-only">Company value, peer median and percentile rank by metric</caption>
            <thead>
              <tr className="border-b border-zinc-200 text-xs font-semibold text-zinc-600">
                <th scope="col" className="py-2 pr-3 text-left">Metric</th>
                <th scope="col" className="px-2 py-2 text-right">Company</th>
                <th scope="col" className="px-2 py-2 text-right">Peer median</th>
                <th scope="col" className="py-2 pl-3 text-left">Percentile</th>
              </tr>
            </thead>
            <tbody>
              {keys.map((key) => {
                const stat = peers[key];
                const meta = RATIO_METADATA[key];
                const unit = meta?.unit ?? 'num';
                const pct = clampPercentile(stat?.percentile);
                const label = meta?.label ?? formatRatioKey(key);
                return (
                  <tr key={key} className="border-b border-zinc-100 last:border-0">
                    <th scope="row" className="py-2 pr-3 text-left font-medium text-zinc-900">
                      <span className="block">{label}</span>
                      <span className="block text-xs font-normal text-zinc-500">
                        {LOWER_IS_BETTER.has(key) ? 'Lower is better · ' : ''}
                        {stat ? `n = ${stat.n} peers` : 'No peer data'}
                      </span>
                    </th>
                    <td className="px-2 py-2 text-right tabular-nums text-zinc-900">
                      {formatValue(stat?.value ?? null, unit)}
                    </td>
                    <td className="px-2 py-2 text-right tabular-nums text-zinc-700">
                      {formatValue(stat?.peer_median ?? null, unit)}
                    </td>
                    <td className="py-2 pl-3">
                      {pct === null ? (
                        <span className="tabular-nums text-zinc-500">—<span className="sr-only"> Not available</span></span>
                      ) : (
                        <div className="flex items-center gap-2">
                          <div aria-hidden="true" className="h-2 w-20 shrink-0 overflow-hidden rounded-full bg-zinc-200 sm:w-28">
                            <div className="h-full rounded-full bg-brand-600" style={{ width: `${pct}%` }} />
                          </div>
                          <span className="tabular-nums text-zinc-900">{Math.round(pct)}</span>
                          <span className="sr-only">percentile</span>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </FigureFrame>
    </>
  );
};

export default PeersFigure;
