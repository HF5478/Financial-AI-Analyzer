import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';

// ============================================================================
// Dynamic Resolution of Task 18 ToneAnalysis Component
// ============================================================================

interface ToneResultPayload {
  positive: number;
  negative: number;
  uncertainty: number;
  words: number;
  net_tone: number | null;
  uncertainty_share: number | null;
}

interface ToneAnalysisProps {
  tone?: ToneResultPayload | null;
  loading?: boolean;
  error?: string | null;
  ticker?: string;
  fy?: number;
  className?: string;
}

// Dynamically discover ToneAnalysis component from src/components/
const toneModules = import.meta.glob<{
  ToneAnalysis?: React.ComponentType<ToneAnalysisProps>;
  default?: React.ComponentType<ToneAnalysisProps>;
}>('./components/ToneAnalysis*', { eager: true });

function getToneAnalysisComponent(): React.ComponentType<ToneAnalysisProps> {
  for (const path in toneModules) {
    const mod = toneModules[path];
    const comp = mod.ToneAnalysis || mod.default;
    if (comp) {
      return comp;
    }
  }
  // Also check if any file in components matches Tone*
  const altModules = import.meta.glob<{
    ToneAnalysis?: React.ComponentType<ToneAnalysisProps>;
    default?: React.ComponentType<ToneAnalysisProps>;
  }>('./components/Tone*', { eager: true });
  for (const path in altModules) {
    const mod = altModules[path];
    const comp = mod.ToneAnalysis || mod.default;
    if (comp) {
      return comp;
    }
  }

  // If not yet implemented by Builder, fail with clear diagnostic
  expect.fail(
    "Task 18 requirement unmet: 'ToneAnalysis' component is not defined in " +
    "src/components/ToneAnalysis.tsx. Builder must author and export ToneAnalysis."
  );
}

