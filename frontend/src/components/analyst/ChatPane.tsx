import React, { useEffect, useRef, useState } from 'react';
import { Loader2, Send, Trash2, AlertTriangle, CheckCircle2, Sparkles } from 'lucide-react';
import type { Citation, Guard, ToolCall } from '../../api';
import { Markdown } from './Markdown';

export interface ChatEntry {
  id: string;
  role: 'user' | 'assistant' | 'error';
  content: string;
  citations?: Citation[];
  toolCalls?: ToolCall[];
  guard?: Guard;
}

export const SUGGESTED_PROMPTS: string[] = [
  'Compare AAPL, MSFT and NVDA on margins and risk',
  "How has NVDA's stock moved over 5 years vs the S&P 500?",
  "What do Tesla's latest 10-K risk factors say about competition?",
  "Screen for companies with Altman Z'' below 1.1",
];

export interface ChatPaneProps {
  entries: ChatEntry[];
  busy: boolean;
  offline: boolean;
  onSend: (text: string) => void;
  onCitation: (c: Citation) => void;
  onClear: () => void;
}

export const GuardBadge: React.FC<{ guard: Guard }> = ({ guard }) => {
  if (guard.numbers_cited === 0) {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-2xs font-medium bg-zinc-100 text-zinc-600">
        No figures cited
      </span>
    );
  }
  const clean = guard.unverified.length === 0;
  const tip = clean
    ? `All ${guard.numbers_cited} numbers match tool results`
    : `Not verified against tool results:\n${guard.unverified.join('\n')}`;
  return (
    <span
      title={tip}
      data-testid="guard-badge"
      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-2xs font-semibold ${
        clean ? 'bg-emerald-50 text-emerald-800 border border-emerald-200' : 'bg-amber-50 text-amber-800 border border-amber-300'
      }`}
    >
      {clean ? <CheckCircle2 className="w-3 h-3" aria-hidden="true" /> : <AlertTriangle className="w-3 h-3" aria-hidden="true" />}
      {guard.verified}/{guard.numbers_cited} numbers verified
    </span>
  );
};

const ToolTrace: React.FC<{ calls: ToolCall[] }> = ({ calls }) => {
  if (calls.length === 0) return null;
  const names = Array.from(new Set(calls.map((c) => c.name))).join(', ');
  return (
    <details className="text-2xs text-zinc-500">
      <summary className="cursor-pointer select-none hover:text-zinc-700">Used: {names}</summary>
      <ul className="mt-1 space-y-0.5 font-mono">
        {calls.map((c, i) => (
          <li key={i} className={c.ok ? '' : 'text-rose-600'}>
            {c.name} · {c.ms} ms{c.ok ? '' : ' · failed'}
          </li>
        ))}
      </ul>
    </details>
  );
};

const Sources: React.FC<{ citations: Citation[]; onCitation: (c: Citation) => void }> = ({ citations, onCitation }) => (
  <details className="text-2xs text-zinc-500">
    <summary className="cursor-pointer select-none hover:text-zinc-700">Sources ({citations.length})</summary>
    <ol className="mt-1 space-y-1 list-decimal pl-4">
      {citations.map((c) => (
        <li key={c.id}>
          <button type="button" onClick={() => onCitation(c)} className="text-left font-medium text-brand-700 underline-offset-2 hover:underline dark:text-brand-300">
            {c.title}
          </button>
          {c.snippet && <span className="block text-zinc-500">{c.snippet}</span>}
        </li>
      ))}
    </ol>
  </details>
);

export const ChatPane: React.FC<ChatPaneProps> = ({ entries, busy, offline, onSend, onCitation, onClear }) => {
  const [draft, setDraft] = useState('');
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = listRef.current;
    if (el && typeof el.scrollTo === 'function') el.scrollTo({ top: el.scrollHeight });
  }, [entries.length, busy]);

  const submit = (text: string) => {
    const t = text.trim();
    if (!t || busy || offline) return;
    onSend(t);
    setDraft('');
  };

  return (
    <section aria-label="Chat" className="flex h-full min-h-[28rem] flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-surface shadow-card">
      <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-brand-gradient text-white shadow-glow-sm">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <h2 className="text-sm font-semibold text-zinc-900">Chat</h2>
        </div>
        {entries.length > 0 && (
          <button
            type="button"
            onClick={onClear}
            className="inline-flex items-center gap-1 text-xs text-zinc-500 hover:text-zinc-800"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
            Clear chat
          </button>
        )}
      </div>

      <div ref={listRef} className="flex-1 overflow-y-auto px-4 py-4 space-y-4" data-testid="chat-messages">
        {entries.length === 0 && (
          <div className="space-y-3">
            <p className="text-sm text-zinc-600">
              Ask about any S&amp;P 500 company. Numbers come from the data tools and are shown on the board.
            </p>
            <div className="flex flex-col gap-2">
              {SUGGESTED_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  disabled={offline || busy}
                  onClick={() => submit(p)}
                  className="text-left text-sm px-3 py-2 rounded-xl border border-zinc-200 bg-zinc-50 text-zinc-700 transition-[background-color,border-color,color,transform] duration-200 ease-smooth hover:border-brand-300 hover:bg-brand-50 hover:text-brand-800 motion-safe:hover:-translate-y-px disabled:opacity-50 disabled:cursor-not-allowed dark:hover:border-brand-500/40 dark:hover:bg-brand-500/10 dark:hover:text-brand-200"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        )}

        {entries.map((e) => {
          if (e.role === 'user') {
            return (
              <div key={e.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-md bg-action-gradient px-3.5 py-2 text-sm text-white shadow-glow-sm whitespace-pre-wrap break-words">
                  {e.content}
                </div>
              </div>
            );
          }
          if (e.role === 'error') {
            return (
              <div key={e.id} role="alert" className="max-w-[90%] rounded-lg border border-rose-200 bg-rose-50 text-rose-800 text-sm px-3 py-2">
                {e.content}
              </div>
            );
          }
          return (
            <div key={e.id} className="space-y-2 max-w-[95%]">
              <Markdown text={e.content} citations={e.citations} onCitation={onCitation} />
              <div className="flex flex-wrap items-center gap-2">
                {e.guard && <GuardBadge guard={e.guard} />}
              </div>
              {e.toolCalls && <ToolTrace calls={e.toolCalls} />}
              {e.citations && e.citations.length > 0 && <Sources citations={e.citations} onCitation={onCitation} />}
            </div>
          );
        })}

        {busy && (
          <div role="status" className="flex items-center gap-2 text-sm text-zinc-500">
            <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
            thinking…
          </div>
        )}
      </div>

      <form
        className="border-t border-zinc-200 bg-surface p-3 flex items-end gap-2"
        onSubmit={(ev) => {
          ev.preventDefault();
          submit(draft);
        }}
      >
        <textarea
          aria-label="Message the AI analyst"
          value={draft}
          disabled={offline}
          rows={2}
          onChange={(ev) => setDraft(ev.target.value)}
          onKeyDown={(ev) => {
            if (ev.key === 'Enter' && !ev.shiftKey) {
              ev.preventDefault();
              submit(draft);
            }
          }}
          placeholder={offline ? 'AI offline' : 'Ask about a company, compare tickers, search filings…'}
          className="flex-1 resize-none rounded-xl border border-zinc-300 bg-surface px-3 py-2 text-sm text-zinc-900 placeholder-zinc-500 transition-[border-color,box-shadow] duration-150 hover:border-brand-300 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30 disabled:bg-zinc-100 disabled:text-zinc-500"
        />
        <button
          type="submit"
          aria-label="Send"
          disabled={offline || busy || draft.trim() === ''}
          className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-action-gradient text-white shadow-glow-sm transition-[box-shadow,filter,transform] duration-200 ease-smooth hover:shadow-glow hover:brightness-110 active:brightness-95 motion-safe:active:scale-95 disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none"
        >
          <Send className="w-4 h-4" aria-hidden="true" />
        </button>
      </form>
    </section>
  );
};

export default ChatPane;
