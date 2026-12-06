import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import * as api from '../api';
import type { FullReportResponse } from '../api';
import { ReportView, parseReport } from './ReportView';

const MARKDOWN = `## Executive Summary
Revenue reached $383.3 billion in FY2024.

## Profitability & Margins
Gross margin was 46.2%.
- Revenue grew 2.0% year over year.

## Liquidity & Working Capital
Cash reserves reached $999.9 billion.

## Bottom Line
Balanced outlook.`;

function sampleReport(overrides: Partial<FullReportResponse> = {}): FullReportResponse {
  const gm = MARKDOWN.indexOf('46.2%');
  const yoy = MARKDOWN.indexOf('2.0%');
  const cash = MARKDOWN.indexOf('$999.9 billion');
  return {
    ticker: 'AAPL',
    fy: 2024,
    markdown: MARKDOWN,
    sections: [
      { id: 'summary', title: 'Executive Summary', numbers_cited: 1, verified: 1, unverified: [] },
      { id: 'profitability', title: 'Profitability & Margins', numbers_cited: 2, verified: 2, unverified: [] },
      { id: 'liquidity', title: 'Liquidity & Working Capital', numbers_cited: 1, verified: 0, unverified: ['$999.9 billion'] },
      { id: 'bottom_line', title: 'Bottom Line', numbers_cited: 0, verified: 0, unverified: [] },
    ],
    totals: {
      numbers_cited: 5,
      verified: 4,
      unverified: 1,
      unverified_mentions: ['$999.9 billion'],
      verified_pct: 80,
      unsupported_rate: 0.2,
      word_count: 42,
      sections_expected: 12,
      sections_found: 4,
      missing_sections: ['overview'],
      judged: false,
      verdict_counts: null,
    },
    model: 'spark-x2.5-4b',
    latency_ms: 3200,
    generated_at: '2026-12-06T10:00:00+00:00',
    cached: false,
    mentions: [
      { text: '$383.3 billion', start: MARKDOWN.indexOf('$383.3'), end: MARKDOWN.indexOf('$383.3') + '$383.3 billion'.length, value: 383.3, unit: 'USD', decimals: 1, status: 'verified', entry_id: 'revenue.FY2024' },
      { text: '46.2%', start: gm, end: gm + 5, value: 46.2, unit: 'pct', decimals: 1, status: 'verified', entry_id: 'gross_margin.FY2024' },
      { text: '2.0%', start: yoy, end: yoy + 4, value: 2.0, unit: 'pct', decimals: 1, status: 'verified', entry_id: 'revenue.yoy_pct.FY2024' },
      { text: '$999.9 billion', start: cash, end: cash + '$999.9 billion'.length, value: 999.9, unit: 'USD', decimals: 1, status: 'unverified', entry_id: null },
    ],
    excerpts: [{ id: 'RF1', item: '1A', text: 'Supply chain concentration remains a material risk.' }],
    verdicts: null,
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('parseReport', () => {
  it('groups blocks under level-2 headings with absolute offsets', () => {
    const groups = parseReport(MARKDOWN);
    expect(groups.map((g) => g.title)).toEqual([
      'Executive Summary',
      'Profitability & Margins',
      'Liquidity & Working Capital',
      'Bottom Line',
    ]);
    expect(groups.map((g) => g.index)).toEqual([0, 1, 2, 3]);
    const profit = groups[1];
    expect(profit.blocks.map((b) => b.kind)).toEqual(['paragraph', 'list']);
    const para = profit.blocks[0];
    if (para.kind !== 'paragraph') throw new Error('expected paragraph');
    expect(MARKDOWN.slice(para.span.start, para.span.end)).toBe('Gross margin was 46.2%.');
  });
});

describe('ReportView', () => {
  it('starts with a single generate button and no per-section cards', () => {
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    expect(screen.getByRole('button', { name: /Generate full report/i })).toBeInTheDocument();
    expect(screen.queryByText('Profitability & Margins')).not.toBeInTheDocument();
    expect(screen.getByText(/Educational analysis generated with AI assistance/i)).toBeInTheDocument();
  });

  it('shows progress while generating, then renders one document with totals', async () => {
    let resolve!: (r: FullReportResponse) => void;
    const spy = vi.spyOn(api, 'generateFullReport').mockImplementation(
      () => new Promise<FullReportResponse>((r) => (resolve = r))
    );

    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));

    expect(screen.getByRole('status')).toHaveTextContent(/Collecting ledger facts/i);
    expect(spy).toHaveBeenCalledWith('AAPL', { fy: 2024, backend: 'local', judge: false, refresh: false });

    resolve(sampleReport());

    await waitFor(() => expect(screen.getByRole('button', { name: /Regenerate/i })).toBeInTheDocument());
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    expect(screen.getByText('80.0%')).toBeInTheDocument();
    expect(screen.getByText('spark-x2.5-4b')).toBeInTheDocument();
    expect(screen.getByText('3.2s')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Regenerate/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Copy markdown/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Download .md/i })).toBeInTheDocument();
  });

  it('highlights verified and unverified figures with VerifiedText', async () => {
    vi.spyOn(api, 'generateFullReport').mockResolvedValue(sampleReport());
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));

    await waitFor(() => expect(document.querySelector('[data-status="unverified"]')).not.toBeNull());
    const unverified = document.querySelectorAll('[data-status="unverified"]');
    const verified = document.querySelectorAll('[data-status="verified"]');
    expect(Array.from(unverified).map((n) => n.textContent)).toEqual(['$999.9 billion']);
    expect(Array.from(verified).map((n) => n.textContent)).toEqual(['$383.3 billion', '46.2%', '2.0%']);
  });

  it('builds a sticky table of contents linking to each ## heading', async () => {
    vi.spyOn(api, 'generateFullReport').mockResolvedValue(sampleReport());
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));

    const toc = await screen.findByRole('navigation', { name: /Report contents/i });
    const links = within(toc).getAllByRole('link');
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '#report-sec-0',
      '#report-sec-1',
      '#report-sec-2',
      '#report-sec-3',
    ]);
    expect(links.map((a) => a.textContent)).toEqual([
      'Executive Summary',
      'Profitability & Margins',
      'Liquidity & Working Capital',
      'Bottom Line',
    ]);
  });

  it('shows per-heading verification badges and missing-topic warning', async () => {
    vi.spyOn(api, 'generateFullReport').mockResolvedValue(sampleReport());
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));

    await waitFor(() => expect(screen.getByText('2/2 figures verified')).toBeInTheDocument());
    expect(screen.getByText('0/1 figures verified')).toBeInTheDocument();
    expect(screen.getByText(/left out 1 topic/i)).toBeInTheDocument();
  });

  it('renders citations and cached source label', async () => {
    vi.spyOn(api, 'generateFullReport').mockResolvedValue(sampleReport({ cached: true }));
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));

    await waitFor(() => expect(screen.getByText('Citations')).toBeInTheDocument());
    expect(screen.getByText('RF1')).toBeInTheDocument();
    expect(screen.getByText('Item 1A (Risk Factors)')).toBeInTheDocument();
    expect(screen.getByText('Cached')).toBeInTheDocument();
  });

  it('regenerate passes refresh: true', async () => {
    const spy = vi.spyOn(api, 'generateFullReport').mockResolvedValue(sampleReport());
    render(<ReportView ticker="AAPL" fy={2024} backend="openrouter" judge={true} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));
    await waitFor(() => expect(screen.getByRole('button', { name: /Regenerate/i })).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /Regenerate/i }));
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    expect(spy).toHaveBeenLastCalledWith('AAPL', { fy: 2024, backend: 'openrouter', judge: true, refresh: true });
  });

  it('shows an error alert when generation fails', async () => {
    vi.spyOn(api, 'generateFullReport').mockRejectedValue(new Error('API Error (503): Backend \'local\' unavailable'));
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/503/);
    expect(screen.getByRole('button', { name: /Generate full report/i })).toBeInTheDocument();
  });

  it('copies markdown to the clipboard', async () => {
    vi.spyOn(api, 'generateFullReport').mockResolvedValue(sampleReport());
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });

    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));
    const copy = await screen.findByRole('button', { name: /Copy markdown/i });
    fireEvent.click(copy);

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(MARKDOWN));
  });
});

describe('statForTitle', () => {
  it('matches section stats by title, not position', async () => {
    const { statForTitle } = await import('./ReportView');
    const stats = [
      { id: 'summary', title: 'Executive Summary', numbers_cited: 1, verified: 1, unverified: [] },
      { id: 'profitability', title: 'Profitability & Margins', numbers_cited: 4, verified: 3, unverified: ['9%'] },
    ] as any;
    expect(statForTitle(stats, 'Profitability and Margins')?.id).toBe('profitability');
    expect(statForTitle(stats, 'executive summary')?.id).toBe('summary');
    expect(statForTitle(stats, 'Extra heading the model invented')).toBeUndefined();
  });
});
