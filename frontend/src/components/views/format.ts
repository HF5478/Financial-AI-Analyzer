/** Display formatting shared by the AI Analyst view renderers. Units follow the spec: pct | x | usd | num | score. */

const USD_COMPACT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

const isFiniteNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** Format a value for display. `pct` values are already in percent units (12.3 -> "12.3%"). */
export const formatValue = (v: number | null | undefined, unit?: string | null): string => {
  if (!isFiniteNumber(v)) return "—";
  switch (unit) {
    case "pct":
    case "%":
      return `${v.toFixed(1)}%`;
    case "x":
      return `${v.toFixed(2)}x`;
    case "usd":
      return USD_COMPACT.format(v);
    case "score":
      return v.toFixed(2);
    case "num":
    case "":
    case undefined:
    case null:
      return v.toLocaleString("en-US", { maximumFractionDigits: 2 });
    default:
      return `${v.toLocaleString("en-US", { maximumFractionDigits: 2 })} ${unit}`;
  }
};

/** Signed percent change, e.g. "+1.2%". */
export const formatChangePct = (v: number | null | undefined): string => {
  if (!isFiniteNumber(v)) return "—";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toFixed(1)}%`;
};

/** Text colour for a change value: emerald up, rose down, gray flat or missing. */
export const changeClass = (v: number | null | undefined): string => {
  if (!isFiniteNumber(v) || v === 0) return "text-zinc-500";
  return v > 0 ? "text-emerald-700" : "text-rose-600";
};

/** Only http(s) links may be rendered as anchors. */
export const safeHref = (url: string | null | undefined): string | null => {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.toString() : null;
  } catch {
    return null;
  }
};

/** Anchor id used by citation chips to scroll to a quote or web result. */
export const citationAnchorId = (citationId: string): string => `cite-${citationId}`;
