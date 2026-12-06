import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { SCORECARD_SPECS, ScorecardFigure, rateDimension, type ScorecardSpec } from './ScorecardFigure';
import { FY, makeAnalysis, makeFinancials } from './testData';

const spec = (partial: Partial<ScorecardSpec>): ScorecardSpec => ({
  dimension: 'Test',
  metric: 'm',
  unit: 'pct',
  strong: 10,
  ok: 0,
  ...partial,
});

describe('rateDimension', () => {
  it('uses the peer percentile when present (66 and 33 cut-offs)', () => {
    expect(rateDimension(spec({}), 5, 80)).toEqual({ label: 'Strong', basis: 'peers' });
    expect(rateDimension(spec({}), 5, 50)).toEqual({ label: 'OK', basis: 'peers' });
    expect(rateDimension(spec({}), 5, 10)).toEqual({ label: 'Weak', basis: 'peers' });
  });

  it('inverts the percentile for lower-is-better metrics', () => {
    const leverage = spec({ metric: 'debt_to_equity', lowerIsBetter: true, strong: 0.5, ok: 1.5, unit: 'x' });
    expect(rateDimension(leverage, 1.0, 30)).toEqual({ label: 'Strong', basis: 'peers' });
    expect(rateDimension(leverage, 1.0, 90)).toEqual({ label: 'Weak', basis: 'peers' });
  });

  it('falls back to fixed thresholds without a percentile', () => {
    expect(rateDimension(spec({ strong: 15, ok: 5 }), 14, null)).toEqual({ label: 'OK', basis: 'thresholds' });
    expect(rateDimension(spec({ strong: 15, ok: 5 }), 16, undefined)).toEqual({ label: 'Strong', basis: 'thresholds' });
    expect(rateDimension(spec({ strong: 15, ok: 5 }), 2, null)).toEqual({ label: 'Weak', basis: 'thresholds' });
  });

  it('thresholds for lower-is-better: lower is Strong', () => {
    const leverage = spec({ lowerIsBetter: true, strong: 0.5, ok: 1.5, unit: 'x' });
    expect(rateDimension(leverage, 0.4, null).label).toBe('Strong');
    expect(rateDimension(leverage, 1.2, null).label).toBe('OK');
    expect(rateDimension(leverage, 2.5, null).label).toBe('Weak');
  });

  it('always rates negative leverage (negative equity) as Weak, even with a good percentile', () => {
    const leverage = spec({ lowerIsBetter: true, strong: 0.5, ok: 1.5, unit: 'x' });
    expect(rateDimension(leverage, -0.3, 5)).toEqual({ label: 'Weak', basis: 'thresholds' });
  });

  it('does not rate a missing value', () => {
    expect(rateDimension(spec({}), null, 80)).toEqual({ label: null, basis: null });
  });

  it('defines six dimensions', () => {
    expect(SCORECARD_SPECS.map((s) => s.dimension)).toEqual([
      'Profitability',
      'Growth',
      'Liquidity',
      'Leverage',
      'Efficiency',
      'Cash flow',
    ]);
  });
});

describe('ScorecardFigure', () => {
  it('renders six chips with the value, a text rating and its basis', () => {
    render(<ScorecardFigure fy={FY} financials={makeFinancials()} analysis={makeAnalysis()} />);
    expect(screen.getByText('Figure · Scorecard')).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(6);

    const profitability = screen.getByTestId('scorecard-net_margin');
    expect(within(profitability).getByText('14.0%')).toBeInTheDocument();
    expect(within(profitability).getByText('Strong')).toBeInTheDocument();
    expect(within(profitability).getByText('vs peers')).toBeInTheDocument();

    const cashFlow = screen.getByTestId('scorecard-fcf_margin');
    expect(within(cashFlow).getByText('Strong')).toBeInTheDocument();
    expect(within(cashFlow).getByText('vs thresholds')).toBeInTheDocument();
  });

  it('says Not rated when the ratio is missing', () => {
    const financials = makeFinancials();
    financials.ratios[2024] = { ...financials.ratios[2024], current_ratio: { value: null, unit: 'x', status: 'missing_input', inputs: {} } };
    render(<ScorecardFigure fy={FY} financials={financials} analysis={makeAnalysis()} />);
    expect(within(screen.getByTestId('scorecard-current_ratio')).getByText('Not rated')).toBeInTheDocument();
  });

  it('renders nothing without financials or without any values for the year', () => {
    const { container: a } = render(<ScorecardFigure fy={FY} financials={null} />);
    expect(a).toBeEmptyDOMElement();
    const { container: b } = render(<ScorecardFigure fy={2010} financials={makeFinancials()} />);
    expect(b).toBeEmptyDOMElement();
  });
});
