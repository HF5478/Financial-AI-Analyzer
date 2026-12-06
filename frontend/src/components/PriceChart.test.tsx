import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as api from '../api';
import { PriceChart, buildChartRows, snapEvents } from './PriceChart';

// jsdom has no ResizeObserver (recharts' ResponsiveContainer needs one).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = ResizeObserverStub;

const payload = (range: api.PriceRange = '1y', down = false): api.PricesResponse => ({
  ticker: 'AAPL',
  currency: 'USD',
  range,
  points: [
    { date: '2024-01-02', close: 100, volume: 1000 },
    { date: '2024-01-03', close: down ? 80 : 110, volume: 2000 },
    { date: '2024-01-04', close: down ? 90 : 120, volume: 1500 },
  ],
  benchmark: [
    { date: '2024-01-02', close: 4000 },
    { date: '2024-01-03', close: 4200 },
    { date: '2024-01-04', close: 4400 },
  ],
  summary: {
    last: down ? 90 : 120,
    change_abs: down ? -10 : 20,
    change_pct: down ? -10 : 20,
    high: down ? 100 : 120,
    low: down ? 80 : 100,
    period_return_pct: down ? -10 : 20,
    benchmark_return_pct: 10,
  },
  events: [{ date: '2024-01-03', label: '10-K filed' }],
  as_of: '2024-01-04',
  source: 'Yahoo Finance via yfinance',
});

describe('PriceChart helpers', () => {
  it('rebases stock and benchmark to 100 in compare mode', () => {
    const rows = buildChartRows(payload(), true);
    expect(rows[0].stock).toBe(100);
    expect(rows[0].bench).toBe(100);
    expect(rows[2].stock).toBeCloseTo(120);
    expect(rows[2].bench).toBeCloseTo(110);
    expect(rows[2].pct).toBeCloseTo(20);
  });

  it('keeps raw close when not comparing', () => {
    const rows = buildChartRows(payload(), false);
    expect(rows[1].stock).toBe(110);
    expect(rows[1].bench).toBeNull();
  });

  it('snaps events to the next charted date and drops events after the range', () => {
    const dates = ['2024-01-02', '2024-01-05'];
    expect(
      snapEvents(
        [
          { date: '2024-01-03', label: 'a' },
          { date: '2024-02-01', label: 'b' },
        ],
        dates,
      ),
    ).toEqual([{ date: '2024-01-03', label: 'a', at: '2024-01-05' }]);
  });
});

describe('PriceChart component', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('shows a skeleton, then the summary, caption and legend', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    render(<PriceChart ticker="AAPL" />);
    expect(screen.getByTestId('price-skeleton')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('price-last')).toHaveTextContent('$120.00'));
    expect(screen.getByTestId('price-change')).toHaveTextContent('+20.00 (+20.00%)');
    expect(screen.getByTestId('price-change').className).toContain('emerald');
    expect(screen.getByTestId('price-hilo')).toHaveTextContent('High $120.00');
    expect(screen.getByTestId('price-hilo')).toHaveTextContent('Low $100.00');
    expect(screen.getByTestId('price-caption')).toHaveTextContent(
      'Prices: Yahoo Finance, delayed; not investment advice',
    );
    expect(screen.getByTestId('price-events-legend')).toBeInTheDocument();
    expect(api.getPrices).toHaveBeenCalledWith('AAPL', '1y');
  });

  it('colors a decline red', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload('1y', true));
    render(<PriceChart ticker="AAPL" />);
    await waitFor(() => expect(screen.getByTestId('price-change')).toHaveTextContent('−10.00 (−10.00%)'));
    expect(screen.getByTestId('price-change').className).toContain('rose');
  });

  it('refetches when a range button is clicked', async () => {
    const spy = vi.spyOn(api, 'getPrices').mockImplementation(async (_t, r = '1y') => payload(r));
    render(<PriceChart ticker="AAPL" />);
    await waitFor(() => expect(screen.getByTestId('price-last')).toBeInTheDocument());
    fireEvent.click(screen.getByTestId('range-5y'));
    await waitFor(() => expect(spy).toHaveBeenCalledWith('AAPL', '5y'));
    expect(screen.getByTestId('range-5y')).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows the S&P comparison summary when the toggle is on', async () => {
    vi.spyOn(api, 'getPrices').mockResolvedValue(payload());
    render(<PriceChart ticker="AAPL" />);
    await waitFor(() => expect(screen.getByTestId('price-last')).toBeInTheDocument());
    expect(screen.queryByTestId('price-compare-summary')).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('compare-sp500'));
    expect(screen.getByTestId('price-compare-summary')).toHaveTextContent('AAPL +20.00% vs S&P 500 +10.00%');
  });

  it('renders a friendly unavailable state when the API fails', async () => {
    vi.spyOn(api, 'getPrices').mockRejectedValue(new Error('prices_unavailable'));
    render(<PriceChart ticker="AAPL" />);
    await waitFor(() => expect(screen.getByTestId('price-unavailable')).toHaveTextContent('Price data unavailable'));
    expect(screen.getByTestId('price-caption')).toBeInTheDocument();
  });
});
