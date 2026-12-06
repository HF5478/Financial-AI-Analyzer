import React from 'react';
import { Cpu, ShieldCheck } from 'lucide-react';

export type BackendType = 'local' | 'openrouter' | 'gemini';

interface BackendSelectorProps {
  backend: BackendType;
  onBackendChange: (backend: BackendType) => void;
  judge: boolean;
  onJudgeChange: (judge: boolean) => void;
  className?: string;
  disabled?: boolean;
}

export const BackendSelector: React.FC<BackendSelectorProps> = ({
  backend,
  onBackendChange,
  judge,
  onJudgeChange,
  className = '',
  disabled = false,
}) => {
  return (
    <div
      className={`flex flex-wrap items-center gap-3 rounded-xl border border-zinc-200 bg-surface/90 p-2 pl-2.5 text-sm shadow-card ring-1 ring-inset ring-brand-100 dark:ring-brand-500/20 ${className}`}
    >
      <div className="flex items-center gap-2 text-zinc-700">
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-brand-gradient text-white shadow-glow-sm">
          <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
        <label htmlFor="backend-select" className="font-semibold text-xs text-zinc-500 uppercase tracking-wider">
          LLM Backend:
        </label>
        <select
          id="backend-select"
          value={backend}
          onChange={(e) => onBackendChange(e.target.value as BackendType)}
          disabled={disabled}
          className="rounded-md border border-zinc-300 bg-surface px-2.5 py-1 text-sm font-medium text-zinc-800 transition-[border-color,box-shadow] duration-150 hover:border-brand-300 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/40 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <option value="local">Local (LM Studio / 4B)</option>
          <option value="openrouter">OpenRouter (DeepSeek / API)</option>
          <option value="gemini">Google Gemini (API)</option>
        </select>
      </div>

      <div className="hidden h-4 w-px bg-zinc-200 sm:block" aria-hidden="true" />

      <label className="flex cursor-pointer select-none items-center gap-2 rounded-md px-1.5 py-1 text-zinc-700 transition-colors duration-150 hover:bg-brand-50 dark:hover:bg-brand-500/10">
        <input
          type="checkbox"
          checked={judge}
          onChange={(e) => onJudgeChange(e.target.checked)}
          disabled={disabled}
          className="h-4 w-4 cursor-pointer rounded border-zinc-300 accent-brand-600 focus-visible:outline-offset-2 disabled:cursor-not-allowed"
        />
        <span className="flex items-center gap-1 text-xs font-medium">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
          LLM-as-a-Judge
        </span>
      </label>
    </div>
  );
};

export default BackendSelector;
