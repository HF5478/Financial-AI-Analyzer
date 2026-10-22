import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { ToneAnalysis } from './ToneAnalysis';
import { ToneResult } from '../api';

describe('ToneAnalysis Component', () => {
  it('renders loading state when loading=true', () => {
    render(<ToneAnalysis loading={true} />);
    expect(screen.getByTestId('tone-loading')).toBeInTheDocument();
    expect(screen.getByText(/Analyzing 10-K narrative sentiment/i)).toBeInTheDocument();
  });

  it('renders error state when error is provided', () => {
    render(<ToneAnalysis error="Failed to fetch 10-K sections" />);
    expect(screen.getByTestId('tone-error')).toBeInTheDocument();
    expect(screen.getByText('Failed to load narrative tone analysis')).toBeInTheDocument();
    expect(screen.getByText('Failed to fetch 10-K sections')).toBeInTheDocument();
  });

  it('renders empty state when tone is null', () => {
    render(<ToneAnalysis tone={null} fy={2024} />);
    expect(screen.getByTestId('tone-empty')).toBeInTheDocument();
    expect(screen.getByText('No Tone Data Available')).toBeInTheDocument();
  });

  it('renders positive tone result with score badge, word counts, and distribution bars', () => {
    const mockTone: ToneResult = {
      positive: 45,
      negative: 15,
      uncertainty: 20,
      words: 2500,
      net_tone: 0.50,
      uncertainty_share: 0.008,
    };

    render(<ToneAnalysis tone={mockTone} fy={2024} />);

    expect(screen.getByTestId('tone-analysis')).toBeInTheDocument();
    expect(screen.getByText(/Loughran–McDonald 10-K Narrative Tone/i)).toBeInTheDocument();
    expect(screen.getByText('FY 2024')).toBeInTheDocument();

    // Badge
    expect(screen.getByText(/Positive Tone \(\+0.50\)/i)).toBeInTheDocument();

    // Word counts
    expect(screen.getByText('2,500')).toBeInTheDocument(); // total words
    expect(screen.getByText('45')).toBeInTheDocument(); // positive
    expect(screen.getByText('15')).toBeInTheDocument(); // negative
    expect(screen.getByText('20')).toBeInTheDocument(); // uncertainty
    expect(screen.getByText('0.8%')).toBeInTheDocument(); // uncertainty share

    // Sentiment distribution
    expect(screen.getByText(/80 classified financial terms/i)).toBeInTheDocument();
    expect(screen.getByText('56.3%')).toBeInTheDocument(); // 45 / 80
    expect(screen.getByText('18.8%')).toBeInTheDocument(); // 15 / 80
    expect(screen.getByText('25.0%')).toBeInTheDocument(); // 20 / 80

    // Invariant note
    expect(screen.getByText(/D13 Accounting Safeguard/i)).toBeInTheDocument();
  });

  it('renders negative tone badge correctly', () => {
    const mockTone: ToneResult = {
      positive: 10,
      negative: 40,
      uncertainty: 15,
      words: 1800,
      net_tone: -0.60,
      uncertainty_share: 0.0083,
    };

    render(<ToneAnalysis tone={mockTone} fy={2024} />);
    expect(screen.getByText(/Negative Tone \(-0.60\)/i)).toBeInTheDocument();
  });

  it('renders neutral / balanced tone badge correctly', () => {
    const mockTone: ToneResult = {
      positive: 20,
      negative: 20,
      uncertainty: 10,
      words: 1500,
      net_tone: 0.0,
      uncertainty_share: 0.0067,
    };

    render(<ToneAnalysis tone={mockTone} fy={2024} />);
    expect(screen.getByText(/Balanced Tone \(\+0.00\)/i)).toBeInTheDocument();
  });

  it('renders no tone words badge when net_tone is null', () => {
    const mockTone: ToneResult = {
      positive: 0,
      negative: 0,
      uncertainty: 5,
      words: 500,
      net_tone: null,
      uncertainty_share: 0.01,
    };

    render(<ToneAnalysis tone={mockTone} fy={2024} />);
    expect(screen.getByText(/Neutral \/ No Tone Words/i)).toBeInTheDocument();
  });
});
