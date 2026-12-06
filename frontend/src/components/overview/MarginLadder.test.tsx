import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import {
  MarginLadder,
  buildMarginRows,
  describeMarginChart,
  formatMarginDropOff,
  formatPercent,
  latestMarginRow,
} from './MarginLadder';
import type { RatioValueResponse } from '../../api';

// jsdom has no ResizeObserver (recharts' ResponsiveContainer needs one).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = ResizeObserverStub;

const rv = (value: number | null, status = 'ok'): RatioValueResponse => ({
  value,
  unit: 'pct',
  status,
  inputs: {},
});

type RatioMap = Record<number, Record<string, RatioValueResponse>>;

// Percent-unit values, as produced by the backend (gross_profit / revenue * 100).
const ratios: RatioMap = {
  2022: {
    gross_margin: rv(43.3),
    operating_margin: rv(30.3),
    net_margin: rv(25.9),
  },
  2023: {
    gross_margin: rv(44.1),
    operating_margin: rv(41.8),
    net_margin: rv(36.1),
  },
  2024: {
    gross_margin: rv(68.8),
    operating_margin: rv(45.6),
    net_margin: rv(36.1),
  },
};

describe('MarginLadder helpers', () => {
  it('builds ascending rows with percent-unit values unchanged', () => {
    const rows = buildMarginRows([2024, 2022, 2023], ratios);
    expect(rows.map((r) => r.label)).toEqual(['FY2022', 'FY2023', 'FY2024']);
    expect(rows[2]).toEqual({ fy: 2024, label: 'FY2024', gross: 68.8, operating: 45.6, net: 36.1 });
  });

  it('maps non-ok or non-finite ratios to null', () => {
    const rows = buildMarginRows([2024, 2025], {
      2024: {
        gross_margin: rv(null, 'missing_input'),
        operating_margin: rv(Number.NaN),
        net_margin: rv(12.5),
      },
    });
    expect(rows[0]).toMatchObject({ gross: null, operating: null, net: 12.5 });
    expect(rows[1]).toMatchObject({ gross: null, operating: null, net: null });
  });

  it('de-duplicates repeated fiscal years', () => {
    expect(buildMarginRows([2024, 2024], ratios)).toHaveLength(1);
  });

  it('finds the latest year that has any value', () => {
    const rows = buildMarginRows([2022, 2023, 2024, 2025], {
      ...ratios,
      2025: { gross_margin: rv(null, 'undefined') },
    });
    expect(latestMarginRow(rows)?.label).toBe('FY2024');
    expect(latestMarginRow([])).toBeNull();
  });

  it('formats the drop-off summary for the latest year', () => {
    const latest = latestMarginRow(buildMarginRows([2024], ratios));
    expect(formatMarginDropOff(latest)).toBe('Gross 68.8% → Operating 45.6% → Net 36.1%');
    expect(formatMarginDropOff(null)).toBeNull();
  });

  it('renders missing values as an em dash', () => {
    expect(formatPercent(null)).toBe('—');
    expect(formatPercent(Number.NaN)).toBe('—');
    expect(formatPercent(0)).toBe('0.0%');
  });

  it('describes the chart range and latest values', () => {
    const text = describeMarginChart(buildMarginRows([2022, 2023, 2024], ratios));
    expect(text).toContain('from FY2022 to FY2024');
    expect(text).toContain('gross 68.8%');
    expect(describeMarginChart(buildMarginRows([2024], {}))).toMatch(/no data/);
  });
});

describe('MarginLadder component', () => {
  it('shows the drop-off summary and an accessible chart description', () => {
    render(<MarginLadder fiscalYears={[2022, 2023, 2024]} ratios={ratios} />);

    expect(screen.getByRole('heading', { name: 'Margin Ladder' })).toBeInTheDocument();
    expect(screen.getByTestId('margin-drop-off')).toHaveTextContent(
      'FY2024 · Gross 68.8% → Operating 45.6% → Net 36.1%',
    );

    const chart = screen.getByRole('img');
    expect(chart).toHaveAttribute('aria-label', expect.stringContaining('Latest FY2024: gross 68.8%'));
  });

  it('exposes the plotted values in a screen-reader table', () => {
    render(<MarginLadder fiscalYears={[2022, 2023, 2024]} ratios={ratios} />);
    const table = screen.getByRole('table', { hidden: true });
    const rows = within(table).getAllByRole('row');
    // header + three fiscal years
    expect(rows).toHaveLength(4);
    expect(within(rows[3]!).getByRole('rowheader')).toHaveTextContent('FY2024');
    expect(within(rows[3]!).getByText('68.8%')).toBeInTheDocument();
  });

  it('shows the empty state when fewer than two years have data', () => {
    render(<MarginLadder fiscalYears={[2024]} ratios={{ 2024: ratios[2024]! }} />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
    expect(screen.queryByRole('img')).toBeNull();
  });

  it('shows the empty state when there are no fiscal years', () => {
    render(<MarginLadder fiscalYears={[]} ratios={{}} />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
  });

  it('renders a skeleton while loading', () => {
    const { container } = render(<MarginLadder fiscalYears={[]} ratios={{}} loading />);
    expect(screen.queryByText('Not enough data')).toBeNull();
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(screen.getByText('Loading…')).toBeInTheDocument();
  });

  it('applies the className to the card', () => {
    render(<MarginLadder fiscalYears={[2023, 2024]} ratios={ratios} className="custom-marker" />);
    expect(screen.getByTestId('margin-ladder')).toHaveClass('custom-marker');
    expect(screen.getByTestId('margin-ladder')).toHaveClass('rounded-2xl', 'shadow-card');
  });
});
