import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { PeersFigure, clampPercentile, orderedPeerKeys } from './PeersFigure';
import { makeAnalysis } from './testData';

describe('PeersFigure', () => {
  it('renders the peer radar and a percentile table', () => {
    render(<PeersFigure peers={makeAnalysis().peers} />);
    expect(screen.getByText('Figure · Peer position')).toBeInTheDocument();
    expect(screen.getByTestId('peer-radar')).toBeInTheDocument();
    expect(screen.getByText('Figure · Percentile by metric')).toBeInTheDocument();
  });

  it('lists company value, peer median and percentile per metric', () => {
    render(<PeersFigure peers={makeAnalysis().peers} />);
    const table = screen.getByRole('table', { name: 'Company value, peer median and percentile rank by metric' });
    expect(within(table).getByRole('rowheader', { name: /Net Margin/ })).toBeInTheDocument();
    // Net margin: company 14.0%, peer median 15.0%, percentile 80.
    const netRow = within(table).getByRole('rowheader', { name: /Net Margin/ }).closest('tr');
    expect(netRow).not.toBeNull();
    expect(within(netRow as HTMLElement).getByText('14.0%')).toBeInTheDocument();
    expect(within(netRow as HTMLElement).getByText('15.0%')).toBeInTheDocument();
    expect(within(netRow as HTMLElement).getByText('80')).toBeInTheDocument();
  });

  it('hints that a lower raw value is better for leverage', () => {
    render(<PeersFigure peers={makeAnalysis().peers} />);
    const table = screen.getByRole('table', { name: 'Company value, peer median and percentile rank by metric' });
    expect(within(table).getByText(/Lower is better/)).toBeInTheDocument();
  });

  it('renders nothing without peer data', () => {
    const { container: a } = render(<PeersFigure peers={null} />);
    expect(a).toBeEmptyDOMElement();
    const { container: b } = render(<PeersFigure peers={{}} />);
    expect(b).toBeEmptyDOMElement();
  });
});

describe('peer helpers', () => {
  it('orders known metrics first, then any unknown keys alphabetically', () => {
    const peers = makeAnalysis().peers;
    const extra = { zeta: { value: 1, peer_median: 1, percentile: 50, n: 3 }, alpha: { value: 1, peer_median: 1, percentile: 50, n: 3 } };
    const keys = orderedPeerKeys({ ...peers, ...extra });
    expect(keys.slice(-2)).toEqual(['alpha', 'zeta']);
    expect(keys.indexOf('gross_margin')).toBeLessThan(keys.indexOf('net_margin'));
  });

  it('clamps percentiles and rejects non-finite input', () => {
    expect(clampPercentile(120)).toBe(100);
    expect(clampPercentile(-5)).toBe(0);
    expect(clampPercentile(null)).toBeNull();
    expect(clampPercentile(Number.NaN)).toBeNull();
  });
});
