import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { CashFlowFigures } from './CashFlowFigures';
import { FY, makeEmptyFinancials, makeFinancials } from './testData';

describe('CashFlowFigures', () => {
  it('compares operating and free cash flow in dollars when the operating cash flow fact exists', () => {
    render(<CashFlowFigures fy={FY} financials={makeFinancials()} />);
    expect(screen.getByText('Figure · Operating and free cash flow by year')).toBeInTheDocument();
    expect(screen.queryByText('Figure · Cash flow margins by year')).toBeNull();
    const img = screen.getByRole('img', { name: /Operating cash flow and free cash flow by fiscal year/ });
    expect(img).toHaveAttribute('aria-label', expect.stringContaining('Operating cash flow $2.10B'));
  });

  it('falls back to margin lines when there is no operating cash flow fact', () => {
    const financials = makeFinancials();
    for (const fy of Object.keys(financials.facts)) {
      delete financials.facts[Number(fy)]?.['operating_cash_flow'];
    }
    render(<CashFlowFigures fy={FY} financials={financials} />);
    expect(screen.queryByText('Figure · Operating and free cash flow by year')).toBeNull();
    expect(screen.getByText('Figure · Cash flow margins by year')).toBeInTheDocument();
  });

  it('lists cash flow, free cash flow and cash conversion in the table', () => {
    render(<CashFlowFigures fy={FY} financials={makeFinancials()} />);
    const table = screen.getByRole('table', { name: 'Cash flow, free cash flow and cash conversion by fiscal year' });
    expect(within(table).getByText('$2.40B')).toBeInTheDocument();
    const conversionRow = within(table).getByRole('rowheader', { name: 'Cash conversion' }).closest('tr');
    expect(conversionRow).not.toBeNull();
    // The fixture holds cash conversion at 1.20x in every year, so all five cells match.
    expect(within(conversionRow as HTMLElement).getAllByText('1.20x')).toHaveLength(5);
  });

  it('renders nothing without cash flow data', () => {
    const { container } = render(<CashFlowFigures fy={FY} financials={makeEmptyFinancials()} />);
    expect(container).toBeEmptyDOMElement();
  });
});
