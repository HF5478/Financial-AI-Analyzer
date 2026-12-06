import { render, screen, within, fireEvent } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { ModelSignals, probTone, formatContribution } from './ModelSignals';
import { ModelsResponse } from '../api';

const trained = (): ModelsResponse => ({
  earnings: {
    model_version: 'earn-v1',
    trained_at: '2026-11-30T10:00:00Z',
    metrics: { accuracy: 0.61, auc: 0.66, baseline_accuracy: 0.55 },
    prediction: {
      fy: 2024,
      prob_up: 0.72,
      drivers: [
        { feature: 'eps_growth', label: 'EPS growth', contribution: 0.12 },
        { feature: 'roa', label: 'ROA', contribution: -0.05 },
      ],
    },
  },
});

describe('ModelSignals helpers', () => {
  it('colours probability: >=60% up, <=40% down, otherwise neutral', () => {
    expect(probTone(0.6)).toBe('up');
    expect(probTone(0.95)).toBe('up');
    expect(probTone(0.4)).toBe('down');
    expect(probTone(0.1)).toBe('down');
    expect(probTone(0.5)).toBe('neutral');
    expect(probTone(0.59)).toBe('neutral');
  });

  it('formats contributions with arrows and sign', () => {
    expect(formatContribution(0.123)).toMatchObject({ arrow: '↑', text: '+0.12' });
    expect(formatContribution(-0.05)).toMatchObject({ arrow: '↓', text: '-0.05' });
    expect(formatContribution(null)).toBeNull();
  });
});

describe('ModelSignals Component', () => {
  it('renders the trained earnings card with prediction, drivers, metrics and captions', () => {
    render(<ModelSignals models={trained()} />);

    const earnings = screen.getByTestId('model-earnings');
    expect(within(earnings).getByText('Earnings outlook')).toBeInTheDocument();
    const prob = within(earnings).getByTestId('earnings-probability');
    expect(prob).toHaveTextContent('72%');
    expect(prob).toHaveAttribute('data-tone', 'up');
    expect(within(earnings).getByText('for FY2025')).toBeInTheDocument();

    const drivers = within(earnings).getByTestId('earnings-drivers');
    expect(within(drivers).getByText('EPS growth')).toBeInTheDocument();
    expect(within(drivers).getByText(/↑ \+0\.12/)).toBeInTheDocument();
    expect(within(drivers).getByText(/↓ -0\.05/)).toBeInTheDocument();

    const footer = within(earnings).getByTestId('earnings-footer');
    expect(footer).toHaveTextContent('Test accuracy 61.0%');
    expect(footer).toHaveTextContent('AUC 0.66');
    expect(footer).toHaveTextContent('vs baseline 55.0%');
    expect(footer).toHaveTextContent('Walk-forward tested on FY2016–2024');

    const captions = screen.getAllByText('Experimental model — not investment advice.');
    expect(captions).toHaveLength(1);
    expect(screen.queryByText('Model not trained yet')).not.toBeInTheDocument();
  });

  it('colours a low probability red and a middling one neutral', () => {
    const models = trained();
    models.earnings!.prediction!.prob_up = 0.3;
    const { unmount } = render(<ModelSignals models={models} />);
    expect(screen.getByTestId('earnings-probability')).toHaveAttribute('data-tone', 'down');
    expect(screen.getByTestId('earnings-probability')).toHaveClass('text-rose-600');
    unmount();

    models.earnings!.prediction!.prob_up = 0.5;
    render(<ModelSignals models={models} />);
    expect(screen.getByTestId('earnings-probability')).toHaveAttribute('data-tone', 'neutral');
    expect(screen.getByTestId('earnings-probability')).toHaveClass('text-zinc-700');
  });

  it('shows "Model not trained yet" in the card when the whole payload is null', () => {
    render(<ModelSignals models={{ earnings: null }} />);
    const notTrained = screen.getAllByText('Model not trained yet');
    expect(notTrained).toHaveLength(1);
    expect(screen.getAllByText('Experimental model — not investment advice.')).toHaveLength(1);
    expect(screen.queryByTestId('earnings-probability')).not.toBeInTheDocument();
    expect(screen.queryByTestId('model-ranking')).not.toBeInTheDocument();
  });

  it('shows "Model not trained yet" when models itself is missing', () => {
    render(<ModelSignals models={null} />);
    expect(screen.getAllByText('Model not trained yet')).toHaveLength(1);
  });

  it('shows "No prediction for this company" when the ticker is missing from the model', () => {
    const models = trained();
    models.earnings!.prediction = null;
    render(<ModelSignals models={models} />);

    expect(screen.getByTestId('earnings-no-prediction')).toHaveTextContent('No prediction for this company');
    // Model-level summary is still shown for an untracked ticker.
    expect(screen.getByTestId('earnings-footer')).toHaveTextContent('Test accuracy 61.0%');
    expect(screen.queryByText('Model not trained yet')).not.toBeInTheDocument();
  });

  it('renders partial metrics without crashing and omits missing ones', () => {
    const models = trained();
    models.earnings!.metrics = { accuracy: 0.6 };
    render(<ModelSignals models={models} />);

    const footer = screen.getByTestId('earnings-footer');
    expect(footer).toHaveTextContent('Test accuracy 60.0%');
    expect(footer).not.toHaveTextContent('AUC');
    expect(footer).not.toHaveTextContent('baseline');
    expect(footer).toHaveTextContent('Walk-forward tested on FY2016–2024');

  });

  it('handles empty metrics, missing fy and non-finite values', () => {
    const models: ModelsResponse = {
      earnings: {
        model_version: null,
        trained_at: null,
        metrics: { accuracy: Number.NaN, auc: 'high' },
        prediction: {
          fy: null,
          prob_up: 0.5,
          drivers: [{ feature: 'roa', label: 'ROA', contribution: null }],
        },
      },
    };
    render(<ModelSignals models={models} />);

    expect(screen.getByText('for the next fiscal year')).toBeInTheDocument();
    expect(screen.getByTestId('earnings-drivers')).toHaveTextContent('ROA');
    expect(screen.getByTestId('earnings-footer')).not.toHaveTextContent('accuracy');
  });

  it('renders the loading state', () => {
    render(<ModelSignals loading={true} />);
    expect(screen.getByTestId('models-loading')).toBeInTheDocument();
    expect(screen.queryByTestId('model-signals')).not.toBeInTheDocument();
  });

  it('renders the error state with the message', () => {
    render(<ModelSignals error="API Error (500): boom" />);
    expect(screen.getByTestId('models-error')).toHaveTextContent('Failed to load model signals');
    expect(screen.getByText('API Error (500): boom')).toBeInTheDocument();
  });
});


