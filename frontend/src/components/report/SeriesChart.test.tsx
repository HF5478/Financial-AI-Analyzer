import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { SeriesChart, axisTick, describeSeriesChart } from './SeriesChart';

const years = [2022, 2023, 2024];

describe('describeSeriesChart', () => {
  it('summarises the range and the latest value of every series', () => {
    const text = describeSeriesChart('Current ratio by year', years, [
      { key: 'current', label: 'Current', values: [1.2, 1.4, 1.6] },
      { key: 'quick', label: 'Quick', values: [null, 1.0, 1.1] },
    ], 'x');
    expect(text).toBe(
      'Current ratio by year, FY2022 to FY2024. Latest FY2024: Current 1.60x, Quick 1.10x.',
    );
  });

  it('says so when there is no data', () => {
    expect(describeSeriesChart('Revenue', years, [{ key: 'r', label: 'R', values: [null, null, null] }], 'usd')).toBe(
      'Revenue: no data available.',
    );
  });
});

describe('axisTick', () => {
  it('formats ticks per unit', () => {
    expect(axisTick(2_000_000_000, 'usd')).toBe('$2.00B');
    expect(axisTick(40, 'pct')).toBe('40%');
    expect(axisTick(1.5, 'x')).toBe('1.5x');
  });
});

describe('SeriesChart', () => {
  it('exposes the plot as an image with a data summary and a matching sr-only table', () => {
    render(
      <SeriesChart
        kind="bar"
        years={years}
        unit="x"
        caption="Current ratio by year"
        series={[{ key: 'current', label: 'Current', values: [1.2, 1.4, 1.6] }]}
      />,
    );
    const img = screen.getByRole('img', { name: /Current ratio by year, FY2022 to FY2024/ });
    expect(img).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Current ratio by year' });
    expect(within(table).getByRole('rowheader', { name: 'FY2023' })).toBeInTheDocument();
    expect(within(table).getByText('1.60x')).toBeInTheDocument();
    expect(table).toHaveClass('sr-only');
  });

  it('renders a series key only for multi-series charts', () => {
    const { rerender } = render(
      <SeriesChart kind="line" years={years} unit="pct" caption="Margins" series={[{ key: 'a', label: 'Gross', values: [1, 2, 3] }]} />,
    );
    expect(screen.queryByRole('list', { name: 'Series key' })).toBeNull();
    rerender(
      <SeriesChart
        kind="line"
        years={years}
        unit="pct"
        caption="Margins"
        series={[
          { key: 'a', label: 'Gross', values: [1, 2, 3] },
          { key: 'b', label: 'Net', values: [1, 1, 1] },
        ]}
      />,
    );
    const key = screen.getByRole('list', { name: 'Series key' });
    expect(within(key).getByText('Gross')).toBeInTheDocument();
    expect(within(key).getByText('Net')).toBeInTheDocument();
  });

  it('renders nothing when no series has a value', () => {
    const { container } = render(
      <SeriesChart kind="bar" years={years} unit="usd" caption="Revenue" series={[{ key: 'r', label: 'Revenue', values: [null, null, null] }]} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
