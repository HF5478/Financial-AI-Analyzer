import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { PeerRadar, buildRadarData, describeRadar, percentileTier } from './PeerRadar';
import type { PeerStat } from '../../api';

// jsdom has no ResizeObserver (recharts' ResponsiveContainer needs one).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = ResizeObserverStub;

const stat = (percentile: number | null, value: number | null = 1): PeerStat => ({
  value,
  peer_median: 1,
  percentile,
  n: 120,
});

const fullPeers = (): Record<string, PeerStat> => ({
  net_margin: stat(80),
  roe: stat(60),
  revenue_growth: stat(45),
  current_ratio: stat(20),
  debt_to_equity: stat(30), // lower leverage percentile => better => 70 after inversion
  asset_turnover: stat(50),
});

describe('PeerRadar helpers', () => {
  it('classifies percentiles into Strong / Average / Weak at the documented cut-offs', () => {
    expect(percentileTier(66)).toBe('Strong');
    expect(percentileTier(100)).toBe('Strong');
    expect(percentileTier(65.9)).toBe('Average');
    expect(percentileTier(33)).toBe('Average');
    expect(percentileTier(32.9)).toBe('Weak');
    expect(percentileTier(0)).toBe('Weak');
  });

  it('builds six axes in order and inverts leverage', () => {
    const data = buildRadarData(fullPeers());
    expect(data.map((d) => d.axis)).toEqual([
      'Profitability',
      'Returns',
      'Growth',
      'Liquidity',
      'Leverage',
      'Efficiency',
    ]);
    const leverage = data.find((d) => d.axis === 'Leverage');
    expect(leverage).toMatchObject({ metric: 'debt_to_equity', percentile: 70, rawPercentile: 30, inverted: true });
    expect(data.find((d) => d.axis === 'Profitability')).toMatchObject({ percentile: 80, inverted: false, median: 50 });
  });

  it('skips axes with missing or non-finite percentiles', () => {
    const peers = fullPeers();
    peers.roe = stat(null);
    peers.revenue_growth = stat(Number.NaN);
    delete peers.asset_turnover;
    const axes = buildRadarData(peers).map((d) => d.axis);
    expect(axes).toEqual(['Profitability', 'Liquidity', 'Leverage']);
  });

  it('clamps out-of-range percentiles to 0 to 100', () => {
    const data = buildRadarData({ net_margin: stat(140), roe: stat(-5), current_ratio: stat(50) });
    expect(data.find((d) => d.axis === 'Profitability')?.percentile).toBe(100);
    expect(data.find((d) => d.axis === 'Returns')?.percentile).toBe(0);
  });

  it('returns no data when peers are undefined', () => {
    expect(buildRadarData(undefined)).toEqual([]);
  });

  it('describes every axis for assistive technology', () => {
    const text = describeRadar(buildRadarData(fullPeers()));
    expect(text).toContain('Leverage 70');
    expect(text).toContain('Dashed line marks the peer median at 50');
  });
});

describe('PeerRadar component', () => {
  it('renders the legend with percentile and tier badge per axis', () => {
    render(<PeerRadar peers={fullPeers()} />);
    expect(screen.getByRole('heading', { name: 'Peer Position' })).toBeInTheDocument();

    const legend = screen.getByTestId('peer-radar-legend');
    const items = within(legend).getAllByRole('listitem');
    expect(items).toHaveLength(6);

    const profitability = items[0]!;
    expect(within(profitability).getByText('80')).toBeInTheDocument();
    expect(within(profitability).getByText('Strong')).toBeInTheDocument();

    const leverage = items[4]!;
    expect(within(leverage).getByText('70')).toBeInTheDocument();
    expect(within(leverage).getByText('Strong')).toBeInTheDocument();
    expect(within(leverage).getByText(/scored inverted/)).toBeInTheDocument();

    const liquidity = items[3]!;
    expect(within(liquidity).getByText('Weak')).toBeInTheDocument();
  });

  it('labels the chart with an accessible description', () => {
    render(<PeerRadar peers={fullPeers()} />);
    expect(screen.getByRole('img')).toHaveAttribute('aria-label', expect.stringContaining('Profitability 80'));
  });

  it('shows the empty state when fewer than three axes have data', () => {
    render(<PeerRadar peers={{ net_margin: stat(80), roe: stat(60) }} />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
    expect(screen.queryByRole('img')).toBeNull();
  });

  it('shows the empty state when peers are missing', () => {
    render(<PeerRadar />);
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
  });

  it('renders the error state with the message', () => {
    render(<PeerRadar error="cohort lookup timed out" />);
    expect(screen.getByRole('alert')).toHaveTextContent('cohort lookup timed out');
  });

  it('renders a skeleton while loading', () => {
    const { container } = render(<PeerRadar loading peers={fullPeers()} />);
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(screen.queryByTestId('peer-radar-legend')).toBeNull();
  });
});
