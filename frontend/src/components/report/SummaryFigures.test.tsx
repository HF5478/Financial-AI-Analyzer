import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import './chartTestSupport';
import { SummaryFigures } from './SummaryFigures';
import { FY, makeEmptyFinancials, makeFinancials } from './testData';

describe('SummaryFigures', () => {
  it('renders four KPI tiles for the selected year with formatted values', () => {
    render(<SummaryFigures fy={FY} financials={makeFinancials()} />);
    const tiles = screen.getAllByTestId('kpi-tile');
    expect(tiles).toHaveLength(4);
    expect(within(tiles[0]!).getByText('Revenue')).toBeInTheDocument();
    expect(within(tiles[0]!).getByText('$140.00B')).toBeInTheDocument();
    expect(within(tiles[1]!).getByText('$1.40B')).toBeInTheDocument();
    expect(within(tiles[2]!).getByText('44.0%')).toBeInTheDocument();
    expect(within(tiles[3]!).getByText('1.90x')).toBeInTheDocument();
  });

  it('shows year-over-year chips with a sign and unit', () => {
    render(<SummaryFigures fy={FY} financials={makeFinancials()} />);
    const tiles = screen.getAllByTestId('kpi-tile');
    expect(within(tiles[0]!).getByText('+7.7% YoY')).toBeInTheDocument();
    expect(within(tiles[2]!).getByText('+1.0 pp YoY')).toBeInTheDocument();
    expect(within(tiles[3]!).getByText('+0.10x YoY')).toBeInTheDocument();
  });

  it('says when there is no prior year to compare with', () => {
    render(<SummaryFigures fy={2020} financials={makeFinancials()} />);
    expect(screen.getAllByText('No prior year')).toHaveLength(4);
  });

  it('adds a revenue and net income chart with an accessible summary', () => {
    render(<SummaryFigures fy={FY} financials={makeFinancials()} />);
    expect(screen.getByText('Figure · Revenue and net income by year')).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: /Revenue and net income by fiscal year, FY2020 to FY2024/ }),
    ).toBeInTheDocument();
  });

  it('renders nothing without financials or without any current-year values', () => {
    const { container: a } = render(<SummaryFigures fy={FY} financials={null} />);
    expect(a).toBeEmptyDOMElement();
    const { container: b } = render(<SummaryFigures fy={FY} financials={makeEmptyFinancials()} />);
    expect(b).toBeEmptyDOMElement();
  });
});
