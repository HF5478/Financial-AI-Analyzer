import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, cleanup, fireEvent, within } from '@testing-library/react';
import type {
  CompareTableData,
  EarningsOutlookData,
  FilingQuotesData,
  FinancialsTableData,
  KpiData,
  PriceChartData,
  ScoresPanelData,
  ScreenResultsData,
  View,
  WebResultsData,
} from '../../api';
import { ViewRenderer } from './ViewRenderer';
import { bestTickers, CompareTableView } from './CompareTableView';
import { buildPriceRows, PriceChartView } from './PriceChartView';
import { ScoresPanelView } from './ScoresPanelView';
import { EarningsOutlookView } from './EarningsOutlookView';
import { FilingQuotesView } from './FilingQuotesView';
import { WebResultsView } from './WebResultsView';
import { FinancialsTableView } from './FinancialsTableView';
import { ScreenResultsView } from './ScreenResultsView';
import { KpiView } from './KpiView';
import { formatChangePct, formatValue, safeHref } from './format';

vi.mock('recharts', async () => {
  const original = await vi.importActual<Record<string, any>>('recharts');
  return {
    ...original,
    ResponsiveContainer: ({ children }: { children?: React.ReactNode }) => (
      <div data-testid="mock-responsive-container" style={{ width: 800, height: 400 }}>
        {children}
      </div>
    ),
  };
});

afterEach(() => cleanup());

const compareData: CompareTableData = {
  tickers: ['AAPL', 'MSFT'],
  fy: { AAPL: 2024, MSFT: 2024 },
  rows: [
    { metric: 'gross_margin', label: 'Gross margin', unit: 'pct', values: { AAPL: 46.2, MSFT: 69.8 }, better: 'higher' },
    { metric: 'debt_to_equity', label: 'Debt / equity', unit: 'x', values: { AAPL: 1.5, MSFT: 0.8 }, better: 'lower' },
    { metric: 'revenue', label: 'Revenue', unit: 'usd', values: { AAPL: 391035000000, MSFT: null }, better: null },
  ],
};

describe('formatting helpers', () => {
  it('formats each unit', () => {
    expect(formatValue(46.2, 'pct')).toBe('46.2%');
    expect(formatValue(1.5, 'x')).toBe('1.50x');
    expect(formatValue(391035000000, 'usd')).toBe('$391B');
    expect(formatValue(1234.5, 'num')).toBe('1,234.5');
    expect(formatValue(1.2345, 'score')).toBe('1.23');
    expect(formatValue(null, 'pct')).toBe('—');
    expect(formatChangePct(-2.14)).toBe('-2.1%');
    expect(formatChangePct(3)).toBe('+3.0%');
  });

  it('only allows http(s) links', () => {
    expect(safeHref('https://example.com/a')).toBe('https://example.com/a');
    expect(safeHref('javascript:alert(1)')).toBeNull();
    expect(safeHref('not a url')).toBeNull();
  });
});

describe('CompareTableView', () => {
  it('highlights the best value per row using the better direction', () => {
    render(<CompareTableView data={compareData} />);
    const margin = screen.getByTestId('compare-row-gross_margin');
    const cells = within(margin).getAllByRole('cell');
    expect(cells[2]).toHaveAttribute('data-best', 'true');
    expect(cells[1]).toHaveAttribute('data-best', 'false');
    const debt = screen.getByTestId('compare-row-debt_to_equity');
    expect(within(debt).getAllByRole('cell')[2]).toHaveAttribute('data-best', 'true');
    expect(screen.getByText('46.2%')).toBeInTheDocument();
    expect(screen.getAllByText('FY2024')).toHaveLength(2);
  });

  it('highlights nothing when there is no direction or only null values', () => {
    expect(bestTickers(compareData.rows[2])).toEqual(new Set());
    expect(
      bestTickers({ metric: 'm', label: 'M', unit: 'num', values: { A: null }, better: 'higher' })
    ).toEqual(new Set());
  });

  it('marks all tied tickers as best', () => {
    const tied = bestTickers({ metric: 'm', label: 'M', unit: 'num', values: { A: 2, B: 2, C: 1 }, better: 'higher' });
    expect([...tied].sort()).toEqual(['A', 'B']);
  });
});

