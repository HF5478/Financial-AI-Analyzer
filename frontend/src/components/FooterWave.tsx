/**
 * Decorative animated "market wave" for the footer.
 * Three layered sine-like paths drift at different speeds; all motion is
 * CSS-only and switches off under prefers-reduced-motion (see index.css).
 * Purely visual: aria-hidden, not focusable, ignores pointer events.
 */

// One period is 300 wide; 8 periods span 2400. The svg is 200% wide and drifts -50%
// (= 4 whole periods), so the loop is seamless. Alternating C curves keep it smooth.
const PERIOD = 300;
const PERIODS = 8;
const line = (y: number, amp: number) => {
  let d = `M0,${y}`;
  for (let i = 0; i < PERIODS; i++) {
    const x = i * PERIOD;
    d += ` C${x + 50},${y - amp} ${x + 100},${y - amp} ${x + 150},${y}` +
         ` C${x + 200},${y + amp} ${x + 250},${y + amp} ${x + 300},${y}`;
  }
  return d;
};

const area = (d: string) => `${d} L2400,100 L0,100 Z`;

const LAYERS = [
  { y: 52, amp: 26, cls: 'animate-wave-slow', opacity: 0.28, stroke: 'url(#fw-a)', fill: 'url(#fw-fill-a)' },
  { y: 62, amp: 20, cls: 'animate-wave-mid', opacity: 0.4, stroke: 'url(#fw-b)', fill: 'url(#fw-fill-b)' },
  { y: 72, amp: 14, cls: 'animate-wave-fast', opacity: 0.6, stroke: 'url(#fw-c)', fill: 'url(#fw-fill-c)' },
] as const;

export const FooterWave = () => (
  <div
    aria-hidden="true"
    data-testid="footer-wave"
    className="pointer-events-none absolute inset-x-0 bottom-0 h-24 select-none overflow-hidden [mask-image:linear-gradient(to_bottom,transparent,black_55%)]"
  >
    {LAYERS.map((l, i) => {
      const d = line(l.y, l.amp);
      return (
        <svg
          key={i}
          viewBox="0 0 2400 100"
          preserveAspectRatio="none"
          className={`absolute bottom-0 left-0 h-full w-[200%] ${l.cls}`}
          style={{ opacity: l.opacity }}
          focusable="false"
        >
          <defs>
            <linearGradient id="fw-a" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#6366f1" />
              <stop offset="50%" stopColor="#8b5cf6" />
              <stop offset="100%" stopColor="#6366f1" />
            </linearGradient>
            <linearGradient id="fw-b" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#22d3ee" />
              <stop offset="50%" stopColor="#6366f1" />
              <stop offset="100%" stopColor="#22d3ee" />
            </linearGradient>
            <linearGradient id="fw-c" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#d946ef" />
              <stop offset="50%" stopColor="#f472b6" />
              <stop offset="100%" stopColor="#d946ef" />
            </linearGradient>
            <linearGradient id="fw-fill-a" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#6366f1" stopOpacity="0.55" />
              <stop offset="100%" stopColor="#6366f1" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="fw-fill-b" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#22d3ee" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="fw-fill-c" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#d946ef" stopOpacity="0.4" />
              <stop offset="100%" stopColor="#d946ef" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path d={area(d)} fill={l.fill} />
          <path d={d} fill="none" stroke={l.stroke} strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </svg>
      );
    })}
  </div>
);

export default FooterWave;
