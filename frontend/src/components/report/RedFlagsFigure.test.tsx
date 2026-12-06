import { render, screen, within } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { RedFlagsFigure, countBySeverity, sortFlags } from './RedFlagsFigure';
import { FLAGS, FY, makeAnalysis } from './testData';

describe('RedFlagsFigure', () => {
  it('lists flags ordered by severity with text labels on each chip', () => {
    render(<RedFlagsFigure fy={FY} analysis={makeAnalysis({ flags: [FLAGS[2]!, FLAGS[0]!, FLAGS[1]!] })} />);
    expect(screen.getByText('Figure · Flags by severity')).toBeInTheDocument();
    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(3);
    expect(within(items[0]!).getByText('High')).toBeInTheDocument();
    expect(within(items[0]!).getByText('Altman Z-score in grey zone')).toBeInTheDocument();
    expect(within(items[1]!).getByText('Warning')).toBeInTheDocument();
    expect(within(items[2]!).getByText('Info')).toBeInTheDocument();
  });

  it('summarises counts and shows evidence ids', () => {
    render(<RedFlagsFigure fy={FY} analysis={makeAnalysis()} />);
    expect(screen.getByText('3 flags')).toBeInTheDocument();
    expect(screen.getByText('ev-tone-1, ev-tone-2')).toBeInTheDocument();
  });

  it('shows a healthy state when there are no flags', () => {
    render(<RedFlagsFigure fy={FY} analysis={makeAnalysis({ flags: [] })} />);
    const status = screen.getByRole('status');
    expect(within(status).getByText('No red flags')).toBeInTheDocument();
    expect(screen.getByText(/No rule-based warning fired for FY2024/)).toBeInTheDocument();
  });

  it('renders nothing without analysis', () => {
    const { container } = render(<RedFlagsFigure fy={FY} analysis={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('sortFlags and countBySeverity', () => {
  it('sorts high, warning, info and keeps order within a severity', () => {
    const sorted = sortFlags([
      { ...FLAGS[2]!, id: 'i1' },
      { ...FLAGS[1]!, id: 'w1' },
      { ...FLAGS[0]!, id: 'h1' },
      { ...FLAGS[1]!, id: 'w2' },
    ]);
    expect(sorted.map((f) => f.id)).toEqual(['h1', 'w1', 'w2', 'i1']);
  });

  it('counts every severity, treating unknown ones as info', () => {
    const counts = countBySeverity([
      ...FLAGS,
      { ...FLAGS[0]!, severity: 'critical' as unknown as 'high' },
    ]);
    expect(counts).toEqual({ high: 1, warning: 1, info: 2 });
  });
});
