import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import * as api from '../api';
import type { FullReportResponse } from '../api';
import { ReportView, parseReport, splitCitations, findCitationContexts } from './ReportView';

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


describe('ReportView saved report', () => {
  it('shows an already-saved report on open without generating', async () => {
    const saved = vi.spyOn(api, 'getSavedReport').mockResolvedValue(sampleReport({ cached: true }));
    const gen = vi.spyOn(api, 'generateFullReport');
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    expect(await screen.findByText('Cached')).toBeInTheDocument();
    expect(screen.getByText('Citations')).toBeInTheDocument();
    expect(saved).toHaveBeenCalledWith('AAPL', { fy: 2024, backend: 'local', judge: false });
    expect(gen).not.toHaveBeenCalled();
  });

  it('falls back to the empty state when nothing is saved', async () => {
    vi.spyOn(api, 'getSavedReport').mockResolvedValue(null);
    render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
    expect(await screen.findByText(/No report yet/)).toBeInTheDocument();
  });
});

const RF1_TEXT = [
  'Supplier concentration',
  'We depend on a small number of suppliers for key components.',
  'Loss of a supplier could halt production.',
].join('\n');

const CITED_MARKDOWN = `## Risk Outlook
Supply concentration is a major exposure [RF1][MD3]. Demand is steady.
- Foreign exchange swings add volatility [MD1].
Unknown reference [XX9] stays as text.

## Liquidity
Cash stayed high [MD1].`;

const CITED_EXCERPTS = [
  { id: 'RF1', item: '1A', text: RF1_TEXT },
  { id: 'MD3', item: '7', text: 'Services mix.' },
  { id: 'MD1', item: '7', text: 'Liquidity remained strong across the year with cash on hand.' },
  { id: 'MD9', item: '7', text: 'Capital returns were steady across the year.' },
];

function citedReport(): FullReportResponse {
  return sampleReport({ markdown: CITED_MARKDOWN, mentions: [], sections: [], excerpts: CITED_EXCERPTS });
}

/** Generates the cited report with both API calls mocked, so no request leaves the test. */
async function renderCitedReport(report: FullReportResponse = citedReport()) {
  vi.spyOn(api, 'getSavedReport').mockResolvedValue(null);
  vi.spyOn(api, 'generateFullReport').mockResolvedValue(report);
  render(<ReportView ticker="AAPL" fy={2024} backend="local" judge={false} />);
  fireEvent.click(screen.getByRole('button', { name: /Generate full report/i }));
  await screen.findByRole('button', { name: /Regenerate/i });
}

/** Inline chip inside one report section (section 0 is "Risk Outlook", section 1 is "Liquidity"). */
function inlineChip(id: string, label: string, sectionIndex = 0): HTMLElement {
  const section = document.getElementById(`report-sec-${sectionIndex}`);
  if (!section) throw new Error(`section ${sectionIndex} not rendered`);
  return within(section).getByRole('button', { name: `Open citation ${id}: ${label}` });
}

const ITEM_1A = 'Item 1A — Risk Factors';
const ITEM_7 = 'Item 7 — MD&A';

describe('splitCitations', () => {
  it('splits known markers into citation segments around plain text', () => {
    expect(splitCitations('Risk [RF1] is high.', ['RF1'])).toEqual([
      { kind: 'text', text: 'Risk ' },
      { kind: 'citation', id: 'RF1' },
      { kind: 'text', text: ' is high.' },
    ]);
  });

  it('keeps adjacent markers such as [MD3][MD1] as separate citation segments', () => {
    expect(splitCitations('Mix [MD3][MD1].', ['MD3', 'MD1'])).toEqual([
      { kind: 'text', text: 'Mix ' },
      { kind: 'citation', id: 'MD3' },
      { kind: 'citation', id: 'MD1' },
      { kind: 'text', text: '.' },
    ]);
  });

  it('leaves unknown ids and numeric brackets as plain text', () => {
    expect(splitCitations('See [XX9] and [1].', ['RF1'])).toEqual([{ kind: 'text', text: 'See [XX9] and [1].' }]);
  });

  it('returns no segments for empty text', () => {
    expect(splitCitations('', ['RF1'])).toEqual([]);
  });
});

describe('findCitationContexts', () => {
  const MD = `Intro cites [RF1].

## Executive Summary
Revenue was strong [MD3][MD1]. Supply risk grew [RF1].
- Concentration risk is high [RF1].

## Risks
The U.S. market cites [RF1]. Next point.
Supply risk grew [RF1].`;

  it('returns each citing sentence with its section, in document order', () => {
    expect(findCitationContexts(MD, 'RF1')).toEqual([
      { section: 'Opening text', sentence: 'Intro cites [RF1].' },
      { section: 'Executive Summary', sentence: 'Supply risk grew [RF1].' },
      { section: 'Executive Summary', sentence: 'Concentration risk is high [RF1].' },
      { section: 'Risks', sentence: 'The U.S. market cites [RF1].' },
      { section: 'Risks', sentence: 'Supply risk grew [RF1].' },
    ]);
  });

  it('matches sentences that carry adjacent markers', () => {
    expect(findCitationContexts(MD, 'MD3')).toEqual([
      { section: 'Executive Summary', sentence: 'Revenue was strong [MD3][MD1].' },
    ]);
  });

  it('reports a repeated identical sentence once per section', () => {
    expect(findCitationContexts('Same [RF1]. Same [RF1].', 'RF1')).toEqual([
      { section: 'Opening text', sentence: 'Same [RF1].' },
    ]);
  });

  it('returns an empty list when the id is never cited', () => {
    expect(findCitationContexts('Nothing here.', 'RF1')).toEqual([]);
  });
});

