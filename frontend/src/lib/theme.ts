import { useEffect, useState } from 'react';

export type ThemeMode = 'light' | 'dark';

const STORAGE_KEY = 'theme';
const EVENT = 'app-theme-change';

function systemPrefersDark(): boolean {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  } catch {
    return false;
  }
}

/** Saved choice wins; otherwise follow the system preference. */
export function readTheme(): ThemeMode {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // storage unavailable (private mode): fall back to system
  }
  return systemPrefersDark() ? 'dark' : 'light';
}

export function applyTheme(mode: ThemeMode): void {
  document.documentElement.classList.toggle('dark', mode === 'dark');
  try {
    localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // ignore write failures
  }
  window.dispatchEvent(new Event(EVENT));
}

/** Current theme, kept in sync with toggles and charts. */
export function useThemeMode(): ThemeMode {
  const [mode, setMode] = useState<ThemeMode>(() =>
    document.documentElement.classList.contains('dark') ? 'dark' : 'light',
  );
  useEffect(() => {
    const sync = () => setMode(document.documentElement.classList.contains('dark') ? 'dark' : 'light');
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return mode;
}

/** Chart palette resolved per theme (recharts needs concrete colours). */
export function useChartColors() {
  const dark = useThemeMode() === 'dark';
  return dark
    ? { grid: '#3f3f46', axis: '#a1a1aa', tooltipBg: '#18181b', tooltipBorder: '#3f3f46', series: ['#818cf8', '#34d399', '#fbbf24', '#f87171', '#a78bfa'] }
    : { grid: '#e4e4e7', axis: '#71717a', tooltipBg: '#ffffff', tooltipBorder: '#e4e4e7', series: ['#4f46e5', '#059669', '#d97706', '#e11d48', '#7c3aed'] };
}
