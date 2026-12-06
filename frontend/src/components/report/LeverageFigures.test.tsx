import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { LeverageFigures } from './LeverageFigures';
import { FY, makeEmptyFinancials, makeFinancials } from './testData';

describe('LeverageFigures', () => {
  it('plots debt to equity and liabilities to assets as separate line charts', () => {
    render(<LeverageFigures fy={FY} financials={makeFinancials()} />);
    expect(screen.getByText('Figure · Debt to equity by year')).toBeInTheDocument();
    expect(screen.getByText('Figure · Liabilities to assets by year')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Debt to equity by fiscal year/ })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Liabilities to assets by fiscal year/ })).toBeInTheDocument();
  });

  it('adds interest coverage to the table with the latest values', () => {
    render(<LeverageFigures fy={FY} financials={makeFinancials()} />);
    const table = screen.getByRole('table', { name: 'Debt, liabilities and interest coverage by fiscal year' });
    expect(within(table).getByRole('rowheader', { name: 'Interest coverage' })).toBeInTheDocument();
    expect(within(table).getByText('12.00x')).toBeInTheDocument();
    expect(within(table).getByText('1.00x')).toBeInTheDocument();
    expect(within(table).getByText('56.0%')).toBeInTheDocument();
  });

  it('renders nothing without solvency data', () => {
    const { container } = render(<LeverageFigures fy={FY} financials={makeEmptyFinancials()} />);
    expect(container).toBeEmptyDOMElement();
  });
});
