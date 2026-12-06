import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react';
import AIAnalyst, { BOARD_STORAGE_KEY, CHAT_STORAGE_KEY, OFFLINE_MESSAGE } from './AIAnalyst';
import type { AgentChatResponse, AgentStatus, View } from '../api';
import { installMemoryLocalStorage } from '../test/storage';

installMemoryLocalStorage();

vi.mock('recharts', async () => {
  const original = await vi.importActual<Record<string, any>>('recharts');
  return {
    ...original,
    ResponsiveContainer: ({ children }: { children?: React.ReactNode }) => (
      <div style={{ width: 800, height: 400 }}>{children}</div>
    ),
  };
});

const ONLINE: AgentStatus = { available: true, model: 'test-model', web_search: false };
const OFFLINE_STATUS: AgentStatus = { available: false, model: null, web_search: false };

const kpiView = (id: string, title: string): View => ({
  id,
  type: 'kpi',
  title,
  source: 'test',
  data: { ticker: 'AAPL', items: [{ label: 'Price', value: 189.3, unit: 'usd', change_pct: 1.2 }] },
});

const quoteView: View = {
  id: 'quotes-1',
  type: 'filing_quotes',
  title: 'TSLA competition',
  source: '10-K',
  data: {
    quotes: [{ ticker: 'TSLA', fy: 2024, section: 'Item 1A', text: 'Competition is intense.', citation_id: '1' }],
  },
};

const chatResponse = (overrides: Partial<AgentChatResponse> = {}): AgentChatResponse => ({
  reply: 'Tesla faces intense competition [1].\n\n**Key point:** margins are under pressure.',
  views: [quoteView],
  remove_view_ids: [],
  citations: [
    {
      id: '1',
      kind: '10k',
      title: 'TSLA 10-K FY2024 Item 1A',
      url: null,
      ticker: 'TSLA',
      fy: 2024,
      section: 'Item 1A',
      snippet: 'Competition is intense.',
    },
  ],
  tool_calls: [{ name: 'search_10k', args: { ticker: 'TSLA' }, ok: true, ms: 120 }],
  guard: { numbers_cited: 2, verified: 2, unverified: [] },
  model: 'test-model',
  ...overrides,
});

type Reply = { status: number; body: unknown };

/** Route fetch by URL: status endpoint returns `status`; chat endpoint pops queued replies (last one repeats). */
const installFetch = (status: AgentStatus | 'error', replies: Reply[] = []) => {
  const queue = [...replies];
  const fn = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/agent/status')) {
      if (status === 'error') throw new TypeError('Failed to fetch');
      return { ok: true, status: 200, statusText: 'OK', json: async () => status };
    }
    if (url.endsWith('/agent/chat')) {
      const next = queue.length > 1 ? queue.shift()! : queue[0];
      return { ok: next.status < 400, status: next.status, statusText: '', json: async () => next.body };
    }
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
};

const chatCalls = (fn: ReturnType<typeof installFetch>) =>
  fn.mock.calls.filter(([u]) => String(u).endsWith('/agent/chat'));

