import React from 'react';
import { Cpu, ShieldCheck } from 'lucide-react';

export type BackendType = 'local' | 'openrouter';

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
    <div className={`flex flex-wrap items-center gap-3 rounded-xl border border-zinc-200 bg-surface p-2 text-sm shadow-card ${className}`}>
      <div className="flex items-center gap-1.5 text-zinc-700">
        <Cpu className="w-4 h-4 text-indigo-600" />
        <label htmlFor="backend-select" className="font-medium text-xs text-zinc-500 uppercase tracking-wider">
          LLM Backend:
        </label>
        <select
          id="backend-select"
          value={backend}
          onChange={(e) => onBackendChange(e.target.value as BackendType)}
          disabled={disabled}
          className="border border-zinc-300 rounded px-2.5 py-1 text-sm bg-surface font-medium text-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
        >
          <option value="local">Local (LM Studio / 4B)</option>
          <option value="openrouter">OpenRouter (DeepSeek / API)</option>
        </select>
      </div>

      <div className="h-4 w-px bg-zinc-200 hidden sm:block" />

      <label className="flex items-center gap-2 cursor-pointer select-none text-zinc-700">
        <input
          type="checkbox"
          checked={judge}
          onChange={(e) => onJudgeChange(e.target.checked)}
          disabled={disabled}
          className="w-4 h-4 text-indigo-600 rounded border-zinc-300 focus:ring-indigo-500 cursor-pointer"
        />
        <span className="flex items-center gap-1 text-xs font-medium">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
          LLM-as-a-Judge
        </span>
      </label>
    </div>
  );
};

export default BackendSelector;
