import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { ReportView } from './components/ReportView';
import * as api from './api';
import type { Excerpt, FullReportResponse, FullReportSectionStat, FullReportTotals } from './api';

describe('Adversarial Test Suite: Task 17 Cited 10-K Excerpts & Citations Frontend Quality', () => {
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
      markdown: '',
      sections: [],
      totals: emptyTotals,
      model: 'local-4b',
      latency_ms: 500,
      generated_at: '2026-12-06T10:00:00+00:00',
      cached: false,
      mentions: [],
      excerpts: null,
      verdicts: null,
      ...overrides,
    };
  }

  const generateButton = () => screen.getByRole('button', { name: /Generate full report/i });

  async function generate(report: FullReportResponse, props: { ticker?: string; judge?: boolean } = {}) {
    vi.spyOn(api, 'generateFullReport').mockResolvedValue(report);
    render(<ReportView ticker={props.ticker ?? 'AAPL'} fy={2024} backend="local" judge={props.judge ?? false} />);
    fireEvent.click(generateButton());
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Regenerate/i })).toBeInTheDocument();
    });
  }

  const riskMarkdown = `## Qualitative Risk Factors
Qualitative risk disclosures indicate significant supply chain vulnerabilities [E1] alongside currency volatility [E2].`;

  const riskExcerpts: Excerpt[] = [
    {
      id: 'E1',
      item: '1A',
      text: 'We face concentrated operational dependencies on single-source semiconductor foundries in East Asia.',
    },
    {
      id: 'E2',
      item: '7',
      text: 'Foreign exchange rate fluctuations reduced consolidated net sales by approximately 2.3% during FY2024.',
    },
  ];

  // =========================================================================
  // 1. Citation Rendering & Provenance
  // =========================================================================
  describe('Citation Rendering & Visual Indicators', () => {
    it('renders the citations list with [E1]/[E2] ids and the excerpt quotes', async () => {
      await generate(makeReport({ markdown: riskMarkdown, excerpts: riskExcerpts }));

      expect(screen.getByRole('heading', { name: 'Citations' })).toBeInTheDocument();
      expect(screen.getByText('E1')).toBeInTheDocument();
      expect(screen.getByText('E2')).toBeInTheDocument();
      expect(screen.getByText(riskExcerpts[0].text)).toBeInTheDocument();
      expect(screen.getByText(riskExcerpts[1].text)).toBeInTheDocument();
      expect(screen.getByText(/Qualitative risk disclosures indicate/)).toBeInTheDocument();
    });

    it('displays correct item provenance labels for Item 1A and Item 7', async () => {
      await generate(
        makeReport({
          markdown: '## Qualitative Risk Factors\nRisk analysis with provenance metadata [E1] [E2].',
          excerpts: [
            { id: 'E1', item: '1A', text: 'Risk factor quote.' },
            { id: 'E2', item: '7', text: 'MD&A quote.' },
          ],
        }),
        { ticker: 'MSFT' }
      );

      expect(screen.getByText('Item 1A (Risk Factors)')).toBeInTheDocument();
      expect(screen.getByText('Item 7 (MD&A)')).toBeInTheDocument();
    });
  });

  // =========================================================================
  // 2. Citation Visibility
  // =========================================================================
  describe('Citation Visibility', () => {
    it('shows the full quote text in the citations list without any toggle', async () => {
      const quoteText = 'Port congestion and maritime container rates increased distribution costs.';
      await generate(
        makeReport({
          markdown: '## Qualitative Risk Factors\nSupply chain friction [E1].',
          excerpts: [{ id: 'E1', item: '1A', text: quoteText }],
        }),
        { ticker: 'WMT' }
      );

      expect(screen.getByText(quoteText)).toBeInTheDocument();
      expect(screen.getByText('E1')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /excerpt/i })).toBeNull();
    });
  });

  // =========================================================================
  // 3. Handling Reports with 0 Excerpts
  // =========================================================================
  describe('Zero Excerpts Handling & Graceful Degradation', () => {
    it('handles report with excerpts: [] without rendering a citations block', async () => {
      await generate(
        makeReport({
          markdown: '## Profitability & Margins\nIn FY2024, gross margin was 46.2%, expanding 210 basis points.',
          sections: [{ id: 'profitability', title: 'Profitability & Margins', numbers_cited: 1, verified: 1, unverified: [] }],
          excerpts: [],
        }),
        { ticker: 'AAPL' }
      );

      expect(screen.getByRole('heading', { name: 'Profitability & Margins' })).toBeInTheDocument();
      expect(screen.queryByRole('heading', { name: 'Citations' })).toBeNull();
    });

    it('handles report with excerpts: null cleanly', async () => {
      await generate(
        makeReport({
          markdown: '## Profitability & Margins\nStandard numerical analysis without qualitative citations.',
          excerpts: null,
        })
      );

      expect(screen.getByText('Standard numerical analysis without qualitative citations.')).toBeInTheDocument();
      expect(screen.queryByRole('heading', { name: 'Citations' })).toBeNull();
    });

    it('handles citation marker in report text when excerpts array is empty without crash', async () => {
      await generate(
        makeReport({
          markdown: '## Qualitative Risk Factors\nReport text mentions orphan citation [E999] but excerpts array is empty.',
          excerpts: [],
        })
      );

      expect(screen.getByText(/orphan citation \[E999\]/i)).toBeInTheDocument();
      expect(screen.queryByRole('heading', { name: 'Citations' })).toBeNull();
    });
  });

  // =========================================================================
  // 4. Multi-Topic Reports
  // =========================================================================
  describe('Multi-Topic Citation Handling', () => {
    it('renders one citations block for the whole report, and topics without citations still render', async () => {
      const sections: FullReportSectionStat[] = [
        { id: 'risks', title: 'Qualitative Risk Factors', numbers_cited: 0, verified: 0, unverified: [] },
        { id: 'profitability', title: 'Profitability & Margins', numbers_cited: 1, verified: 1, unverified: [] },
      ];
      await generate(
        makeReport({
          markdown:
            '## Qualitative Risk Factors\nQualitative risks [E1].\n\n## Profitability & Margins\nFinancial profitability analysis without excerpts.',
          sections,
          excerpts: [{ id: 'E1', item: '1A', text: 'Risks disclosure quote.' }],
        })
      );

      expect(screen.getByRole('heading', { name: 'Qualitative Risk Factors' })).toBeInTheDocument();
      expect(screen.getByRole('heading', { name: 'Profitability & Margins' })).toBeInTheDocument();
      expect(screen.getAllByRole('heading', { name: 'Citations' })).toHaveLength(1);
      expect(screen.getAllByText('Risks disclosure quote.')).toHaveLength(1);
    });
  });

  // =========================================================================
  // 5. Extreme Payloads, Security (XSS) & Pathological Inputs
  // =========================================================================
  describe('Security (XSS) & Pathological Input Defenses', () => {
    it('escapes malicious XSS payloads in excerpt text and citation ids safely', async () => {
      const xssScript = '<script>window.__task17_xss = true;</script>';
      const xssImg = '<img src="invalid-url" onerror="window.__task17_xss = true;" />';
      const maliciousExcerptText = `Malicious injection: ${xssScript} ${xssImg} end of quote.`;
      const malformedId = '<b>E1</b>';

      const { container } = await (async () => {
        vi.spyOn(api, 'generateFullReport').mockResolvedValue(
          makeReport({
            markdown: '## Qualitative Risk Factors\nReport citing potentially untrusted text [E1].',
            excerpts: [
              { id: 'E1', item: '1A', text: maliciousExcerptText },
              { id: malformedId, item: '7', text: 'Second quote.' },
            ],
          })
        );
        const rendered = render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
        fireEvent.click(generateButton());
        await waitFor(() => {
          expect(screen.getByRole('button', { name: /Regenerate/i })).toBeInTheDocument();
        });
        return rendered;
      })();

      // The payload was not executed and no live elements were inserted.
      expect((window as any).__task17_xss).toBeUndefined();
      expect(container.querySelector('img[src="invalid-url"]')).toBeNull();
      expect(container.querySelector('script')).toBeNull();

      // The malicious text is shown verbatim as text, and the id is shown as text too.
      expect(screen.getByText(maliciousExcerptText)).toBeInTheDocument();
      expect(screen.getByText(malformedId)).toBeInTheDocument();
      expect(container.querySelector('b')).toBeNull();
    });

    it('renders custom non-standard item codes gracefully without crashing', async () => {
      await generate(
        makeReport({
          markdown: '## Qualitative Risk Factors\nCiting unusual item sections [E1] [E2].',
          excerpts: [
            { id: 'E1', item: '99', text: 'Item 99 unknown disclosure.' },
            { id: 'E2', item: '', text: 'Item blank disclosure.' },
          ],
        })
      );

      expect(screen.getByText('Item 99')).toBeInTheDocument();
      expect(screen.getByText('Item')).toBeInTheDocument();
      expect(screen.getByText('Item blank disclosure.')).toBeInTheDocument();
    });

    it('renders extremely long excerpt text without layout failure', async () => {
      const longExcerptText = Array(200)
        .fill('Long qualitative filing text paragraph explaining geopolitical exposure.')
        .join(' ');

      await generate(
        makeReport({
          markdown: '## Qualitative Risk Factors\nAnalysis citing extensive 10-K excerpt [E1].',
          excerpts: [{ id: 'E1', item: '1A', text: longExcerptText }],
        })
      );

      expect(screen.getByText(longExcerptText)).toBeInTheDocument();
    });
  });
});
