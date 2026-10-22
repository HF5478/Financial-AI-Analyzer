import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { RedFlags } from './RedFlags';
import { RedFlag } from '../api';

describe('RedFlags Component', () => {
  it('renders loading state when loading=true', () => {
    render(<RedFlags loading={true} />);
    expect(screen.getByTestId('redflags-loading')).toBeInTheDocument();
    expect(screen.getByText(/Scanning Forensic Indicators/i)).toBeInTheDocument();
  });

  it('renders error state when error is provided', () => {
    render(<RedFlags error="Network error loading flags" />);
    expect(screen.getByTestId('redflags-error')).toBeInTheDocument();
    expect(screen.getByText('Failed to Load Red Flags')).toBeInTheDocument();
    expect(screen.getByText('Network error loading flags')).toBeInTheDocument();
  });

  it('renders empty state when no flags are detected', () => {
    render(<RedFlags flags={[]} fy={2024} />);
    expect(screen.getByTestId('redflags-empty')).toBeInTheDocument();
    expect(screen.getByText('No Red Flags Detected')).toBeInTheDocument();
    expect(screen.getByText(/Healthy Forensic Profile/i)).toBeInTheDocument();
  });

  it('renders flag cards with severity badges, titles, descriptions, and evidence chips', () => {
    const mockFlags: RedFlag[] = [
      {
        id: 'receivables_outpace_revenue',
        severity: 'warning',
        title: 'Receivables Outpacing Revenue Growth',
        description: 'Accounts receivable grew by 35.0% YoY, outpacing revenue growth of 10.0%.',
        evidence_ids: ['receivables.yoy_pct.FY2024', 'revenue.yoy_pct.FY2024'],
      },
      {
        id: 'ni_positive_ocf_negative',
        severity: 'high',
        title: 'Positive Net Income with Negative Operating Cash Flow',
        description: 'Net income is positive at $150,000 while operating cash flow is negative at -$45,000.',
        evidence_ids: ['net_income.FY2024', 'operating_cash_flow.FY2024'],
      },
    ];

    render(<RedFlags flags={mockFlags} fy={2024} />);

    // Header summary
    expect(screen.getByText(/Red Flags & Risk Signals \(FY 2024\)/i)).toBeInTheDocument();
    expect(screen.getByText('1 High')).toBeInTheDocument();
    expect(screen.getByText('1 Warning')).toBeInTheDocument();
    expect(screen.getByText('(2 total)')).toBeInTheDocument();

    // Flag cards
    expect(screen.getByTestId('flag-card-receivables_outpace_revenue')).toBeInTheDocument();
    expect(screen.getByTestId('flag-card-ni_positive_ocf_negative')).toBeInTheDocument();

    // Badges & Titles
    expect(screen.getByText('Warning')).toBeInTheDocument();
    expect(screen.getByText('High Severity')).toBeInTheDocument();
    expect(screen.getByText('Receivables Outpacing Revenue Growth')).toBeInTheDocument();
    expect(screen.getByText('Positive Net Income with Negative Operating Cash Flow')).toBeInTheDocument();

    // Descriptions
    expect(
      screen.getByText('Accounts receivable grew by 35.0% YoY, outpacing revenue growth of 10.0%.')
    ).toBeInTheDocument();

    // Evidence chips
    const chips = screen.getAllByTestId('evidence-chip');
    expect(chips.length).toBe(4);
    expect(screen.getByText('receivables.yoy_pct.FY2024')).toBeInTheDocument();
    expect(screen.getByText('revenue.yoy_pct.FY2024')).toBeInTheDocument();
    expect(screen.getByText('net_income.FY2024')).toBeInTheDocument();
    expect(screen.getByText('operating_cash_flow.FY2024')).toBeInTheDocument();
  });
});
