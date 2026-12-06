/**
 * Maps report section ids (as produced by the backend `_id_for_heading`) to the figure set
 * shown under that section. Pure module: no React, so the mapping is easy to test.
 */
import type { AnalysisResponse, CompanyFinancialsResponse } from '../../api';
import { SCORECARD_SPECS } from './ScorecardFigure';
import { anyRatioValue, factSeries, hasAnyValue, recentYears } from './reportData';
import { PROFITABILITY_RATIO_KEYS } from './ProfitabilityFigures';

/** Section ids the figures know about. `risks` (qualitative) is intentionally absent. */
export const FIGURE_SECTION_IDS = [
  'summary',
  'overview',
  'profitability',
  'liquidity',
  'leverage',
  'efficiency',
  'cash_flow',
  'health_scores',
  'peers',
  'red_flags',
  'bottom_line',
] as const;

export type FigureSectionId = (typeof FIGURE_SECTION_IDS)[number];

export const FIGURE_KINDS = [
  'overview',
  'profitability',
  'liquidity',
  'leverage',
  'efficiency',
  'cash_flow',
  'health_scores',
  'peers',
  'red_flags',
  'scorecard',
] as const;

export type FigureKind = (typeof FIGURE_KINDS)[number];

/** Which figure component a section id renders. */
export const FIGURE_KIND_BY_SECTION: Record<FigureSectionId, FigureKind> = {
  summary: 'overview',
  overview: 'overview',
  profitability: 'profitability',
  liquidity: 'liquidity',
  leverage: 'leverage',
  efficiency: 'efficiency',
  cash_flow: 'cash_flow',
  health_scores: 'health_scores',
  peers: 'peers',
  red_flags: 'red_flags',
  bottom_line: 'scorecard',
};

/** Backend titles (lower-cased) to ids, copied from insight/sections.py and insight/full_report.py. */
const TITLE_IDS: Readonly<Record<string, string>> = {
  'executive summary': 'summary',
  'bottom line': 'bottom_line',
  'executive overview': 'overview',
  'profitability & margins': 'profitability',
  'liquidity & working capital': 'liquidity',
  'solvency & capital structure': 'leverage',
  'operating efficiency': 'efficiency',
  'cash flow & capital allocation': 'cash_flow',
  'financial health & distress scores': 'health_scores',
  'industry peer benchmarking': 'peers',
  'red flags & risk signals': 'red_flags',
  'qualitative risk factors': 'risks',
};

/**
 * Section id for a heading title, mirroring backend `_id_for_heading`:
 * strip whitespace, `*` and `:` from the ends, lower-case, look up, else slugify.
 */
export function sectionIdForTitle(title: string): string {
  const norm = title.trim().replace(/^[*:]+|[*:]+$/g, '').trim().toLowerCase();
  const known = TITLE_IDS[norm];
  if (known !== undefined) return known;
  return norm.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'untitled';
}

/** Figure kind for a section id, or null for unknown ids and `risks`. */
export function figureKindFor(sectionId: string): FigureKind | null {
  return Object.prototype.hasOwnProperty.call(FIGURE_KIND_BY_SECTION, sectionId)
    ? FIGURE_KIND_BY_SECTION[sectionId as FigureSectionId]
    : null;
}

const SECTION_INPUTS: Partial<Record<FigureKind, { ratios: readonly string[]; facts: readonly string[] }>> = {
  overview: { ratios: ['gross_margin', 'current_ratio'], facts: ['revenue', 'net_income'] },
  profitability: { ratios: PROFITABILITY_RATIO_KEYS, facts: [] },
  liquidity: { ratios: ['current_ratio', 'quick_ratio', 'cash_ratio', 'dso'], facts: [] },
  leverage: { ratios: ['debt_to_equity', 'liabilities_to_assets', 'interest_coverage'], facts: [] },
  efficiency: { ratios: ['asset_turnover', 'inventory_turnover', 'receivables_turnover', 'dso'], facts: [] },
  cash_flow: {
    ratios: ['free_cash_flow', 'operating_cash_flow_margin', 'fcf_margin', 'cash_conversion'],
    facts: ['operating_cash_flow'],
  },
};

/**
 * True when the figure kind has at least one plotted value to show.
 * Used by ReportFigures to render nothing (not an empty wrapper) when there is no data.
 */
export function kindHasData(
  kind: FigureKind,
  fy: number,
  financials: CompanyFinancialsResponse | null | undefined,
  analysis: AnalysisResponse | null | undefined,
): boolean {
  switch (kind) {
    case 'health_scores':
      return Object.values(analysis?.scores ?? {}).some((s) => s.value !== null || s.label !== null);
    case 'peers':
      return Object.keys(analysis?.peers ?? {}).length > 0;
    case 'red_flags':
      return analysis != null;
    case 'scorecard': {
      if (!financials) return false;
      const keys = SCORECARD_SPECS.map((s) => s.metric);
      return anyRatioValue(financials, [fy], keys);
    }
    default: {
      const spec = SECTION_INPUTS[kind];
      if (!spec || !financials) return false;
      const years = recentYears(financials, fy);
      if (years.length === 0) return false;
      return (
        anyRatioValue(financials, years, spec.ratios) ||
        spec.facts.some((item) => hasAnyValue(factSeries(financials, years, item)))
      );
    }
  }
}