describe('ReportView citations', () => {
  it('turns known markers into chips and leaves unknown ids as plain text', async () => {
    await renderCitedReport();
    expect(inlineChip('RF1', ITEM_1A)).toBeInTheDocument();
    expect(inlineChip('MD3', ITEM_7)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /XX9/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Unknown reference \[XX9\] stays as text\./)).toBeInTheDocument();
  });

  it('renders adjacent markers as separate chips', async () => {
    await renderCitedReport();
    const section = document.getElementById('report-sec-0') as HTMLElement;
    expect(within(section).getAllByRole('button', { name: /^Open citation (RF1|MD3):/ })).toHaveLength(2);
  });

  it('keeps figure highlighting working alongside citation chips', async () => {
    const md = `## Summary\nRevenue reached $383.3 billion [RF1] in FY2024.`;
    const at = md.indexOf('$383.3');
    const report = sampleReport({
      markdown: md,
      sections: [],
      excerpts: [{ id: 'RF1', item: '1A', text: RF1_TEXT }],
      mentions: [
        {
          text: '$383.3 billion',
          start: at,
          end: at + '$383.3 billion'.length,
          value: 383.3,
          unit: 'USD',
          decimals: 1,
          status: 'verified',
          entry_id: 'revenue.FY2024',
        },
      ],
    });
    await renderCitedReport(report);
    const verified = document.querySelector('[data-status="verified"]');
    expect(verified?.textContent).toBe('$383.3 billion');
    expect(inlineChip('RF1', ITEM_1A)).toBeInTheDocument();
  });

  it('clicking an inline chip opens the popup with the passage and the citing sentence', async () => {
    await renderCitedReport();
    fireEvent.click(inlineChip('RF1', ITEM_1A));

    const dialog = await screen.findByRole('dialog', { name: ITEM_1A });
    expect(within(dialog).getByRole('region', { name: 'Passage text' })).toHaveTextContent(
      'We depend on a small number of suppliers for key components.',
    );
    expect(dialog).toHaveTextContent('Supply concentration is a major exposure [RF1][MD3].');
    expect(dialog).toHaveTextContent('Form 10-K · AAPL · FY2024');
  });

  it('clicking a Citations row opens the same popup', async () => {
    await renderCitedReport();
    const list = screen.getByRole('list', { name: 'Cited passages' });
    fireEvent.click(within(list).getByRole('button', { name: `Open citation MD1: ${ITEM_7}` }));

    const dialog = await screen.findByRole('dialog', { name: ITEM_7 });
    expect(dialog).toHaveTextContent('Liquidity remained strong across the year with cash on hand.');
  });

  it('Escape closes the popup and returns focus to the chip that opened it', async () => {
    await renderCitedReport();
    const chip = inlineChip('RF1', ITEM_1A);
    chip.focus();
    fireEvent.click(chip);
    await screen.findByRole('dialog');

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(chip).toHaveFocus();
  });

  it('next and previous move through citations in report order, with n of N', async () => {
    await renderCitedReport();
    fireEvent.click(inlineChip('RF1', ITEM_1A));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('1 of 4')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Previous citation' })).toBeDisabled();

    fireEvent.click(within(dialog).getByRole('button', { name: 'Next citation' }));
    expect(within(dialog).getByText('2 of 4')).toBeInTheDocument();
    expect(dialog).toHaveTextContent('Services mix.');

    fireEvent.keyDown(document, { key: 'ArrowRight' });
    expect(within(dialog).getByText('3 of 4')).toBeInTheDocument();
    expect(dialog).toHaveTextContent('Liquidity remained strong');

    fireEvent.keyDown(document, { key: 'ArrowRight' });
    expect(within(dialog).getByText('4 of 4')).toBeInTheDocument();
    expect(dialog).toHaveTextContent('Capital returns were steady across the year.');
    expect(within(dialog).getByText('No sentence in the report cites this passage.')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Next citation' })).toBeDisabled();

    fireEvent.keyDown(document, { key: 'ArrowLeft' });
    expect(within(dialog).getByText('3 of 4')).toBeInTheDocument();
  });

  it('shows the heading-only note for a short excerpt', async () => {
    await renderCitedReport();
    fireEvent.click(inlineChip('RF1', ITEM_1A));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Next citation' }));
    expect(within(dialog).getByText('This passage is a heading only.')).toBeInTheDocument();
  });

  it('copy passage in the popup writes the full passage text', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    await renderCitedReport();
    fireEvent.click(inlineChip('RF1', ITEM_1A));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Copy passage' }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(RF1_TEXT));
  });
});