describe('PriceChartView', () => {
  const priceData: PriceChartData = {
    range: '1y',
    rebased: false,
    series: [
      {
        ticker: 'NVDA',
        points: [
          { date: '2025-01-02', value: 100 },
          { date: '2025-01-03', value: 110 },
        ],
        last: 110,
        change_pct: 10,
      },
      {
        ticker: 'SPY',
        points: [
          { date: '2025-01-02', value: 400 },
          { date: '2025-01-03', value: 404 },
        ],
        last: 404,
        change_pct: 1,
      },
    ],
  };

  it('merges series on one date axis and rebases to 100 when asked', () => {
    const rows = buildPriceRows(priceData, true);
    expect(rows).toHaveLength(2);
    expect(rows[0].NVDA).toBe(100);
    expect(rows[1].NVDA as number).toBeCloseTo(110);
    expect(rows[1].SPY as number).toBeCloseTo(101);
    expect(buildPriceRows(priceData, false)[1].SPY).toBe(404);
  });

  it('renders per-series last and change and toggles rebased mode', () => {
    render(<PriceChartView data={priceData} />);
    const summary = screen.getByTestId('price-series-summary');
    expect(within(summary).getByText('NVDA')).toBeInTheDocument();
    expect(within(summary).getByText('+10.0%')).toBeInTheDocument();
    const toggle = screen.getByRole('button', { name: 'Absolute price' });
    fireEvent.click(toggle);
    expect(screen.getByRole('button', { name: 'Rebased to 100' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('starts rebased when the data says so', () => {
    render(<PriceChartView data={{ ...priceData, rebased: true }} />);
    expect(screen.getByRole('button', { name: 'Rebased to 100' })).toBeInTheDocument();
  });
});

describe('ScoresPanelView', () => {
  const scores: ScoresPanelData = {
    tickers: ['AAPL', 'XYZ'],
    scores: {
      AAPL: {
        altman_z2: { value: 6.12, label: 'safe' },
        piotroski_f: { value: 7, label: 'strong' },
        beneish_m: { value: -2.4, label: 'not_manipulator' },
        dechow_f: { value: 0.9, label: 'normal' },
        chs: { value: 0.0123, label: 'low', percentile: 12.4 },
      },
      XYZ: {
        altman_z2: { value: 0.4, label: 'distress' },
        piotroski_f: { value: null, label: null },
        beneish_m: { value: -1.1, label: 'possible_manipulator' },
      },
    },
  };

  it('shows values with label colours taken from the health badges', () => {
    render(<ScoresPanelView data={scores} />);
    expect(screen.getByText('6.12')).toBeInTheDocument();
    expect(screen.getByText('safe')).toHaveClass('bg-emerald-100');
    expect(screen.getByText('distress')).toHaveClass('bg-rose-100');
    expect(screen.getByText('possible manipulator')).toHaveClass('bg-rose-100');
    expect(screen.getByText('1.23%')).toBeInTheDocument();
    expect(screen.getByText('12th pct')).toBeInTheDocument();
    expect(screen.getByTestId('scores-row-piotroski_f')).toHaveTextContent('n/a');
  });
});

describe('EarningsOutlookView', () => {
  const outlook: EarningsOutlookData = {
    items: [
      {
        ticker: 'AAPL',
        fy: 2025,
        prob_up: 0.72,
        drivers: [
          { label: 'Revenue growth', contribution: 0.31 },
          { label: 'Margin trend', contribution: null },
        ],
      },
    ],
    metrics: { auc: 0.61, walk_forward: { folds: 9 } },
  };

  it('renders probability, drivers, metrics and the experimental caption', () => {
    render(<EarningsOutlookView data={outlook} />);
    expect(screen.getByTestId('earnings-AAPL')).toHaveTextContent('P(EPS up) 72%');
    expect(screen.getByText('Revenue growth')).toBeInTheDocument();
    expect(screen.getByText('↑ +0.31')).toBeInTheDocument();
    expect(screen.getByText('0.610')).toBeInTheDocument();
    expect(screen.getByText('{"folds":9}')).toBeInTheDocument();
    expect(screen.getByText(/Experimental model/)).toBeInTheDocument();
  });
});

describe('FilingQuotesView', () => {
  const quotes: FilingQuotesData = {
    quotes: [
      { ticker: 'TSLA', fy: 2024, section: 'Item 1A', text: 'Competition could reduce our margins.', citation_id: '1' },
    ],
  };

  it('renders each quote with ticker, FY, section and a citation anchor id', () => {
    const { container } = render(<FilingQuotesView data={quotes} />);
    expect(screen.getByText('TSLA')).toBeInTheDocument();
    expect(screen.getByText('FY2024')).toBeInTheDocument();
    expect(screen.getByText('Item 1A')).toBeInTheDocument();
    expect(container.querySelector('#cite-1')).not.toBeNull();
  });

  it('omits anchor ids when anchors are disabled (expanded view)', () => {
    const { container } = render(<FilingQuotesView data={quotes} anchors={false} />);
    expect(container.querySelector('#cite-1')).toBeNull();
  });
});

describe('WebResultsView', () => {
  it('links only http(s) results and renders other urls as plain text', () => {
    const data: WebResultsData = {
      query: 'NVDA export controls',
      results: [
        { title: 'Reuters story', url: 'https://www.reuters.com/x', snippet: 'Export rules tighten.', citation_id: 'w1' },
        { title: 'Shady', url: 'javascript:alert(1)', snippet: 'nope', citation_id: 'w2' },
      ],
    };
    const { container } = render(<WebResultsView data={data} />);
    const link = screen.getByRole('link', { name: /Reuters story/ });
    expect(link).toHaveAttribute('href', 'https://www.reuters.com/x');
    expect(link).toHaveAttribute('target', '_blank');
    expect(screen.queryByRole('link', { name: /Shady/ })).toBeNull();
    expect(screen.getByText('Shady')).toBeInTheDocument();
    expect(container.querySelector('#cite-w1')).not.toBeNull();
  });
});

describe('FinancialsTableView', () => {
  it('formats each row by its unit across years', () => {
    const data: FinancialsTableData = {
      ticker: 'MSFT',
      years: [2023, 2024],
      rows: [
        { label: 'Revenue', unit: 'usd', values: { '2023': 211915000000, '2024': 245122000000 } },
        { label: 'Operating margin', unit: 'pct', values: { '2023': 42.1, '2024': null } },
      ],
    };
    render(<FinancialsTableView data={data} />);
    expect(screen.getByText('FY2023')).toBeInTheDocument();
    expect(screen.getByText('$211.9B')).toBeInTheDocument();
    expect(screen.getByText('$245.1B')).toBeInTheDocument();
    expect(screen.getByText('42.1%')).toBeInTheDocument();
    expect(screen.getByText('—')).toBeInTheDocument();
  });
});

describe('ScreenResultsView', () => {
  it('shows the criteria and one column per metric', () => {
    const data: ScreenResultsData = {
      criteria: "Altman Z'' < 1.1",
      rows: [
        { ticker: 'AAA', name: 'Alpha', values: { altman_z2: 0.9, net_margin: 0.02 } },
        { ticker: 'BBB', name: 'Beta', values: { altman_z2: 1.0, net_margin: null } },
      ],
    };
    render(<ScreenResultsView data={data} />);
    expect(screen.getByText("Altman Z'' < 1.1")).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'altman z2' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '0.9' })).toBeInTheDocument();
  });
});

describe('KpiView', () => {
  it('shows formatted values and signed changes', () => {
    const data: KpiData = {
      ticker: 'AAPL',
      items: [
        { label: 'Price', value: 189.3, unit: 'usd', change_pct: -2.1 },
        { label: 'Market cap', value: 2900000000000, unit: 'usd', change_pct: null },
      ],
    };
    render(<KpiView data={data} />);
    expect(screen.getByText('$189.3')).toBeInTheDocument();
    expect(screen.getByText('-2.1%')).toHaveClass('text-rose-600');
    expect(screen.getByText('$2.9T')).toBeInTheDocument();
  });
});

describe('ViewRenderer', () => {
  it('dispatches each view type to its renderer', () => {
    const views: View[] = [
      { id: 'c', type: 'compare_table', title: 'Cmp', source: 's', data: compareData },
      { id: 'k', type: 'kpi', title: 'KPI', source: 's', data: { ticker: 'A', items: [{ label: 'Lbl', value: 1, unit: 'num', change_pct: null }] } },
    ];
    render(
      <>
        {views.map((v) => (
          <ViewRenderer key={v.id} view={v} />
        ))}
      </>
    );
    expect(screen.getByTestId('compare-table')).toBeInTheDocument();
    expect(screen.getByText('Lbl')).toBeInTheDocument();
  });

  it('falls back to JSON for unknown view types', () => {
    const unknown = { id: 'x', type: 'mystery_chart', title: 'Mystery', source: 's', data: { foo: 42 } } as unknown as View;
    render(<ViewRenderer view={unknown} />);
    expect(screen.getByTestId('view-json-fallback')).toHaveTextContent('mystery_chart');
    expect(screen.getByText(/"foo": 42/)).toBeInTheDocument();
  });
});
