import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { Company } from './pages/Company';
import * as api from './api';
import type { AnalysisResponse, CompanyFinancialsResponse } from './api';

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

describe('Adversarial Test Suite: Task 12 Health Scores (Altman Z″, Piotroski F, Beneish M)', () => {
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
  // 1. api.getAnalysis Contract & Adversarial Network Tests
  // =========================================================================
  describe('api.getAnalysis Contract & Network Defenses', () => {
    it('constructs correct endpoint URL with URL-encoded ticker and fy query parameters', async () => {
      const mockAnalysis: AnalysisResponse = {
        ticker: 'AAPL',
        fy: 2024,
        scores: {
          altman_z2: { name: 'altman_z2', value: 4.5, label: 'safe', components: { X1: 0.1, X2: 0.2, X3: 0.15, X4: 1.5 }, status: 'ok' },
          piotroski_f: { name: 'piotroski_f', value: 8, label: 'strong', components: {}, status: 'ok' },
          beneish_m: { name: 'beneish_m', value: -2.6, label: 'non_manipulator', components: {}, status: 'ok' },
        },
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
      expect(res.scores.altman_z2.value).toBe(4.5);
      expect(res.scores.altman_z2.label).toBe('safe');
      expect(res.scores.piotroski_f.value).toBe(8);
      expect(res.scores.beneish_m.label).toBe('non_manipulator');
    });

    it('handles HTTP 404 Not Found error detail with ticker name', async () => {
      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        statusText: 'Not Found',
        json: async () => ({ detail: "Company 'UNKNOWN' not found" }),
      } as unknown as Response);

      await expect(api.getAnalysis('UNKNOWN', 2024)).rejects.toThrow(
        "API Error (404): Company 'UNKNOWN' not found"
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
        json: async () => ({ detail: 'Fatal computation error in financial scores' }),
      } as unknown as Response);

      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow(
        'API Error (500): Fatal computation error in financial scores'
      );
    });

    it('handles network failure (DNS / offline) without unhandled exceptions', async () => {
      globalThis.fetch = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));

      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow('Failed to fetch');
    });
  });

  // =========================================================================
  // 2. Health Scores Payload Boundary & Type Invariance Tests
  // =========================================================================
  describe('Health Scores Payload Invariants', () => {
    it('parses empty scores dictionary without throwing', async () => {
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
      expect(res.scores).toEqual({});
    });

    it('handles missing_input and undefined statuses with null values and empty components', async () => {
      const mockPayload: AnalysisResponse = {
        ticker: 'DISTRESSED',
        fy: 2024,
        scores: {
          altman_z2: {
            name: 'altman_z2',
            value: null,
            label: null,
            components: { X1: null, X2: null, X3: null, X4: null },
            status: 'undefined',
          },
          piotroski_f: {
            name: 'piotroski_f',
            value: null,
            label: null,
            components: {},
            status: 'missing_input',
          },
          beneish_m: {
            name: 'beneish_m',
            value: null,
            label: null,
            components: {},
            status: 'missing_input',
          },
        },
        flags: [],
        peers: {},
        tone: null,
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => mockPayload,
      } as unknown as Response);

      const res = await api.getAnalysis('DISTRESSED', 2024);
      expect(res.scores.altman_z2.status).toBe('undefined');
      expect(res.scores.altman_z2.value).toBeNull();
      expect(res.scores.piotroski_f.status).toBe('missing_input');
      expect(res.scores.piotroski_f.value).toBeNull();
      expect(res.scores.beneish_m.status).toBe('missing_input');
      expect(res.scores.beneish_m.value).toBeNull();
    });

    it('parses exact boundary values for Altman Z″ (safe vs grey vs distress)', async () => {
      const boundaryCases = [
        { z: 2.61, label: 'safe' },
        { z: 2.60, label: 'grey' },
        { z: 1.10, label: 'grey' },
        { z: 1.09, label: 'distress' },
        { z: -2.5, label: 'distress' },
      ];

      for (const b of boundaryCases) {
        globalThis.fetch = vi.fn().mockResolvedValue({
          ok: true,
          json: async () => ({
            ticker: 'TEST',
            fy: 2024,
            scores: {
              altman_z2: { name: 'altman_z2', value: b.z, label: b.label, components: {}, status: 'ok' },
            },
            flags: [],
            peers: {},
            tone: null,
          }),
        } as unknown as Response);

        const res = await api.getAnalysis('TEST', 2024);
        expect(res.scores.altman_z2.value).toBe(b.z);
        expect(res.scores.altman_z2.label).toBe(b.label);
      }
    });

    it('parses exact boundary values for Beneish M (-1.78 boundary)', async () => {
      const boundaryCases = [
        { m: -1.78, label: 'non_manipulator' },
        { m: -2.48, label: 'non_manipulator' },
        { m: -1.7799, label: 'possible_manipulator' },
        { m: 0.5, label: 'possible_manipulator' },
      ];

      for (const b of boundaryCases) {
        globalThis.fetch = vi.fn().mockResolvedValue({
          ok: true,
          json: async () => ({
            ticker: 'TEST',
            fy: 2024,
            scores: {
              beneish_m: { name: 'beneish_m', value: b.m, label: b.label, components: {}, status: 'ok' },
            },
            flags: [],
            peers: {},
            tone: null,
          }),
        } as unknown as Response);

        const res = await api.getAnalysis('TEST', 2024);
        expect(res.scores.beneish_m.value).toBe(b.m);
        expect(res.scores.beneish_m.label).toBe(b.label);
      }
    });

    it('parses all 9 Piotroski components and integer range 0 to 9', async () => {
      const mockPiotroskiComponents = {
        roa: 1,
        cfo: 1,
        delta_roa: 1,
        cfo_gt_ni: 1,
        delta_leverage: 1,
        delta_current_ratio: 1,
        no_dilution: 1,
        delta_gross_margin: 1,
        delta_asset_turnover: 1,
      };

      globalThis.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          ticker: 'TEST',
          fy: 2024,
          scores: {
            piotroski_f: {
              name: 'piotroski_f',
              value: 9,
              label: 'strong',
              components: mockPiotroskiComponents,
              status: 'ok',
            },
          },
          flags: [],
          peers: {},
          tone: null,
        }),
      } as unknown as Response);

      const res = await api.getAnalysis('TEST', 2024);
      expect(res.scores.piotroski_f.value).toBe(9);
      expect(res.scores.piotroski_f.label).toBe('strong');
      expect(Object.keys(res.scores.piotroski_f.components).length).toBe(9);
      for (const val of Object.values(res.scores.piotroski_f.components)) {
        expect(val).toBe(1);
      }
    });
  });

  // =========================================================================
  // 3. UI Navigation & Health Tab Integration Tests in Company Page
  // =========================================================================
  describe('Company Dashboard Health Tab Integration', () => {
    it('switches to Health Scores tab cleanly without crashing', async () => {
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

      // Find and click the Health tab
      const healthTab = screen.getByRole('button', { name: /Health Scores/i });
      expect(healthTab).toBeInTheDocument();

      fireEvent.click(healthTab);

      // Verify active tab displays health content
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: /Health Scores/i })).toBeInTheDocument();
        expect(screen.getByText(/Altman Z''-Score/i)).toBeInTheDocument();
      });
    });

    it('navigates across tabs (Overview -> Health -> Ratios -> Health) preserving state', async () => {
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
      const healthTab = screen.getByRole('button', { name: /Health Scores/i });
      const ratiosTab = screen.getByRole('button', { name: /Ratios/i });

      // Click Health tab
      fireEvent.click(healthTab);
      expect(screen.getByRole('heading', { name: /Health Scores/i })).toBeInTheDocument();

      // Click Ratios tab
      fireEvent.click(ratiosTab);
      expect(screen.getByText(/Computed Ratios for FY 2024/i)).toBeInTheDocument();

      // Switch back to Health tab
      fireEvent.click(healthTab);
      expect(screen.getByRole('heading', { name: /Health Scores/i })).toBeInTheDocument();

      // Switch back to Overview
      fireEvent.click(overviewTab);
      expect(screen.getByText(/Multi-Year Financial Trends/i)).toBeInTheDocument();
    });
  });
});
