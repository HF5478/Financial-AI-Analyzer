import { describe, it, expect, vi, afterEach } from 'vitest';
import { agentChat, getAgentStatus, LlmUnavailableError } from './api';

afterEach(() => vi.unstubAllGlobals());

describe('agent API client', () => {
  it('posts messages and workspace to /api/agent/chat', async () => {
    const fn = vi.fn(async () => ({ ok: true, status: 200, statusText: 'OK', json: async () => ({ reply: 'hi' }) }));
    vi.stubGlobal('fetch', fn);
    const out = await agentChat([{ role: 'user', content: 'x' }], [{ id: 'a', type: 'kpi', title: 'A' }]);
    expect(out).toEqual({ reply: 'hi' });
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/api/agent/chat');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual({
      messages: [{ role: 'user', content: 'x' }],
      workspace: [{ id: 'a', type: 'kpi', title: 'A' }],
    });
  });

  it('maps a 503 to a typed llm_unavailable error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false,
      status: 503,
      statusText: 'Service Unavailable',
      json: async () => ({ error: 'llm_unavailable', message: 'no key' }),
    })));
    const err = await agentChat([], []).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(LlmUnavailableError);
    expect((err as LlmUnavailableError).code).toBe('llm_unavailable');
    expect((err as Error).message).toBe('no key');
  });

  it('reads the agent status', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      status: 200,
      statusText: 'OK',
      json: async () => ({ available: true, model: 'm', web_search: true }),
    })));
    expect(await getAgentStatus()).toEqual({ available: true, model: 'm', web_search: true });
  });
});
