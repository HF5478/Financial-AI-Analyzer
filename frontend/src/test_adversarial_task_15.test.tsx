import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { ReportView } from './components/ReportView';
import * as api from './api';
import type {
  JudgeVerdictResponse,
  SectionItemResponse,
  SectionReportResponse,
} from './api';

describe('Adversarial Test Suite: Task 15 LLM-as-a-Judge Frontend Quality & Resilience', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const mockSections: SectionItemResponse[] = [
    { id: 'profitability', title: 'Profitability & Margins', available: true },
    { id: 'liquidity', title: 'Liquidity & Solvency', available: true },
  ];

  // =========================================================================
  // 1. API Contract & Parameter Transmission Defenses
  // =========================================================================
  describe('api.generateSection Contract & Parameter Transmission', () => {
    it('sends judge: true when judge prop is true', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue(mockSections);
      const generateSpy = vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'In FY2024, revenue was $383.3 billion.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [
          {
            claim: 'Revenue reached $383.3 billion.',
            verdict: 'supported',
            evidence: ['revenue.FY2024'],
          },
        ],
        model: 'spark-x2.5-4b',
        latency_s: 0.42,
        judged: true,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(generateSpy).toHaveBeenCalledWith(
          'AAPL',
          'profitability',
          expect.objectContaining({
            fy: 2024,
            backend: 'local',
            judge: true,
          })
        );
      });
    });

    it('sends judge: false when judge prop is false', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);
      const generateSpy = vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'In FY2024, revenue was $383.3 billion.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'spark-x2.5-4b',
        latency_s: 0.35,
        judged: false,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(generateSpy).toHaveBeenCalledWith(
          'AAPL',
          'profitability',
          expect.objectContaining({
            fy: 2024,
            backend: 'local',
            judge: false,
          })
        );
      });
    });
  });

  // =========================================================================
  // 2. Verdict Chip Rendering & Styling Invariants
  // =========================================================================
  describe('Verdict Chip Rendering & Visual Status Invariants', () => {
    it('renders chips for supported (green/emerald), contradicted (red/rose), and not_verifiable (gray)', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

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

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Apple reported strong revenue expansion with stable margins.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: mockVerdicts,
        model: 'openrouter/deepseek-v3',
        latency_s: 1.25,
        judged: true,
      });

      const { container } = render(
        <ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />
      );

      // Verify all claim texts are rendered
      await waitFor(() => {
        expect(
          screen.getByText('Revenue expanded by 2.0% in FY2024.')
        ).toBeInTheDocument();
      });
      expect(
        screen.getByText('Operating profit experienced a catastrophic 75% collapse.')
      ).toBeInTheDocument();
      expect(
        screen.getByText('Customer satisfaction metrics attained historic highs.')
      ).toBeInTheDocument();

      // Verify chips text badges
      expect(screen.getByText('Supported')).toBeInTheDocument();
      expect(screen.getByText('Contradicted')).toBeInTheDocument();
      expect(screen.getByText('Not Verifiable')).toBeInTheDocument();

      // Verify attributes
      const supportedCard = container.querySelector('[data-verdict="supported"]');
      const contradictedCard = container.querySelector('[data-verdict="contradicted"]');
      const notVerifiableCard = container.querySelector('[data-verdict="not_verifiable"]');

      expect(supportedCard).not.toBeNull();
      expect(contradictedCard).not.toBeNull();
      expect(notVerifiableCard).not.toBeNull();

      // Verify Green / Emerald styling for supported
      expect(supportedCard?.className).toMatch(/emerald|green/i);
      const supportedBadge = screen.getByText('Supported');
      expect(supportedBadge.className).toMatch(/emerald|green/i);

      // Verify Red / Rose styling for contradicted
      expect(contradictedCard?.className).toMatch(/rose|red/i);
      const contradictedBadge = screen.getByText('Contradicted');
      expect(contradictedBadge.className).toMatch(/rose|red/i);

      // Verify Gray styling for not_verifiable
      expect(notVerifiableCard?.className).toMatch(/gray/i);
      const notVerifiableBadge = screen.getByText('Not Verifiable');
      expect(notVerifiableBadge.className).toMatch(/gray/i);

      // Verify evidence tokens rendered in monospace pills
      expect(screen.getByText('revenue.FY2024')).toBeInTheDocument();
      expect(screen.getByText('revenue.yoy_pct.FY2024')).toBeInTheDocument();
      expect(screen.getByText('operating_income.FY2024')).toBeInTheDocument();

      // Verify overall Fact Checks count header
      expect(screen.getByText(/LLM-as-a-Judge Fact Checks \(3\)/i)).toBeInTheDocument();
    });

    it('renders empty evidence gracefully without dangling evidence label', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Qualitative analysis without evidence tokens.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [
          {
            claim: 'Unsubstantiated qualitative opinion.',
            verdict: 'not_verifiable',
            evidence: [],
          },
        ],
        model: 'spark-x2.5-4b',
        latency_s: 0.5,
        judged: true,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(screen.getByText('Unsubstantiated qualitative opinion.')).toBeInTheDocument();
      });
      expect(screen.queryByText(/^Evidence:$/i)).toBeNull();
    });
  });

  // =========================================================================
  // 3. Unjudged ("Not Judged") State & Non-blocking Resilience
  // =========================================================================
  describe('Unjudged State & Non-blocking Resilience', () => {
    it('does not render verdict cards when judge: false (judged: false)', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Gross margin expanded to 46.2% while revenue reached $383.3 billion.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'spark-x2.5-4b',
        latency_s: 0.38,
        judged: false,
      });

      const { container } = render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(
          screen.getByText(/Gross margin expanded to 46\.2% while revenue reached \$383\.3 billion\./i)
        ).toBeInTheDocument();
      });

      // Fact checks header and verdict chips MUST NOT be rendered
      expect(screen.queryByText(/LLM-as-a-Judge Fact Checks/i)).toBeNull();
      expect(screen.queryByText('Supported')).toBeNull();
      expect(screen.queryByText('Contradicted')).toBeNull();
      expect(screen.queryByText('Not Verifiable')).toBeNull();
      expect(container.querySelector('[data-verdict]')).toBeNull();
    });

    it('renders report text cleanly when judge: true but backend judge fails (judged: false)', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      // Backend succeeded in generating commentary, but judge raised JudgeFailed / BackendUnavailable
      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'In FY2024, operating margin was 30.7%.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'spark-x2.5-4b',
        latency_s: 0.45,
        judged: false,
      });

      const { container } = render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(screen.getByText('In FY2024, operating margin was 30.7%.')).toBeInTheDocument();
      });

      // Must be completely non-blocking: no crash, no error banner, no verdict cards
      expect(screen.queryByText(/Section Generation Warning/i)).toBeNull();
      expect(screen.queryByText(/LLM-as-a-Judge Fact Checks/i)).toBeNull();
      expect(container.querySelector('[data-verdict]')).toBeNull();
    });

    it('handles empty verdicts array when judged: true', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Purely mathematical text without checkable claims.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [],
        model: 'spark-x2.5-4b',
        latency_s: 0.22,
        judged: true,
      });

      const { container } = render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(screen.getByText('Purely mathematical text without checkable claims.')).toBeInTheDocument();
      });

      expect(screen.queryByText(/LLM-as-a-Judge Fact Checks/i)).toBeNull();
      expect(container.querySelector('[data-verdict]')).toBeNull();
    });
  });

  // =========================================================================
  // 4. Extreme Payloads, Security (XSS) & Stress Defenses
  // =========================================================================
  describe('Extreme Payloads, Security (XSS) & Edge Defenses', () => {
    it('safely escapes HTML tags and prompt injection payloads in claims and evidence', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const xssClaim = '<script>window.__injected = true;</script><img src=x onerror=alert(1)>Malicious claim';
      const xssEvidence = '<b onmouseover=alert("pwned")>xss_evidence_id</b>';

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Section with adversarial payloads.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [
          {
            claim: xssClaim,
            verdict: 'supported',
            evidence: [xssEvidence],
          },
        ],
        model: 'spark-x2.5-4b',
        latency_s: 0.5,
        judged: true,
      });

      const { container } = render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(screen.getByText(xssClaim)).toBeInTheDocument();
      });

      // Ensure script was NOT executed or inserted as raw HTML DOM elements
      expect((window as any).__injected).toBeUndefined();
      expect(container.querySelector('img[src="x"]')).toBeNull();
      expect(screen.getByText(xssEvidence)).toBeInTheDocument();
    });

    it('renders extreme long claims and multilingual unicode with emojis without crashing', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const longClaim = 'Very long analytical commentary. '.repeat(40).trim();
      const unicodeClaim = "Le chiffre d'affaires a bondi de 2,0% 🚀 | 苹果公司营业额增加 📈 | حققت الشركة نمواً";

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Multilingual and extreme length claims.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [
          {
            claim: longClaim,
            verdict: 'supported',
            evidence: ['ev.long.1', 'ev.long.2'],
          },
          {
            claim: unicodeClaim,
            verdict: 'not_verifiable',
            evidence: [],
          },
        ],
        model: 'openrouter/deepseek-v3',
        latency_s: 1.1,
        judged: true,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />
      );

      await waitFor(() => {
        expect(screen.getByText((content) => content.includes(longClaim))).toBeInTheDocument();
      });
      expect(screen.getByText(unicodeClaim)).toBeInTheDocument();
    });

    it('renders multiple evidence pills (20 items) without layout breaking', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);

      const twentyEvidence = Array.from({ length: 20 }, (_, i) => `ev_slice_item_${i}`);

      vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Section with high evidence density.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: [
          {
            claim: 'Claim backed by 20 distinct ledger entries.',
            verdict: 'supported',
            evidence: twentyEvidence,
          },
        ],
        model: 'spark-x2.5-4b',
        latency_s: 0.8,
        judged: true,
      });

      render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(screen.getByText('Claim backed by 20 distinct ledger entries.')).toBeInTheDocument();
      });

      for (let i = 0; i < 20; i++) {
        expect(screen.getByText(`ev_slice_item_${i}`)).toBeInTheDocument();
      }
    });

    it('updates generation parameters and triggers re-generation when judge prop changes', async () => {
      vi.spyOn(api, 'getSections').mockResolvedValue([mockSections[0]]);
      const generateSpy = vi.spyOn(api, 'generateSection').mockResolvedValue({
        section_id: 'profitability',
        text: 'Content generated.',
        mentions: [],
        unsupported_rate: 0.0,
        verdicts: null,
        model: 'spark-x2.5-4b',
        latency_s: 0.3,
        judged: false,
      });

      const { rerender } = render(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />
      );

      await waitFor(() => {
        expect(generateSpy).toHaveBeenCalledTimes(1);
      });
      expect(generateSpy).toHaveBeenLastCalledWith(
        'AAPL',
        'profitability',
        expect.objectContaining({ judge: false })
      );

      // Change prop judge: false -> judge: true
      rerender(
        <ReportView ticker="AAPL" fy={2024} backend="local" judge={true} />
      );

      await waitFor(() => {
        expect(generateSpy).toHaveBeenCalledTimes(2);
      });
      expect(generateSpy).toHaveBeenLastCalledWith(
        'AAPL',
        'profitability',
        expect.objectContaining({ judge: true })
      );
    });
  });
});
