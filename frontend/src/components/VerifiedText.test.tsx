import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { VerifiedText } from './VerifiedText';
import { MentionResponse } from '../api';

describe('VerifiedText Component', () => {
  it('VerifiedText wraps verified spans with data-status="verified"', () => {
    const text = 'Apple reported FY2023 revenue of $383.29B in annual filings.';
    const mentions: MentionResponse[] = [
      {
        text: '$383.29B',
        start: 33,
        end: 41,
        value: 383.29,
        unit: 'USD',
        decimals: 2,
        status: 'verified',
        entry_id: 'AAPL:2023:revenue',
      },
    ];

    render(<VerifiedText text={text} mentions={mentions} />);

    const verifiedSpan = screen.getByText('$383.29B');
    expect(verifiedSpan).toBeInTheDocument();
    expect(verifiedSpan).toHaveAttribute('data-status', 'verified');
    expect(verifiedSpan).toHaveAttribute('title', 'AAPL:2023:revenue');
    expect(verifiedSpan.className).toContain('bg-emerald-100');
  });

  it('unverified spans get data-status="unverified" and a tooltip "Not found in computed data"', () => {
    const text = 'The company claimed operating profit grew by 42.5% this quarter.';
    const mentions: MentionResponse[] = [
      {
        text: '42.5%',
        start: 45,
        end: 50,
        value: 42.5,
        unit: 'pct',
        decimals: 1,
        status: 'unverified',
        entry_id: null,
      },
    ];

    render(<VerifiedText text={text} mentions={mentions} />);

    const unverifiedSpan = screen.getByText('42.5%');
    expect(unverifiedSpan).toBeInTheDocument();
    expect(unverifiedSpan).toHaveAttribute('data-status', 'unverified');
    expect(unverifiedSpan).toHaveAttribute('title', 'Not found in computed data');
    expect(unverifiedSpan.className).toContain('bg-amber-100');
  });

  it('ignored spans are plain text', () => {
    const text = 'Operating metrics for fiscal year 2024 were highlighted.';
    const mentions: MentionResponse[] = [
      {
        text: '2024',
        start: 34,
        end: 38,
        value: 2024,
        unit: 'year',
        decimals: 0,
        status: 'ignored',
        entry_id: null,
      },
    ];

    const { container } = render(<VerifiedText text={text} mentions={mentions} />);

    expect(container.querySelector('[data-status]')).toBeNull();
    expect(screen.getByText(/Operating metrics for fiscal year 2024 were highlighted\./)).toBeInTheDocument();
  });

  it('renders multiple mentions in a paragraph with surrounding text', () => {
    const text = 'Revenue was $100M with a margin of 25.5% in 2023.';
    const mentions: MentionResponse[] = [
      {
        text: '$100M',
        start: 12,
        end: 17,
        value: 100,
        unit: 'USD',
        decimals: 0,
        status: 'verified',
        entry_id: 'REV_2023',
      },
      {
        text: '25.5%',
        start: 35,
        end: 40,
        value: 25.5,
        unit: 'pct',
        decimals: 1,
        status: 'unverified',
        entry_id: null,
      },
      {
        text: '2023',
        start: 44,
        end: 48,
        value: 2023,
        unit: 'year',
        decimals: 0,
        status: 'ignored',
        entry_id: null,
      },
    ];

    const { container } = render(<VerifiedText text={text} mentions={mentions} />);

    const verified = container.querySelector('[data-status="verified"]');
    expect(verified).toHaveTextContent('$100M');
    expect(verified).toHaveAttribute('title', 'REV_2023');

    const unverified = container.querySelector('[data-status="unverified"]');
    expect(unverified).toHaveTextContent('25.5%');
    expect(unverified).toHaveAttribute('title', 'Not found in computed data');

    expect(screen.getByText(/Revenue was/)).toBeInTheDocument();
    expect(screen.getByText(/with a margin of/)).toBeInTheDocument();
    expect(screen.getByText(/in 2023\./)).toBeInTheDocument();
  });

  it('safely handles out-of-order and overlapping mentions', () => {
    const text = 'Net income reached $50M while cash flow was $60M.';
    const mentions: MentionResponse[] = [
      // Out of order: mention 2 comes first in array
      {
        text: '$60M',
        start: 44,
        end: 48,
        value: 60,
        unit: 'USD',
        decimals: 0,
        status: 'verified',
        entry_id: 'CF_2023',
      },
      // First in text
      {
        text: '$50M',
        start: 19,
        end: 24,
        value: 50,
        unit: 'USD',
        decimals: 0,
        status: 'verified',
        entry_id: 'NI_2023',
      },
      // Overlapping with first (start 20, end 26): should be skipped
      {
        text: '50M wh',
        start: 20,
        end: 26,
        value: 50,
        unit: 'USD',
        decimals: 0,
        status: 'unverified',
        entry_id: null,
      },
    ];

    const { container } = render(<VerifiedText text={text} mentions={mentions} />);

    const verified = container.querySelectorAll('[data-status="verified"]');
    expect(verified.length).toBe(2);
    expect(verified[0]).toHaveTextContent('$50M');
    expect(verified[1]).toHaveTextContent('$60M');

    // Overlapping mention should have been safely ignored
    expect(container.querySelector('[data-status="unverified"]')).toBeNull();
  });

  it('safely handles bounds clamping and empty/undefined inputs', () => {
    const text = 'Simple text';
    const mentions: MentionResponse[] = [
      {
        text: 'invalid',
        start: -5,
        end: 200,
        value: 0,
        unit: 'USD',
        decimals: 0,
        status: 'verified',
        entry_id: 'CLAMPED',
      },
    ];

    const { container } = render(<VerifiedText text={text} mentions={mentions} />);
    const verified = container.querySelector('[data-status="verified"]');
    expect(verified).toHaveTextContent('Simple text');

    // Empty text renders safely
    const { container: emptyContainer } = render(<VerifiedText text="" />);
    expect(emptyContainer.firstChild).toBeInTheDocument();

    // Undefined mentions renders plain text safely
    render(<VerifiedText text="Plain text without mentions" />);
    expect(screen.getByText('Plain text without mentions')).toBeInTheDocument();
  });
});
