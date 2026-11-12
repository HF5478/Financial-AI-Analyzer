import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { ChatPanel } from './ChatPanel';

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const ask = (text: string) => {
  fireEvent.change(screen.getByLabelText('Chat question'), { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: /send/i }));
};

describe('ChatPanel', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('shows backend, empty state and disclaimer', () => {
    render(<ChatPanel ticker="AAPL" fy={2024} backend="openrouter" />);
    expect(screen.getByTestId('chat-backend')).toHaveTextContent('openrouter');
    expect(screen.getByTestId('chat-empty')).toBeInTheDocument();
    expect(screen.getByText(/Not investment advice/i)).toBeInTheDocument();
  });

  it('sends question and renders highlighted answer', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({
        answer: 'Revenue was $383.3 billion [revenue.FY2024].',
        mentions: [
          { text: '$383.3 billion', start: 12, end: 26, value: 383.3, unit: 'USD', decimals: 1, status: 'verified', entry_id: 'revenue.FY2024' },
        ],
        unsupported_rate: 0,
        model: 'mock-4b',
        latency_s: 0.4,
        cited_ids: ['revenue.FY2024'],
      })
    );
    render(<ChatPanel ticker="AAPL" fy={2024} backend="local" />);
    ask('Revenue?');
    expect(await screen.findByText('$383.3 billion')).toHaveAttribute('data-status', 'verified');

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain('/companies/AAPL/chat');
    expect(JSON.parse(init.body)).toEqual({ question: 'Revenue?', fy: 2024, backend: 'local', history: [] });
    expect(screen.getByTestId('chat-user')).toHaveTextContent('Revenue?');
    expect(screen.getByText(/Sources: revenue.FY2024/)).toBeInTheDocument();
  });

  it('shows a clear error when the backend is unavailable', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: "Backend 'local' unavailable: refused" }, 503));
    render(<ChatPanel ticker="AAPL" fy={2024} backend="local" />);
    ask('Hello?');
    expect(await screen.findByTestId('chat-error')).toHaveTextContent('unavailable');
    expect(screen.queryByTestId('chat-loading')).not.toBeInTheDocument();
  });

  it('ignores blank questions', () => {
    render(<ChatPanel ticker="AAPL" fy={2024} backend="local" />);
    ask('   ');
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
