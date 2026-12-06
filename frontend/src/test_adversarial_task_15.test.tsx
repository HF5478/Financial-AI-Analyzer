import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, waitFor, cleanup, fireEvent } from '@testing-library/react';
import { ReportView } from './components/ReportView';
import * as api from './api';
import type { FullReportResponse, FullReportTotals, JudgeVerdictResponse } from './api';

describe('Adversarial Test Suite: Task 15 LLM-as-a-Judge Frontend Quality & Resilience', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const emptyTotals: FullReportTotals = {
    numbers_cited: 0,
    verified: 0,
    unverified: 0,
    unverified_mentions: [],
    verified_pct: null,
    unsupported_rate: null,
    word_count: 0,
    sections_expected: 10,
    sections_found: 0,
    missing_sections: [],
    judged: false,
    verdict_counts: null,
  };

  function makeReport(overrides: Partial<FullReportResponse> = {}): FullReportResponse {
    return {
      ticker: 'AAPL',
      fy: 2024,
      markdown: '## Profitability & Margins\nSection text.',
      sections: [],
      totals: emptyTotals,
      model: 'spark-x2.5-4b',
      latency_ms: 420,
      generated_at: '2026-12-06T10:00:00+00:00',
      cached: false,
      mentions: [],
      excerpts: null,
      verdicts: null,
      ...overrides,
    };
  }

  const generateButton = () => screen.getByRole('button', { name: /Generate full report/i });

  // =========================================================================
  // 1. API Contract & Parameter Transmission Defenses
  // =========================================================================
  describe('api.generateFullReport Contract & Parameter Transmission', () => {
    it('sends judge: true when judge prop is true', async () => {
      const spy = vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nIn FY2024, revenue was $383.3 billion.',
          verdicts: [{ claim: 'Revenue reached $383.3 billion.', verdict: 'supported', evidence: ['revenue.FY2024'] }],
          totals: { ...emptyTotals, judged: true },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(spy).toHaveBeenCalledWith(
          'AAPL',
          expect.objectContaining({ fy: 2024, backend: 'local', judge: true })
        );
      });
    });

    it('sends judge: false when judge prop is false', async () => {
      const spy = vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({ markdown: '## Profitability & Margins\nIn FY2024, revenue was $383.3 billion.' })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(spy).toHaveBeenCalledWith(
          'AAPL',
          expect.objectContaining({ fy: 2024, backend: 'local', judge: false })
        );
      });
    });
  });

  // =========================================================================
  // 2. Verdict Chip Rendering & Styling Invariants
  // =========================================================================
  describe('Verdict Chip Rendering & Visual Status Invariants', () => {
    it('renders chips for supported (emerald), contradicted (rose), and not_verifiable (amber) with distinct styling', async () => {
      const mockVerdicts: JudgeVerdictResponse[] = [
        {
          claim: 'Revenue expanded by 2.0% in FY2024.',
          verdict: 'supported',
          evidence: ['revenue.FY2024', 'revenue.yoy_pct.FY2024'],
        },
        {
          claim: 'Operating profit experienced a catastrophic 75% collapse.',
          verdict: 'contradicted',
          evidence: ['operating_income.FY2024'],
        },
        {
          claim: 'Customer satisfaction metrics attained historic highs.',
          verdict: 'not_verifiable',
          evidence: [],
        },
      ];

      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nApple reported strong revenue expansion with stable margins.',
          verdicts: mockVerdicts,
          totals: { ...emptyTotals, judged: true },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText('Revenue expanded by 2.0% in FY2024.')).toBeInTheDocument();
      });
      expect(screen.getByText('Operating profit experienced a catastrophic 75% collapse.')).toBeInTheDocument();
      expect(screen.getByText('Customer satisfaction metrics attained historic highs.')).toBeInTheDocument();
      expect(screen.getByRole('heading', { name: 'Fact checks' })).toBeInTheDocument();

      // Each verdict badge carries its own colour family.
      const supportedBadge = screen.getByText('Supported');
      const contradictedBadge = screen.getByText('Contradicted');
      const notVerifiableBadge = screen.getByText('Not verifiable');
      expect(supportedBadge.className).toMatch(/emerald/);
      expect(contradictedBadge.className).toMatch(/rose/);
      expect(notVerifiableBadge.className).toMatch(/amber/);
      expect(new Set([supportedBadge.className, contradictedBadge.className, notVerifiableBadge.className]).size).toBe(3);

      // Evidence tokens are rendered as individual items.
      expect(screen.getByText('revenue.FY2024')).toBeInTheDocument();
      expect(screen.getByText('revenue.yoy_pct.FY2024')).toBeInTheDocument();
      expect(screen.getByText('operating_income.FY2024')).toBeInTheDocument();
    });

    it('renders empty evidence gracefully without dangling evidence label', async () => {
      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nQualitative analysis without evidence tokens.',
          verdicts: [{ claim: 'Unsubstantiated qualitative opinion.', verdict: 'not_verifiable', evidence: [] }],
          totals: { ...emptyTotals, judged: true },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText('Unsubstantiated qualitative opinion.')).toBeInTheDocument();
      });
      expect(screen.queryByText(/^Evidence:$/i)).toBeNull();
      expect(screen.getByText('Not verifiable')).toBeInTheDocument();
    });
  });

  // =========================================================================
  // 3. Unjudged State & Non-blocking Resilience
  // =========================================================================
  describe('Unjudged State & Non-blocking Resilience', () => {
    it('does not render verdict cards when judge: false (judged: false)', async () => {
      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nGross margin expanded to 46.2% while revenue reached $383.3 billion.',
          verdicts: null,
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText(/Gross margin expanded to 46\.2% while revenue reached \$383\.3 billion\./i)).toBeInTheDocument();
      });

      expect(screen.queryByRole('heading', { name: 'Fact checks' })).toBeNull();
      expect(screen.queryByText('Supported')).toBeNull();
      expect(screen.queryByText('Contradicted')).toBeNull();
      expect(screen.queryByText('Not verifiable')).toBeNull();
    });

    it('renders report text cleanly when judge: true but backend judge fails (judged: false)', async () => {
      // Commentary succeeded; the judge step was skipped/failed server-side and reported judged: false.
      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nIn FY2024, operating margin was 30.7%.',
          verdicts: null,
          totals: { ...emptyTotals, judged: false },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText('In FY2024, operating margin was 30.7%.')).toBeInTheDocument();
      });

      // Non-blocking: no error banner, no verdict section, and the source is reported as unjudged.
      expect(screen.queryByRole('alert')).toBeNull();
      expect(screen.queryByRole('heading', { name: 'Fact checks' })).toBeNull();
      expect(screen.getByText('Fresh')).toBeInTheDocument();
    });

    it('handles empty verdicts array when judged: true', async () => {
      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nPurely mathematical text without checkable claims.',
          verdicts: [],
          totals: { ...emptyTotals, judged: true },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText('Purely mathematical text without checkable claims.')).toBeInTheDocument();
      });
      expect(screen.queryByRole('heading', { name: 'Fact checks' })).toBeNull();
    });
  });

  // =========================================================================
  // 4. Extreme Payloads, Security (XSS) & Stress Defenses
  // =========================================================================
  describe('Extreme Payloads, Security (XSS) & Edge Defenses', () => {
    it('safely escapes HTML tags and prompt injection payloads in claims and evidence', async () => {
      const xssClaim = '<script>window.__injected = true;</script><img src=x onerror=alert(1)>Malicious claim';
      const xssEvidence = '<b onmouseover=alert("pwned")>xss_evidence_id</b>';

      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nSection with adversarial payloads.',
          verdicts: [{ claim: xssClaim, verdict: 'supported', evidence: [xssEvidence] }],
          totals: { ...emptyTotals, judged: true },
        })
      );

      const { container } = render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText(xssClaim)).toBeInTheDocument();
      });

      // Payloads are rendered as text, never as live DOM.
      expect((window as any).__injected).toBeUndefined();
      expect(container.querySelector('img[src="x"]')).toBeNull();
      expect(container.querySelector('b[onmouseover]')).toBeNull();
      expect(screen.getByText(xssEvidence)).toBeInTheDocument();
    });

    it('renders extreme long claims and multilingual unicode with emojis without crashing', async () => {
      const longClaim = 'Very long analytical commentary. '.repeat(40).trim();
      const unicodeClaim = "Le chiffre d'affaires a bondi de 2,0% 🚀 | 苹果公司营业额增加 📈 | حققت الشركة نمواً";

      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nMultilingual and extreme length claims.',
          verdicts: [
            { claim: longClaim, verdict: 'supported', evidence: ['ev.long.1', 'ev.long.2'] },
            { claim: unicodeClaim, verdict: 'not_verifiable', evidence: [] },
          ],
          totals: { ...emptyTotals, judged: true },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText(longClaim)).toBeInTheDocument();
      });
      expect(screen.getByText(unicodeClaim)).toBeInTheDocument();
    });

    it('renders multiple evidence items (20) without layout breaking', async () => {
      const twentyEvidence = Array.from({ length: 20 }, (_, i) => `ev_slice_item_${i}`);

      vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({
          markdown: '## Profitability & Margins\nSection with high evidence density.',
          verdicts: [{ claim: 'Claim backed by 20 distinct ledger entries.', verdict: 'supported', evidence: twentyEvidence }],
          totals: { ...emptyTotals, judged: true },
        })
      );

      render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText('Claim backed by 20 distinct ledger entries.')).toBeInTheDocument();
      });

      for (let i = 0; i < 20; i++) {
        expect(screen.getByText(`ev_slice_item_${i}`)).toBeInTheDocument();
      }
    });

    it('drops a report generated under the old judge setting when the judge prop changes', async () => {
      const spy = vi.spyOn(api, 'generateFullReport').mockResolvedValue(
        makeReport({ markdown: '## Profitability & Margins\nContent generated.' })
      );

      const { rerender } = render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(screen.getByText('Content generated.')).toBeInTheDocument();
      });
      expect(spy).toHaveBeenLastCalledWith('AAPL', expect.objectContaining({ judge: false }));

      // judge false -> true: the stale report must disappear, and the next request carries judge: true.
      rerender(<ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />);
      expect(screen.queryByText('Content generated.')).toBeNull();

      fireEvent.click(generateButton());

      await waitFor(() => {
        expect(spy).toHaveBeenCalledTimes(2);
      });
      expect(spy).toHaveBeenLastCalledWith('AAPL', expect.objectContaining({ judge: true }));
    });
  });
});
