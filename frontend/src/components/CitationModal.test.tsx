import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { CitationModal, citationItemTitle, splitPassage, tidyPassageBody, type CitationContext } from './CitationModal';

const RISK_TEXT = [
  'Supplier concentration',
  'We depend on a small number of suppliers for key components.',
  'Loss of a supplier could halt production.',
].join('\n');

const CITED_IN: CitationContext[] = [
  { section: 'Executive Summary', sentence: 'Supply concentration is a major exposure [RF1][MD3].' },
];

type Props = Parameters<typeof CitationModal>[0];

function renderModal(overrides: Partial<Props> = {}) {
  const props: Props = {
    open: true,
    onClose: vi.fn(),
    excerpt: { id: 'RF1', item: '1A', text: RISK_TEXT },
    ticker: 'AAPL',
    fy: 2024,
    citedIn: CITED_IN,
    onNavigate: vi.fn(),
    position: { index: 1, total: 3 },
    ...overrides,
  };
  const utils = render(<CitationModal {...props} />);
  return { ...utils, props };
}

afterEach(() => {
  vi.restoreAllMocks();
  document.body.style.overflow = '';
});

describe('citationItemTitle', () => {
  it('maps known 10-K items and falls back for others', () => {
    expect(citationItemTitle('1A')).toBe('Item 1A — Risk Factors');
    expect(citationItemTitle('7')).toBe('Item 7 — MD&A');
    expect(citationItemTitle('9B')).toBe('Item 9B');
  });
});

describe('splitPassage', () => {
  it('treats a short first line of a multi-line passage as a heading', () => {
    expect(splitPassage(RISK_TEXT)).toEqual({
      heading: 'Supplier concentration',
      body: 'We depend on a small number of suppliers for key components.\nLoss of a supplier could halt production.',
    });
  });

  it('has no heading for a single-line passage', () => {
    expect(splitPassage('Cash reserves were strong.')).toEqual({ heading: null, body: 'Cash reserves were strong.' });
  });
});

