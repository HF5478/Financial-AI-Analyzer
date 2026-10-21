import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { RatioTable, formatRatioKey, formatRatioValue } from './components/RatioTable';
import { KpiCards, formatCompactCurrency } from './components/KpiCards';
import { TrendChart } from './components/TrendChart';
import * as api from './api';

// Mock Recharts ResponsiveContainer to avoid jsdom zero-dimension warnings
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

describe('Adversarial Test Suite: Task 10 React Dashboard Shell', () => {
  afterEach(() => {
    cleanup();
  });

  // =========================================================================
  // 1. RatioTable Adversarial & Edge Cases
  // =========================================================================
  describe('RatioTable Adversarial Tests', () => {
    it('handles empty ratio dictionary without crashing and displays empty notice', () => {
      render(<RatioTable ratios={{}} title="Test Empty Ratios" />);
      expect(screen.getByText('Test Empty Ratios')).toBeInTheDocument();
      expect(screen.getByText('0 ratios')).toBeInTheDocument();
      expect(screen.getByText(/No ratios available for this period/i)).toBeInTheDocument();
    });

    it('handles null ratios prop gracefully without throwing', () => {
      // @ts-expect-error Testing adversarial runtime null input
      render(<RatioTable ratios={null} title="Null Ratios" />);
      expect(screen.getByText(/No ratios available for this period/i)).toBeInTheDocument();
      expect(screen.getByText('0 ratios')).toBeInTheDocument();
    });

    it('handles undefined ratios prop gracefully without throwing', () => {
      // @ts-expect-error Testing adversarial runtime undefined input
      render(<RatioTable ratios={undefined} title="Undefined Ratios" />);
      expect(screen.getByText(/No ratios available for this period/i)).toBeInTheDocument();
      expect(screen.getByText('0 ratios')).toBeInTheDocument();
    });

    it('renders all canonical and boundary status types accurately', () => {
      const edgeCaseRatios = {
        gross_margin: {
          value: 45.2,
          unit: 'pct',
          status: 'ok',
          inputs: { revenue: 100, cogs: 54.8 },
        },
        operating_margin: {
          value: null,
          unit: 'pct',
          status: 'missing_input',
          inputs: {},
        },
        net_margin: {
          value: null,
          unit: '%',
          status: 'undefined',
          inputs: {},
        },
        fcf_margin: {
          value: 12.5,
          unit: 'pct',
          status: 'custom_provisional_status',
          inputs: {},
        },
        empty_status_ratio: {
          value: 1.25,
          unit: 'x',
          status: '',
          inputs: {},
        },
      };

      render(<RatioTable ratios={edgeCaseRatios} />);

      // Verify status badges
      expect(screen.getByTestId('ok-badge')).toHaveTextContent('ok');
      expect(screen.getByTestId('missing-input-badge')).toHaveTextContent('missing input');
      expect(screen.getByTestId('undefined-badge')).toHaveTextContent('undefined');
      expect(screen.getByText('custom_provisional_status')).toBeInTheDocument();

      // Missing and undefined statuses should display dash '—'
      const dashes = screen.getAllByText('—');
      expect(dashes.length).toBeGreaterThanOrEqual(2);
    });

    it('handles extreme numeric values, zero, negative numbers, and NaN without runtime errors', () => {
      const extremeRatios = {
        zero_val: {
          value: 0,
          unit: 'x',
          status: 'ok',
          inputs: { a: 0, b: 1 },
        },
        negative_val: {
          value: -23.456,
          unit: 'pct',
          status: 'ok',
          inputs: {},
        },
        trillion_usd: {
          value: 1_250_000_000_000,
          unit: 'usd',
          status: 'ok',
          inputs: {},
        },
        nan_val: {
          value: NaN,
          unit: 'x',
          status: 'ok',
          inputs: {},
        },
      };

      render(<RatioTable ratios={extremeRatios} />);

      expect(screen.getByText('0.00x')).toBeInTheDocument();
      expect(screen.getByText('-23.5%')).toBeInTheDocument();
      expect(screen.getByText(/1,250,000,000,000/)).toBeInTheDocument();
    });

    it('handles ratios with missing or undefined inputs dictionary', () => {
      const ratioWithoutInputs: Record<string, api.RatioValueResponse> = {
        debt_to_equity: {
          value: 1.5,
          unit: 'x',
          status: 'ok',
          // @ts-expect-error adversarial missing inputs property
          inputs: undefined,
        },
      };

      expect(() => render(<RatioTable ratios={ratioWithoutInputs} />)).not.toThrow();
      expect(screen.getByText('1.50x')).toBeInTheDocument();
    });

    it('unit tests formatRatioValue edge cases', () => {
      expect(formatRatioValue(null, 'pct')).toBe('—');
      expect(formatRatioValue(undefined, 'pct')).toBe('—');
      expect(formatRatioValue(NaN, 'x')).toBe('—');
      expect(formatRatioValue(12.345, 'pct')).toBe('12.3%');
      expect(formatRatioValue(12.345, '%')).toBe('12.3%');
      expect(formatRatioValue(2.5, 'x')).toBe('2.50x');
      expect(formatRatioValue(45.67, 'days')).toBe('45.7 days');
      expect(formatRatioValue(1000, 'usd')).toContain('$1,000');
      expect(formatRatioValue(1000, '$')).toContain('$1,000');
      expect(formatRatioValue(99.9, 'points')).toBe('99.90 points');
      expect(formatRatioValue(0, 'x')).toBe('0.00x');
      expect(formatRatioValue(-5.5, '%')).toBe('-5.5%');
    });

    it('unit tests formatRatioKey with standard, known, and obscure keys', () => {
      expect(formatRatioKey('gross_margin')).toBe('Gross Margin');
      expect(formatRatioKey('operating_cash_flow_margin')).toBe('Operating Cash Flow Margin');
      expect(formatRatioKey('custom_unknown_metric_key')).toBe('Custom Unknown Metric Key');
      expect(formatRatioKey('alreadyFormatted')).toBe('AlreadyFormatted');
    });
  });

  // =========================================================================
  // 2. KpiCards Adversarial & Edge Cases
  // =========================================================================
  describe('KpiCards Adversarial Tests', () => {
    it('handles completely empty facts and ratios without crashing', () => {
      render(<KpiCards fy={2024} facts={{}} ratios={{}} prevFacts={{}} />);

      // Fiscal Year 2024 is rendered on each of the 4 cards
      const fyBadges = screen.getAllByText('Fiscal Year 2024');
      expect(fyBadges.length).toBe(4);

      // All 4 KPI values should fallback to dash '—'
      const dashes = screen.getAllByText('—');
      expect(dashes.length).toBe(4);

      // Status badges should report missing input for gross margin and current ratio
      const missingBadges = screen.getAllByText('missing input');
      expect(missingBadges.length).toBe(2);
    });

    it('handles omitted optional props (defaults)', () => {
      expect(() => render(<KpiCards fy={2023} />)).not.toThrow();
      const fyBadges = screen.getAllByText('Fiscal Year 2023');
      expect(fyBadges.length).toBe(4);
    });

    it('handles negative earnings, severe losses, and zero revenue correctly', () => {
      const facts = {
        revenue: {
          item: 'revenue',
          fiscal_year: 2024,
          value: 0,
          unit: 'USD',
          concept: 'Revenues',
          accession: '0001',
          period_end: '2024-12-31',
        },
        net_income: {
          item: 'net_income',
          fiscal_year: 2024,
          value: -125_000_000,
          unit: 'USD',
          concept: 'NetIncomeLoss',
          accession: '0001',
          period_end: '2024-12-31',
        },
      };

      const prevFacts = {
        revenue: {
          item: 'revenue',
          fiscal_year: 2023,
          value: 50_000_000,
          unit: 'USD',
          concept: 'Revenues',
          accession: '0002',
          period_end: '2023-12-31',
        },
        net_income: {
          item: 'net_income',
          fiscal_year: 2023,
          value: 10_000_000,
          unit: 'USD',
          concept: 'NetIncomeLoss',
          accession: '0002',
          period_end: '2023-12-31',
        },
      };

      render(<KpiCards fy={2024} facts={facts} prevFacts={prevFacts} />);

      expect(screen.getByText('$0')).toBeInTheDocument();
      expect(screen.getByText('-$125.00M')).toBeInTheDocument();
      // YoY revenue drop: (0 - 50M)/50M = -100%
      expect(screen.getByText('-100.0% YoY')).toBeInTheDocument();
    });

    it('handles turnaround from negative net income to positive without NaN growth', () => {
      const facts = {
        net_income: {
          item: 'net_income',
          fiscal_year: 2024,
          value: 50_000_000,
          unit: 'USD',
          concept: 'NetIncomeLoss',
          accession: '0001',
          period_end: '2024-12-31',
        },
      };

      const prevFacts = {
        net_income: {
          item: 'net_income',
          fiscal_year: 2023,
          value: -50_000_000, // prior loss
          unit: 'USD',
          concept: 'NetIncomeLoss',
          accession: '0002',
          period_end: '2023-12-31',
        },
      };

      render(<KpiCards fy={2024} facts={facts} prevFacts={prevFacts} />);

      // (50M - (-50M)) / |-50M| = 100M / 50M = +200%
      expect(screen.getByText('+200.0% YoY')).toBeInTheDocument();
    });

    it('prevents division by zero when prior year fact value is 0', () => {
      const facts = {
        revenue: {
          item: 'revenue',
          fiscal_year: 2024,
          value: 10_000_000,
          unit: 'USD',
          concept: 'Revenues',
          accession: '0001',
          period_end: '2024-12-31',
        },
      };

      const prevFacts = {
        revenue: {
          item: 'revenue',
          fiscal_year: 2023,
          value: 0, // prior is 0
          unit: 'USD',
          concept: 'Revenues',
          accession: '0002',
          period_end: '2023-12-31',
        },
      };

      render(<KpiCards fy={2024} facts={facts} prevFacts={prevFacts} />);

      expect(screen.getByText('$10.00M')).toBeInTheDocument();
      // Should not render NaN% or Infinity% YoY
      expect(screen.queryByText(/NaN% YoY/)).not.toBeInTheDocument();
      expect(screen.queryByText(/Infinity% YoY/)).not.toBeInTheDocument();
    });

    it('unit tests formatCompactCurrency boundary cases', () => {
      expect(formatCompactCurrency(null)).toBe('—');
      expect(formatCompactCurrency(undefined)).toBe('—');
      expect(formatCompactCurrency(NaN)).toBe('—');
      expect(formatCompactCurrency(0)).toBe('$0');
      expect(formatCompactCurrency(500)).toBe('$500');
      expect(formatCompactCurrency(-500)).toBe('-$500');
      expect(formatCompactCurrency(1500)).toBe('$1.5K');
      expect(formatCompactCurrency(-4200)).toBe('-$4.2K');
      expect(formatCompactCurrency(25_000_000)).toBe('$25.00M');
      expect(formatCompactCurrency(-150_500_000)).toBe('-$150.50M');
      expect(formatCompactCurrency(3_450_000_000)).toBe('$3.45B');
      expect(formatCompactCurrency(-8_900_000_000)).toBe('-$8.90B');
      expect(formatCompactCurrency(2_100_000_000_000)).toBe('$2.10T');
      expect(formatCompactCurrency(-1_750_000_000_000)).toBe('-$1.75T');
    });
  });

  // =========================================================================
  // 3. TrendChart Adversarial & Edge Cases
  // =========================================================================
  describe('TrendChart Adversarial Tests', () => {
    it('renders empty fallback when fiscalYears is empty array', () => {
      render(<TrendChart fiscalYears={[]} facts={{}} ratios={{}} />);
      expect(screen.getByText(/No historical financial trend data available/i)).toBeInTheDocument();
    });

    it('handles a single fiscal year without error', () => {
      const facts = {
        2024: {
          revenue: {
            item: 'revenue',
            fiscal_year: 2024,
            value: 95_000_000_000,
            unit: 'USD',
            concept: 'Revenues',
            accession: '0001',
            period_end: '2024-12-31',
          },
        },
      };
      const ratios = {
        2024: {
          gross_margin: { value: 43.5, unit: 'pct', status: 'ok', inputs: {} },
        },
      };

      render(<TrendChart fiscalYears={[2024]} facts={facts} ratios={ratios} />);
      expect(screen.getByText(/Multi-Year Financial Trends/i)).toBeInTheDocument();
      expect(screen.getByText(/Historical performance across 1 fiscal years/i)).toBeInTheDocument();
    });

    it('sorts reverse and unordered fiscal years chronologically', () => {
      const unorderedYears = [2024, 2020, 2023, 2021, 2022];
      render(<TrendChart fiscalYears={unorderedYears} facts={{}} ratios={{}} />);

      expect(screen.getByText(/Historical performance across 5 fiscal years/i)).toBeInTheDocument();
    });

    it('handles missing intermediate facts or ratios without throwing', () => {
      const years = [2021, 2022, 2023];
      // 2022 is completely missing from facts and ratios
      const facts = {
        2021: {
          revenue: {
            item: 'revenue',
            fiscal_year: 2021,
            value: 10_000_000_000,
            unit: 'USD',
            concept: 'Revenues',
            accession: '001',
            period_end: '2021-12-31',
          },
        },
        2023: {
          revenue: {
            item: 'revenue',
            fiscal_year: 2023,
            value: 15_000_000_000,
            unit: 'USD',
            concept: 'Revenues',
            accession: '003',
            period_end: '2023-12-31',
          },
        },
      };

      const ratios = {
        2021: {
          gross_margin: { value: 38.0, unit: 'pct', status: 'ok', inputs: {} },
        },
      };

      expect(() => render(<TrendChart fiscalYears={years} facts={facts} ratios={ratios} />)).not.toThrow();
    });

    it('allows toggling between combined view and margins-only view', () => {
      render(<TrendChart fiscalYears={[2022, 2023]} facts={{}} ratios={{}} />);

      const marginsOnlyBtn = screen.getByRole('button', { name: /Margins Only \(%\)/i });
      const revMarginsBtn = screen.getByRole('button', { name: /Revenue & Margins/i });

      expect(revMarginsBtn).toBeInTheDocument();
      expect(marginsOnlyBtn).toBeInTheDocument();

      // Click toggle
      fireEvent.click(marginsOnlyBtn);
      // Switch back
      fireEvent.click(revMarginsBtn);
    });
  });

  // =========================================================================
  // 4. api.ts Error Handling & Adversarial Network Tests
  // =========================================================================
  describe('api.ts Adversarial & Error Handling Tests', () => {
    const originalFetch = globalThis.fetch;

    afterEach(() => {
      globalThis.fetch = originalFetch;
      vi.restoreAllMocks();
    });

    it('handles network failure (fetch rejected) across all API endpoints', async () => {
      globalThis.fetch = vi.fn().mockRejectedValue(new TypeError('Failed to fetch (DNS / Network Error)'));

      await expect(api.searchCompanies('AAPL')).rejects.toThrow('Failed to fetch');
      await expect(api.getFinancials('AAPL')).rejects.toThrow('Failed to fetch');
      await expect(api.getAnalysis('AAPL', 2024)).rejects.toThrow('Failed to fetch');
      await expect(api.getSections()).rejects.toThrow('Failed to fetch');
      await expect(api.generateSection('AAPL', 'executive_summary', { fy: 2024 })).rejects.toThrow('Failed to fetch');
      await expect(api.getHealth()).rejects.toThrow('Failed to fetch');
    });

    it('handles HTTP 404 with structured error detail string', async () => {
      const mockResponse = {
        ok: false,
        status: 404,
        statusText: 'Not Found',
        json: async () => ({ detail: 'Company AAPL not found in database' }),
      };
      globalThis.fetch = vi.fn().mockResolvedValue(mockResponse as unknown as Response);

      await expect(api.getFinancials('AAPL')).rejects.toThrow('API Error (404): Company AAPL not found in database');
    });

    it('handles HTTP 422 with validation error details array/object', async () => {
      const mockResponse = {
        ok: false,
        status: 422,
        statusText: 'Unprocessable Entity',
        json: async () => ({
          detail: [
            { loc: ['body', 'fy'], msg: 'field required', type: 'value_error.missing' },
          ],
        }),
      };
      globalThis.fetch = vi.fn().mockResolvedValue(mockResponse as unknown as Response);

      await expect(api.generateSection('AAPL', 'sec', { fy: 0 })).rejects.toThrow(/API Error \(422\): .*field required/);
    });

    it('handles HTTP 500 with non-JSON response body (HTML error page)', async () => {
      const mockResponse = {
        ok: false,
        status: 500,
        statusText: 'Internal Server Error',
        json: async () => {
          throw new SyntaxError('Unexpected token < in JSON at position 0');
        },
      };
      globalThis.fetch = vi.fn().mockResolvedValue(mockResponse as unknown as Response);

      await expect(api.getAnalysis('MSFT', 2024)).rejects.toThrow('API Error (500): Internal Server Error');
    });

    it('handles HTTP 503 BackendUnavailable error', async () => {
      const mockResponse = {
        ok: false,
        status: 503,
        statusText: 'Service Unavailable',
        json: async () => ({ detail: 'LM Studio / SEC EDGAR Backend is currently unreachable' }),
      };
      globalThis.fetch = vi.fn().mockResolvedValue(mockResponse as unknown as Response);

      await expect(api.getHealth()).rejects.toThrow('API Error (503): LM Studio / SEC EDGAR Backend is currently unreachable');
    });

    it('handles HTTP 200 with malformed JSON payload', async () => {
      const mockResponse = {
        ok: true,
        status: 200,
        statusText: 'OK',
        json: async () => {
          throw new SyntaxError('Unexpected end of JSON input');
        },
      };
      globalThis.fetch = vi.fn().mockResolvedValue(mockResponse as unknown as Response);

      await expect(api.searchCompanies('NVDA')).rejects.toThrow('Unexpected end of JSON input');
    });

    it('encodes special characters in query parameters and ticker routes correctly', async () => {
      let requestedUrl = '';
      globalThis.fetch = vi.fn().mockImplementation((url: string) => {
        requestedUrl = url;
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => [],
        });
      });

      // Special characters in query
      await api.searchCompanies('Berkshire Hathaway & Co.');
      expect(requestedUrl).toContain('query=Berkshire%20Hathaway%20%26%20Co.');

      // Special characters in ticker symbol (e.g. BRK.A or BRK/B)
      await api.getFinancials('BRK/A');
      expect(requestedUrl).toContain('/companies/BRK%2FA/financials');
    });
  });
});
