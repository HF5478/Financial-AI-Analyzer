import defaultTheme from 'tailwindcss/defaultTheme';

// Neutral scale, surfaces, brand and chart colours are driven by CSS variables
// (see src/index.css), so utilities like `zinc-*`, `bg-surface`, `brand-*` and
// `chart-*` can be re-tuned in one place without touching components.
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;
const scale = (prefix, steps) =>
  Object.fromEntries(steps.map((n) => [n, v(`${prefix}-${n}`)]));

const STEPS = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950];
const zinc = scale('zinc', STEPS);
const brand = scale('brand', STEPS);
const chart = Object.fromEntries([1, 2, 3, 4, 5].map((n) => [n, v(`chart-${n}`)]));

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', ...defaultTheme.fontFamily.sans],
        mono: ['"JetBrains Mono"', ...defaultTheme.fontFamily.mono],
      },
      colors: {
        zinc,
        surface: v('surface'),
        /** Brand hue (indigo). Use `brand-600` for solid fills, `brand-700` / `dark:brand-300` for text. */
        brand,
        /** Categorical palette for charts and tags; mirrors the chart colours in lib/theme.ts. */
        chart,
      },
      backgroundImage: {
        /** Decorative multi-stop gradient: logo tiles, hero strips, accent bars. */
        'brand-gradient':
          'linear-gradient(135deg, rgb(var(--grad-start)) 0%, rgb(var(--grad-mid)) 55%, rgb(var(--grad-end)) 100%)',
        /** Text-safe gradient for filled buttons and chips (white text passes AA). */
        'action-gradient':
          'linear-gradient(135deg, rgb(var(--grad-start)) 0%, rgb(var(--grad-mid)) 100%)',
        /** Soft tinted wash for hero surfaces and empty states. */
        'brand-wash':
          'linear-gradient(135deg, rgb(var(--brand-50) / 1) 0%, rgb(var(--brand-100) / 0.6) 100%)',
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      boxShadow: {
        card: '0 1px 2px 0 rgb(0 0 0 / 0.04), 0 1px 3px 0 rgb(0 0 0 / 0.06)',
        pop: '0 8px 24px -6px rgb(0 0 0 / 0.12), 0 2px 6px -2px rgb(0 0 0 / 0.08)',
        soft: '0 12px 32px -14px rgb(15 23 42 / 0.22), 0 4px 10px -4px rgb(15 23 42 / 0.08)',
        glow: '0 10px 24px -10px rgb(var(--grad-start) / 0.55)',
        'glow-sm': '0 6px 16px -8px rgb(var(--grad-start) / 0.5)',
      },
      keyframes: {
        'fade-up': {
          '0%': { opacity: '0', transform: 'translateY(4px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'fade-in': {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        'scale-in': {
          '0%': { opacity: '0', transform: 'scale(0.98) translateY(4px)' },
          '100%': { opacity: '1', transform: 'scale(1) translateY(0)' },
        },
      },
      animation: {
        'fade-up': 'fade-up 200ms ease-out both',
        'fade-in': 'fade-in 180ms ease-out both',
        'scale-in': 'scale-in 220ms cubic-bezier(0.2, 0.8, 0.2, 1) both',
      },
      transitionTimingFunction: {
        smooth: 'cubic-bezier(0.2, 0.8, 0.2, 1)',
      },
    },
  },
  plugins: [],
};
