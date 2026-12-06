import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as api from '../api';
import type { CompanyResponse, SectorGroup } from '../api';
import { SectorMap } from './SectorMap';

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
  companies: [
    co('ADBE', 'Adobe Inc.'),
    co('CRM', 'Salesforce Inc.'),
    co('MSFT', 'Microsoft Corp'),
  ],
};

const CHEMICALS: SectorGroup = {
  sector: 'Chemicals & Pharma',
  sic_group: '28',
  count: 2,
  companies: [co('LLY', 'Eli Lilly and Co', 2834, 'Pharmaceutical Preparations'), co('DOW', 'Dow Inc', 2821, 'Plastic Materials')],
};

const OTHER: SectorGroup = {
  sector: 'Other',
  sic_group: 'other',
  count: 1,
  companies: [co('ZZZ', 'Zed Holdings', 1311, 'Crude Petroleum')],
};

const GROUPS: SectorGroup[] = [SOFTWARE, CHEMICALS, OTHER];

function mockSectors(value: SectorGroup[] | Error) {
  const spy = vi.spyOn(api, 'getSectors');
  if (value instanceof Error) spy.mockRejectedValue(value);
  else spy.mockResolvedValue(value);
  return spy;
}

async function renderReady(onSelectCompany = vi.fn()) {
  render(<SectorMap onSelectCompany={onSelectCompany} />);
  await screen.findByTestId('sector-tile-73');
  return onSelectCompany;
}

