import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { ReportTable, type ReportTableRow } from './ReportTable';

const years = [2022, 2023, 2024];

const rows: ReportTableRow[] = [
  { key: 'net_margin', label: 'Net margin', unit: 'pct', values: [10, 12, 11], goodWhen: 'higher' },
  { key: 'dso', label: 'Days sales outstanding', unit: 'days', values: [40, null, 36], goodWhen: 'lower' },
];

describe('ReportTable', () => {
  it('renders a real table with a screen-reader caption and scoped headers', () => {
    render(<ReportTable caption="Profitability by year" years={years} rows={rows} />);
    const table = screen.getByRole('table', { name: 'Profitability by year' });
    expect(within(table).getByText('Profitability by year', { selector: 'caption' })).toHaveClass('sr-only');
    expect(within(table).getAllByRole('columnheader').length).toBe(4);
    expect(within(table).getAllByRole('rowheader').map((h) => h.textContent)).toEqual([
      'Net margin',
      'Days sales outstanding',
    ]);
  });

  it('formats values by unit and marks missing values for assistive tech', () => {
    render(<ReportTable caption="Profitability by year" years={years} rows={rows} />);
    expect(screen.getByText('10.0%')).toBeInTheDocument();
    expect(screen.getByText('36.0 days')).toBeInTheDocument();
    expect(screen.getByText('Not available')).toBeInTheDocument();
  });

  it('emphasises the latest year and tags it', () => {
    const { container } = render(<ReportTable caption="Profitability by year" years={years} rows={rows} />);
    const latestCells = container.querySelectorAll('[data-latest]');
    // One header cell plus one body cell per row, for the latest column only.
    expect(latestCells.length).toBe(1 + rows.length);
    expect(screen.getByText('Latest')).toBeInTheDocument();
  });

  it('shows up and down arrows with spoken text, coloured by whether the change is favourable', () => {
    const { container } = render(<ReportTable caption="Profitability by year" years={years} rows={rows} />);
    // Net margin 10 -> 12 (up, good), 12 -> 11 (down, bad): arrows are decorative, text is spoken.
    expect(screen.getByText(/up from prior year/)).toBeInTheDocument();
    expect(screen.getByText(/down from prior year/)).toBeInTheDocument();
    const decorative = container.querySelectorAll('[aria-hidden="true"] svg');
    expect(decorative.length).toBeGreaterThan(0);
  });

  it('inverts the favourable colour for lower-is-better metrics', () => {
    const { container } = render(
      <ReportTable caption="Days" years={[2023, 2024]} rows={[{ key: 'dso', label: 'DSO', unit: 'days', values: [40, 36], goodWhen: 'lower' }]} />,
    );
    // Days fell from 40 to 36: a down move, which is favourable when lower is better.
    const arrow = container.querySelector('[aria-hidden="true"].text-emerald-700');
    expect(arrow).not.toBeNull();
    expect(container.querySelector('[aria-hidden="true"].text-rose-700')).toBeNull();
  });

  it('renders mini bars in an aria-hidden column when requested', () => {
    render(<ReportTable caption="Turnover" years={years} rows={rows} showBars />);
    expect(screen.getByText('Trend')).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Turnover' });
    const trendCells = within(table).getAllByRole('row').slice(1).map((r) => r.lastElementChild);
    trendCells.forEach((cell) => expect(cell).toHaveAttribute('aria-hidden', 'true'));
  });

  it('makes the horizontally scrollable region keyboard focusable and named', () => {
    render(<ReportTable caption="Profitability by year" years={years} rows={rows} />);
    const region = screen.getByRole('region', { name: 'Profitability by year' });
    expect(region).toHaveAttribute('tabindex', '0');
    expect(region.className).toContain('overflow-x-auto');
  });
});
