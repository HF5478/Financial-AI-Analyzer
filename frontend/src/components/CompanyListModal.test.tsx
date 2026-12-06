import { render, screen, fireEvent, within, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { useState } from 'react';
import * as api from '../api';
import type { CompanyResponse, SectorGroup } from '../api';
import { CompanyListModal, __resetCompanyListCacheForTests } from './CompanyListModal';

const co = (ticker: string, name: string, sic = 7372, desc = 'Services-Prepackaged Software'): CompanyResponse => ({
  ticker,
  name,
  cik: 1000 + ticker.length,
  sic,
  sic_description: desc,
});

const SOFTWARE: SectorGroup = {
  sector: 'Business Services & Software',
  sic_group: '73',
  count: 3,
  companies: [co('MSFT', 'Microsoft Corp'), co('CRM', 'Salesforce Inc.'), co('ADBE', 'Adobe Inc.')],
};

const CHEMICALS: SectorGroup = {
  sector: 'Chemicals & Pharma',
  sic_group: '28',
  count: 2,
  companies: [co('LLY', 'Eli Lilly and Co', 2834, 'Pharmaceutical Preparations'), co('DOW', 'Dow Inc', 2821, 'Plastic Materials')],
};

// MSFT appears again in a small group. The list must show it once.
const OTHER: SectorGroup = {
  sector: 'Other',
  sic_group: 'other',
  count: 2,
  companies: [co('ZZZ', 'Zed Holdings', 1311, 'Crude Petroleum'), co('MSFT', 'Microsoft Corp')],
};

const GROUPS: SectorGroup[] = [SOFTWARE, CHEMICALS, OTHER];

/** Six unique tickers, sorted: ADBE, CRM, DOW, LLY, MSFT, ZZZ. */
const SORTED_TICKERS = ['ADBE', 'CRM', 'DOW', 'LLY', 'MSFT', 'ZZZ'];

function mockSectors(value: SectorGroup[] | Error) {
  const spy = vi.spyOn(api, 'getSectors');
  if (value instanceof Error) spy.mockRejectedValue(value);
  else spy.mockResolvedValue(value);
  return spy;
}

const rowButtons = () => {
  const list = screen.getByRole('list', { name: 'Covered companies' });
  return within(list).getAllByRole('button');
};

const renderOpen = (props: Partial<Parameters<typeof CompanyListModal>[0]> = {}) => {
  const onClose = vi.fn();
  const onSelectCompany = vi.fn();
  render(<CompanyListModal open onClose={onClose} onSelectCompany={onSelectCompany} {...props} />);
  return { onClose, onSelectCompany };
};

/** Open the dialog and wait for the list to arrive. */
async function renderReady(props: Partial<Parameters<typeof CompanyListModal>[0]> = {}) {
  const handlers = renderOpen(props);
  await screen.findByRole('list', { name: 'Covered companies' });
  return handlers;
}

describe('CompanyListModal', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    __resetCompanyListCacheForTests();
    document.body.style.overflow = '';
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.style.overflow = '';
  });

  it('opens as a labelled modal dialog with the search input focused', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const dialog = screen.getByRole('dialog', { name: 'All companies' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog).toHaveClass('motion-reduce:animate-none', 'animate-scale-in');
    expect(screen.getByRole('searchbox')).toHaveFocus();
    expect(screen.getByText('6 covered companies')).toBeInTheDocument();
  });

  it('renders the portal into document.body', async () => {
    mockSectors(GROUPS);
    const { container } = render(<CompanyListModal open onClose={vi.fn()} onSelectCompany={vi.fn()} />);
    await screen.findByRole('list', { name: 'Covered companies' });

    expect(container).toBeEmptyDOMElement();
    expect(document.body).toContainElement(screen.getByRole('dialog'));
  });

  it('lists every covered company once, sorted by ticker, with name and SIC description', async () => {
    const spy = mockSectors(GROUPS);
    await renderReady();

    expect(spy).toHaveBeenCalledTimes(1);
    const rows = rowButtons();
    expect(rows.map((r) => r.querySelector('[translate="no"]')?.textContent)).toEqual(SORTED_TICKERS);
    expect(within(rows[0]).getByText('Adobe Inc.')).toBeInTheDocument();
    expect(within(rows[0]).getAllByText('Services-Prepackaged Software').length).toBeGreaterThan(0);
  });

  it('filters live by ticker or name, case-insensitively, and shows an empty state', async () => {
    mockSectors(GROUPS);
    await renderReady();
    const input = screen.getByRole('searchbox');

    fireEvent.change(input, { target: { value: 'lilly' } });
    expect(rowButtons()).toHaveLength(1);
    expect(screen.getByText('LLY')).toBeInTheDocument();
    expect(screen.getByText('Showing 1 of 6')).toBeInTheDocument();

    fireEvent.change(input, { target: { value: 'zzz' } });
    expect(rowButtons()).toHaveLength(1);
    expect(screen.getByText('ZZZ')).toBeInTheDocument();

    fireEvent.change(input, { target: { value: '  MSF ' } });
    expect(screen.getByText('MSFT')).toBeInTheDocument();

    fireEvent.change(input, { target: { value: 'no such company' } });
    expect(screen.getByText(/No companies match/)).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Covered companies' })).toBeNull();
  });

  it('selects a company on click, passes it to onSelectCompany, and closes', async () => {
    mockSectors(GROUPS);
    const { onClose, onSelectCompany } = await renderReady();

    fireEvent.click(screen.getByRole('button', { name: /LLY/ }));

    expect(onSelectCompany).toHaveBeenCalledTimes(1);
    expect(onSelectCompany).toHaveBeenCalledWith(CHEMICALS.companies[0]);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('moves into the list with ArrowDown and selects the focused row with Enter', async () => {
    mockSectors(GROUPS);
    const user = userEvent.setup();
    const { onSelectCompany, onClose } = await renderReady();

    await user.keyboard('{ArrowDown}');
    expect(rowButtons()[0]).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(rowButtons()[1]).toHaveFocus();
    await user.keyboard('{ArrowUp}{ArrowUp}');
    expect(screen.getByRole('searchbox')).toHaveFocus();

    await user.keyboard('{ArrowDown}{Enter}');
    expect(onSelectCompany).toHaveBeenCalledWith(expect.objectContaining({ ticker: 'ADBE' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes on Escape', async () => {
    mockSectors(GROUPS);
    const { onClose } = await renderReady();

    fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes on a backdrop click but not on a click inside the panel', async () => {
    mockSectors(GROUPS);
    const { onClose } = await renderReady();

    const dialog = screen.getByRole('dialog');
    fireEvent.mouseDown(dialog);
    fireEvent.click(dialog);
    expect(onClose).not.toHaveBeenCalled();

    const backdrop = dialog.parentElement as HTMLElement;
    fireEvent.mouseDown(backdrop);
    fireEvent.click(backdrop);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes from the header close button', async () => {
    mockSectors(GROUPS);
    const { onClose } = await renderReady();

    fireEvent.click(screen.getByRole('button', { name: 'Close company list' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('wraps Tab and Shift+Tab inside the dialog', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const close = screen.getByRole('button', { name: 'Close company list' });
    const rows = rowButtons();
    const lastRow = rows[rows.length - 1];

    lastRow.focus();
    fireEvent.keyDown(lastRow, { key: 'Tab' });
    expect(close).toHaveFocus();

    fireEvent.keyDown(close, { key: 'Tab', shiftKey: true });
    expect(lastRow).toHaveFocus();
  });

  it('locks body scroll while open and restores it on close', async () => {
    mockSectors(GROUPS);
    document.body.style.overflow = 'auto';
    const onClose = vi.fn();
    const { rerender } = render(<CompanyListModal open onClose={onClose} onSelectCompany={vi.fn()} />);
    await screen.findByRole('list', { name: 'Covered companies' });
    expect(document.body.style.overflow).toBe('hidden');

    rerender(<CompanyListModal open={false} onClose={onClose} onSelectCompany={vi.fn()} />);
    expect(document.body.style.overflow).toBe('auto');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('returns focus to the element that opened it', async () => {
    mockSectors(GROUPS);
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            Open list
          </button>
          <CompanyListModal open={open} onClose={() => setOpen(false)} onSelectCompany={vi.fn()} />
        </>
      );
    }
    render(<Harness />);

    const trigger = screen.getByRole('button', { name: 'Open list' });
    act(() => trigger.focus());
    fireEvent.click(trigger);
    await screen.findByRole('list', { name: 'Covered companies' });

    fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it('reuses the cached list on reopen without fetching again', async () => {
    const spy = mockSectors(GROUPS);
    const { rerender } = render(<CompanyListModal open onClose={vi.fn()} onSelectCompany={vi.fn()} />);
    await screen.findByRole('list', { name: 'Covered companies' });

    rerender(<CompanyListModal open={false} onClose={vi.fn()} onSelectCompany={vi.fn()} />);
    rerender(<CompanyListModal open onClose={vi.fn()} onSelectCompany={vi.fn()} />);

    expect(screen.getByRole('list', { name: 'Covered companies' })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it('shows a loading skeleton while the list is pending', () => {
    vi.spyOn(api, 'getSectors').mockReturnValue(new Promise(() => {}));
    render(<CompanyListModal open onClose={vi.fn()} onSelectCompany={vi.fn()} />);

    expect(screen.getByText('Loading companies…')).toBeInTheDocument();
    expect(screen.queryByRole('list')).toBeNull();
  });

  it('shows a friendly error with a Retry that recovers', async () => {
    const spy = vi
      .spyOn(api, 'getSectors')
      .mockRejectedValueOnce(new Error('API Error (500): boom'))
      .mockResolvedValueOnce(GROUPS);
    render(<CompanyListModal open onClose={vi.fn()} onSelectCompany={vi.fn()} />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Couldn’t load the company list.');

    fireEvent.click(within(alert).getByRole('button', { name: 'Retry' }));
    await screen.findByRole('list', { name: 'Covered companies' });
    expect(spy).toHaveBeenCalledTimes(2);
    expect(rowButtons()).toHaveLength(SORTED_TICKERS.length);
  });

  it('renders rows in chunks of 60 and loads the next chunk on demand', async () => {
    const many: SectorGroup = {
      sector: 'Big',
      sic_group: '35',
      count: 130,
      companies: Array.from({ length: 130 }, (_, i) =>
        co(`C${String(i).padStart(3, '0')}`, `Company ${i}`, 3571, 'Electronic Computers'),
      ),
    };
    mockSectors([many]);
    await renderReady();

    expect(rowButtons()).toHaveLength(60);
    fireEvent.click(screen.getByRole('button', { name: 'Show 60 more' }));
    expect(rowButtons()).toHaveLength(120);
    fireEvent.click(screen.getByRole('button', { name: 'Show 10 more' }));
    expect(rowButtons()).toHaveLength(130);
    expect(screen.queryByRole('button', { name: /Show \d+ more/ })).toBeNull();
  });

  it('uses zinc/surface tokens for the panel chrome (no dark: overrides) and a non-zinc backdrop', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const dialog = screen.getByRole('dialog');
    // zinc-950 flips to near-white in dark mode, so the backdrop must not use a zinc shade.
    expect(dialog.parentElement?.className).toContain('bg-black/60');
    expect(dialog.className).toContain('bg-surface');
    expect(dialog.className).not.toMatch(/dark:/);
    expect(screen.getByRole('searchbox').className).not.toMatch(/dark:/);
  });
});
