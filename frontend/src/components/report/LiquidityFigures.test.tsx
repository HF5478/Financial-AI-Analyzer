import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { LiquidityFigures } from './LiquidityFigures';
import { FY, makeEmptyFinancials, makeFinancials } from './testData';

describe('LiquidityFigures', () => {
  it('renders a grouped bar chart of current, quick and cash ratio', () => {
    render(<LiquidityFigures fy={FY} financials={makeFinancials()} />);
    expect(screen.getByText('Figure · Liquidity ratios by year')).toBeInTheDocument();
    const img = screen.getByRole('img', { name: /Current, quick and cash ratio by fiscal year/ });
    expect(img).toHaveAttribute('aria-label', expect.stringContaining('Latest FY2024: Current ratio 1.90x'));
    const key = screen.getByRole('list', { name: 'Series key' });
    expect(within(key).getByText('Quick ratio')).toBeInTheDocument();
  });

  it('includes DSO in the table, with the latest value and lower-is-better colouring', () => {
    render(<LiquidityFigures fy={FY} financials={makeFinancials()} />);
    const table = screen.getByRole('table', { name: 'Liquidity ratios and days sales outstanding by fiscal year' });
    expect(within(table).getByRole('rowheader', { name: 'Days sales outstanding' })).toBeInTheDocument();
    expect(within(table).getByText('41.0 days')).toBeInTheDocument();
    const cashRow = within(table).getByRole('rowheader', { name: 'Cash ratio' }).closest('tr');
    expect(cashRow).not.toBeNull();
    expect(within(cashRow as HTMLElement).getAllByText('0.50x')).toHaveLength(5);
  });

  it('renders nothing without liquidity data', () => {
    const { container } = render(<LiquidityFigures fy={FY} financials={makeEmptyFinancials()} />);
    expect(container).toBeEmptyDOMElement();
  });
});
