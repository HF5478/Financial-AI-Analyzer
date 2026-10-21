import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { VerifiedText } from './components/VerifiedText';
import { ReportView } from './components/ReportView';
import * as api from './api';
import type { MentionResponse, SectionItemResponse, SectionReportResponse } from './api';

describe('Adversarial Test Suite: Task 11 AI Report View & Verification Highlighting', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  // =========================================================================
  // 1. VerifiedText Adversarial & Edge Cases
  // =========================================================================
  describe('VerifiedText Adversarial Tests', () => {
    it('handles empty string text and empty mentions array without crashing', () => {
      const { container } = render(<VerifiedText text="" mentions={[]} />);
      expect(container.textContent).toBe('');
    });

    it('handles empty string text with undefined mentions prop', () => {
      const { container } = render(<VerifiedText text="" />);
      expect(container.textContent).toBe('');
    });

    it('handles non-empty text with omitted or undefined mentions prop', () => {
      const { container } = render(<VerifiedText text="Plain text without any mentions." />);
      expect(container.textContent).toBe('Plain text without any mentions.');
      expect(screen.queryByTestId('verified-mention')).not.toBeInTheDocument();
      expect(container.querySelector('[data-status]')).toBeNull();
    });

    it('renders all status types (verified, unverified, ignored) in a single text', () => {
      // Slices:
      // "In FY2024, revenue was " (0..23)
      // "$391.0B" (23..30) -> verified
      // ", while free cash flow reached " (30..61)
      // "$108.8B" (61..68) -> unverified
      // ", reflecting an estimated " (68..95)
      // "27.8%" (95..100) -> ignored
      // " conversion rate." (100..117)
      const text = 'In FY2024, revenue was $391.0B, while free cash flow reached $108.8B, reflecting an estimated 27.8% conversion rate.';
      const mentions: MentionResponse[] = [
        {
          text: '$391.0B',
          start: 23,
          end: 30,
          value: 391000000000,
          unit: 'USD',
          decimals: 1,
          status: 'verified',
          entry_id: 'rev_2024',
        },
        {
          text: '$108.8B',
          start: 61,
          end: 68,
          value: 108800000000,
          unit: 'USD',
          decimals: 1,
          status: 'unverified',
          entry_id: null,
        },
        {
          text: '27.8%',
          start: 95,
          end: 100,
          value: 27.8,
          unit: 'pct',
          decimals: 1,
          status: 'ignored',
          entry_id: null,
        },
      ];

      const { container } = render(<VerifiedText text={text} mentions={mentions} />);

      // Verify the entire text is rendered faithfully without dropped segments
      expect(container.textContent).toBe(text);

      // Verify verified mention has data-status="verified"
      const verifiedEl = container.querySelector('[data-status="verified"]');
      expect(verifiedEl).not.toBeNull();
      expect(verifiedEl?.textContent).toBe('$391.0B');

      // Verify unverified mention has data-status="unverified" and tooltip
      const unverifiedEl = container.querySelector('[data-status="unverified"]');
      expect(unverifiedEl).not.toBeNull();
      expect(unverifiedEl?.textContent).toBe('$108.8B');
      // Must contain tooltip "Not found in computed data"
      const tooltip = unverifiedEl?.getAttribute('title') || unverifiedEl?.getAttribute('data-tooltip') || '';
      expect(tooltip).toContain('Not found in computed data');

      // Verify ignored mention does NOT have data-status attribute
      expect(container.querySelector('[data-status="ignored"]')).toBeNull();
      expect(container.textContent).toContain('27.8%');
    });

    it('corrects mentions provided out of chronological order', () => {
      // Text: "Alpha 100 Beta 200 Gamma 300"
      // Indices:
      // "Alpha " (0..6)
      // "100" (6..9)
      // " Beta " (9..15)
      // "200" (15..18)
      // " Gamma " (18..25)
      // "300" (25..28)
      const text = 'Alpha 100 Beta 200 Gamma 300';
      const outOfOrderMentions: MentionResponse[] = [
        {
          text: '300',
          start: 25,
          end: 28,
          value: 300,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: 'g300',
        },
        {
          text: '100',
          start: 6,
          end: 9,
          value: 100,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: 'a100',
        },
        {
          text: '200',
          start: 15,
          end: 18,
          value: 200,
          unit: '',
          decimals: 0,
          status: 'unverified',
          entry_id: null,
        },
      ];

      const { container } = render(<VerifiedText text={text} mentions={outOfOrderMentions} />);

      // Content text must be in original chronological sequence
      expect(container.textContent).toBe('Alpha 100 Beta 200 Gamma 300');

      const statusNodes = container.querySelectorAll('[data-status]');
      expect(statusNodes.length).toBe(3);
      expect(statusNodes[0].textContent).toBe('100');
      expect(statusNodes[0].getAttribute('data-status')).toBe('verified');
      expect(statusNodes[1].textContent).toBe('200');
      expect(statusNodes[1].getAttribute('data-status')).toBe('unverified');
      expect(statusNodes[2].textContent).toBe('300');
      expect(statusNodes[2].getAttribute('data-status')).toBe('verified');
    });

    it('handles overlapping mentions without crashing or corrupting text', () => {
      // Overlapping spans: [0..10] and [5..15]
      const text = '0123456789abcdefghij';
      const overlappingMentions: MentionResponse[] = [
        {
          text: '0123456789',
          start: 0,
          end: 10,
          value: 1,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: 'm1',
        },
        {
          text: '56789abcde',
          start: 5,
          end: 15,
          value: 2,
          unit: '',
          decimals: 0,
          status: 'unverified',
          entry_id: null,
        },
      ];

      // Must not throw exception
      expect(() => render(<VerifiedText text={text} mentions={overlappingMentions} />)).not.toThrow();

      // The rendered text must still contain all original characters
      const { container } = render(<VerifiedText text={text} mentions={overlappingMentions} />);
      expect(container.textContent).toContain('0123456789');
      expect(container.textContent).toContain('abcdefghij');
    });

    it('handles out-of-bounds start/end indices gracefully', () => {
      const text = 'Normal bounded text message.';
      const outOfBoundsMentions: MentionResponse[] = [
        // Negative start
        {
          text: 'invalid_negative',
          start: -10,
          end: 5,
          value: 0,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: null,
        },
        // Inverted range (start > end)
        {
          text: 'inverted',
          start: 20,
          end: 10,
          value: 0,
          unit: '',
          decimals: 0,
          status: 'unverified',
          entry_id: null,
        },
        // End beyond text length
        {
          text: 'overflow',
          start: 7,
          end: 99999,
          value: 0,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: null,
        },
      ];

      expect(() => render(<VerifiedText text={text} mentions={outOfBoundsMentions} />)).not.toThrow();
      const { container } = render(<VerifiedText text={text} mentions={outOfBoundsMentions} />);
      expect(container.textContent).toBeDefined();
    });

    it('handles contiguous / adjacent mentions without losing characters', () => {
      // Slices: [0..10] followed immediately by [10..20]
      const text = 'FirstPart_SecondPart';
      const contiguousMentions: MentionResponse[] = [
        {
          text: 'FirstPart_',
          start: 0,
          end: 10,
          value: 1,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: 'p1',
        },
        {
          text: 'SecondPart',
          start: 10,
          end: 20,
          value: 2,
          unit: '',
          decimals: 0,
          status: 'unverified',
          entry_id: null,
        },
      ];

      const { container } = render(<VerifiedText text={text} mentions={contiguousMentions} />);
      expect(container.textContent).toBe('FirstPart_SecondPart');

      const verified = container.querySelector('[data-status="verified"]');
      const unverified = container.querySelector('[data-status="unverified"]');

      expect(verified?.textContent).toBe('FirstPart_');
      expect(unverified?.textContent).toBe('SecondPart');
    });

    it('prevents XSS and HTML injection in text and mentions', () => {
      const dangerousPayload = '<script>window.__pwned = true;</script><img src="invalid.jpg" onerror="alert(1)"><b>Bold</b>';
      const mentions: MentionResponse[] = [
        {
          text: '<b>Bold</b>',
          start: 70,
          end: 81,
          value: 0,
          unit: '',
          decimals: 0,
          status: 'verified',
          entry_id: null,
        },
      ];

      const { container } = render(<VerifiedText text={dangerousPayload} mentions={mentions} />);

      // No actual script tag or img tag must be created in the DOM
      expect(container.querySelector('script')).toBeNull();
      expect(container.querySelector('img')).toBeNull();
      // Must be rendered as literal text nodes
      expect(container.textContent).toContain('<script>window.__pwned = true;</script>');
      expect(container.textContent).toContain('<img src="invalid.jpg" onerror="alert(1)">');
    });

    it('renders Unicode, emojis, and international currency symbols safely', () => {
      const unicodeText = 'Net Profit was €50.2M (or ¥7.8B), representing an increase of +12.4% 🚀 — standard margin.';
      const mentions: MentionResponse[] = [
        {
          text: '€50.2M',
          start: 15,
          end: 21,
          value: 50.2,
          unit: 'EUR',
          decimals: 1,
          status: 'verified',
          entry_id: 'eur_profit',
        },
        {
          text: '¥7.8B',
          start: 26,
          end: 31,
          value: 7.8,
          unit: 'JPY',
          decimals: 1,
          status: 'unverified',
          entry_id: null,
        },
        {
          text: '+12.4%',
          start: 62,
          end: 68,
          value: 12.4,
          unit: 'pct',
          decimals: 1,
          status: 'ignored',
          entry_id: null,
        },
      ];

      const { container } = render(<VerifiedText text={unicodeText} mentions={mentions} />);
      expect(container.textContent).toBe(unicodeText);

      const verified = container.querySelector('[data-status="verified"]');
      expect(verified?.textContent).toBe('€50.2M');

      const unverified = container.querySelector('[data-status="unverified"]');
      expect(unverified?.textContent).toBe('¥7.8B');
      expect(unverified?.getAttribute('title')).toContain('Not found in computed data');
    });
  });

  // =========================================================================
  // 2. ReportView Adversarial & Sequential Generation Tests
  // =========================================================================
  describe('ReportView Adversarial & Sequential Generation Tests', () => {
    const mockSections: SectionItemResponse[] = [
      { id: 'executive_summary', title: 'Executive Summary', available: true },
      { id: 'profitability', title: 'Profitability Analysis', available: true },
      { id: 'solvency_liquidity', title: 'Solvency & Liquidity', available: true },
    ];

    it('handles empty sections list from API gracefully', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([]);

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);

      // Should show disclaimer
      expect(
        screen.getByText(/Educational analysis generated with AI assistance. Not investment advice./i)
      ).toBeInTheDocument();

      await waitFor(() => {
        expect(api.getSections).toHaveBeenCalledTimes(1);
      });

      // Does not throw and displays notice or empty report container
      expect(screen.queryByText(/An unexpected error occurred/i)).not.toBeInTheDocument();
    });

    it('handles partial failure during sequential generation and supports retry', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue(mockSections);

      const generateSectionSpy = vi.spyOn(api, 'generateSection').mockImplementation(
        async (_ticker: string, sectionId: string) => {
          if (sectionId === 'executive_summary') {
            return {
              section_id: 'executive_summary',
              text: 'Executive Summary: Revenue reached $391.0B in FY 2024.',
              mentions: [
                {
                  text: '$391.0B',
                  start: 35,
                  end: 42,
                  value: 391000000000,
                  unit: 'USD',
                  decimals: 1,
                  status: 'verified',
                  entry_id: 'rev_2024',
                },
              ],
              unsupported_rate: 0.0,
              verdicts: null,
              model: 'local-4b',
              latency_s: 1.1,
              judged: false,
            };
          }
          if (sectionId === 'profitability') {
            throw new Error('API Error (503): BackendUnavailable - LM Studio is offline');
          }
          if (sectionId === 'solvency_liquidity') {
            return {
              section_id: 'solvency_liquidity',
              text: 'Solvency: Current ratio stands at 1.05x with moderate debt.',
              mentions: [
                {
                  text: '1.05x',
                  start: 34,
                  end: 39,
                  value: 1.05,
                  unit: 'x',
                  decimals: 2,
                  status: 'verified',
                  entry_id: 'cr_2024',
                },
              ],
              unsupported_rate: 0.0,
              verdicts: null,
              model: 'local-4b',
              latency_s: 0.9,
              judged: false,
            };
          }
          throw new Error('Unexpected sectionId');
        }
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);

      // 1. Wait for Section 1 (Executive Summary) to render successfully
      await waitFor(() => {
        expect(screen.getByText('Executive Summary')).toBeInTheDocument();
        expect(screen.getByText(/Revenue reached/i)).toBeInTheDocument();
      });

      // 2. Wait for Section 2 (Profitability Analysis) error and retry button
      await waitFor(() => {
        expect(screen.getByText('Profitability Analysis')).toBeInTheDocument();
        expect(screen.getByText(/LM Studio is offline/i)).toBeInTheDocument();
      });

      // 3. Wait for Section 3 (Solvency & Liquidity) to succeed despite Section 2 failure
      await waitFor(() => {
        expect(screen.getByText('Solvency & Liquidity')).toBeInTheDocument();
        expect(screen.getByText(/Current ratio stands at/i)).toBeInTheDocument();
      });

      // 4. Test Retry on the failed section (profitability)
      // Mock generateSection to succeed on retry
      generateSectionSpy.mockImplementation(async (_ticker: string, sectionId: string) => {
        if (sectionId === 'profitability') {
          return {
            section_id: 'profitability',
            text: 'Profitability Analysis: Gross margin expanded to 46.2%.',
            mentions: [
              {
                text: '46.2%',
                start: 48,
                end: 53,
                value: 46.2,
                unit: 'pct',
                decimals: 1,
                status: 'verified',
                entry_id: 'gm_2024',
              },
            ],
            unsupported_rate: 0.0,
            verdicts: null,
            model: 'local-4b',
            latency_s: 1.0,
            judged: false,
          };
        }
        throw new Error('Unexpected section');
      });

      // Find the Retry button for Profitability Analysis
      const retryBtn = screen.getByRole('button', { name: /Retry Section/i });
      expect(retryBtn).toBeInTheDocument();

      fireEvent.click(retryBtn);

      // Verify that Profitability Analysis recovers and renders content
      await waitFor(() => {
        const profCard = screen.getByTestId('section-card-profitability');
        expect(profCard.textContent).toContain('Gross margin expanded to 46.2%');
      });
    });

    it('renders LLM-as-a-judge verdicts accurately: supported, contradicted, not_verifiable', async () => {
      const singleSection: SectionItemResponse[] = [
        { id: 'executive_summary', title: 'Executive Summary', available: true },
      ];
      vi.spyOn(api, 'getSections').mockResolvedValue(singleSection);

      const sectionWithVerdicts: SectionReportResponse = {
        section_id: 'executive_summary',
        text: 'Apple reported strong performance with high revenue and expanding margins.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [
          {
            claim: 'Revenue increased substantially YoY.',
            verdict: 'supported',
            evidence: ['10-K reported revenue increased by $7.8B YoY'],
          },
          {
            claim: 'Cost of goods declined drastically.',
            verdict: 'contradicted',
            evidence: ['COGS actually increased by 2.1%'],
          },
          {
            claim: 'R&D efficiency surpassed all historical records.',
            verdict: 'not_verifiable',
            evidence: ['Historical benchmark not found in filing context'],
          },
        ],
        model: 'deepseek-v3',
        latency_s: 3.4,
        judged: true,
      };

      vi.spyOn(api, 'generateSection').mockResolvedValue(sectionWithVerdicts);

      const { container } = render(
        <ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />
      );

      // Verify claims are present
      await waitFor(() => {
        expect(screen.getByText('Revenue increased substantially YoY.')).toBeInTheDocument();
      });
      expect(screen.getByText('Cost of goods declined drastically.')).toBeInTheDocument();
      expect(screen.getByText('R&D efficiency surpassed all historical records.')).toBeInTheDocument();

      // Verify verdict indicators and attributes
      expect(screen.getByText('Supported')).toBeInTheDocument();
      expect(screen.getByText('Contradicted')).toBeInTheDocument();
      expect(screen.getByText('Not Verifiable')).toBeInTheDocument();

      expect(container.querySelector('[data-verdict="supported"]')).not.toBeNull();
      expect(container.querySelector('[data-verdict="contradicted"]')).not.toBeNull();
      expect(container.querySelector('[data-verdict="not_verifiable"]')).not.toBeNull();

      // Verify evidence is displayed
      expect(screen.getByText(/10-K reported revenue increased by \$7\.8B YoY/i)).toBeInTheDocument();
    });

    it('handles zero-mention sections with unsupported_rate null or 0.0', async () => {
      const singleSection: SectionItemResponse[] = [
        { id: 'qualitative_overview', title: 'Qualitative Overview', available: true },
      ];
      vi.spyOn(api, 'getSections').mockResolvedValue(singleSection);

      const zeroMentionReport: SectionReportResponse = {
        section_id: 'qualitative_overview',
        text: 'This section contains strictly qualitative commentary without numerical data points.',
        mentions: [],
        unsupported_rate: null, // null unsupported rate
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.5,
        judged: false,
      };

      vi.spyOn(api, 'generateSection').mockResolvedValue(zeroMentionReport);

      render(<ReportView ticker="MSFT" fy={2024} backend="local" judge={false} />);

      await waitFor(() => {
        expect(screen.getByText('Qualitative Overview')).toBeInTheDocument();
      });

      expect(
        screen.getByText(/This section contains strictly qualitative commentary/i)
      ).toBeInTheDocument();

      // Should not display NaN% or broken metric indicators
      expect(screen.queryByText(/\bNaN\b/)).not.toBeInTheDocument();
      expect(screen.queryByText(/NaN%/)).not.toBeInTheDocument();
      expect(screen.queryByText(/Infinity/i)).not.toBeInTheDocument();
    });

    it('ensures disclaimer is persistently visible across all view states', async () => {
      vi.spyOn(api, 'getSections').mockReturnValue(new Promise(() => {})); // Never resolves (infinite loading)

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);

      // Disclaimer must be visible during initial loading state
      expect(
        screen.getByText(/Educational analysis generated with AI assistance. Not investment advice./i)
      ).toBeInTheDocument();
    });

    it('passes updated backend and judge parameters when props change', async () => {
      const singleSection: SectionItemResponse[] = [
        { id: 'executive_summary', title: 'Executive Summary', available: true },
      ];
      vi.spyOn(api, 'getSections').mockResolvedValue(singleSection);
      const generateSpy = vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'executive_summary',
        text: 'Summary content.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 1.0,
        judged: false,
      });

      const { rerender } = render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(generateSpy).toHaveBeenCalledWith(
          'AAPL',
          'executive_summary',
          expect.objectContaining({ fy: 2024, backend: 'local', judge: false })
        );
      });

      // Rerender with judge: true and backend: 'openrouter'
      rerender(
        <ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />
      );

      await waitFor(() => {
        expect(generateSpy).toHaveBeenCalledWith(
          'AAPL',
          'executive_summary',
          expect.objectContaining({ fy: 2024, backend: 'openrouter', judge: true })
        );
      });
    });
  });
});
