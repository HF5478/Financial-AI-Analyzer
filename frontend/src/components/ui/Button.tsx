import React from 'react';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost';
export type ButtonSize = 'sm' | 'md';

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    'bg-action-gradient text-white shadow-glow-sm hover:shadow-glow hover:brightness-110 active:brightness-95 motion-safe:hover:-translate-y-px',
  secondary:
    'bg-surface text-zinc-800 ring-1 ring-inset ring-zinc-200 shadow-sm hover:bg-zinc-50 hover:ring-brand-300 hover:text-brand-700 dark:hover:text-brand-300 dark:hover:bg-zinc-100',
  ghost:
    'text-zinc-600 hover:bg-brand-50 hover:text-brand-700 dark:hover:bg-brand-500/15 dark:hover:text-brand-300',
};

const SIZES: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-xs gap-1.5',
  md: 'h-9 px-4 text-sm gap-2',
};

export type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'secondary', size = 'md', className = '', type = 'button', ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={[
        'inline-flex items-center justify-center rounded-lg font-medium',
        'transition-[background-color,box-shadow,color,filter,transform] duration-200 ease-smooth',
        'motion-safe:active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:shadow-none focus-visible:outline-offset-2',
        VARIANTS[variant],
        SIZES[size],
        className,
      ].join(' ')}
      {...rest}
    />
  );
});

export default Button;
