import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import {
  GrowthChart,
  buildGrowthRows,
  countPositiveYears,
  describeGrowthChart,
  formatGrowth,
} from './GrowthChart';
import type { FactValueResponse, RatioValueResponse } from '../../api';

// jsdom has no ResizeObserver (recharts' ResponsiveContainer needs one).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = ResizeObserverStub;

const fact = (fy: number, value: number, item = 'revenue'): FactValueResponse => ({
  item,
  fiscal_year: fy,
  value,
  unit: 'USD',
  concept: item,
  accession: `acc-${fy}`,
  period_end: `${fy}-12-31`,
});

const rv = (value: number | null, status = 'ok'): RatioValueResponse => ({
  value,
  unit: 'pct',
  status,
  inputs: {},
});

describe('GrowthChart helpers', () => {
  it('prefers backend growth ratios when they are ok', () => {
    const rows = buildGrowthRows(
      [2023, 2024],
      {},
      {
        2023: { revenue_growth: rv(5.5), net_income_growth: rv(-2.0) },
        2024: { revenue_growth: rv(12.3), net_income_growth: rv(40.0) },
      },
    );
    expect(rows).toEqual([
      { fy: 2023, label: 'FY2023', revenue: 5.5, netIncome: -2.0 },
      { fy: 2024, label: 'FY2024', revenue: 12.3, netIncome: 40.0 },
    ]);
  });

  it('derives growth from consecutive-year facts when the ratio is absent', () => {
    const facts = {
      2022: { revenue: fact(2022, 100e9), net_income: fact(2022, 20e9, 'net_income') },
      2023: { revenue: fact(2023, 120e9), net_income: fact(2023, 15e9, 'net_income') },
    };
    const rows = buildGrowthRows([2022, 2023], facts, {});
    expect(rows[0]).toEqual({ fy: 2022, label: 'FY2022', revenue: null, netIncome: null });
    expect(rows[1]?.revenue).toBeCloseTo(20, 6);
    // Negative move divides by |prev|: (15 - 20) / 20 = -25%.
    expect(rows[1]?.netIncome).toBeCloseTo(-25, 6);
  });

  it('uses the absolute prior value as the denominator for negative bases', () => {
    const facts = {
      2022: { net_income: fact(2022, -10e9, 'net_income') },
      2023: { net_income: fact(2023, 5e9, 'net_income') },
    };
    const rows = buildGrowthRows([2023], facts, {});
    // (5 - (-10)) / |-10| = +150%
    expect(rows[0]?.netIncome).toBeCloseTo(150, 6);
  });

  it('does not derive growth when the prior year is missing or zero', () => {
    const facts = {
      2021: { revenue: fact(2021, 0) },
      2022: { revenue: fact(2022, 10) },
      2024: { revenue: fact(2024, 30) },
    };
    const rows = buildGrowthRows([2022, 2024], facts, {});
    expect(rows[0]?.revenue).toBeNull(); // FY2022: prior-year (FY2021) revenue is zero
    expect(rows[1]?.revenue).toBeNull(); // FY2024: prior-year (FY2023) revenue is absent
  });

  it('ignores ratios that are not ok and falls back to facts', () => {
    const facts = {
      2022: { revenue: fact(2022, 50) },
      2023: { revenue: fact(2023, 75) },
    };
    const rows = buildGrowthRows([2023], facts, { 2023: { revenue_growth: rv(null, 'undefined') } });
    expect(rows[0]?.revenue).toBeCloseTo(50, 6);
  });

  it('counts positive years against years with known revenue growth', () => {
    const summary = countPositiveYears([
      { fy: 2021, label: 'FY2021', revenue: null, netIncome: 3 },
      { fy: 2022, label: 'FY2022', revenue: 4, netIncome: -1 },
      { fy: 2023, label: 'FY2023', revenue: -2, netIncome: -5 },
      { fy: 2024, label: 'FY2024', revenue: 9, netIncome: 2 },
    ]);
    expect(summary).toEqual({ positive: 2, total: 3 });
  });

  it('formats signed percentages and dashes for missing values', () => {
    expect(formatGrowth(12.345)).toBe('+12.3%');
    expect(formatGrowth(-4.06)).toBe('-4.1%');
    expect(formatGrowth(0)).toBe('0.0%');
    expect(formatGrowth(null)).toBe('—');
  });

  it('describes the chart span', () => {
    const rows = buildGrowthRows([2022, 2023, 2024], {}, {
      2022: { revenue_growth: rv(1) },
      2024: { revenue_growth: rv(2) },
    });
    expect(describeGrowthChart(rows)).toContain('FY2022 to FY2024');
    expect(describeGrowthChart([])).toMatch(/no data/);
  });
});

describe('GrowthChart component', () => {
  const ratios = {
    2022: { revenue_growth: rv(8.0), net_income_growth: rv(-3.0) },
    2023: { revenue_growth: rv(-2.5), net_income_growth: rv(-10.0) },
    2024: { revenue_growth: rv(6.25), net_income_growth: rv(12.0) },
  };

  it('renders the positive-years chip and accessible chart text', () => {
    render(<GrowthChart fiscalYears={[2022, 2023, 2024]} facts={{}} ratios={ratios} />);

    expect(screen.getByRole('heading', { name: 'Growth' })).toBeInTheDocument();
    expect(screen.getByText('+2 of 3 years positive')).toBeInTheDocument();
    expect(screen.getByRole('img')).toHaveAttribute('aria-label', expect.stringContaining('FY2022 to FY2024'));
  });

  it('exposes signed values in a screen-reader table', () => {
    render(<GrowthChart fiscalYears={[2022, 2023, 2024]} facts={{}} ratios={ratios} />);
    const table = screen.getByRole('table', { hidden: true });
    const row = within(table).getAllByRole('row')[2];
    expect(row).toBeDefined();
    expect(within(row!).getByText('-2.5%')).toBeInTheDocument();
    expect(within(row!).getByText('-10.0%')).toBeInTheDocument();
  });

  it('shows the empty state when no growth can be computed', () => {
    render(<GrowthChart fiscalYears={[2024]} facts={{}} ratios={{}} />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
    expect(screen.queryByText(/years positive/)).toBeNull();
  });

  it('renders a skeleton while loading', () => {
    const { container } = render(<GrowthChart fiscalYears={[]} facts={{}} ratios={{}} loading />);
    expect(screen.queryByText('Not enough data')).toBeNull();
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
  });
});
