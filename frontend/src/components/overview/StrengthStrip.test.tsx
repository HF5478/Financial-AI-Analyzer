import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { StrengthStrip, formatMultiple, ratioStatus } from './StrengthStrip';
import type { PeerStat, RatioValueResponse } from '../../api';

const rv = (value: number | null, status = 'ok'): RatioValueResponse => ({
  value,
  unit: 'x',
  status,
  inputs: {},
});

const peer = (percentile: number | null, peer_median: number | null = 1.2): PeerStat => ({
  value: null,
  peer_median,
  percentile,
  n: 80,
});

describe('ratioStatus', () => {
  it('ranks higher-is-better ratios by peer percentile', () => {
    expect(ratioStatus('current_ratio', 2.1, peer(90))).toEqual({ label: 'Strong', basis: 'peers' });
    expect(ratioStatus('current_ratio', 1.1, peer(50))).toEqual({ label: 'OK', basis: 'peers' });
    expect(ratioStatus('current_ratio', 0.7, peer(10))).toEqual({ label: 'Weak', basis: 'peers' });
  });

  it('inverts debt_to_equity so a low leverage percentile is Strong', () => {
    // Low debt-to-equity sits at a low percentile, which is good: 100 - 10 = 90.
    expect(ratioStatus('debt_to_equity', 0.3, peer(10))).toEqual({ label: 'Strong', basis: 'peers' });
    // High leverage at a high percentile is Weak: 100 - 95 = 5.
    expect(ratioStatus('debt_to_equity', 3.2, peer(95))).toEqual({ label: 'Weak', basis: 'peers' });
  });

  it('uses the 66 and 33 cut-offs on the directed score', () => {
    expect(ratioStatus('interest_coverage', 9, peer(66)).label).toBe('Strong');
    expect(ratioStatus('interest_coverage', 9, peer(65)).label).toBe('OK');
    expect(ratioStatus('interest_coverage', 9, peer(33)).label).toBe('OK');
    expect(ratioStatus('interest_coverage', 9, peer(32)).label).toBe('Weak');
  });

  it('falls back to thresholds when peers are missing', () => {
    expect(ratioStatus('current_ratio', 1.8)).toEqual({ label: 'Strong', basis: 'thresholds' });
    expect(ratioStatus('current_ratio', 1.2)).toEqual({ label: 'OK', basis: 'thresholds' });
    expect(ratioStatus('current_ratio', 0.8)).toEqual({ label: 'Weak', basis: 'thresholds' });
    expect(ratioStatus('cash_ratio', 0.6, null)).toEqual({ label: 'Strong', basis: 'thresholds' });
    expect(ratioStatus('interest_coverage', 2.5)).toEqual({ label: 'OK', basis: 'thresholds' });
  });

  it('treats low debt-to-equity as Strong and high as Weak under thresholds', () => {
    expect(ratioStatus('debt_to_equity', 0.4)).toEqual({ label: 'Strong', basis: 'thresholds' });
    expect(ratioStatus('debt_to_equity', 1.0)).toEqual({ label: 'OK', basis: 'thresholds' });
    expect(ratioStatus('debt_to_equity', 2.4)).toEqual({ label: 'Weak', basis: 'thresholds' });
  });

  it('marks negative leverage (negative equity) as Weak', () => {
    expect(ratioStatus('debt_to_equity', -0.4)).toEqual({ label: 'Weak', basis: 'thresholds' });
  });

  it('cannot rate a missing value', () => {
    expect(ratioStatus('current_ratio', null, peer(90))).toEqual({ label: null, basis: null });
    expect(ratioStatus('current_ratio', undefined)).toEqual({ label: null, basis: null });
    expect(ratioStatus('current_ratio', Number.NaN)).toEqual({ label: null, basis: null });
  });

  it('cannot rate a ratio with neither peers nor a threshold', () => {
    expect(ratioStatus('roe', 12)).toEqual({ label: null, basis: null });
  });

  it('ignores a non-finite percentile and falls back to thresholds', () => {
    expect(ratioStatus('current_ratio', 2, peer(null))).toEqual({ label: 'Strong', basis: 'thresholds' });
  });

  it('formats multiples and dashes', () => {
    expect(formatMultiple(1.234)).toBe('1.23x');
    expect(formatMultiple(null)).toBe('—');
  });
});

describe('StrengthStrip component', () => {
  const ratios = {
    current_ratio: rv(2.1),
    debt_to_equity: rv(0.8),
    interest_coverage: rv(3.4),
    cash_ratio: rv(0.3),
  };

  it('renders four chips with values, status text and peer medians', () => {
    const peers = {
      current_ratio: peer(90, 1.4),
      debt_to_equity: peer(20, 0.9),
      interest_coverage: peer(50, 6.0),
      cash_ratio: peer(40, 0.5),
    };
    render(<StrengthStrip ratios={ratios} peers={peers} />);

    expect(screen.getByRole('heading', { name: 'Financial Strength' })).toBeInTheDocument();

    const current = screen.getByTestId('strength-current_ratio');
    expect(within(current).getByText('Current ratio')).toBeInTheDocument();
    expect(within(current).getByText('2.10x')).toBeInTheDocument();
    expect(within(current).getByText('Peer median 1.40x')).toBeInTheDocument();
    expect(within(current).getByText('Strong')).toBeInTheDocument();

    // Debt to equity: percentile 20 is inverted to 80, so it is Strong.
    const debt = screen.getByTestId('strength-debt_to_equity');
    expect(within(debt).getByText('Strong')).toBeInTheDocument();
    expect(within(debt).getByText('vs peers')).toBeInTheDocument();

    const coverage = screen.getByTestId('strength-interest_coverage');
    expect(within(coverage).getByText('OK')).toBeInTheDocument();

    const cash = screen.getByTestId('strength-cash_ratio');
    expect(within(cash).getByText('OK')).toBeInTheDocument();
  });

  it('falls back to thresholds and omits peer medians when peers are not passed', () => {
    render(<StrengthStrip ratios={ratios} />);
    const current = screen.getByTestId('strength-current_ratio');
    expect(within(current).queryByText(/Peer median/)).toBeNull();
    expect(within(current).getByText('vs thresholds')).toBeInTheDocument();
    expect(within(current).getByText('Strong')).toBeInTheDocument();
  });

  it('shows a dash and not-rated text for a missing ratio', () => {
    render(
      <StrengthStrip
        ratios={{ current_ratio: rv(null, 'missing_input'), cash_ratio: rv(0.6) }}
        peers={{}}
      />,
    );
    const chip = screen.getByTestId('strength-current_ratio');
    expect(within(chip).getByText('—')).toBeInTheDocument();
    expect(within(chip).getByText('Not rated')).toBeInTheDocument();
    // The present ratio is still rated from thresholds.
    expect(within(screen.getByTestId('strength-cash_ratio')).getByText('Strong')).toBeInTheDocument();
  });

  it('shows the empty state when no strength ratios are present', () => {
    render(<StrengthStrip ratios={{}} />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
    expect(screen.queryByRole('list')).toBeNull();
  });

  it('shows the empty state when ratios are undefined', () => {
    render(<StrengthStrip />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
  });

  it('renders a skeleton while loading', () => {
    const { container } = render(<StrengthStrip loading ratios={ratios} />);
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(screen.queryByRole('list')).toBeNull();
  });
});
