import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { PeerBenchmarking } from './PeerBenchmarking';
import { PeerStat } from '../api';

describe('PeerBenchmarking Component', () => {
  it('renders loading state when loading=true', () => {
    render(<PeerBenchmarking loading={true} />);
    expect(screen.getByTestId('peers-loading')).toBeInTheDocument();
    expect(screen.getByText(/Calculating Peer Benchmarking & Percentiles/i)).toBeInTheDocument();
  });

  it('renders error state when error is provided', () => {
    render(<PeerBenchmarking error="Network error loading peer cohort" />);
    expect(screen.getByTestId('peers-error')).toBeInTheDocument();
    expect(screen.getByText('Failed to Load Peer Benchmarking')).toBeInTheDocument();
    expect(screen.getByText('Network error loading peer cohort')).toBeInTheDocument();
  });

  it('renders empty state when peers map is empty', () => {
    render(<PeerBenchmarking peers={{}} fy={2024} />);
    expect(screen.getByTestId('peers-empty')).toBeInTheDocument();
    expect(screen.getByText('No Peer Benchmarking Available')).toBeInTheDocument();
  });

  it('renders table with company value, peer median, percentile progress bar, and cohort size n', () => {
    const mockPeers: Record<string, PeerStat> = {
      gross_margin: {
        value: 46.2,
        peer_median: 41.5,
        percentile: 75.0,
        n: 8,
      },
      current_ratio: {
        value: 1.45,
        peer_median: 1.20,
        percentile: 60.0,
        n: 8,
      },
      net_margin: {
        value: 26.4,
        peer_median: 15.0,
        percentile: 85.0,
        n: 8,
      },
      debt_to_equity: {
        value: 1.82,
        peer_median: 1.50,
        percentile: 20.0,
        n: 7,
      },
    };

    render(
      <PeerBenchmarking
        peers={mockPeers}
        fy={2024}
        ticker="AAPL"
      />
    );

    // Header info
    expect(screen.getByText(/Industry Peer Benchmarking \(FY 2024\)/i)).toBeInTheDocument();
    expect(screen.getByText('4 Ratios Benchmarked')).toBeInTheDocument();

    // Table presence
    expect(screen.getByTestId('peer-benchmarking-table')).toBeInTheDocument();
    expect(screen.getByText('AAPL Value')).toBeInTheDocument();

    // Gross Margin row
    expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
    expect(screen.getByText('Gross Margin')).toBeInTheDocument();
    expect(screen.getByText('46.2%')).toBeInTheDocument();
    expect(screen.getByText('41.5%')).toBeInTheDocument();
    expect(screen.getByText('75.0th percentile')).toBeInTheDocument();
    expect(screen.getAllByText('Top Quartile (≥ 75th)').length).toBe(2);

    // Check progress bar style
    const gmFill = screen.getByTestId('percentile-fill-gross_margin');
    expect(gmFill).toHaveStyle({ width: '75%' });

    // Current ratio row
    expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
    expect(screen.getByText('Current Ratio')).toBeInTheDocument();
    expect(screen.getByText('1.45x')).toBeInTheDocument();
    expect(screen.getByText('1.20x')).toBeInTheDocument();
    expect(screen.getByText('60.0th percentile')).toBeInTheDocument();
    expect(screen.getByText('Above Median (50–74th)')).toBeInTheDocument();

    // Debt to equity row
    expect(screen.getByTestId('peer-stat-debt_to_equity')).toBeInTheDocument();
    expect(screen.getByText('Debt to Equity')).toBeInTheDocument();
    expect(screen.getByText('Bottom Quartile (< 25th)')).toBeInTheDocument();

    // Cohort sizes
    expect(screen.getAllByText('n = 8').length).toBe(3);
    expect(screen.getByText('n = 7')).toBeInTheDocument();
  });

  it('handles null company value gracefully and displays N/A percentile', () => {
    const mockPeers: Record<string, PeerStat> = {
      dso: {
        value: null,
        peer_median: 45.2,
        percentile: null,
        n: 6,
      },
    };

    render(<PeerBenchmarking peers={mockPeers} fy={2024} />);

    expect(screen.getByTestId('peer-stat-dso')).toBeInTheDocument();
    expect(screen.getByText('—')).toBeInTheDocument();
    expect(screen.getByText('45.2 days')).toBeInTheDocument();
    expect(screen.getAllByText('N/A').length).toBeGreaterThan(0);
    expect(screen.queryByTestId('percentile-fill-dso')).not.toBeInTheDocument();
    expect(screen.getByText('n = 6')).toBeInTheDocument();
  });

  it('filters ratios by category button click', () => {
    const mockPeers: Record<string, PeerStat> = {
      gross_margin: { value: 45.0, peer_median: 40.0, percentile: 70.0, n: 5 },
      current_ratio: { value: 1.5, peer_median: 1.2, percentile: 60.0, n: 5 },
    };

    render(<PeerBenchmarking peers={mockPeers} fy={2024} />);

    expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
    expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();

    // Click 'Liquidity' category button
    const liquidityBtn = screen.getByRole('button', { name: /liquidity/i });
    fireEvent.click(liquidityBtn);

    expect(screen.queryByTestId('peer-stat-gross_margin')).not.toBeInTheDocument();
    expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();

    // Click 'All' category button
    const allBtn = screen.getByRole('button', { name: /all/i });
    fireEvent.click(allBtn);

    expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
    expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
  });

  it('searches ratios dynamically via search input', () => {
    const mockPeers: Record<string, PeerStat> = {
      gross_margin: { value: 45.0, peer_median: 40.0, percentile: 70.0, n: 5 },
      operating_margin: { value: 25.0, peer_median: 20.0, percentile: 65.0, n: 5 },
      current_ratio: { value: 1.5, peer_median: 1.2, percentile: 60.0, n: 5 },
    };

    render(<PeerBenchmarking peers={mockPeers} fy={2024} />);

    const searchInput = screen.getByPlaceholderText(/search ratios/i);
    fireEvent.change(searchInput, { target: { value: 'gross' } });

    expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
    expect(screen.queryByTestId('peer-stat-operating_margin')).not.toBeInTheDocument();
    expect(screen.queryByTestId('peer-stat-current_ratio')).not.toBeInTheDocument();
  });
});
