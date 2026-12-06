import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { ProfitabilityFigures } from './ProfitabilityFigures';
import { FY, makeEmptyFinancials, makeFinancials } from './testData';

describe('ProfitabilityFigures', () => {
  it('composes the existing margin ladder and a profitability table', () => {
    render(<ProfitabilityFigures fy={FY} financials={makeFinancials()} />);
    expect(screen.getByText('Figure · Margin ladder')).toBeInTheDocument();
    expect(screen.getByTestId('margin-ladder')).toBeInTheDocument();
    expect(screen.getByText('Figure · Profitability by year')).toBeInTheDocument();
  });

  it('lists gross, operating and net margin, ROA and ROE for the trailing years', () => {
    render(<ProfitabilityFigures fy={FY} financials={makeFinancials()} />);
    const table = screen.getByRole('table', { name: 'Profitability by year' });
    const headers = within(table).getAllByRole('columnheader').map((h) => h.textContent);
    expect(headers).toEqual(['Metric', 'FY2020', 'FY2021', 'FY2022', 'FY2023', 'FY2024Latest']);
    expect(within(table).getAllByRole('rowheader').map((h) => h.textContent)).toEqual([
      'Gross margin',
      'Operating margin',
      'Net margin',
      'Return on assets',
      'Return on equity',
    ]);
    expect(within(table).getByText('44.0%')).toBeInTheDocument();
    expect(within(table).getByText('14.0%')).toBeInTheDocument();
  });

  it('marks the latest column and the direction against the prior year', () => {
    const { container } = render(<ProfitabilityFigures fy={FY} financials={makeFinancials()} />);
    const table = screen.getByRole('table', { name: 'Profitability by year' });
    const latestCell = within(table).getByText('44.0%').closest('td');
    expect(latestCell).toHaveAttribute('data-latest');
    expect(latestCell?.className).toContain('font-semibold');
    // Every margin rises each year in the fixture, so the spoken direction is "up".
    expect(within(table).getAllByText(/up from prior year/).length).toBeGreaterThan(0);
    expect(container.querySelector('table')).not.toBeNull();
  });

  it('renders nothing without financials', () => {
    const { container } = render(<ProfitabilityFigures fy={FY} financials={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders nothing when there are no profitability ratios', () => {
    const { container } = render(<ProfitabilityFigures fy={FY} financials={makeEmptyFinancials()} />);
    expect(container).toBeEmptyDOMElement();
  });
});