describe('ModelSignals expandable details', () => {
  it('starts collapsed and toggles details from the button', () => {
    render(<ModelSignals models={trained()} />);
    const btn = screen.getByRole('button', { name: /show details/i });
    expect(btn).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByTestId('earnings-details')).not.toBeInTheDocument();

    fireEvent.click(btn);
    const details = screen.getByTestId('earnings-details');
    expect(screen.getByRole('button', { name: /hide details/i })).toHaveAttribute('aria-expanded', 'true');
    expect(within(details).getByText('The model leans toward earnings growth')).toBeInTheDocument();
    expect(within(details).getByText('Test accuracy')).toBeInTheDocument();
    expect(within(details).getByText('+6.0 pp')).toBeInTheDocument();
    expect(within(details).getByTestId('earnings-driver-bars')).toHaveTextContent('EPS growth');

    fireEvent.click(screen.getByRole('button', { name: /hide details/i }));
    expect(screen.queryByTestId('earnings-details')).not.toBeInTheDocument();
  });

  it('toggles when the card itself is clicked, but not when the details panel is clicked', () => {
    render(<ModelSignals models={trained()} />);
    fireEvent.click(screen.getByTestId('model-earnings'));
    const details = screen.getByTestId('earnings-details');
    fireEvent.click(details);
    expect(screen.getByTestId('earnings-details')).toBeInTheDocument();
  });

  it('has no toggle when there is no prediction', () => {
    render(<ModelSignals models={{ earnings: { ...trained().earnings!, prediction: null } }} />);
    expect(screen.queryByRole('button', { name: /details/i })).not.toBeInTheDocument();
  });
});