describe('SectorMap', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('shows a loading skeleton with its heading while sectors are pending', () => {
    vi.spyOn(api, 'getSectors').mockReturnValue(new Promise(() => {}));
    render(<SectorMap onSelectCompany={vi.fn()} />);

    expect(screen.getByRole('heading', { name: 'Explore by sector' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Loading sectors…');
    expect(screen.queryAllByRole('button')).toHaveLength(0);
  });

  it('fetches sectors exactly once', async () => {
    const spy = mockSectors(GROUPS);
    const { rerender } = render(<SectorMap onSelectCompany={vi.fn()} />);
    await screen.findByTestId('sector-tile-73');
    rerender(<SectorMap onSelectCompany={vi.fn()} />);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it('renders one keyboard-accessible button per sector with a count label', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const tiles = screen.getAllByRole('button').filter((b) => b.dataset.testid?.startsWith('sector-tile-'));
    expect(tiles).toHaveLength(GROUPS.length);
    expect(tiles[0].tagName).toBe('BUTTON');
    expect(tiles[0]).toHaveAttribute('type', 'button');
    expect(screen.getByRole('button', { name: 'Business Services & Software: 3 companies' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Other: 1 company' })).toBeInTheDocument();
    expect(screen.getByText(/6 companies across 3 sectors/)).toBeInTheDocument();
  });

  it('sizes tiles by company count (larger groups get larger areas)', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const area = (testId: string) => {
      const wrapper = screen.getByTestId(testId).parentElement!.parentElement as HTMLElement;
      return parseFloat(wrapper.style.width) * parseFloat(wrapper.style.height);
    };
    expect(area('sector-tile-73')).toBeGreaterThan(area('sector-tile-28'));
    expect(area('sector-tile-28')).toBeGreaterThan(area('sector-tile-other'));
  });

  it('opens an inline panel listing the sector companies when a tile is clicked', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const tile = screen.getByTestId('sector-tile-73');
    expect(tile).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(tile);

    expect(tile).toHaveAttribute('aria-expanded', 'true');
    const panel = screen.getByTestId('sector-panel');
    expect(within(panel).getByRole('heading', { name: 'Business Services & Software' })).toBeInTheDocument();
    expect(within(panel).getByText(/3 companies · SIC major group 73/)).toBeInTheDocument();
    for (const c of SOFTWARE.companies) {
      expect(within(panel).getByText(c.ticker)).toBeInTheDocument();
      expect(within(panel).getByText(c.name)).toBeInTheDocument();
    }
    // Focus moves into the panel so keyboard users land on its content.
    expect(panel).toHaveFocus();
  });

  it('calls onSelectCompany with the exact company when a chip is clicked', async () => {
    mockSectors(GROUPS);
    const onSelect = await renderReady();

    fireEvent.click(screen.getByTestId('sector-tile-73'));
    const panel = screen.getByTestId('sector-panel');
    fireEvent.click(within(panel).getByRole('button', { name: /MSFT/ }));

    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect).toHaveBeenCalledWith(SOFTWARE.companies[2]);
  });

  it('switches the panel when a different tile is clicked', async () => {
    mockSectors(GROUPS);
    await renderReady();

    fireEvent.click(screen.getByTestId('sector-tile-73'));
    fireEvent.click(screen.getByTestId('sector-tile-28'));

    expect(screen.getByTestId('sector-tile-73')).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByTestId('sector-tile-28')).toHaveAttribute('aria-expanded', 'true');
    const panel = screen.getByTestId('sector-panel');
    expect(within(panel).getByText('LLY')).toBeInTheDocument();
    expect(within(panel).queryByText('MSFT')).toBeNull();
  });

  it('closes the panel when the same tile is clicked again', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const tile = screen.getByTestId('sector-tile-73');
    fireEvent.click(tile);
    fireEvent.click(tile);
    expect(screen.queryByTestId('sector-panel')).toBeNull();
    expect(tile).toHaveAttribute('aria-expanded', 'false');
  });

  it('closes via the close button and returns focus to the opening tile', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const tile = screen.getByTestId('sector-tile-73');
    fireEvent.click(tile);
    fireEvent.click(screen.getByRole('button', { name: 'Close sector panel' }));

    expect(screen.queryByTestId('sector-panel')).toBeNull();
    expect(tile).toHaveFocus();
  });

  it('closes on Escape and returns focus to the opening tile', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const tile = screen.getByTestId('sector-tile-28');
    fireEvent.click(tile);
    expect(screen.getByTestId('sector-panel')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByTestId('sector-panel')).toBeNull();
    expect(tile).toHaveFocus();
  });

  it('ignores keys other than Escape while the panel is open', async () => {
    mockSectors(GROUPS);
    await renderReady();

    fireEvent.click(screen.getByTestId('sector-tile-73'));
    fireEvent.keyDown(window, { key: 'Enter' });
    expect(screen.getByTestId('sector-panel')).toBeInTheDocument();
  });

  it('hides the whole section quietly when the request fails', async () => {
    mockSectors(new Error('API Error (500): boom'));
    const { container } = render(<SectorMap onSelectCompany={vi.fn()} />);

    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
    expect(screen.queryByText('Explore by sector')).toBeNull();
    expect(container).toBeEmptyDOMElement();
  });

  it('renders nothing when the coverage list is empty', async () => {
    mockSectors([]);
    const { container } = render(<SectorMap onSelectCompany={vi.fn()} />);
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
    expect(container).toBeEmptyDOMElement();
  });

  it('staggers the entrance animation and disables it under reduced motion', async () => {
    mockSectors(GROUPS);
    await renderReady();

    const first = screen.getByTestId('sector-tile-73').parentElement!.parentElement as HTMLElement;
    const second = screen.getByTestId('sector-tile-28').parentElement!.parentElement as HTMLElement;
    expect(first).toHaveClass('animate-scale-in', 'motion-reduce:animate-none');
    expect(first.style.animationDelay).toBe('0ms');
    expect(second.style.animationDelay).toBe('40ms');
  });

  it('dims other tiles on hover and drifts tiles gently', async () => {
    mockSectors(GROUPS);
    await renderReady();
    const outer = (id: string) => screen.getByTestId(id).parentElement!.parentElement as HTMLElement;
    expect(screen.getByTestId('sector-tile-73').parentElement).toHaveClass('animate-tile-drift');
    fireEvent.mouseEnter(screen.getByTestId('sector-tile-73'));
    expect(outer('sector-tile-28')).toHaveClass('opacity-50');
    expect(outer('sector-tile-73')).not.toHaveClass('opacity-50');
    fireEvent.mouseLeave(screen.getByTestId('sector-map'));
    expect(outer('sector-tile-28')).not.toHaveClass('opacity-50');
  });

  it('does not use dark: variants (dark mode comes from the zinc/surface token flip)', async () => {
    mockSectors(GROUPS);
    const { container } = render(<SectorMap onSelectCompany={vi.fn()} />);
    await screen.findByTestId('sector-tile-73');
    fireEvent.click(screen.getByTestId('sector-tile-73'));

    expect(container.innerHTML).not.toMatch(/dark:/);
  });
});