const sendMessage = async (text: string) => {
  const box = screen.getByLabelText('Message the AI analyst');
  fireEvent.change(box, { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
};

const cardTitles = () => screen.queryAllByRole('article').map((a) => a.getAttribute('aria-label'));

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('AIAnalyst offline state', () => {
  it('shows the offline banner, disables input, and still offers prompts and an empty board explainer', async () => {
    installFetch(OFFLINE_STATUS);
    render(<AIAnalyst />);
    expect(await screen.findByText(OFFLINE_MESSAGE)).toBeInTheDocument();
    expect(screen.getByLabelText('Message the AI analyst')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Compare AAPL, MSFT and NVDA on margins and risk' })).toBeDisabled();
    expect(screen.getByText('The board is empty')).toBeInTheDocument();
    expect(screen.getByText('Educational analysis. Not investment advice.')).toBeInTheDocument();
  });

  it('treats a failed status request as offline', async () => {
    installFetch('error');
    render(<AIAnalyst />);
    expect(await screen.findByText(OFFLINE_MESSAGE)).toBeInTheDocument();
  });

  it('shows the offline banner when a chat request answers 503', async () => {
    const fn = installFetch(ONLINE, [{ status: 503, body: { error: 'llm_unavailable', message: 'no key' } }]);
    render(<AIAnalyst />);
    await waitFor(() => expect(screen.getByLabelText('Message the AI analyst')).toBeEnabled());
    await sendMessage('Hello there');
    expect(await screen.findByRole('alert')).toHaveTextContent(OFFLINE_MESSAGE);
    expect(screen.getByLabelText('Message the AI analyst')).toBeDisabled();
    expect(chatCalls(fn)).toHaveLength(1);
  });
});

describe('AIAnalyst conversation and board', () => {
  it('sends history and workspace, renders returned views, a citation chip and a guard badge', async () => {
    const fn = installFetch(ONLINE, [{ status: 200, body: chatResponse() }]);
    render(<AIAnalyst />);
    await sendMessage('What do Tesla risk factors say about competition?');

    expect(await screen.findByRole('article', { name: 'TSLA competition' })).toBeInTheDocument();
    const [, init] = chatCalls(fn)[0];
    const body = JSON.parse(String((init as RequestInit).body));
    expect(body.messages).toEqual([
      { role: 'user', content: 'What do Tesla risk factors say about competition?' },
    ]);
    expect(body.workspace).toEqual([]);

    expect(screen.getByRole('button', { name: 'Citation 1: TSLA 10-K FY2024 Item 1A' })).toHaveTextContent('[1]');
    expect(screen.getByTestId('guard-badge')).toHaveTextContent('2/2 numbers verified');
    expect(screen.getByText('Used: search_10k')).toBeInTheDocument();
    expect(screen.getByText('Key point:')).toBeInTheDocument();
  });

  it('sends the full history and current board summaries on the next turn', async () => {
    const fn = installFetch(ONLINE, [
      { status: 200, body: chatResponse() },
      { status: 200, body: chatResponse({ views: [], reply: 'Follow-up answer.' }) },
    ]);
    render(<AIAnalyst />);
    await sendMessage('First question');
    await screen.findByRole('article', { name: 'TSLA competition' });
    await sendMessage('Second question');
    await screen.findByText('Follow-up answer.');

    const [, init] = chatCalls(fn)[1];
    const body = JSON.parse(String((init as RequestInit).body));
    expect(body.messages.map((m: { role: string }) => m.role)).toEqual(['user', 'assistant', 'user']);
    expect(body.workspace).toEqual([{ id: 'quotes-1', type: 'filing_quotes', title: 'TSLA competition' }]);
  });

  it('replaces a view with the same id in place', async () => {
    installFetch(ONLINE, [
      { status: 200, body: chatResponse({ views: [kpiView('k1', 'AAPL price v1'), kpiView('k2', 'Other')] }) },
      { status: 200, body: chatResponse({ views: [kpiView('k1', 'AAPL price v2')], reply: 'Updated.' }) },
    ]);
    render(<AIAnalyst />);
    await sendMessage('first');
    await screen.findByRole('article', { name: 'AAPL price v1' });
    await sendMessage('update it');
    await screen.findByText('Updated.');
    expect(cardTitles()).toEqual(['AAPL price v2', 'Other']);
  });

  it('prepends new ids and removes views named in remove_view_ids', async () => {
    installFetch(ONLINE, [
      { status: 200, body: chatResponse({ views: [kpiView('k1', 'First card')] }) },
      { status: 200, body: chatResponse({ views: [kpiView('k2', 'Second card')], reply: 'two' }) },
      { status: 200, body: chatResponse({ views: [], remove_view_ids: ['k1'], reply: 'three' }) },
    ]);
    render(<AIAnalyst />);
    await sendMessage('one');
    await screen.findByRole('article', { name: 'First card' });
    await sendMessage('two');
    await screen.findByRole('article', { name: 'Second card' });
    expect(cardTitles()).toEqual(['Second card', 'First card']);
    await sendMessage('three');
    await screen.findByText('three');
    expect(cardTitles()).toEqual(['Second card']);
  });

  it('keeps a pinned view through Clear board and removes unpinned ones', async () => {
    installFetch(ONLINE, [
      { status: 200, body: chatResponse({ views: [kpiView('k1', 'Keep me'), kpiView('k2', 'Drop me')] }) },
    ]);
    render(<AIAnalyst />);
    await sendMessage('go');
    await screen.findByRole('article', { name: 'Keep me' });

    fireEvent.click(screen.getByRole('button', { name: 'Pin Keep me' }));
    expect(screen.getByRole('button', { name: 'Unpin Keep me' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Clear board' }));

    expect(cardTitles()).toEqual(['Keep me']);
  });

  it('pinned views are not removed by remove_view_ids', async () => {
    installFetch(ONLINE, [
      { status: 200, body: chatResponse({ views: [kpiView('k1', 'Pinned one')] }) },
      { status: 200, body: chatResponse({ views: [], remove_view_ids: ['k1'], reply: 'removed?' }) },
    ]);
    render(<AIAnalyst />);
    await sendMessage('a');
    await screen.findByRole('article', { name: 'Pinned one' });
    fireEvent.click(screen.getByRole('button', { name: 'Pin Pinned one' }));
    await sendMessage('b');
    await screen.findByText('removed?');
    expect(cardTitles()).toEqual(['Pinned one']);
  });

  it('removes a card with its remove button and expands it in a dialog', async () => {
    installFetch(ONLINE, [{ status: 200, body: chatResponse({ views: [kpiView('k1', 'Card A')] }) }]);
    render(<AIAnalyst />);
    await sendMessage('go');
    await screen.findByRole('article', { name: 'Card A' });

    fireEvent.click(screen.getByRole('button', { name: 'Expand Card A' }));
    const dialog = screen.getByRole('dialog', { name: 'Card A' });
    expect(within(dialog).getByText('$189.3')).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Remove Card A' }));
    expect(cardTitles()).toEqual([]);
  });

  it('shows an amber guard badge with unverified numbers in its tooltip', async () => {
    installFetch(ONLINE, [
      {
        status: 200,
        body: chatResponse({ guard: { numbers_cited: 3, verified: 2, unverified: ['14.2%'] }, views: [] }),
      },
    ]);
    render(<AIAnalyst />);
    await sendMessage('check');
    const badge = await screen.findByTestId('guard-badge');
    expect(badge).toHaveTextContent('2/3 numbers verified');
    expect(badge).toHaveClass('bg-amber-50');
    expect(badge).toHaveAttribute('title', expect.stringContaining('14.2%'));
  });

  it('clicking a citation chip highlights the matching quote on the board', async () => {
    installFetch(ONLINE, [{ status: 200, body: chatResponse() }]);
    render(<AIAnalyst />);
    await sendMessage('risk');
    await screen.findByRole('article', { name: 'TSLA competition' });
    const anchor = document.getElementById('cite-1');
    expect(anchor).not.toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /Citation 1/ }));
    expect(anchor).toHaveClass('ring-2');
  });

  it('persists the board and chat in localStorage and restores them on mount', async () => {
    installFetch(ONLINE, [{ status: 200, body: chatResponse({ views: [kpiView('k1', 'Saved card')] }) }]);
    const first = render(<AIAnalyst />);
    await sendMessage('save this');
    await screen.findByRole('article', { name: 'Saved card' });
    expect(window.localStorage.getItem(BOARD_STORAGE_KEY)).toContain('Saved card');
    expect(window.localStorage.getItem(CHAT_STORAGE_KEY)).toContain('save this');
    first.unmount();

    installFetch(ONLINE);
    render(<AIAnalyst />);
    expect(await screen.findByRole('article', { name: 'Saved card' })).toBeInTheDocument();
    expect(screen.getByText('save this')).toBeInTheDocument();
  });

  it('ignores corrupt localStorage instead of crashing', () => {
    window.localStorage.setItem(BOARD_STORAGE_KEY, '{not json');
    window.localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify({ nope: true }));
    installFetch(ONLINE);
    render(<AIAnalyst />);
    expect(screen.getByText('The board is empty')).toBeInTheDocument();
  });
});
