import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { FigureFrame } from './FigureFrame';
import { SOURCE_CAPTION } from './reportData';

describe('FigureFrame', () => {
  it('shows the figure title with the "Figure ·" prefix and a source caption', () => {
    render(
      <FigureFrame title="Profitability by year">
        <p>chart body</p>
      </FigureFrame>,
    );
    expect(screen.getByText('Figure · Profitability by year')).toBeInTheDocument();
    expect(screen.getByText(SOURCE_CAPTION)).toBeInTheDocument();
    expect(screen.getByText('chart body')).toBeInTheDocument();
  });

  it('labels the figure element with its title', () => {
    render(
      <FigureFrame title="Liquidity ratios">
        <p>body</p>
      </FigureFrame>,
    );
    expect(screen.getByRole('figure', { name: 'Figure · Liquidity ratios' })).toBeInTheDocument();
  });

  it('accepts a custom caption and drops the card chrome when bare', () => {
    render(
      <FigureFrame title="Peer position" bare caption="Custom source">
        <p>body</p>
      </FigureFrame>,
    );
    expect(screen.getByText('Custom source')).toBeInTheDocument();
    const figure = screen.getByTestId('report-figure');
    expect(figure.className).not.toContain('shadow-card');
  });
});
