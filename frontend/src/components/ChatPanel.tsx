import React, { useState, useRef, useEffect } from 'react';
import { Send, RefreshCw, AlertCircle, MessageSquare } from 'lucide-react';
import { chatWithCompany, ChatResponse, ChatTurn } from '../api';
import { BackendType } from './BackendSelector';
import VerifiedText from './VerifiedText';
import Disclaimer from './Disclaimer';

export interface ChatPanelProps {
  ticker: string;
  fy: number;
  backend: BackendType;
  className?: string;
}

interface Message {
  role: 'user' | 'assistant';
  content: string;
  response?: ChatResponse;
}

const HISTORY_TURNS = 6;

export const ChatPanel: React.FC<ChatPanelProps> = ({ ticker, fy, backend, className = '' }) => {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  // Reset the conversation when the company or fiscal year changes.
  useEffect(() => {
    setMessages([]);
    setError(null);
  }, [ticker, fy]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages, loading]);

  const send = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const question = input.trim();
    if (!question || loading) return;

    const history: ChatTurn[] = messages
      .slice(-HISTORY_TURNS)
      .map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, { role: 'user', content: question }]);
    setInput('');
    setError(null);
    setLoading(true);
    try {
      const res = await chatWithCompany(ticker, { question, fy, backend, history });
      setMessages((prev) => [...prev, { role: 'assistant', content: res.answer, response: res }]);
    } catch (err: any) {
      setError(err?.message || 'The chat backend is unavailable. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={`rounded-2xl border border-zinc-200 bg-surface p-4 shadow-card sm:p-6 transition-shadow duration-200 hover:shadow-pop ${className}`} data-testid="chat-panel">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <h2 className="flex items-center gap-2 text-base font-semibold tracking-tight text-zinc-900">
          <MessageSquare className="w-4 h-4 text-indigo-600" />
          Ask about {ticker.toUpperCase()} · FY{fy}
        </h2>
        <span data-testid="chat-backend" className="text-xs font-medium text-zinc-600 bg-zinc-100 ring-1 ring-inset ring-zinc-200 rounded-md px-2 py-1">
          Backend: {backend}
        </span>
      </div>

      <div className="space-y-3 max-h-[28rem] overflow-y-auto mb-4" aria-live="polite">
        {messages.length === 0 && !loading && (
          <p className="text-sm text-zinc-500" data-testid="chat-empty">
            Ask a question about this company's reported numbers or 10-K. Answers use only the verified data.
          </p>
        )}
        {messages.map((m, i) =>
          m.role === 'user' ? (
            <div key={i} data-testid="chat-user" className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-gradient-to-br from-indigo-600 to-violet-600 px-3.5 py-2 text-sm text-white shadow-sm">
              {m.content}
            </div>
          ) : (
            <div key={i} data-testid="chat-assistant" className="max-w-[90%] rounded-2xl rounded-bl-md border border-zinc-200 bg-gradient-to-br from-zinc-50 to-surface shadow-card px-3.5 py-2 text-sm text-zinc-800">
              <VerifiedText text={m.content} mentions={m.response?.mentions} />
              {m.response && (
                <div className="mt-2 text-xs text-zinc-500 flex flex-wrap gap-x-3">
                  <span>{m.response.model}</span>
                  <span>{m.response.latency_s.toFixed(1)}s</span>
                  {m.response.unsupported_rate !== null && (
                    <span>Unsupported numbers: {(m.response.unsupported_rate * 100).toFixed(0)}%</span>
                  )}
                  {m.response.cited_ids.length > 0 && <span>Sources: {m.response.cited_ids.join(', ')}</span>}
                </div>
              )}
            </div>
          )
        )}
        {loading && (
          <div data-testid="chat-loading" className="flex items-center gap-2 text-sm text-zinc-500">
            <RefreshCw className="w-4 h-4 animate-spin motion-reduce:animate-none text-indigo-600" /> Thinking…
          </div>
        )}
        <div ref={endRef} />
      </div>

      {error && (
        <div role="alert" data-testid="chat-error" className="flex items-start gap-2 mb-3 p-3 bg-rose-50 border border-rose-200 rounded-lg text-sm text-rose-700">
          <AlertCircle className="w-4 h-4 mt-0.5 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={send} className="flex gap-2 mb-3">
        <input
          type="text"
          aria-label="Chat question"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="e.g. How did gross margin change?"
          maxLength={1000}
          className="flex-1 rounded-lg border border-zinc-300 bg-surface px-3 py-2 text-sm text-zinc-900 placeholder-zinc-500 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/30"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-[filter,opacity] hover:brightness-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Send className="w-4 h-4" /> Send
        </button>
      </form>
      <Disclaimer />
    </div>
  );
};

export default ChatPanel;
