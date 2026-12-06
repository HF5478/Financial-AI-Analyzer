import React from 'react';

export type CardProps = React.HTMLAttributes<HTMLDivElement> & {
  /** Use `flat` for nested panels that should not lift off the surface. */
  flat?: boolean;
  padded?: boolean;
};

export const Card = React.forwardRef<HTMLDivElement, CardProps>(function Card(
  { flat = false, padded = true, className = '', children, ...rest },
  ref,
) {
  return (
    <div
      ref={ref}
      className={[
        'rounded-xl border border-zinc-200 bg-surface text-zinc-900',
        flat ? '' : 'shadow-card',
        padded ? 'p-5' : '',
        '',
        className,
      ].join(' ')}
      {...rest}
    >
      {children}
    </div>
  );
});

export default Card;
