import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { ReportView } from './components/ReportView';
import * as api from './api';
import type {
  Excerpt,
  SectionItemResponse,
  SectionReportResponse,
} from './api';

describe('Adversarial Test Suite: Task 17 Cited 10-K Excerpts & RAG Drawer Frontend Quality', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const mockSections: SectionItemResponse[] = [
    { id: 'risks', title: 'Qualitative Risk Factors', available: true },
    { id: 'profitability', title: 'Profitability & Margins', available: true },
  ];

  // =========================================================================
  // 1. Citation Rendering & Visual Elements
  // =========================================================================
  describe('Citation Rendering & Visual Indicators', () => {
    it('renders citation badges [E1], [E2] and excerpt count in section header', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const mockExcerpts: Excerpt[] = [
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

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Qualitative risk disclosures indicate significant supply chain vulnerabilities [E1] alongside currency volatility [E2].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'spark-x2.5-4b',
        latency_s: 0.65,
        judged: false,
        excerpts: mockExcerpts,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      // Verify section title
      await waitFor(() => {
        expect(screen.getByText('Qualitative Risk Factors')).toBeInTheDocument();
      });

      // Verify cited excerpts count badge
      const countBadge = await screen.findByTestId('cited-excerpts-badge');
      expect(countBadge).toBeInTheDocument();
      expect(countBadge.textContent).toContain('2 Excerpts');

      // Verify citation pills in toggle header
      expect(screen.getByTestId('cited-pill-E1')).toHaveTextContent('[E1]');
      expect(screen.getByTestId('cited-pill-E2')).toHaveTextContent('[E2]');

      // Verify excerpt section header
      expect(
        screen.getByText(/10-K Qualitative Excerpts \(2\)/i)
      ).toBeInTheDocument();
    });

    it('renders singular "1 Excerpt" badge when exactly one excerpt is present', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Single risk factor cited regarding cybersecurity [E1].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.32,
        judged: false,
        excerpts: [
          {
            id: 'E1',
            item: '1A',
            text: 'Cybersecurity breaches could compromise customer proprietary information.',
          },
        ],
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      const countBadge = await screen.findByTestId('cited-excerpts-badge');
      expect(countBadge.textContent).toContain('1 Excerpt');
      expect(countBadge.textContent).not.toContain('1 Excerpts');
    });

    it('displays correct item provenance labels for Item 1A and Item 7', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Risk analysis with provenance metadata [E1] [E2].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.4,
        judged: false,
        excerpts: [
          { id: 'E1', item: '1A', text: 'Risk factor quote.' },
          { id: 'E2', item: '7', text: 'MD&A quote.' },
        ],
      });

      render(
        <ReportView ticker="MSFT" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(
          screen.getByText('Item 1A (Risk Factors)')
        ).toBeInTheDocument();
        expect(
          screen.getByText("Item 7 (Management's Discussion & Analysis)")
        ).toBeInTheDocument();
      });
    });
  });

  // =========================================================================
  // 2. Expand / Collapse Drawer Interaction
  // =========================================================================
  describe('Expand / Collapse Drawer Interaction', () => {
    it('is expanded by default and displays full excerpt quote text', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const quoteText =
        'Port congestion and maritime container rates increased distribution costs.';

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Supply chain friction [E1].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.5,
        judged: false,
        excerpts: [{ id: 'E1', item: '1A', text: quoteText }],
      });

      render(
        <ReportView ticker="WMT" fy={2024} backend="local" judge={false} />
      );

      // Verify drawer is visible
      const drawer = await screen.findByTestId('excerpts-drawer-risks');
      expect(drawer).toBeInTheDocument();

      // Verify quote text is rendered
      expect(screen.getByText(`"${quoteText}"`)).toBeInTheDocument();
      expect(screen.getByTestId('excerpt-id-E1')).toHaveTextContent('[E1]');
    });

    it('collapses drawer when toggle button is clicked and re-expands on subsequent click', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const quoteText = 'High inflation reduced discretionary retail spending.';

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Consumer demand contraction [E1].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.5,
        judged: false,
        excerpts: [{ id: 'E1', item: '1A', text: quoteText }],
      });

      render(
        <ReportView ticker="TGT" fy={2024} backend="local" judge={false} />
      );

      // 1. Initial state: drawer is expanded
      await waitFor(() => {
        expect(screen.getByTestId('excerpts-drawer-risks')).toBeInTheDocument();
      });

      const toggleBtn = screen.getByTestId('toggle-excerpts-risks');
      expect(toggleBtn).toBeInTheDocument();

      // 2. Click toggle button -> drawer collapses
      fireEvent.click(toggleBtn);
      expect(
        screen.queryByTestId('excerpts-drawer-risks')
      ).not.toBeInTheDocument();
      expect(screen.queryByText(`"${quoteText}"`)).not.toBeInTheDocument();

      // 3. Click toggle button again -> drawer re-expands
      fireEvent.click(toggleBtn);
      expect(screen.getByTestId('excerpts-drawer-risks')).toBeInTheDocument();
      expect(screen.getByText(`"${quoteText}"`)).toBeInTheDocument();
    });
  });

  // =========================================================================
  // 3. Handling Reports with 0 Excerpts
  // =========================================================================
  describe('Zero Excerpts Handling & Graceful Degradation', () => {
    it('handles report with excerpts: [] without rendering drawer or badge', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[1]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'In FY2024, gross margin was 46.2%, expanding 210 basis points.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.35,
        judged: false,
        excerpts: [],
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(screen.getByText('Profitability & Margins')).toBeInTheDocument();
      });

      // No excerpt badge or section rendered
      expect(
        screen.queryByTestId('cited-excerpts-badge')
      ).not.toBeInTheDocument();
      expect(
        screen.queryByTestId('excerpts-section-profitability')
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText(/10-K Qualitative Excerpts/i)
      ).not.toBeInTheDocument();
    });

    it('handles report with excerpts: null or undefined cleanly', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[1]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Standard numerical analysis without qualitative citations.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.28,
        judged: false,
        excerpts: null,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(screen.getByText('Profitability & Margins')).toBeInTheDocument();
      });

      expect(
        screen.queryByTestId('cited-excerpts-badge')
      ).not.toBeInTheDocument();
      expect(
        screen.queryByTestId('excerpts-section-profitability')
      ).not.toBeInTheDocument();
    });

    it('handles citation marker in report text when excerpts array is empty without crash', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Report text mentions orphan citation [E999] but excerpts array is empty.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.4,
        judged: false,
        excerpts: [],
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      // Verified report text renders cleanly without uncaught React render error
      await waitFor(() => {
        expect(
          screen.getByText(/orphan citation \[E999\]/i)
        ).toBeInTheDocument();
      });
      expect(
        screen.queryByTestId('excerpts-section-risks')
      ).not.toBeInTheDocument();
    });
  });

  // =========================================================================
  // 4. Multi-Section Independence & Drawer Isolation
  // =========================================================================
  describe('Multi-Section Drawer Isolation', () => {
    it('renders excerpts drawer only for sections that have excerpts', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue(mockSections);

      vi.spyOn(api, 'generateSection').mockImplementation(
        async (_ticker: string, sectionId: string) => {
          if (sectionId === 'risks') {
            return {
              section_id: 'risks',
              text: 'Qualitative risks [E1].',
              mentions: [],
              unsupported_rate: 0.0,
              verdicts: null,
              model: 'local-4b',
              latency_s: 0.5,
              judged: false,
              excerpts: [
                { id: 'E1', item: '1A', text: 'Risks disclosure quote.' },
              ],
            };
          }
          if (sectionId === 'profitability') {
            return {
              section_id: 'profitability',
              text: 'Financial profitability analysis without excerpts.',
              mentions: [],
              unsupported_rate: 0.0,
              verdicts: null,
              model: 'local-4b',
              latency_s: 0.3,
              judged: false,
              excerpts: null,
            };
          }
          throw new Error('Unknown section');
        }
      );

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      // Section 1 (risks) has excerpt section
      await waitFor(() => {
        expect(
          screen.getByTestId('excerpts-section-risks')
        ).toBeInTheDocument();
      });

      // Section 2 (profitability) does NOT have excerpt section
      expect(
        screen.queryByTestId('excerpts-section-profitability')
      ).not.toBeInTheDocument();
    });
  });

  // =========================================================================
  // 5. Extreme Payloads, Security (XSS) & Pathological Inputs
  // =========================================================================
  describe('Security (XSS) & Pathological Input Defenses', () => {
    it('escapes malicious XSS payloads in excerpt text and citation ID safely', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const xssScript = '<script>window.__task17_xss = true;</script>';
      const xssImg = '<img src="invalid-url" onerror="window.__task17_xss = true;" />';
      const maliciousExcerptText = `Malicious injection: ${xssScript} ${xssImg} end of quote.`;

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Report citing potentially untrusted text [E1].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.45,
        judged: false,
        excerpts: [
          {
            id: 'E1',
            item: '1A',
            text: maliciousExcerptText,
          },
        ],
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(screen.getByTestId('excerpts-drawer-risks')).toBeInTheDocument();
      });

      // Assert XSS payload was NOT executed
      expect((window as any).__task17_xss).toBeUndefined();

      // Assert malicious tags are rendered safely as string text content
      const card = screen.getByTestId('excerpt-card-E1');
      expect(card.textContent).toContain('<script>');
      expect(card.textContent).toContain('<img');
    });

    it('renders custom non-standard item codes gracefully without crashing', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Citing unusual item sections [E1] [E2].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.4,
        judged: false,
        excerpts: [
          { id: 'E1', item: '99', text: 'Item 99 unknown disclosure.' },
          { id: 'E2', item: '', text: 'Item blank disclosure.' },
        ],
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(screen.getByText('Item 99')).toBeInTheDocument();
        expect(screen.getByText('Item')).toBeInTheDocument();
      });
    });

    it('renders extremely long excerpt text (2,000 words) without layout failure', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const longExcerptText = Array(200)
        .fill('Long qualitative filing text paragraph explaining geopolitical exposure.')
        .join(' ');

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'risks',
        text: 'Analysis citing extensive 10-K excerpt [E1].',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'local-4b',
        latency_s: 0.7,
        judged: false,
        excerpts: [{ id: 'E1', item: '1A', text: longExcerptText }],
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(screen.getByTestId('excerpt-card-E1')).toBeInTheDocument();
      });

      const card = screen.getByTestId('excerpt-card-E1');
      expect(card.textContent).toContain(
        'Long qualitative filing text paragraph'
      );
    });
  });
});
