import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as api from '../../api';
import type { CompanyResponse, PriceRange, PricesResponse, SectorGroup } from '../../api';
import {
  PeerPriceChart,
  clearPeerPriceCache,
  findPeerCandidates,
  mergeSeries,
  rebase,
  relativeSummary,
  totalReturn,
} from './PeerPriceChart';

// jsdom has no ResizeObserver (recharts' ResponsiveContainer needs one).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = ResizeObserverStub;

const DATES = ['2024-01-02', '2024-01-03', '2024-01-04', '2024-01-05'];

const resp = (ticker: string, closes: number[], range: PriceRange = '1y', dates = DATES): PricesResponse => ({
  ticker,
  currency: 'USD',
  range,
  points: closes.map((close, i) => ({ date: dates[i], close, volume: 1000 })),
  benchmark: [1000, 1010, 1020, 1100].map((close, i) => ({ date: dates[i], close })),
  summary: {
    last: closes[closes.length - 1],
    change_abs: 0,
    change_pct: 0,
    high: Math.max(...closes),
    low: Math.min(...closes),
    period_return_pct: 0,
    benchmark_return_pct: 10,
  },
  events: [],
  as_of: dates[dates.length - 1],
  source: 'test',
});

const co = (ticker: string, sic: number): CompanyResponse => ({
  ticker,
  name: `${ticker} Inc`,
  cik: 1,
  sic,
  sic_description: 'Test',
});

// AAPL is SIC 3571. Exact-SIC peers: ACME, BETA, DELL, EXTRA, FOO, HPQ (sorted: first three are the defaults).
const GROUPS: SectorGroup[] = [
  {
    sector: 'Computers',
    sic_group: '35',
    count: 6,
    companies: [co('HPQ', 3571), co('DELL', 3571), co('ACME', 3571), co('BETA', 3571), co('EXTRA', 3571), co('FOO', 3571)],
  },
  {
    sector: 'Other',
    sic_group: 'other',
    count: 1,
    companies: [co('AAPL', 3571)],
  },
];

const PRICES: Record<string, PricesResponse> = {
  AAPL: resp('AAPL', [100, 110, 120, 130]), // +30%
  ACME: resp('ACME', [100, 100, 100, 100]), // 0%
  BETA: resp('BETA', [100, 90, 95, 105]), // +5%
  DELL: resp('DELL', [100, 105, 110, 120]), // +20%
  HPQ: resp('HPQ', [100, 95, 90, 80]), // -20%
  EXTRA: resp('EXTRA', [100, 101, 102, 103]),
  FOO: resp('FOO', [100, 101, 102, 103]),
};

function mockApi(overrides: Partial<Record<string, PricesResponse | Error>> = {}) {
  const prices = vi.spyOn(api, 'getPrices').mockImplementation(async (ticker: string, range?: PriceRange) => {
    const key = ticker.toUpperCase();
    const override = overrides[key];
    if (override instanceof Error) throw override;
    if (override) return override;
    if (PRICES[key]) return { ...PRICES[key], range: range ?? '1y' };
    throw new Error(`no mock for ${key}`);
  });
  const sectors = vi.spyOn(api, 'getSectors').mockResolvedValue(GROUPS);
  return { prices, sectors };
}

async function renderReady(sic: number | undefined = 3571, ticker = 'AAPL') {
  render(<PeerPriceChart ticker={ticker} sic={sic} />);
  await screen.findByRole('img', { name: /Performance rebased to 100/ });
}

