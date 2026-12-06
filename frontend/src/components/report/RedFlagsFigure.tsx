import React from 'react';
import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import type { AnalysisResponse, RedFlag } from '../../api';
import { Badge, type BadgeTone } from '../ui/Badge';
import { FigureFrame } from './FigureFrame';

export interface RedFlagsFigureProps {
  fy: number;
  analysis?: AnalysisResponse | null;
}

export type Severity = RedFlag['severity'];

const SEVERITY_RANK: Record<Severity, number> = { high: 0, warning: 1, info: 2 };

const SEVERITY_META: Record<Severity, { text: string; tone: BadgeTone; icon: React.ReactNode }> = {
  high: { text: 'High', tone: 'rose', icon: <ShieldAlert aria-hidden="true" className="h-3.5 w-3.5" /> },
  warning: { text: 'Warning', tone: 'amber', icon: <AlertTriangle aria-hidden="true" className="h-3.5 w-3.5" /> },
  info: { text: 'Info', tone: 'sky', icon: <Info aria-hidden="true" className="h-3.5 w-3.5" /> },
};

/** Unknown severities from the backend are treated as info rather than breaking the list. */
const rankOf = (flag: RedFlag): number => SEVERITY_RANK[flag.severity] ?? SEVERITY_RANK.info;

/** Flags ordered high, then warning, then info. Stable within a severity. */
export function sortFlags(flags: readonly RedFlag[]): RedFlag[] {
  return flags
    .map((flag, index) => ({ flag, index }))
    .sort((a, b) => rankOf(a.flag) - rankOf(b.flag) || a.index - b.index)
    .map((x) => x.flag);
}

/** Count of flags per severity (every severity present, zero when absent). */
export function countBySeverity(flags: readonly RedFlag[]): Record<Severity, number> {
  const counts: Record<Severity, number> = { high: 0, warning: 0, info: 0 };
  for (const f of flags) {
    const key: Severity = f.severity in counts ? f.severity : 'info';
    counts[key] += 1;
  }
  return counts;
}

/**
 * Compact list of rule-based red flags with severity chips (icon plus text, never colour alone).
 * With no flags it shows an explicit healthy state rather than an empty box.
 */
export const RedFlagsFigure: React.FC<RedFlagsFigureProps> = ({ fy, analysis }) => {
  if (!analysis) return null;
  const flags = analysis.flags ?? [];

  if (flags.length === 0) {
    return (
      <FigureFrame title="Flags by severity">
        <div
          role="status"
          className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-200"
        >
          <CheckCircle2 aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <div>
            <p className="text-sm font-semibold">No red flags</p>
            <p className="mt-0.5 text-xs">No rule-based warning fired for FY{fy}.</p>
          </div>
        </div>
      </FigureFrame>
    );
  }

  const counts = countBySeverity(flags);
  const ordered = sortFlags(flags);

  return (
    <FigureFrame title="Flags by severity">
      <p className="flex flex-wrap gap-2 text-xs text-zinc-600" aria-label="Flag counts">
        <span className="font-medium text-zinc-900">{flags.length} {flags.length === 1 ? 'flag' : 'flags'}</span>
        <span>· High {counts.high}</span>
        <span>· Warning {counts.warning}</span>
        <span>· Info {counts.info}</span>
      </p>
      <ul className="divide-y divide-zinc-100">
        {ordered.map((flag, index) => {
          const meta = SEVERITY_META[flag.severity] ?? SEVERITY_META.info;
          return (
            <li key={`${flag.id}-${index}`} className="flex flex-col gap-1.5 py-3 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={meta.tone} className="gap-1">
                  {meta.icon}
                  {meta.text}
                </Badge>
                <p className="min-w-0 break-words text-sm font-medium text-zinc-900">{flag.title}</p>
              </div>
              {flag.description && <p className="break-words text-xs leading-relaxed text-zinc-600">{flag.description}</p>}
              {flag.evidence_ids.length > 0 && (
                <p className="text-[11px] text-zinc-500">
                  Evidence: <span className="font-mono break-all">{flag.evidence_ids.join(', ')}</span>
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </FigureFrame>
  );
};

export default RedFlagsFigure;
