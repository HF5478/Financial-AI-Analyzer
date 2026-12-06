import React, { useCallback, useEffect, useState } from 'react';
import {
  agentChat,
  getAgentStatus,
  LlmUnavailableError,
  type AgentChatResponse,
  type AgentStatus,
  type Citation,
  type View,
} from '../api';
import { ChatPane, type ChatEntry } from '../components/analyst/ChatPane';
import { WorkspacePane } from '../components/analyst/WorkspacePane';
import {
  applyAgentViews,
  clearUnpinned,
  displayOrder,
  moveItem,
  removeItem,
  togglePin,
  workspaceSummaries,
  type BoardItem,
} from '../components/analyst/boardState';
import { citationAnchorId, safeHref } from '../components/views/format';

export const BOARD_STORAGE_KEY = 'fin-analyzer.ai-analyst.board.v1';
export const CHAT_STORAGE_KEY = 'fin-analyzer.ai-analyst.chat.v1';

export const OFFLINE_MESSAGE = 'AI offline — add OPENROUTER_API_KEY to backend/.env';

const uid = (): string => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

/* Persistence: per-viewer convenience only. Every access is guarded, and the page works without storage. */
const loadJson = <T,>(key: string, fallback: T, check: (v: unknown) => v is T): T => {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed: unknown = JSON.parse(raw);
    return check(parsed) ? parsed : fallback;
  } catch {
    return fallback;
  }
};

const saveJson = (key: string, value: unknown): void => {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // storage unavailable or full: keep working in memory
  }
};

const isBoard = (v: unknown): v is BoardItem[] =>
  Array.isArray(v) &&
  v.every(
    (i) =>
      i &&
      typeof i === 'object' &&
      typeof (i as BoardItem).pinned === 'boolean' &&
      typeof (i as BoardItem).view?.id === 'string'
  );

const isChat = (v: unknown): v is ChatEntry[] =>
  Array.isArray(v) && v.every((e) => e && typeof e === 'object' && typeof (e as ChatEntry).content === 'string');

/** Scroll to the card element for a citation and flash it briefly; otherwise open a web source in a new tab. */
export const focusCitation = (c: Citation): void => {
  const el = document.getElementById(citationAnchorId(c.id));
  if (el) {
    if (typeof el.scrollIntoView === 'function') el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const classes = ['ring-2', 'ring-indigo-400', 'bg-indigo-50'];
    el.classList.add(...classes);
    window.setTimeout(() => el.classList.remove(...classes), 2000);
    return;
  }
  const href = safeHref(c.url);
  if (href) window.open(href, '_blank', 'noopener,noreferrer');
};

export const AIAnalyst: React.FC = () => {
  const [items, setItems] = useState<BoardItem[]>(() => loadJson(BOARD_STORAGE_KEY, [], isBoard));
  const [entries, setEntries] = useState<ChatEntry[]>(() => loadJson(CHAT_STORAGE_KEY, [], isChat));
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<AgentStatus | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getAgentStatus()
      .then((s) => {
        if (cancelled) return;
        setStatus(s);
        setOffline(!s.available);
      })
      .catch(() => {
        if (cancelled) return;
        setStatus(null);
        setOffline(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => saveJson(BOARD_STORAGE_KEY, items), [items]);
  useEffect(() => saveJson(CHAT_STORAGE_KEY, entries), [entries]);

  const handleResponse = useCallback((res: AgentChatResponse) => {
    setItems((prev) => applyAgentViews(prev, res.views as View[], res.remove_view_ids));
    setEntries((prev) => [
      ...prev,
      {
        id: uid(),
        role: 'assistant',
        content: res.reply,
        citations: res.citations,
        toolCalls: res.tool_calls,
        guard: res.guard,
      },
    ]);
  }, []);

  const send = async (text: string) => {
    const userEntry: ChatEntry = { id: uid(), role: 'user', content: text };
    const history = [...entries, userEntry]
      .filter((e) => e.role === 'user' || e.role === 'assistant')
      .map((e) => ({ role: e.role as 'user' | 'assistant', content: e.content }));
    setEntries((prev) => [...prev, userEntry]);
    setBusy(true);
    try {
      const res = await agentChat(history, workspaceSummaries(items));
      handleResponse(res);
    } catch (err) {
      if (err instanceof LlmUnavailableError) {
        setOffline(true);
        setEntries((prev) => [...prev, { id: uid(), role: 'error', content: OFFLINE_MESSAGE }]);
      } else {
        const message = err instanceof Error ? err.message : 'Something went wrong.';
        setEntries((prev) => [...prev, { id: uid(), role: 'error', content: `Request failed: ${message}` }]);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-7xl animate-fade-up space-y-4 px-4 py-6 sm:px-6 lg:px-8">
      {offline && (
        <div role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 shadow-sm dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
          {OFFLINE_MESSAGE}
        </div>
      )}

      <div className="flex flex-col gap-6 lg:flex-row">
        <div className={`min-h-0 lg:sticky lg:top-20 lg:w-[40%] lg:shrink-0 ${offline ? "lg:h-[calc(100vh-12rem)]" : "lg:h-[calc(100vh-8rem)]"}`}>
          <ChatPane
            entries={entries}
            busy={busy}
            offline={offline}
            onSend={send}
            onCitation={focusCitation}
            onClear={() => setEntries([])}
          />
        </div>

        <div className="flex-1 min-w-0">
          <WorkspacePane
            items={displayOrder(items)}
            onPin={(id) => setItems((prev) => togglePin(prev, id))}
            onRemove={(id) => setItems((prev) => removeItem(prev, id))}
            onMove={(id, dir) => setItems((prev) => moveItem(prev, id, dir))}
            onClear={() => setItems((prev) => clearUnpinned(prev))}
          />
        </div>
      </div>

      <p className="text-center pt-2 text-xs text-zinc-500">
        <span className="sr-only">Educational analysis. Not investment advice.</span>
        {status?.available && status.model && <span className="ml-2 text-zinc-500">Model: {status.model}</span>}
      </p>
    </div>
  );
};

export default AIAnalyst;