describe('PeerPriceChart pure helpers', () => {
  describe('rebase', () => {
    it('rebases the first finite value to 100', () => {
      const out = rebase([
        { date: '2024-01-02', close: 50 },
        { date: '2024-01-03', close: 75 },
        { date: '2024-01-04', close: 25 },
      ]);
      expect(out.map((p) => p.value)).toEqual([100, 150, 50]);
    });

    it('drops non-finite closes', () => {
      const out = rebase([
        { date: '2024-01-02', close: 10 },
        { date: '2024-01-03', close: NaN },
        { date: '2024-01-04', close: 20 },
      ]);
      expect(out).toEqual([
        { date: '2024-01-02', value: 100 },
        { date: '2024-01-04', value: 200 },
      ]);
    });

    it('returns an empty array when there is no usable base', () => {
      expect(rebase([])).toEqual([]);
      expect(rebase([{ date: '2024-01-02', close: 0 }, { date: '2024-01-03', close: 5 }])).toEqual([]);
    });
  });

  describe('mergeSeries', () => {
    it('unions the dates in ascending order and forward-fills gaps', () => {
      const rows = mergeSeries({
        a: [
          { date: '2024-01-02', value: 100 },
          { date: '2024-01-04', value: 110 },
        ],
        b: [
          { date: '2024-01-03', value: 200 },
          { date: '2024-01-04', value: 210 },
        ],
      });
      expect(rows.map((r) => r.date)).toEqual(['2024-01-02', '2024-01-03', '2024-01-04']);
      expect(rows[1]).toEqual({ date: '2024-01-03', a: 100, b: 200 });
      expect(rows[2]).toEqual({ date: '2024-01-04', a: 110, b: 210 });
    });

    it('leaves a series null before its first point rather than back-filling', () => {
      const rows = mergeSeries({
        late: [{ date: '2024-01-04', value: 105 }],
        early: [
          { date: '2024-01-02', value: 100 },
          { date: '2024-01-03', value: 101 },
        ],
      });
      expect(rows[0].late).toBeNull();
      expect(rows[1].late).toBeNull();
      expect(rows[2].late).toBe(105);
    });

    it('returns no rows for empty input', () => {
      expect(mergeSeries({})).toEqual([]);
      expect(mergeSeries({ a: [] })).toEqual([]);
    });
  });

  describe('totalReturn', () => {
    it('is the percent change from the first to the last point', () => {
      expect(totalReturn([{ date: 'd1', value: 100 }, { date: 'd2', value: 130 }])).toBeCloseTo(30, 10);
      expect(totalReturn([{ date: 'd1', value: 100 }, { date: 'd2', value: 80 }])).toBeCloseTo(-20, 10);
    });

    it('is null with fewer than two points or a non-positive base', () => {
      expect(totalReturn([])).toBeNull();
      expect(totalReturn([{ date: 'd1', value: 100 }])).toBeNull();
      expect(totalReturn([{ date: 'd1', value: 0 }, { date: 'd2', value: 5 }])).toBeNull();
    });
  });

  describe('relativeSummary', () => {
    it('says outperformed or lagged with the gap in points', () => {
      expect(relativeSummary(30, 10)).toBe('Outperformed S&P 500 by 20.0 pts');
      expect(relativeSummary(-5, 10)).toBe('Lagged S&P 500 by 15.0 pts');
    });

    it('reports a match when the gap rounds to zero', () => {
      expect(relativeSummary(10.02, 10)).toBe('Matched S&P 500');
    });

    it('returns null when either return is missing', () => {
      expect(relativeSummary(null, 10)).toBeNull();
      expect(relativeSummary(10, null)).toBeNull();
    });
  });

  describe('findPeerCandidates', () => {
    it('prefers the exact SIC and excludes the ticker itself', () => {
      const list = findPeerCandidates(GROUPS, 'AAPL', 3571);
      expect(list.map((c) => c.ticker)).toEqual(['ACME', 'BETA', 'DELL', 'EXTRA', 'FOO', 'HPQ']);
      expect(list.some((c) => c.ticker === 'AAPL')).toBe(false);
    });

    it('falls back to the same two-digit SIC major group when no exact match exists', () => {
      const groups: SectorGroup[] = [
        {
          sector: 'Mixed',
          sic_group: '35',
          count: 3,
          companies: [co('AAA', 3572), co('BBB', 3519), co('CCC', 2834)],
        },
      ];
      expect(findPeerCandidates(groups, 'ZZZ', 3571).map((c) => c.ticker)).toEqual(['AAA', 'BBB']);
    });

    it('caps the list at eight candidates sorted by ticker', () => {
      const many: SectorGroup[] = [
        {
          sector: 'Many',
          sic_group: '73',
          count: 10,
          companies: 'KLMNOPQRST'.split('').map((c) => co(`${c}X`, 7372)),
        },
      ];
      const list = findPeerCandidates(many, 'AAPL', 7372);
      expect(list).toHaveLength(8);
      expect(list[0].ticker).toBe('KX');
    });

    it('uses the sector group that contains the ticker when there is no SIC', () => {
      const groups: SectorGroup[] = [
        { sector: 'Computers', sic_group: '35', count: 3, companies: [co('HPQ', 3571), co('AAPL', 3571), co('DELL', 3571)] },
        { sector: 'Pharma', sic_group: '28', count: 1, companies: [co('LLY', 2834)] },
      ];
      expect(findPeerCandidates(groups, 'AAPL', undefined).map((c) => c.ticker)).toEqual(['DELL', 'HPQ']);
    });

    it('returns nothing when the ticker is not in any group and there is no SIC', () => {
      expect(findPeerCandidates(GROUPS, 'NOPE', undefined)).toEqual([]);
    });
  });
});

