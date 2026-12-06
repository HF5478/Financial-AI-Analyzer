import { useEffect, useRef, useState } from 'react';
import type { RefObject } from 'react';

export interface UseCountUpOptions {
  /** Length of the count-up in milliseconds. Defaults to 900. */
  duration?: number;
  /** Keep counting even when the user prefers reduced motion (a number ticking is not spatial motion). */
  ignoreReducedMotion?: boolean;
}

export interface UseCountUpResult<E extends Element> {
  /** Attach to the element that should trigger the animation when it scrolls into view. */
  ref: RefObject<E>;
  /**
   * The number to display. Animates from 0 to `target` once, on first view, then tracks
   * `target` directly. Non-finite targets (null, undefined, NaN) are returned unchanged.
   */
  value: number | null | undefined;
}

const DEFAULT_DURATION = 900;

const prefersReducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Counting needs IntersectionObserver and requestAnimationFrame; otherwise show the final value. */
const canCountUp = (ignoreReduced = false): boolean =>
  typeof window !== 'undefined' &&
  typeof window.IntersectionObserver === 'function' &&
  typeof window.requestAnimationFrame === 'function' &&
  (ignoreReduced || !prefersReducedMotion());

const easeOutCubic = (t: number): number => 1 - Math.pow(1 - t, 3);

/**
 * Ease-out count-up for numeric display values.
 *
 * - The first time the element intersects the viewport, the value counts from 0 to `target`
 *   over `duration` ms. Later changes to `target` apply immediately (no replay).
 * - Reduced-motion users, environments without IntersectionObserver/rAF (e.g. jsdom), and
 *   non-finite targets get the final value on the first render.
 * - The last frame is exactly `target`, so formatting the returned value matches formatting
 *   the target directly.
 */
export function useCountUp<E extends Element = HTMLElement>(
  target: number | null | undefined,
  options: UseCountUpOptions = {},
): UseCountUpResult<E> {
  const { duration = DEFAULT_DURATION } = options;
  const ref = useRef<E>(null);
  const finite = typeof target === 'number' && Number.isFinite(target);
  const [value, setValue] = useState<number | null | undefined>(() =>
    finite && canCountUp(options?.ignoreReducedMotion) ? 0 : target,
  );
  const played = useRef(false);

  useEffect(() => {
    if (!finite) {
      setValue(target);
      return;
    }
    const end = target as number;
    const el = ref.current;
    if (played.current || !canCountUp(options?.ignoreReducedMotion) || !el) {
      setValue(end);
      return;
    }

    let frame = 0;
    let observer: IntersectionObserver | null = null;

    const play = () => {
      played.current = true;
      observer?.disconnect();
      const start = performance.now();
      const step = (now: number) => {
        const t = Math.min(1, (now - start) / duration);
        if (t >= 1) {
          setValue(end);
          return;
        }
        setValue(end * easeOutCubic(t));
        frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    };

    observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) play();
      },
      { threshold: 0.1 },
    );
    observer.observe(el);

    return () => {
      observer?.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [finite, target, duration]);

  return { ref, value };
}

export default useCountUp;
