import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { Company } from './pages/Company';
import * as api from './api';
import type { AnalysisResponse, CompanyFinancialsResponse } from './api';

// Interface defining RedFlag per Design Document §5.1 & Task 13
export interface RedFlagPayload {
  id: string;
  severity: 'info' | 'warning' | 'high';
  title: string;
  description?: string;
  evidence_ids: string[];
}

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

describe('Adversarial Test Suite: Task 13 Red Flags & Forensics', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  // Mock standard financials response for Company component testing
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
  // 1. api.getAnalysis Contract & Network Defenses
  // =========================================================================
  describe('api.getAnalysis Contract & Network Defenses', () => {
    it('constructs correct endpoint URL with URL-encoded ticker and fy query parameters', async () => {
      const mockAnalysis: AnalysisResponse = {
        ticker: 'AAPL',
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

      const res = await api.getAnalysis('AAPL', 2024);
      expect(globalThis.fetch).toHaveBeenCalledWith('/api/companies/AAPL/analysis?fy=2024');
      expect(res.ticker).toBe('AAPL');
      expect(res.fy).toBe(2024);
      expect(Array.isArray(res.flags)).toBe(true);
      expect(res.flags.length).toBe(0);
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
        json: async () => ({ detail: [{ loc: ['query', 'fy'], msg: 'Field required', type: 'missing' }] }),
      } as unknown as Response);

      // @ts-expect-error Testing adversarial runtime missing fy
      await expect(api.getAnalysis('AAPL', undefined)).rejects.toThrow('API Error (422)');
    });

    it('handles HTTP 500 Internal Server Error cleanly', async () => {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        statusText: 'Internal Server Error',
        json: async () => ({ detail: 'Internal analytics crash in flags detection' }),
      } as unknown as Response);

      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow(
        'API Error (500): Internal analytics crash in flags detection'
      );
    });

    it('handles network failure (DNS / offline) without unhandled exceptions', async () => {
      globalThis.fetch = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));

      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow('Failed to fetch');
    });
  });

  // =========================================================================
  // 2. Red Flags Payload Invariants & Edge Cases
  // =========================================================================
  describe('Red Flags Payload Invariants & Edge Cases', () => {
    it('parses empty flags array cleanly without throwing', async () => {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'AAPL',
          fy: 2024,
          scores: {},
          flags: [],
          peers: {},
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('AAPL', 2024);
      expect(Array.isArray(res.flags)).toBe(true);
      expect(res.flags).toHaveLength(0);
    });

    it('parses multiple flags across different severities (high, warning, info)', async () => {
      const mockFlags: RedFlagPayload[] = [
        {
          id: 'altman_distress',
          severity: 'high',
          title: "Altman Z''-Score in Distress Zone",
          description: "Altman Z''-Score is below 1.10 indicating severe distress risk.",
          evidence_ids: ['altman_z2.FY2024'],
        },
        {
          id: 'receivables_outpace_revenue',
          severity: 'warning',
          title: 'Receivables Growing Faster Than Revenue',
          description: 'Accounts receivable grew 25.0% YoY outpacing revenue growth of 10.0%.',
          evidence_ids: ['receivables.yoy_pct.FY2024', 'revenue.yoy_pct.FY2024'],
        },
        {
          id: 'liabilities_outpace_assets',
          severity: 'info',
          title: 'Liabilities Outpacing Asset Growth',
          description: 'Total liabilities grew 15.0% YoY outpacing total asset growth of 8.0%.',
          evidence_ids: ['total_liabilities.yoy_pct.FY2024', 'total_assets.yoy_pct.FY2024'],
        },
      ];

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'AAPL',
          fy: 2024,
          scores: {},
          flags: mockFlags,
          peers: {},
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('AAPL', 2024);
      expect(res.flags).toHaveLength(3);

      const highFlag = res.flags.find((f: RedFlagPayload) => f.severity === 'high');
      const warningFlag = res.flags.find((f: RedFlagPayload) => f.severity === 'warning');
      const infoFlag = res.flags.find((f: RedFlagPayload) => f.severity === 'info');

      expect(highFlag).toBeDefined();
      expect(highFlag!.id).toBe('altman_distress');
      expect(highFlag!.evidence_ids).toEqual(['altman_z2.FY2024']);

      expect(warningFlag).toBeDefined();
      expect(warningFlag!.id).toBe('receivables_outpace_revenue');
      expect(warningFlag!.evidence_ids).toHaveLength(2);

      expect(infoFlag).toBeDefined();
      expect(infoFlag!.id).toBe('liabilities_outpace_assets');
      expect(infoFlag!.evidence_ids).toHaveLength(2);
    });

    it('handles flags with empty evidence_ids array without crashing', async () => {
      const mockFlagsWithEmptyEvidence: RedFlagPayload[] = [
        {
          id: 'custom_anomaly',
          severity: 'warning',
          title: 'Custom Forensic Anomaly',
          description: 'Anomaly detected with empty evidence list.',
          evidence_ids: [],
        },
      ];

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'AAPL',
          fy: 2024,
          scores: {},
          flags: mockFlagsWithEmptyEvidence,
          peers: {},
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('AAPL', 2024);
      expect(res.flags).toHaveLength(1);
      expect(res.flags[0].evidence_ids).toEqual([]);
    });

    it('handles flags where evidence_ids contains non-existent or unmapped ledger IDs', async () => {
      const mockFlagsWithUnmappedEvidence: RedFlagPayload[] = [
        {
          id: 'unmapped_evidence_flag',
          severity: 'high',
          title: 'Flag with Unmapped Evidence',
          description: 'Evidence references items not in base facts.',
          evidence_ids: ['unmapped_metric.FY2024', 'missing_ratio.FY2024'],
        },
      ];

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'AAPL',
          fy: 2024,
          scores: {},
          flags: mockFlagsWithUnmappedEvidence,
          peers: {},
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('AAPL', 2024);
      expect(res.flags).toHaveLength(1);
      expect(res.flags[0].evidence_ids).toEqual(['unmapped_metric.FY2024', 'missing_ratio.FY2024']);
    });

    it('handles unexpected or extra properties on flag payload gracefully (forward compatibility)', async () => {
      const flagWithExtraFields = {
        id: 'beneish_manipulation',
        severity: 'high',
        title: 'Possible Financial Statement Manipulation',
        description: 'Beneish M-Score exceeds -1.78 threshold.',
        evidence_ids: ['beneish_m.FY2024'],
        extra_score_details: { M: -1.45, threshold: -1.78 },
        confidence: 0.95,
        created_at: '2026-10-22T00:00:00Z',
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'AAPL',
          fy: 2024,
          scores: {},
          flags: [flagWithExtraFields],
          peers: {},
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('AAPL', 2024);
      expect(res.flags).toHaveLength(1);
      expect(res.flags[0].id).toBe('beneish_manipulation');
      expect((res.flags[0] as any).confidence).toBe(0.95);
    });
  });

  // =========================================================================
  // 3. UI Navigation & Red Flags Tab Integration in Company Dashboard
  // =========================================================================
  describe('Company Dashboard Red Flags Tab Integration', () => {
    it('switches to Red Flags tab cleanly without crashing', async () => {
      vi.spyOn(api, 'getFinancials').mockResolvedValue(mockFinancials);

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

      // Find and click the Red Flags tab
      const flagsTab = screen.getByRole('button', { name: /Red Flags/i });
      expect(flagsTab).toBeInTheDocument();

      fireEvent.click(flagsTab);

      // Verify active tab displays Red Flags content
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: /Red Flags/i })).toBeInTheDocument();
      });
    });

    it('navigates across tabs (Overview -> Red Flags -> Health -> Red Flags) preserving state', async () => {
      vi.spyOn(api, 'getFinancials').mockResolvedValue(mockFinancials);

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
      const flagsTab = screen.getByRole('button', { name: /Red Flags/i });
      const healthTab = screen.getByRole('button', { name: /Health Scores/i });

      // Click Red Flags tab
      fireEvent.click(flagsTab);
      expect(screen.getByRole('heading', { name: /Red Flags/i })).toBeInTheDocument();

      // Click Health tab
      fireEvent.click(healthTab);
      expect(screen.getByRole('heading', { name: /Health Scores/i })).toBeInTheDocument();

      // Switch back to Red Flags tab
      fireEvent.click(flagsTab);
      expect(screen.getByRole('heading', { name: /Red Flags/i })).toBeInTheDocument();

      // Switch back to Overview
      fireEvent.click(overviewTab);
      expect(screen.getByText(/Multi-Year Financial Trends/i)).toBeInTheDocument();
    });
  });
});