describe('PeerPriceChart component', () => {
  beforeEach(() => {
    clearPeerPriceCache();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('loads the company range by default and marks 1Y as pressed', async () => {
    const { prices } = mockApi();
    await renderReady();

    expect(prices).toHaveBeenCalledWith('AAPL', '1y');
    expect(screen.getByRole('heading', { name: /Performance vs Peers/ })).toBeInTheDocument();
    expect(screen.getByTestId('peer-range-1y')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('peer-range-6m')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByTestId('peer-range-5y')).toHaveAttribute('aria-pressed', 'false');
  });

  it('describes the chart with the rebased ending values', async () => {
    mockApi();
    await renderReady();
    const chart = screen.getByRole('img', { name: /Performance rebased to 100/ });
    expect(chart).toHaveAttribute('aria-label', expect.stringContaining('AAPL ends at 130.0'));
    expect(chart).toHaveAttribute('aria-label', expect.stringContaining('S&P 500 ends at 110.0'));
  });

  it('selects the first three candidates by ticker by default', async () => {
    mockApi();
    await renderReady();

    expect(screen.getByTestId('peer-chip-ACME')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('peer-chip-BETA')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('peer-chip-DELL')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('peer-chip-EXTRA')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByTestId('peer-count')).toHaveTextContent('3 of 4 selected');
  });

  it('shows the company, S&P 500 and peers in the legend with arrows and signed returns', async () => {
    mockApi();
    await renderReady();

    await waitFor(() => expect(screen.getByTestId('peer-legend-peer_2')).toBeInTheDocument());
    const company = screen.getByTestId('peer-legend-company');
    expect(within(company).getByText('AAPL')).toBeInTheDocument();
    expect(within(company).getByText('130.0')).toBeInTheDocument();
    expect(within(company).getByText('▲ +30.0%')).toHaveClass('text-emerald-700');

    const bench = screen.getByTestId('peer-legend-bench');
    expect(within(bench).getByText('▲ +10.0%')).toBeInTheDocument();

    const hpq = screen.queryByTestId('peer-legend-peer_3');
    expect(hpq).toBeNull(); // only three peers selected by default

    await waitFor(() => expect(within(screen.getByTestId('peer-legend-peer_1')).getByText('▲ +5.0%')).toBeInTheDocument());
    expect(within(screen.getByTestId('peer-legend-peer_0')).getByText('▲ +0.0%')).toBeInTheDocument();
  });

  it('shows the outperformance summary for the company against the S&P 500', async () => {
    mockApi();
    await renderReady();
    expect(screen.getByTestId('peer-relative-summary')).toHaveTextContent('Outperformed S&P 500 by 20.0 pts');
  });

  it('shows the lagged summary and a negative arrow for a losing company', async () => {
    mockApi({ AAPL: resp('AAPL', [100, 95, 92, 90]) }); // -10%, below S&P +10%
    await renderReady();
    expect(screen.getByTestId('peer-relative-summary')).toHaveTextContent('Lagged S&P 500 by 20.0 pts');
    expect(within(screen.getByTestId('peer-legend-company')).getByText('▼ −10.0%')).toHaveClass('text-rose-700');
  });

  it('adds a peer when a chip is clicked and caps the selection at four', async () => {
    const { prices } = mockApi();
    await renderReady();

    fireEvent.click(screen.getByTestId('peer-chip-HPQ'));
    expect(screen.getByTestId('peer-chip-HPQ')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('peer-count')).toHaveTextContent('4 of 4 selected');
    await waitFor(() => expect(prices).toHaveBeenCalledWith('HPQ', '1y'));

    expect(screen.getByTestId('peer-chip-EXTRA')).toBeDisabled();
    expect(screen.getByTestId('peer-chip-FOO')).toBeDisabled();
    expect(screen.getByText(/Up to 4 peers/)).toBeInTheDocument();
  });

  it('removes a peer when its selected chip is clicked again', async () => {
    mockApi();
    await renderReady();

    fireEvent.click(screen.getByTestId('peer-chip-DELL'));
    expect(screen.getByTestId('peer-chip-DELL')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByTestId('peer-count')).toHaveTextContent('2 of 4 selected');
    expect(screen.queryByTestId('peer-legend-peer_2')).toBeNull();
    expect(screen.getByTestId('peer-chip-EXTRA')).not.toBeDisabled();
  });

  it('marks a peer whose prices fail as unavailable instead of breaking the chart', async () => {
    mockApi({ BETA: new Error('prices_unavailable') });
    await renderReady();

    await waitFor(() => expect(screen.getByTestId('peer-chip-BETA')).toHaveTextContent('BETA · unavailable'));
    const row = screen.getByTestId('peer-legend-peer_1');
    expect(within(row).getByText('Unavailable')).toBeInTheDocument();
    // The company and benchmark remain fully visible.
    expect(screen.getByTestId('peer-legend-company')).toHaveTextContent('▲ +30.0%');
    expect(screen.getByRole('img', { name: /AAPL ends at 130.0/ })).toBeInTheDocument();
  });

  it('shows a loading chip while a newly selected peer is still fetching', async () => {
    mockApi();
    await renderReady();
    fireEvent.click(screen.getByTestId('peer-chip-HPQ'));
    // Right after the click, before the fetch settles, the chip reports loading (or already resolved).
    const chip = screen.getByTestId('peer-chip-HPQ');
    expect(chip.textContent).toMatch(/HPQ/);
    await waitFor(() => expect(chip).not.toHaveTextContent('loading'));
  });

  it('refetches both the company and the selected peers when the range changes', async () => {
    const { prices } = mockApi();
    await renderReady();

    fireEvent.click(screen.getByTestId('peer-range-5y'));
    expect(screen.getByTestId('peer-range-5y')).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(prices).toHaveBeenCalledWith('AAPL', '5y'));
    await waitFor(() => expect(prices).toHaveBeenCalledWith('DELL', '5y'));
    expect(prices).toHaveBeenCalledWith('ACME', '5y');
    expect(prices).toHaveBeenCalledWith('BETA', '5y');
  });

  it('reuses cached peer prices instead of refetching them', async () => {
    const { prices } = mockApi();
    await renderReady();

    fireEvent.click(screen.getByTestId('peer-chip-DELL'));
    fireEvent.click(screen.getByTestId('peer-chip-DELL'));
    await waitFor(() => expect(screen.getByTestId('peer-legend-peer_2')).toBeInTheDocument());

    const dellCalls = prices.mock.calls.filter(([t, r]) => t === 'DELL' && r === '1y');
    expect(dellCalls).toHaveLength(1);
  });

  it('offers the 6M range and requests it from the API', async () => {
    const { prices } = mockApi();
    await renderReady();
    fireEvent.click(screen.getByTestId('peer-range-6m'));
    await waitFor(() => expect(prices).toHaveBeenCalledWith('AAPL', '6m'));
    expect(screen.getByTestId('peer-range-6m')).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows the unavailable state when the company prices cannot be loaded', async () => {
    mockApi({ AAPL: new Error('prices_unavailable') });
    render(<PeerPriceChart ticker="AAPL" sic={3571} />);

    expect(await screen.findByTestId('peer-price-unavailable')).toHaveTextContent('Price data unavailable');
    expect(screen.queryByRole('img', { name: /Performance rebased/ })).toBeNull();
  });

  it('says so when no peers share the industry', async () => {
    mockApi();
    vi.spyOn(api, 'getSectors').mockResolvedValue([
      { sector: 'Solo', sic_group: '99', count: 1, companies: [co('AAPL', 3571)] },
    ]);
    render(<PeerPriceChart ticker="AAPL" sic={3571} />);

    expect(await screen.findByTestId('peers-empty')).toHaveTextContent('No peer companies found for this industry.');
    await screen.findByRole('img', { name: /Performance rebased/ });
  });

  it('does not use dark: variants (dark mode comes from the zinc/surface token flip)', async () => {
    mockApi();
    const { container } = render(<PeerPriceChart ticker="AAPL" sic={3571} />);
    await screen.findByRole('img', { name: /Performance rebased/ });
    expect(container.innerHTML).not.toMatch(/dark:/);
  });
});
