import { render, screen, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import * as api from '../../api';
import type { PriceEvent, PricesResponse } from '../../api';
import { PriceEarningsOverlay, REACTION_HORIZON_DAYS, filingReactions } from './PriceEarningsOverlay';

// jsdom has no ResizeObserver (recharts' ResponsiveContainer needs one).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = ResizeObserverStub;

/** Consecutive calendar dates starting 2024-01-01 (UTC). Trading-day logic is index-based, so this is enough. */
const dayAt = (i: number): string => {
  const d = new Date(Date.UTC(2024, 0, 1 + i));
  return d.toISOString().slice(0, 10);
};
const dates = (n: number): string[] => Array.from({ length: n }, (_, i) => dayAt(i));

const pointsFrom = (closes: number[], ds: string[] = dates(closes.length)) =>
  closes.map((close, i) => ({ date: ds[i], close, volume: 1000 }));

describe('filingReactions', () => {
  it('uses the close on the filing date as base and the close 5 trading days later as end', () => {
    const ds = dates(12);
    const closes = ds.map((_, i) => 100 + i); // 100..111
    const out = filingReactions(pointsFrom(closes, ds), [{ date: ds[2], label: '10-K filed' }]);

    expect(out).toHaveLength(1);
    expect(out[0].status).toBe('ok');
    expect(out[0].baseDate).toBe(ds[2]); // close 102
    expect(out[0].endDate).toBe(ds[2 + REACTION_HORIZON_DAYS]); // close 107
    expect(out[0].changePct).toBeCloseTo((107 / 102 - 1) * 100, 10);
    expect(out[0].at).toBe(ds[2]);
  });

  it('uses the close just before a non-trading filing date (weekend) as base', () => {
    const ds = ['2024-01-05', '2024-01-08', '2024-01-09', '2024-01-10', '2024-01-11', '2024-01-12', '2024-01-15'];
    const closes = [100, 101, 102, 103, 104, 105, 110];
    // 2024-01-06 is a Saturday: base = Friday 2024-01-05 (100), end = 5 trading days later = 2024-01-12 (105).
    const [r] = filingReactions(pointsFrom(closes, ds), [{ date: '2024-01-06', label: '10-K filed' }]);
    expect(r.baseDate).toBe('2024-01-05');
    expect(r.endDate).toBe('2024-01-12');
    expect(r.changePct).toBeCloseTo(5, 10);
    // The marker snaps forward to the first charted day on or after the filing.
    expect(r.at).toBe('2024-01-08');
  });

  it('returns n/a (no_horizon) for a filing on the last day of the series', () => {
    const ds = dates(10);
    const out = filingReactions(pointsFrom(ds.map(() => 100), ds), [{ date: ds[9], label: 'Fiscal year end' }]);
    expect(out[0].status).toBe('no_horizon');
    expect(out[0].changePct).toBeNull();
    expect(out[0].endDate).toBeNull();
  });

  it('returns n/a when fewer than five trading days follow the base', () => {
    const ds = dates(10);
    const out = filingReactions(pointsFrom(ds.map(() => 100), ds), [
      { date: ds[5], label: 'a' }, // only 4 days after
      { date: ds[4], label: 'b' }, // exactly 5 days after: measurable
    ]);
    // Results are in date order, so 'b' (ds[4]) comes first.
    const a = out.find((r) => r.label === 'a');
    const b = out.find((r) => r.label === 'b');
    expect(a?.status).toBe('no_horizon');
    expect(a?.changePct).toBeNull();
    expect(b?.status).toBe('ok');
  });

  it('returns n/a (no_base) for a filing before the first price', () => {
    const ds = dates(10);
    const out = filingReactions(pointsFrom(ds.map(() => 100), ds), [{ date: '2023-06-01', label: 'early' }]);
    expect(out[0].status).toBe('no_base');
    expect(out[0].changePct).toBeNull();
    expect(out[0].baseDate).toBeNull();
    expect(out[0].at).toBe(ds[0]);
  });

  it('returns n/a with no marker for a filing dated after the last price', () => {
    const ds = dates(10);
    const out = filingReactions(pointsFrom(ds.map(() => 100), ds), [{ date: '2030-01-01', label: 'future' }]);
    expect(out[0].status).toBe('no_horizon');
    expect(out[0].at).toBeNull();
    expect(out[0].changePct).toBeNull();
  });

  it('marks the best and worst measurable reactions', () => {
    const ds = dates(20);
    const closes = ds.map(() => 100);
    closes[5] = 110; // +10% from day 0
    closes[8] = 90; // -10% from day 3
    closes[11] = 105; // +5% from day 6
    const events: PriceEvent[] = [0, 3, 6, 9].map((i) => ({ date: ds[i], label: `e${i}` }));
    const out = filingReactions(pointsFrom(closes, ds), events);

    expect(out.map((r) => r.changePct)).toEqual([expect.closeTo(10, 10), expect.closeTo(-10, 10), expect.closeTo(5, 10), 0]);
    expect(out[0].isBest).toBe(true);
    expect(out[1].isWorst).toBe(true);
    expect(out.filter((r) => r.isBest)).toHaveLength(1);
    expect(out.filter((r) => r.isWorst)).toHaveLength(1);
  });

  it('marks nothing when every measurable reaction is identical', () => {
    const ds = dates(12);
    const out = filingReactions(pointsFrom(ds.map(() => 100), ds), [
      { date: ds[0], label: 'a' },
      { date: ds[1], label: 'b' },
    ]);
    expect(out.every((r) => !r.isBest && !r.isWorst)).toBe(true);
  });

  it('marks nothing when only one reaction can be measured', () => {
    const ds = dates(8);
    const out = filingReactions(pointsFrom(ds.map((_, i) => 100 + i), ds), [
      { date: ds[0], label: 'a' }, // ok
      { date: ds[7], label: 'b' }, // n/a
    ]);
    expect(out[0].status).toBe('ok');
    expect(out[0].isBest).toBe(false);
    expect(out[0].isWorst).toBe(false);
  });

  it('numbers reactions in date order regardless of input order', () => {
    const ds = dates(12);
    const out = filingReactions(pointsFrom(ds.map(() => 100), ds), [
      { date: ds[4], label: 'late' },
      { date: ds[1], label: 'early' },
    ]);
    expect(out.map((r) => [r.index, r.label])).toEqual([
      [0, 'early'],
      [1, 'late'],
    ]);
  });

  it('ignores non-finite closes when picking the base and end', () => {
    const ds = dates(8);
    const points = [
      { date: ds[0], close: 100 },
      { date: ds[1], close: NaN },
      ...pointsFrom([100, 100, 100, 100, 100, 120, 120, 120], ds).slice(2),
    ];
    const [r] = filingReactions(points, [{ date: ds[0], label: 'x' }]);
    // NaN is skipped, so the 5th trading day after the base is ds[6] (ds[1] does not count).
    expect(r.status).toBe('ok');
    expect(r.endDate).toBe(ds[6]);
    expect(r.changePct).toBeCloseTo(20, 10);
  });

  it('returns an empty list when there are no events', () => {
    expect(filingReactions(pointsFrom([1, 2, 3]), [])).toEqual([]);
  });
});

describe('PriceEarningsOverlay component', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** 20 trading days. Filings on day 0 (+10%), day 3 (-10%) and the last day (n/a). */
  const payload = (): PricesResponse => {
    const ds = dates(20);
    const closes = ds.map(() => 100);
    closes[5] = 110;
    closes[8] = 90;
    return {
      ticker: 'AAPL',
      currency: 'USD',
      range: '5y',
      points: pointsFrom(closes, ds),
      benchmark: [],
      summary: {
        last: 100,
        change_abs: 0,
        change_pct: 0,
        high: 110,
        low: 90,
        period_return_pct: 0,
        benchmark_return_pct: null,
      },
      events: [
        { date: ds[0], label: '10-K filed' },
        { date: ds[3], label: 'Fiscal year end' },
        { date: ds[19], label: '10-K filed' },
      ],
      as_of: ds[19],
      source: 'test',
    };
  };

  it('requests five years of prices and shows one reaction card per filing', async () => {
    const spy = vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    render(<PriceEarningsOverlay ticker="aapl" />);

    expect(await screen.findByTestId('reaction-cards')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledWith('AAPL', '5y');
    expect(screen.getByRole('heading', { name: /Price Around 10-K Filings/ })).toBeInTheDocument();
    expect(screen.getByTestId('reaction-cards').querySelectorAll('li')).toHaveLength(3);
  });

  it('shows the signed percentage with an arrow and the best and worst badges', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    render(<PriceEarningsOverlay ticker="AAPL" />);
    await screen.findByTestId('reaction-cards');

    const best = screen.getByTestId('reaction-1');
    expect(within(best).getByText('▲ +10.0%')).toHaveClass('text-emerald-700');
    expect(within(best).getByText('Best reaction')).toBeInTheDocument();
    expect(within(best).getByText(/#1 · 10-K filed/)).toBeInTheDocument();

    const worst = screen.getByTestId('reaction-2');
    expect(within(worst).getByText('▼ −10.0%')).toHaveClass('text-rose-700');
    expect(within(worst).getByText('Worst reaction')).toBeInTheDocument();
    expect(within(worst).getByText(/Fiscal year end/)).toBeInTheDocument();
  });

  it('shows n/a for a filing at the end of the series without any badge', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    render(<PriceEarningsOverlay ticker="AAPL" />);
    await screen.findByTestId('reaction-cards');

    const last = screen.getByTestId('reaction-3');
    expect(within(last).getByText('n/a')).toBeInTheDocument();
    expect(within(last).getByText(/Fewer than 5 trading days/)).toBeInTheDocument();
    expect(within(last).queryByText(/reaction$/)).toBeNull();
  });

  it('describes the chart with the filing count and the best and worst reactions', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    render(<PriceEarningsOverlay ticker="AAPL" />);

    const chart = await screen.findByRole('img', { name: /filing markers/ });
    expect(chart).toHaveAttribute('aria-label', expect.stringContaining('with 3 filing markers'));
    expect(chart).toHaveAttribute('aria-label', expect.stringContaining('Best reaction ▲ +10.0%'));
    expect(chart).toHaveAttribute('aria-label', expect.stringContaining('Worst reaction ▼ −10.0%'));
    expect(screen.getByTestId('overlay-summary')).toHaveTextContent('2 of 3 filing reactions measured');
  });

  it('shows the unavailable state when prices cannot be loaded', async () => {
    vi.spyOn(api, 'getPrices').mockRejectedValue(new Error('prices_unavailable'));
    render(<PriceEarningsOverlay ticker="AAPL" />);

    expect(await screen.findByTestId('overlay-unavailable')).toHaveTextContent('Price data unavailable');
    expect(screen.queryByTestId('overlay-chart')).toBeNull();
  });

  it('says so when there are no filing dates in range', async () => {
    const empty = { ...payload(), events: [] };
    vi.spyOn(api, 'getPrices').mockResolvedValue(empty);
    render(<PriceEarningsOverlay ticker="AAPL" />);

    expect(await screen.findByTestId('overlay-no-events')).toHaveTextContent('No filing dates in the last five years.');
    expect(screen.queryByTestId('reaction-cards')).toBeNull();
  });

  it('shows the loading skeleton before prices arrive', async () => {
    let resolve: (v: PricesResponse) => void = () => {};
    vi.spyOn(api, 'getPrices').mockReturnValue(new Promise<PricesResponse>((r) => (resolve = r)));
    render(<PriceEarningsOverlay ticker="AAPL" />);

    expect(screen.getByTestId('overlay-skeleton')).toBeInTheDocument();
    resolve(payload());
    await waitFor(() => expect(screen.queryByTestId('overlay-skeleton')).toBeNull());
  });

  it('does not use dark: variants (dark mode comes from the zinc/surface token flip)', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    const { container } = render(<PriceEarningsOverlay ticker="AAPL" />);
    await screen.findByTestId('reaction-cards');
    expect(container.innerHTML).not.toMatch(/dark:/);
  });
});
