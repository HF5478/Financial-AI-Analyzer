import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup } from '@testing-library/react';
import Compare, { betterSide, commonYears, buildTrendData, formatNumeric } from './Compare';
import * as api from '../api';
import type { AnalysisResponse, CompanyFinancialsResponse, CompanyResponse } from '../api';

vi.mock('recharts', async () => {
  const original = await vi.importActual<Record<string, any>>('recharts');
  return {
    ...original,
    ResponsiveContainer: ({ children }: { children?: React.ReactNode }) => (
      <div data-testid="mock-responsive-container" style={{ width: 800, height: 400 }}>
        {children}
      </div>
    ),
  };
});

const co = (ticker: string, name: string): CompanyResponse => ({
  ticker,
  name,
  cik: 1,
  sic: 1,
  sic_description: 'x',
});
const A = co('AAA', 'Alpha Corp');
const B = co('BBB', 'Beta Inc');

const ratio = (value: number | null, unit = 'pct', status = 'ok') => ({ value, unit, status, inputs: {} });
const fact = (value: number) => ({
  item: 'revenue',
  fiscal_year: 0,
  value,
  unit: 'USD',
  concept: '',
  accession: '',
  period_end: '',
});

const finA: CompanyFinancialsResponse = {
  ticker: 'AAA',
  fiscal_years: [2022, 2023, 2024],
  facts: { 2022: { revenue: fact(10e9) }, 2023: { revenue: fact(12e9) }, 2024: { revenue: fact(14e9) } },
  ratios: {
    2022: { net_margin: ratio(5) },
    2023: { net_margin: ratio(6) },
    2024: {
      net_margin: ratio(10),
      debt_to_equity: ratio(2.0, 'x'),
      current_ratio: ratio(null, 'x', 'missing_input'),
      roa: ratio(4),
    },
  },
};
const finB: CompanyFinancialsResponse = {
  ticker: 'BBB',
  fiscal_years: [2023, 2024],
  facts: { 2023: { revenue: fact(20e9) }, 2024: { revenue: fact(22e9) } },
  ratios: {
    2023: { net_margin: ratio(8) },
    2024: {
      net_margin: ratio(7),
      debt_to_equity: ratio(1.0, 'x'),
      current_ratio: ratio(1.5, 'x'),
      roa: ratio(4),
    },
  },
};

const analysis = (ticker: string, z: number | null, flags: number): AnalysisResponse => ({
  ticker,
  fy: 2024,
  scores: {
    altman_z2: {
      name: 'altman_z2',
      value: z,
      label: z === null ? null : 'safe',
      components: {},
      status: z === null ? 'missing_input' : 'ok',
    },
    piotroski_f: { name: 'piotroski_f', value: 7, label: 'strong', components: {}, status: 'ok' },
    beneish_m: { name: 'beneish_m', value: -2.5, label: 'non_manipulator', components: {}, status: 'ok' },
  },
  flags: Array.from({ length: flags }, (_, i) => ({
    id: `f${i}`,
    severity: 'warning' as const,
    title: 't',
    description: 'd',
    evidence_ids: [],
  })),
  peers: {},
  tone: null,
});

describe('Compare helpers', () => {
  it('betterSide respects direction and ignores ties/missing', () => {
    expect(betterSide('net_margin', 10, 7)).toBe('a');
    expect(betterSide('debt_to_equity', 2, 1)).toBe('b');
    expect(betterSide('dso', 30, 45)).toBe('a');
    expect(betterSide('roa', 4, 4)).toBeNull();
    expect(betterSide('roa', null, 4)).toBeNull();
    expect(betterSide('unknown_ratio', 1, 2)).toBeNull();
  });

  it('commonYears returns the descending intersection', () => {
    expect(commonYears([2022, 2023, 2024], [2023, 2024, 2025])).toEqual([2024, 2023]);
  });

  it('formatNumeric shows n/a, never 0, for missing values', () => {
    expect(formatNumeric(null, 'pct')).toBe('n/a');
    expect(formatNumeric(undefined)).toBe('n/a');
    expect(formatNumeric(NaN)).toBe('n/a');
    expect(formatNumeric(0, 'pct')).toBe('0.0%');
  });

  it('buildTrendData keeps nulls for years a company lacks', () => {
    const data = buildTrendData(finA, finB);
    expect(data.map((d) => d.fy)).toEqual([2022, 2023, 2024]);
    expect(data[0].revenueB).toBeNull();
    expect(data[0].netMarginB).toBeNull();
    expect(data[2].revenueA).toBe(14);
    expect(data[2].netMarginB).toBe(7);
  });
});

