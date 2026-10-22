import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { Company } from './pages/Company';
import { PeerBenchmarking, formatValueWithUnit } from './components/PeerBenchmarking';
import * as api from './api';
import type { AnalysisResponse, CompanyFinancialsResponse, PeerStat } from './api';

// Mock Recharts ResponsiveContainer to prevent jsdom zero-dimension warnings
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

describe('Adversarial Test Suite: Task 14 Peer Benchmarking & Percentiles', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const mockFinancials: CompanyFinancialsResponse = {
    ticker: 'AAPL',
    fiscal_years: [2023, 2024],
    facts: {
      2023: {
        revenue: { item: 'revenue', fiscal_year: 2023, value: 383285000000, unit: 'USD', concept: 'Revenues', accession: '001', period_end: '2023-09-30' },
        total_assets: { item: 'total_assets', fiscal_year: 2023, value: 352583000000, unit: 'USD', concept: 'Assets', accession: '001', period_end: '2023-09-30' },
      },
      2024: {
        revenue: { item: 'revenue', fiscal_year: 2024, value: 391035000000, unit: 'USD', concept: 'Revenues', accession: '002', period_end: '2024-09-28' },
        total_assets: { item: 'total_assets', fiscal_year: 2024, value: 364980000000, unit: 'USD', concept: 'Assets', accession: '002', period_end: '2024-09-28' },
      },
    },
    ratios: {
      2024: {
        gross_margin: { value: 46.2, unit: 'pct', status: 'ok', inputs: {} },
        current_ratio: { value: 1.05, unit: 'x', status: 'ok', inputs: {} },
      },
    },
  };

  // =========================================================================
  // 1. api.getAnalysis Contract & Peer Benchmarking Network Defenses
  // =========================================================================
  describe('api.getAnalysis Contract & Network Defenses', () => {
    it('constructs correct endpoint URL with URL-encoded ticker and fy query parameters', async () => {
      const mockAnalysis: AnalysisResponse = {
        ticker: 'AAPL',
        fy: 2024,
        scores: {},
        flags: [],
        peers: {
          gross_margin: { value: 46.2, peer_median: 38.5, percentile: 78.0, n: 12 },
          current_ratio: { value: 1.05, peer_median: 1.25, percentile: 35.0, n: 12 },
        },
        tone: null,
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => mockAnalysis,
      } as unknown as Response);

      const res = await api.getAnalysis('AAPL', 2024);
      expect(globalThis.fetch).toHaveBeenCalledWith('/api/companies/AAPL/analysis?fy=2024');
      expect(res.ticker).toBe('AAPL');
      expect(res.fy).toBe(2024);
      expect(res.peers).toBeDefined();
      expect(res.peers.gross_margin.percentile).toBe(78.0);
      expect(res.peers.gross_margin.n).toBe(12);
    });

    it('handles HTTP 404 Not Found error detail with ticker name', async () => {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        statusText: 'Not Found',
        json: async () => ({ detail: "Company 'UNKNOWN_TICKER' not found" }),
      } as unknown as Response);

      await expect(api.getAnalysis('UNKNOWN_TICKER', 2024)).rejects.toThrow(
        "API Error (404): Company 'UNKNOWN_TICKER' not found"
      );
    });

    it('handles HTTP 422 Unprocessable Entity error detail when fy is missing or malformed', async () => {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        statusText: 'Unprocessable Entity',
        json: async () => ({ detail: "Field 'fy' is required" }),
      } as unknown as Response);

      await expect(api.getAnalysis('AAPL', 0)).rejects.toThrow(
        "API Error (422): Field 'fy' is required"
      );
    });

    it('handles HTTP 500 Internal Server Error cleanly', async () => {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        statusText: 'Internal Server Error',
        json: async () => ({ detail: 'Database error retrieving peer cache' }),
      } as unknown as Response);

      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow(
        'API Error (500): Database error retrieving peer cache'
      );
    });

    it('handles network failure (DNS / offline) without unhandled exceptions', async () => {
      globalThis.fetch = vi.fn().mockRejectedValue(new Error('Failed to fetch'));

      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow('Failed to fetch');
    });
  });

  // =========================================================================
  // 2. Peer Benchmarking Payload Invariants & Boundary Cases
  // =========================================================================
  describe('Peer Benchmarking Payload Invariants & Boundary Cases', () => {
    it('parses empty peers object cleanly without throwing', async () => {
      const mockAnalysis: AnalysisResponse = {
        ticker: 'ISOLATED',
        fy: 2024,
        scores: {},
        flags: [],
        peers: {},
        tone: null,
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => mockAnalysis,
      } as unknown as Response);

      const res = await api.getAnalysis('ISOLATED', 2024);
      expect(res.peers).toEqual({});
      expect(Object.keys(res.peers).length).toBe(0);
    });

    it('parses extreme percentile boundaries (0.0%, 50.0%, 100.0%)', async () => {
      const mockPeers: Record<string, PeerStat> = {
        min_stat: { value: 5.0, peer_median: 20.0, percentile: 0.0, n: 10 },
        mid_stat: { value: 20.0, peer_median: 20.0, percentile: 50.0, n: 10 },
        max_stat: { value: 95.0, peer_median: 20.0, percentile: 100.0, n: 10 },
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'TEST',
          fy: 2024,
          scores: {},
          flags: [],
          peers: mockPeers,
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('TEST', 2024);
      expect(res.peers.min_stat.percentile).toBe(0.0);
      expect(res.peers.mid_stat.percentile).toBe(50.0);
      expect(res.peers.max_stat.percentile).toBe(100.0);
    });

    it('parses null target value with valid peer median and sample size n', async () => {
      const mockPeers: Record<string, PeerStat> = {
        missing_target: { value: null, peer_median: 14.5, percentile: null, n: 8 },
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'TEST',
          fy: 2024,
          scores: {},
          flags: [],
          peers: mockPeers,
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('TEST', 2024);
      expect(res.peers.missing_target.value).toBeNull();
      expect(res.peers.missing_target.percentile).toBeNull();
      expect(res.peers.missing_target.peer_median).toBe(14.5);
      expect(res.peers.missing_target.n).toBe(8);
    });

    it('parses empty cohort (n=0) with all null statistics', async () => {
      const mockPeers: Record<string, PeerStat> = {
        empty_cohort: { value: 10.0, peer_median: null, percentile: null, n: 0 },
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'TEST',
          fy: 2024,
          scores: {},
          flags: [],
          peers: mockPeers,
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('TEST', 2024);
      expect(res.peers.empty_cohort.value).toBe(10.0);
      expect(res.peers.empty_cohort.peer_median).toBeNull();
      expect(res.peers.empty_cohort.percentile).toBeNull();
      expect(res.peers.empty_cohort.n).toBe(0);
    });
  });

  // =========================================================================
  // 3. PeerBenchmarking Component Unit & Adversarial Tests
  // =========================================================================
  describe('PeerBenchmarking Component Unit & Rendering Defenses', () => {
    it('renders loading state when loading=true', () => {
      render(<PeerBenchmarking loading={true} />);
      expect(screen.getByTestId('peers-loading')).toBeInTheDocument();
      expect(screen.getByText(/Calculating Peer Benchmarking & Percentiles/i)).toBeInTheDocument();
    });

    it('renders error state when error message is supplied', () => {
      render(<PeerBenchmarking error="Failed to fetch SIC cohort data" />);
      expect(screen.getByTestId('peers-error')).toBeInTheDocument();
      expect(screen.getByText('Failed to Load Peer Benchmarking')).toBeInTheDocument();
      expect(screen.getByText('Failed to fetch SIC cohort data')).toBeInTheDocument();
    });

    it('renders empty state when peers prop is empty object', () => {
      render(<PeerBenchmarking peers={{}} fy={2024} />);
      expect(screen.getByTestId('peers-empty')).toBeInTheDocument();
      expect(screen.getByText('No Peer Benchmarking Available')).toBeInTheDocument();
    });

    it('renders empty state when peers prop is undefined', () => {
      render(<PeerBenchmarking peers={undefined} fy={2024} />);
      expect(screen.getByTestId('peers-empty')).toBeInTheDocument();
    });

    it('renders progress bar widths for exact boundaries (0%, 50%, 100%)', () => {
      const mockPeers: Record<string, PeerStat> = {
        gross_margin: { value: 10.0, peer_median: 30.0, percentile: 0.0, n: 10 },
        operating_margin: { value: 30.0, peer_median: 30.0, percentile: 50.0, n: 10 },
        net_margin: { value: 50.0, peer_median: 30.0, percentile: 100.0, n: 10 },
      };

      render(<PeerBenchmarking peers={mockPeers} fy={2024} ticker="AAPL" />);

      const fill0 = screen.getByTestId('percentile-fill-gross_margin');
      expect(fill0).toHaveStyle({ width: '0%' });

      const fill50 = screen.getByTestId('percentile-fill-operating_margin');
      expect(fill50).toHaveStyle({ width: '50%' });

      const fill100 = screen.getByTestId('percentile-fill-net_margin');
      expect(fill100).toHaveStyle({ width: '100%' });
    });

    it('formats null values as em-dash and N/A percentile without crashing', () => {
      const mockPeers: Record<string, PeerStat> = {
        free_cash_flow: { value: null, peer_median: 5000000000, percentile: null, n: 15 },
        roe: { value: 25.0, peer_median: null, percentile: null, n: 0 },
      };

      render(<PeerBenchmarking peers={mockPeers} fy={2024} ticker="AAPL" />);

      // Null target value and null median show '—'
      expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(2);
      // Null percentiles show 'N/A'
      expect(screen.getAllByText(/N\/A/i).length).toBeGreaterThanOrEqual(2);
      // Cohort sizes displayed
      expect(screen.getByText('n = 15')).toBeInTheDocument();
      expect(screen.getByText('n = 0')).toBeInTheDocument();
    });

    it('renders negative ratio values and negative medians cleanly', () => {
      const mockPeers: Record<string, PeerStat> = {
        net_margin: { value: -12.5, peer_median: -5.0, percentile: 25.0, n: 8 },
      };

      render(<PeerBenchmarking peers={mockPeers} fy={2024} ticker="LOSS_MAKER" />);

      expect(screen.getByText('-12.5%')).toBeInTheDocument();
      expect(screen.getByText('-5.0%')).toBeInTheDocument();
      expect(screen.getByText('25.0th percentile')).toBeInTheDocument();
      expect(screen.getByText('n = 8')).toBeInTheDocument();
    });

    it('filters benchmark table by category tabs', () => {
      const mockPeers: Record<string, PeerStat> = {
        gross_margin: { value: 45.0, peer_median: 40.0, percentile: 70.0, n: 5 },
        current_ratio: { value: 1.5, peer_median: 1.2, percentile: 60.0, n: 5 },
        debt_to_equity: { value: 0.8, peer_median: 1.0, percentile: 40.0, n: 5 },
      };

      render(<PeerBenchmarking peers={mockPeers} fy={2024} />);

      expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
      expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
      expect(screen.getByTestId('peer-stat-debt_to_equity')).toBeInTheDocument();

      // Filter by Solvency
      const solvencyBtn = screen.getByRole('button', { name: /solvency/i });
      fireEvent.click(solvencyBtn);

      expect(screen.queryByTestId('peer-stat-gross_margin')).not.toBeInTheDocument();
      expect(screen.queryByTestId('peer-stat-current_ratio')).not.toBeInTheDocument();
      expect(screen.getByTestId('peer-stat-debt_to_equity')).toBeInTheDocument();

      // Return to All
      const allBtn = screen.getByRole('button', { name: /all/i });
      fireEvent.click(allBtn);

      expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
      expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
      expect(screen.getByTestId('peer-stat-debt_to_equity')).toBeInTheDocument();
    });

    it('filters ratios dynamically via search keyword', () => {
      const mockPeers: Record<string, PeerStat> = {
        gross_margin: { value: 45.0, peer_median: 40.0, percentile: 70.0, n: 5 },
        operating_margin: { value: 25.0, peer_median: 20.0, percentile: 65.0, n: 5 },
        current_ratio: { value: 1.5, peer_median: 1.2, percentile: 60.0, n: 5 },
      };

      render(<PeerBenchmarking peers={mockPeers} fy={2024} />);

      const searchInput = screen.getByPlaceholderText(/search ratios/i);
      fireEvent.change(searchInput, { target: { value: 'current' } });

      expect(screen.queryByTestId('peer-stat-gross_margin')).not.toBeInTheDocument();
      expect(screen.queryByTestId('peer-stat-operating_margin')).not.toBeInTheDocument();
      expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
    });
  });

  // =========================================================================
  // 4. Helper Function Unit Tests: formatValueWithUnit
  // =========================================================================
  describe('formatValueWithUnit Helper Defenses', () => {
    it('formats percentages with 1 decimal and % sign', () => {
      expect(formatValueWithUnit(46.234, 'pct')).toBe('46.2%');
      expect(formatValueWithUnit(0.0, 'pct')).toBe('0.0%');
      expect(formatValueWithUnit(-15.67, '%')).toBe('-15.7%');
    });

    it('formats multiples with 2 decimals and x suffix', () => {
      expect(formatValueWithUnit(1.456, 'x')).toBe('1.46x');
      expect(formatValueWithUnit(0.5, 'x')).toBe('0.50x');
    });

    it('formats days with 1 decimal and days suffix', () => {
      expect(formatValueWithUnit(45.23, 'days')).toBe('45.2 days');
    });

    it('formats USD values scaled to Billions and Millions with unicode minus', () => {
      expect(formatValueWithUnit(150000000000, 'USD')).toBe('$150.0B');
      expect(formatValueWithUnit(2500000, 'USD')).toBe('$2.5M');
      expect(formatValueWithUnit(-45000000, 'USD')).toBe('−$45.0M');
    });

    it('handles null, undefined, and NaN by returning em-dash', () => {
      expect(formatValueWithUnit(null, 'pct')).toBe('—');
      expect(formatValueWithUnit(undefined, 'x')).toBe('—');
      expect(formatValueWithUnit(NaN, 'USD')).toBe('—');
    });
  });

  // =========================================================================
  // 5. Company Dashboard Peers Tab Integration Tests
  // =========================================================================
  describe('Company Dashboard Peers Tab Integration', () => {
    it('switches to Peers tab cleanly without crashing', async () => {
      vi.spyOn(api, 'getFinancials').mockResolvedValue(mockFinancials);
      vi.spyOn(api, 'getAnalysis').mockResolvedValue({
        ticker: 'AAPL',
        fy: 2024,
        scores: {},
        flags: [],
        peers: {
          gross_margin: { value: 46.2, peer_median: 41.5, percentile: 75.0, n: 8 },
        },
        tone: null,
      });

      render(
        <Company
          ticker="AAPL"
          initialCompany={{
            ticker: 'AAPL',
            name: 'Apple Inc.',
            cik: 320193,
            sic: 3571,
            sic_description: 'Electronic Computers',
          }}
          onBackToSearch={vi.fn()}
        />
      );

      // Wait for financials to load
      await waitFor(() => {
        expect(screen.queryByText(/Loading aligned financial facts/i)).not.toBeInTheDocument();
      });

      // Find and click the Peers tab
      const peersTab = screen.getByRole('button', { name: /Peers/i });
      expect(peersTab).toBeInTheDocument();

      fireEvent.click(peersTab);

      // Verify active tab displays PeerBenchmarking content
      await waitFor(() => {
        expect(screen.getByText(/Industry Peer Benchmarking \(FY 2024\)/i)).toBeInTheDocument();
        expect(screen.getByTestId('peer-stat-gross_margin')).toBeInTheDocument();
        expect(screen.getByText('75.0th percentile')).toBeInTheDocument();
      });
    });

    it('navigates across tabs (Overview -> Peers -> Health -> Peers) preserving state', async () => {
      vi.spyOn(api, 'getFinancials').mockResolvedValue(mockFinancials);
      vi.spyOn(api, 'getAnalysis').mockResolvedValue({
        ticker: 'AAPL',
        fy: 2024,
        scores: {},
        flags: [],
        peers: {
          current_ratio: { value: 1.45, peer_median: 1.20, percentile: 60.0, n: 8 },
        },
        tone: null,
      });

      render(
        <Company
          ticker="AAPL"
          initialCompany={{
            ticker: 'AAPL',
            name: 'Apple Inc.',
            cik: 320193,
            sic: 3571,
            sic_description: 'Electronic Computers',
          }}
          onBackToSearch={vi.fn()}
        />
      );

      await waitFor(() => {
        expect(screen.queryByText(/Loading aligned financial facts/i)).not.toBeInTheDocument();
      });

      const overviewTab = screen.getByRole('button', { name: /Overview/i });
      const peersTab = screen.getByRole('button', { name: /Peers/i });
      const healthTab = screen.getByRole('button', { name: /Health Scores/i });

      // Click Peers tab
      fireEvent.click(peersTab);
      await waitFor(() => {
        expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
      });

      // Click Health tab
      fireEvent.click(healthTab);
      expect(screen.getByRole('heading', { name: /Health Scores/i })).toBeInTheDocument();

      // Switch back to Peers tab
      fireEvent.click(peersTab);
      await waitFor(() => {
        expect(screen.getByTestId('peer-stat-current_ratio')).toBeInTheDocument();
        expect(screen.getByText('60.0th percentile')).toBeInTheDocument();
      });

      // Switch back to Overview
      fireEvent.click(overviewTab);
      expect(screen.getByText(/Multi-Year Financial Trends/i)).toBeInTheDocument();
    });
  });
});