describe('Adversarial Test Suite: Task 18 Loughran-McDonald Tone Analysis Frontend', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  // =========================================================================
  // 1. Positive Net Tone Rendering
  // =========================================================================
  describe('Positive Net Tone Rendering', () => {
    it('renders ToneAnalysis with positive net tone, word counts, and positive styling', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const positiveTone: ToneResultPayload = {
        positive: 156,
        negative: 48,
        uncertainty: 32,
        words: 2400,
        net_tone: 0.529,
        uncertainty_share: 0.0133,
      };

      const { container } = render(
        <ToneAnalysis tone={positiveTone} ticker="AAPL" fy={2024} />
      );

      // 1. Should display formatted net tone value (e.g. +0.53, 52.9%, or 0.53)
      const textContent = container.textContent || '';
      expect(
        textContent.includes('0.53') ||
        textContent.includes('0.529') ||
        textContent.includes('52.9%') ||
        textContent.includes('53%')
      ).toBe(true);

      // 2. Should display positive sentiment descriptor / indicator
      expect(
        /positive|optimistic|bullish/i.test(textContent)
      ).toBe(true);

      // 3. Should display sentiment word metrics (positive: 156, negative: 48)
      expect(textContent).toContain('156');
      expect(textContent).toContain('48');

      // 4. Container should have positive/emerald/green styling or semantic indicator
      expect(
        container.querySelector('.text-emerald-600') ||
        container.querySelector('.text-green-600') ||
        container.querySelector('.bg-emerald-50') ||
        container.querySelector('.bg-green-50') ||
        container.querySelector('[data-sentiment="positive"]') ||
        container.querySelector('[data-testid="tone-positive"]') ||
        textContent.toLowerCase().includes('positive')
      ).toBeTruthy();
    });

    it('renders extreme 100% positive tone (net_tone = 1.0) without overflow', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const purePositiveTone: ToneResultPayload = {
        positive: 80,
        negative: 0,
        uncertainty: 5,
        words: 1000,
        net_tone: 1.0,
        uncertainty_share: 0.005,
      };

      const { container } = render(
        <ToneAnalysis tone={purePositiveTone} ticker="MSFT" fy={2024} />
      );

      const text = container.textContent || '';
      expect(text.includes('1.0') || text.includes('100%') || text.includes('+1.00')).toBe(true);
      expect(text).toContain('80');
      expect(text).toContain('0');
    });
  });

  // =========================================================================
  // 2. Negative Net Tone Rendering
  // =========================================================================
  describe('Negative Net Tone Rendering', () => {
    it('renders ToneAnalysis with negative net tone, word counts, and warning/cautious styling', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const negativeTone: ToneResultPayload = {
        positive: 25,
        negative: 125,
        uncertainty: 45,
        words: 2100,
        net_tone: -0.667,
        uncertainty_share: 0.0214,
      };

      const { container } = render(
        <ToneAnalysis tone={negativeTone} ticker="WMT" fy={2024} />
      );

      // 1. Should display negative net tone (-0.67, -66.7%, or -0.667)
      const textContent = container.textContent || '';
      expect(
        textContent.includes('-0.67') ||
        textContent.includes('-0.667') ||
        textContent.includes('-66.7%') ||
        textContent.includes('-67%')
      ).toBe(true);

      // 2. Should display negative sentiment descriptor
      expect(
        /negative|cautious|pessimistic|bearish/i.test(textContent)
      ).toBe(true);

      // 3. Should display sentiment word metrics
      expect(textContent).toContain('25');
      expect(textContent).toContain('125');

      // 4. Container should have negative/rose/red styling or semantic indicator
      expect(
        container.querySelector('.text-rose-600') ||
        container.querySelector('.text-red-600') ||
        container.querySelector('.bg-rose-50') ||
        container.querySelector('.bg-red-50') ||
        container.querySelector('[data-sentiment="negative"]') ||
        container.querySelector('[data-testid="tone-negative"]') ||
        textContent.toLowerCase().includes('negative')
      ).toBeTruthy();
    });

    it('renders extreme -100% negative tone (net_tone = -1.0) cleanly', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const pureNegativeTone: ToneResultPayload = {
        positive: 0,
        negative: 90,
        uncertainty: 10,
        words: 1200,
        net_tone: -1.0,
        uncertainty_share: 0.0083,
      };

      const { container } = render(
        <ToneAnalysis tone={pureNegativeTone} ticker="INTC" fy={2024} />
      );

      const text = container.textContent || '';
      expect(text.includes('-1.0') || text.includes('-100%') || text.includes('-1.00')).toBe(true);
      expect(text).toContain('90');
    });
  });

  // =========================================================================
  // 3. Zero / Balanced Net Tone Rendering
  // =========================================================================
  describe('Zero / Balanced Net Tone Rendering', () => {
    it('renders ToneAnalysis with zero net tone (0.0) without misclassifying as positive or negative', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const zeroTone: ToneResultPayload = {
        positive: 50,
        negative: 50,
        uncertainty: 20,
        words: 1500,
        net_tone: 0.0,
        uncertainty_share: 0.0133,
      };

      const { container } = render(
        <ToneAnalysis tone={zeroTone} ticker="NVDA" fy={2024} />
      );

      const textContent = container.textContent || '';

      // Should display 0.00, 0.0, or 0%
      expect(
        textContent.includes('0.00') ||
        textContent.includes('0.0%') ||
        textContent.includes('0%') ||
        textContent.includes('0.0')
      ).toBe(true);

      // Should reflect neutral or balanced tone
      expect(
        /neutral|balanced/i.test(textContent)
      ).toBe(true);

      // Word counts for both positive and negative should be present
      expect(textContent).toContain('50');
    });
  });

  // =========================================================================
  // 4. Null / Undefined Tone & Graceful Degradation
  // =========================================================================
  describe('Null / Undefined Tone & Graceful Degradation', () => {
    it('handles tone={null} without throwing and displays empty fallback state', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      expect(() => {
        const { container } = render(<ToneAnalysis tone={null} />);
        expect(container).toBeDefined();
        const text = container.textContent || '';
        expect(
          /no tone|unavailable|n\/a|not available|no sentiment/i.test(text)
        ).toBe(true);
      }).not.toThrow();
    });

    it('handles tone={undefined} and missing props cleanly', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      expect(() => {
        const { container } = render(<ToneAnalysis tone={undefined} />);
        expect(container).toBeDefined();
      }).not.toThrow();

      expect(() => {
        const { container } = render(<ToneAnalysis />);
        expect(container).toBeDefined();
      }).not.toThrow();
    });

    it('handles net_tone={null} (0 sentiment words in text) without NaN or crash', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const neutralNoSentimentTone: ToneResultPayload = {
        positive: 0,
        negative: 0,
        uncertainty: 0,
        words: 1500,
        net_tone: null,
        uncertainty_share: null,
      };

      const { container } = render(<ToneAnalysis tone={neutralNoSentimentTone} />);
      const text = container.textContent || '';

      // CRITICAL: MUST NOT output "NaN" or "undefined" to user
      expect(text).not.toContain('NaN');
      expect(text).not.toContain('undefined');
      expect(text).not.toContain('null');
    });
  });

  // =========================================================================
  // 5. Loading and Error States
  // =========================================================================
  describe('Loading and Error Handling', () => {
    it('renders loading state when loading={true}', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const { container } = render(<ToneAnalysis loading={true} />);
      expect(
        container.querySelector('[data-testid="tone-loading"]') ||
        container.querySelector('.animate-spin') ||
        container.textContent?.toLowerCase().includes('analyzing') ||
        container.textContent?.toLowerCase().includes('loading')
      ).toBeTruthy();
    });

    it('renders error message cleanly when error is provided', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const errorMsg = 'Failed to fetch Item 7 sentiment analysis';
      render(<ToneAnalysis error={errorMsg} />);

      expect(screen.getByText(new RegExp(errorMsg, 'i'))).toBeInTheDocument();
    });
  });

  // =========================================================================
  // 6. Formatting & Large Word Counts Adversarial Stress
  // =========================================================================
  describe('Formatting & Large Number Stress', () => {
    it('handles 10-decimal floating point precision without displaying raw float', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const recurringDecimalTone: ToneResultPayload = {
        positive: 10,
        negative: 5,
        uncertainty: 2,
        words: 1000,
        net_tone: 0.3333333333333333,
        uncertainty_share: 0.002,
      };

      const { container } = render(<ToneAnalysis tone={recurringDecimalTone} />);
      const text = container.textContent || '';

      // Should round to 2 decimals (+0.33 or 33.3%) rather than raw float
      expect(text).not.toContain('0.3333333333333333');
      expect(text.includes('0.33') || text.includes('33.3%') || text.includes('33%')).toBe(true);
    });

    it('formats very large word counts with standard commas or compact formatting', () => {
      const ToneAnalysis = getToneAnalysisComponent();

      const massiveDocumentTone: ToneResultPayload = {
        positive: 12500,
        negative: 4200,
        uncertainty: 1800,
        words: 450000,
        net_tone: 0.497,
        uncertainty_share: 0.004,
      };

      const { container } = render(<ToneAnalysis tone={massiveDocumentTone} />);
      const text = container.textContent || '';

      // Check that 450,000 or 450k is rendered cleanly
      expect(
        text.includes('450,000') || text.includes('450k') || text.includes('450000')
      ).toBe(true);
    });
  });
});