describe('Compare page', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getFinancials').mockImplementation(async (t: string) => (t === 'AAA' ? finA : finB));
    vi.spyOn(api, 'getAnalysis').mockImplementation(async (t: string) =>
      t === 'AAA' ? analysis('AAA', 3.1, 2) : analysis('BBB', null, 0),
    );
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('prompts to pick companies and still shows the disclaimer', () => {
    render(<Compare />);
    expect(screen.getByText(/Pick two companies/i)).toBeInTheDocument();
    expect(screen.getAllByRole('note').length).toBeGreaterThan(0);
  });

  it('renders ratios with correct highlighting and n/a for missing', async () => {
    render(<Compare initialA={A} initialB={B} />);
    await waitFor(() => expect(screen.getByTestId('compare-ratio-table')).toBeInTheDocument());

    // Net margin: higher better, A=10 vs B=7
    expect(screen.getByTestId('ratio-net_margin-a')).toHaveAttribute('data-better', 'true');
    expect(screen.getByTestId('ratio-net_margin-b')).toHaveAttribute('data-better', 'false');
    // D/E: lower better, B wins
    expect(screen.getByTestId('ratio-debt_to_equity-b')).toHaveAttribute('data-better', 'true');
    expect(screen.getByTestId('ratio-debt_to_equity-a')).toHaveAttribute('data-better', 'false');
    // Tie: no highlight
    expect(screen.getByTestId('ratio-roa-a')).toHaveAttribute('data-better', 'false');
    expect(screen.getByTestId('ratio-roa-b')).toHaveAttribute('data-better', 'false');
    // Missing: n/a, nobody highlighted
    expect(screen.getByTestId('ratio-current_ratio-a')).toHaveTextContent('n/a');
    expect(screen.getByTestId('ratio-current_ratio-b')).toHaveAttribute('data-better', 'false');
    expect(screen.getByTestId('compare-chart')).toBeInTheDocument();
  });

  it('only offers fiscal years both companies have', async () => {
    render(<Compare initialA={A} initialB={B} />);
    const select = (await screen.findByLabelText(/Fiscal Year/i)) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(['2024', '2023']);
  });

  it('shows health scores, labels, flag counts and n/a for missing score', async () => {
    render(<Compare initialA={A} initialB={B} />);
    await waitFor(() => expect(screen.getByTestId('flags-a')).toHaveTextContent('2'));
    expect(screen.getByTestId('flags-b')).toHaveTextContent('0');
    expect(screen.getByTestId('score-altman_z2-a')).toHaveTextContent('3.10');
    expect(screen.getByTestId('score-altman_z2-a')).toHaveTextContent('safe');
    expect(screen.getByTestId('score-altman_z2-b')).toHaveTextContent('n/a');
    expect(screen.getByTestId('score-piotroski_f-a')).toHaveTextContent('7');
    expect(screen.getByTestId('score-beneish_m-b')).toHaveTextContent('non manipulator');
  });

  it('refetches analysis when the year changes', async () => {
    render(<Compare initialA={A} initialB={B} />);
    const select = await screen.findByLabelText(/Fiscal Year/i);
    await waitFor(() => expect(api.getAnalysis).toHaveBeenCalledWith('AAA', 2024));
    fireEvent.change(select, { target: { value: '2023' } });
    await waitFor(() => expect(api.getAnalysis).toHaveBeenCalledWith('BBB', 2023));
  });

  it('reports when there are no common fiscal years', async () => {
    vi.spyOn(api, 'getFinancials').mockImplementation(async (t: string) =>
      t === 'AAA' ? { ...finA, fiscal_years: [2020] } : finB,
    );
    render(<Compare initialA={A} initialB={B} />);
    expect(await screen.findByText(/no fiscal years in common/i)).toBeInTheDocument();
  });

  it('shows an error when financials fail to load', async () => {
    vi.spyOn(api, 'getFinancials').mockRejectedValue(new Error('boom'));
    render(<Compare initialA={A} initialB={B} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('boom');
  });

  it('searches and selects a company through the picker', async () => {
    const search = vi.spyOn(api, 'searchCompanies').mockResolvedValue([B]);
    render(<Compare initialA={A} />);
    fireEvent.change(screen.getByLabelText('Company B'), { target: { value: 'beta' } });
    const result = await screen.findByText('Beta Inc');
    expect(search).toHaveBeenCalledWith('beta');
    fireEvent.click(result);
    await waitFor(() => expect(screen.getByTestId('compare-ratio-table')).toBeInTheDocument());
  });
});