describe('CitationModal', () => {
  it('renders nothing when closed', () => {
    renderModal({ open: false });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows the id, filing context, item label and the full passage', () => {
    renderModal();
    const dialog = screen.getByRole('dialog', { name: 'Item 1A — Risk Factors' });
    expect(within(dialog).getByText('RF1')).toBeInTheDocument();
    expect(within(dialog).getByText('Form 10-K · AAPL · FY2024')).toBeInTheDocument();
    const region = within(dialog).getByRole('region', { name: 'Passage text' });
    expect(region).toHaveTextContent('We depend on a small number of suppliers for key components.');
    expect(region).toHaveTextContent('Loss of a supplier could halt production.');
  });

  it('styles the short first line as a semi-bold heading and preserves line breaks', () => {
    renderModal();
    const heading = screen.getByText('Supplier concentration');
    expect(heading).toHaveClass('font-semibold');
    const quote = screen.getByRole('region', { name: 'Passage text' }).querySelector('blockquote');
    expect(quote).toHaveClass('whitespace-pre-line');
  });

  it('shows the report sentence that cites the passage with the marker highlighted', () => {
    renderModal();
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('Executive Summary')).toBeInTheDocument();
    expect(dialog).toHaveTextContent('Supply concentration is a major exposure [RF1][MD3].');
    const chips = within(dialog).getAllByText('[RF1]');
    expect(chips[0]).toHaveAttribute('translate', 'no');
  });

  it('shows a muted note when there is no citing sentence', () => {
    renderModal({ citedIn: [] });
    expect(screen.getByText('No sentence in the report cites this passage.')).toBeInTheDocument();
  });

  it('shows the heading-only note for passages under eight words', () => {
    renderModal({ excerpt: { id: 'MD2', item: '7', text: 'Liquidity and capital resources' } });
    expect(screen.getByText('This passage is a heading only.')).toBeInTheDocument();
  });

  it('does not show the heading-only note for a full passage', () => {
    renderModal();
    expect(screen.queryByText('This passage is a heading only.')).not.toBeInTheDocument();
  });

  it('shows the n of N position', () => {
    renderModal();
    expect(screen.getByText('2 of 3')).toBeInTheDocument();
  });

  it('closes on Escape', () => {
    const { props } = renderModal();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(props.onClose).toHaveBeenCalledTimes(1);
  });

  it('closes on a backdrop click but not on a click inside the panel', () => {
    const { props } = renderModal();
    fireEvent.click(screen.getByRole('dialog'));
    expect(props.onClose).not.toHaveBeenCalled();
    const backdrop = screen.getByRole('dialog').parentElement as HTMLElement;
    fireEvent.mouseDown(backdrop);
    fireEvent.click(backdrop);
    expect(props.onClose).toHaveBeenCalledTimes(1);
  });

  it('closes from the close button', () => {
    const { props } = renderModal();
    fireEvent.click(screen.getByRole('button', { name: 'Close citation' }));
    expect(props.onClose).toHaveBeenCalledTimes(1);
  });

  it('moves to the next and previous citation with the buttons', () => {
    const { props } = renderModal();
    fireEvent.click(screen.getByRole('button', { name: 'Next citation' }));
    expect(props.onNavigate).toHaveBeenLastCalledWith(1);
    fireEvent.click(screen.getByRole('button', { name: 'Previous citation' }));
    expect(props.onNavigate).toHaveBeenLastCalledWith(-1);
  });

  it('moves with the ArrowLeft and ArrowRight keys', () => {
    const { props } = renderModal();
    fireEvent.keyDown(document, { key: 'ArrowRight' });
    expect(props.onNavigate).toHaveBeenLastCalledWith(1);
    fireEvent.keyDown(document, { key: 'ArrowLeft' });
    expect(props.onNavigate).toHaveBeenLastCalledWith(-1);
  });

  it('disables navigation past either end of the list', () => {
    const { props, rerender } = renderModal({ position: { index: 0, total: 2 } });
    expect(screen.getByRole('button', { name: 'Previous citation' })).toBeDisabled();
    fireEvent.keyDown(document, { key: 'ArrowLeft' });
    expect(props.onNavigate).not.toHaveBeenCalled();

    rerender(<CitationModal {...props} position={{ index: 1, total: 2 }} />);
    expect(screen.getByRole('button', { name: 'Next citation' })).toBeDisabled();
    fireEvent.keyDown(document, { key: 'ArrowRight' });
    expect(props.onNavigate).not.toHaveBeenCalled();
  });

  it('hides the navigation controls when no navigation is provided', () => {
    renderModal({ onNavigate: undefined, position: undefined });
    expect(screen.queryByRole('button', { name: 'Next citation' })).not.toBeInTheDocument();
  });

  it('copies the full passage text to the clipboard', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    renderModal();
    fireEvent.click(screen.getByRole('button', { name: 'Copy passage' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Copied' })).toBeInTheDocument());
    expect(writeText).toHaveBeenCalledWith(RISK_TEXT);
  });

  it('shows a graceful message when the clipboard is unavailable', async () => {
    const writeText = vi.fn().mockRejectedValue(new Error('denied'));
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    renderModal();
    fireEvent.click(screen.getByRole('button', { name: 'Copy passage' }));
    expect(await screen.findByText(/Could not copy here/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Copy passage' })).toBeInTheDocument();
  });

  it('locks body scroll while open and restores it on close', () => {
    const { rerender, props } = renderModal();
    expect(document.body.style.overflow).toBe('hidden');
    rerender(<CitationModal {...props} open={false} />);
    expect(document.body.style.overflow).toBe('');
  });

  it('wraps focus with Tab inside the dialog', () => {
    renderModal();
    const close = screen.getByRole('button', { name: 'Close citation' });
    const next = screen.getByRole('button', { name: 'Next citation' });
    next.focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(close).toHaveFocus();
  });
});


describe('tidyPassageBody', () => {
  it('flows one-cell-per-line tables into a paragraph and tidies currency', () => {
    const table = ['Revenue', '$', '120,810', '$', '106,820', '13', '%', 'Cost', 'of', 'revenue'].join('\n');
    expect(tidyPassageBody(table)).toBe('Revenue $120,810 $106,820 13% Cost of revenue');
  });

  it('leaves normal prose paragraphs untouched', () => {
    const prose = 'We depend on a small number of suppliers for key components and loss of one could halt production.\nSecond paragraph line here with many words in it so it is prose.';
    expect(tidyPassageBody(prose)).toBe(prose);
  });
});
