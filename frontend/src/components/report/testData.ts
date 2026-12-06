/** Fixtures shaped like the real CompanyFinancialsResponse / AnalysisResponse. Test-only. */
import type {
  AnalysisResponse,
  CompanyFinancialsResponse,
  FactValueResponse,
  PeerStat,
  RatioValueResponse,
  RedFlag,
  ScoreResult,
} from '../../api';

export const FY = 2024;
export const YEARS = [2020, 2021, 2022, 2023, 2024];

const fact = (item: string, fiscal_year: number, value: number): FactValueResponse => ({
  item,
  fiscal_year,
  value,
  unit: 'USD',
  concept: '',
  accession: '',
  period_end: '',
});

const ratio = (value: number | null, unit: string, status = 'ok'): RatioValueResponse => ({
  value,
  unit,
  status,
  inputs: {},
});

/**
 * Five fiscal years with a steady trend: gross margin 40 to 44, net margin 10 to 14,
 * current ratio 1.5 to 1.9, debt to equity 1.2 down to 1.0, DSO 45 down to 41.
 */
export function makeFinancials(years: readonly number[] = YEARS): CompanyFinancialsResponse {
  const facts: CompanyFinancialsResponse['facts'] = {};
  const ratios: CompanyFinancialsResponse['ratios'] = {};
  years.forEach((fy, i) => {
    facts[fy] = {
      revenue: fact('revenue', fy, 1e9 * (100 + 10 * i)),
      net_income: fact('net_income', fy, 1e8 * (10 + i)),
      operating_cash_flow: fact('operating_cash_flow', fy, 1.5e8 * (10 + i)),
    };
    ratios[fy] = {
      gross_margin: ratio(40 + i, 'pct'),
      operating_margin: ratio(20 + i, 'pct'),
      net_margin: ratio(10 + i, 'pct'),
      roa: ratio(6 + 0.1 * i, 'pct'),
      roe: ratio(15 + i, 'pct'),
      current_ratio: ratio(1.5 + 0.1 * i, 'x'),
      quick_ratio: ratio(1.0 + 0.05 * i, 'x'),
      cash_ratio: ratio(0.5, 'x'),
      debt_to_equity: ratio(1.2 - 0.05 * i, 'x'),
      liabilities_to_assets: ratio(60 - i, 'pct'),
      interest_coverage: ratio(8 + i, 'x'),
      asset_turnover: ratio(0.9, 'x'),
      inventory_turnover: ratio(6, 'x'),
      receivables_turnover: ratio(7, 'x'),
      dso: ratio(45 - i, 'days'),
      operating_cash_flow_margin: ratio(18, 'pct'),
      free_cash_flow: ratio(2e9 + i * 1e8, 'USD'),
      fcf_margin: ratio(12, 'pct'),
      cash_conversion: ratio(1.2, 'x'),
      revenue_growth: ratio(8, 'pct'),
      net_income_growth: ratio(9, 'pct'),
    };
  });
  return { ticker: 'TEST', fiscal_years: [...years], facts, ratios };
}

/** Financials with no usable data at all (every ratio missing). */
export function makeEmptyFinancials(): CompanyFinancialsResponse {
  return { ticker: 'TEST', fiscal_years: [], facts: {}, ratios: {} };
}

const score = (
  name: string,
  value: number | null,
  label: string | null,
  status: ScoreResult['status'] = 'ok',
): ScoreResult => ({ name, value, label, components: {}, status, notes: [] });

const peer = (value: number | null, percentile: number | null, peer_median: number | null = null): PeerStat => ({
  value,
  peer_median,
  percentile,
  n: 40,
});

export const FLAGS: RedFlag[] = [
  {
    id: 'altman_distress',
    severity: 'high',
    title: 'Altman Z-score in grey zone',
    description: 'Z-score sits between the distress and safe cut-offs.',
    evidence_ids: ['ev-altman'],
  },
  {
    id: 'liabilities_outpace_assets',
    severity: 'warning',
    title: 'Liabilities growing faster than assets',
    description: 'Liabilities rose faster than total assets this year.',
    evidence_ids: [],
  },
  {
    id: 'tone_gap',
    severity: 'info',
    title: 'Filing tone differs from peers',
    description: 'Management tone is more cautious than the peer median.',
    evidence_ids: ['ev-tone-1', 'ev-tone-2'],
  },
];

export function makeAnalysis(overrides: Partial<AnalysisResponse> = {}): AnalysisResponse {
  return {
    ticker: 'TEST',
    fy: FY,
    scores: {
      altman_z2: score('altman_z2', 2.1, 'grey'),
      piotroski_f: score('piotroski_f', 7, 'strong'),
      beneish_m: score('beneish_m', -2.3, 'non_manipulator'),
      dechow_f: score('dechow_f', 1.4, 'above_normal'),
      chs: score('chs', 0.02, 'low'),
    },
    flags: FLAGS,
    peers: {
      gross_margin: peer(44, 70, 41),
      net_margin: peer(14, 80, 15),
      roe: peer(19, 60, 17),
      revenue_growth: peer(8, 55, 6),
      current_ratio: peer(1.9, 66, 1.4),
      debt_to_equity: peer(1.0, 30, 1.4),
      asset_turnover: peer(0.9, 45, 0.8),
    },
    ...overrides,
  };
}

/** Analysis with no score data, no flags and no peers (the "nothing to show" case). */
export function makeEmptyAnalysis(): AnalysisResponse {
  return {
    ticker: 'TEST',
    fy: FY,
    scores: {
      altman_z2: score('altman_z2', null, null, 'missing_input'),
      piotroski_f: score('piotroski_f', null, null, 'missing_input'),
      beneish_m: score('beneish_m', null, null, 'missing_input'),
      dechow_f: score('dechow_f', null, null, 'missing_input'),
      chs: score('chs', null, null, 'missing_input'),
    },
    flags: [],
    peers: {},
  };
}
