import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import App from './App';
import { installMemoryLocalStorage } from './test/storage';

installMemoryLocalStorage();

const installFetch = () => {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const body = url.endsWith('/agent/status')
      ? { available: false, model: null, web_search: false }
      : url.endsWith('/health')
        ? { sec_reachable: true, lmstudio_reachable: false, openrouter_configured: false, judge_enabled: false }
        : [];
    return { ok: true, status: 200, statusText: 'OK', json: async () => body };
  });
  vi.stubGlobal('fetch', fn);
  return fn;
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe('App page switch', () => {
  it('switches between the Dashboard and the AI Analyst window', async () => {
    installFetch();
    render(<App />);

    const analystTab = screen.getByRole('button', { name: 'AI Analyst' });
    const dashboardTab = screen.getByRole('button', { name: 'Dashboard' });
    expect(dashboardTab).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /Compare/ })).toBeInTheDocument();

    fireEvent.click(analystTab);
    expect(analystTab).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Educational analysis. Not investment advice.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/AI offline/)).toBeInTheDocument());

    fireEvent.click(dashboardTab);
    expect(dashboardTab).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText('Educational analysis. Not investment advice.')).toBeNull();
    expect(screen.getByRole('button', { name: /Compare/ })).toBeInTheDocument();
  });
});
