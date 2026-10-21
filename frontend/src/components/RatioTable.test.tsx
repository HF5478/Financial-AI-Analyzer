import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { RatioTable } from './RatioTable';

describe('RatioTable', () => {
  it('RatioTable renders "missing input" badge for status missing_input', () => {
    const mockRatios = {
      gross_margin: {
        value: null,
        unit: 'pct',
        status: 'missing_input',
        inputs: {},
      },
    };

    render(<RatioTable ratios={mockRatios} />);

    const badge = screen.getByTestId('missing-input-badge');
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveTextContent('missing input');
  });

  it('renders normal ratios and formats units correctly', () => {
    const mockRatios = {
      gross_margin: {
        value: 42.5,
        unit: 'pct',
        status: 'ok',
        inputs: { gross_profit: 425, revenue: 1000 },
      },
      current_ratio: {
        value: 1.85,
        unit: 'x',
        status: 'ok',
        inputs: { current_assets: 185, current_liabilities: 100 },
      },
      dso: {
        value: 36.5,
        unit: 'days',
        status: 'ok',
        inputs: { receivables: 100, revenue: 1000 },
      },
    };

    render(<RatioTable ratios={mockRatios} />);

    expect(screen.getByText('Gross Margin')).toBeInTheDocument();
    expect(screen.getByText('42.5%')).toBeInTheDocument();

    expect(screen.getByText('Current Ratio')).toBeInTheDocument();
    expect(screen.getByText('1.85x')).toBeInTheDocument();

    expect(screen.getByText('Days Sales Outstanding')).toBeInTheDocument();
    expect(screen.getByText('36.5 days')).toBeInTheDocument();
  });

  it('renders undefined status appropriately', () => {
    const mockRatios = {
      interest_coverage: {
        value: null,
        unit: 'x',
        status: 'undefined',
        inputs: { operating_income: 100, interest_expense: 0 },
      },
    };

    render(<RatioTable ratios={mockRatios} />);

    const badge = screen.getByTestId('undefined-badge');
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveTextContent('undefined');
  });
});
