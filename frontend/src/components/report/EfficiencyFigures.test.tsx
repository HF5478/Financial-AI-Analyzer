import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { EfficiencyFigures } from './EfficiencyFigures';
import { FY, makeEmptyFinancials, makeFinancials } from './testData';

describe('EfficiencyFigures', () => {
  it('renders turnover ratios and DSO by year with sparkline-style bars', () => {
    render(<EfficiencyFigures fy={FY} financials={makeFinancials()} />);
    expect(screen.getByText('Figure · Turnover and DSO by year')).toBeInTheDocument();
    const table = screen.getByRole('table', {
      name: 'Asset, inventory and receivables turnover and days sales outstanding by fiscal year',
    });
    expect(within(table).getByRole('rowheader', { name: 'Asset turnover' })).toBeInTheDocument();
    expect(within(table).getByRole('rowheader', { name: 'Inventory turnover' })).toBeInTheDocument();
    expect(within(table).getByRole('rowheader', { name: 'Receivables turnover' })).toBeInTheDocument();
    expect(within(table).getByText('41.0 days')).toBeInTheDocument();
    expect(within(table).getByText('Trend')).toBeInTheDocument();
  });

  it('keeps the decorative bars out of the accessibility tree', () => {
    const { container } = render(<EfficiencyFigures fy={FY} financials={makeFinancials()} />);
    const bars = container.querySelectorAll('td[aria-hidden="true"] span');
    expect(bars.length).toBe(4 * 5);
  });

  it('renders nothing without efficiency data', () => {
    const { container } = render(<EfficiencyFigures fy={FY} financials={makeEmptyFinancials()} />);
    expect(container).toBeEmptyDOMElement();
  });
});
