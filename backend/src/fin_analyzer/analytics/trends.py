"""Year-over-year trends computation for Financial AI Analyzer.

Per Section 5.1 and Section 4.3 of Financial AI Analyzer Design Document:
- Computes abs_change, pct_change, and pp_change for annual time series.
- Percentage-point changes (pp_change) are produced only for percentage-unit series.
- Explicit None handling for missing prior years, missing values, or division by zero.
"""

from __future__ import annotations

from typing import Any, Mapping


def yoy(
    series: Mapping[int, Any],
    is_pct: bool = False,
    unit: str | None = None,
) -> dict[int, dict[str, float | None]]:
    """Compute year-over-year changes (abs_change, pct_change, pp_change) for a time series.

    Parameters
    ----------
    series: Mapping[int, Any]
        Mapping from fiscal year (int) to value (float, None, RatioValue, or FactValue).
    is_pct: bool, default False
        True if the series values represent percentages.
    unit: str | None, default None
        Unit of the series (e.g. "pct", "pp", "x", "USD", "days").

    Returns
    -------
    dict[int, dict[str, float | None]]
        For each year fy in sorted(series.keys()):
          abs_change: curr - prev (or None if prev is None or fy-1 not in series or curr is None)
          pct_change: ((curr - prev) / abs(prev)) * 100 (or None if prev is None or prev == 0 or curr is None)
          pp_change: curr - prev if (is_pct or unit in ("pct", "pp")) else None
    """
    result: dict[int, dict[str, float | None]] = {}
    years = sorted(series.keys())

    def _extract(val: Any) -> float | None:
        if val is None:
            return None
        if hasattr(val, "value"):
            v = val.value
            return float(v) if v is not None else None
        if isinstance(val, (int, float)):
            return float(val)
        return None

    # Auto-detect percentage unit if unit was not explicitly provided but values have .unit
    detected_pct = is_pct or (unit in ("pct", "pp"))
    if not detected_pct and unit is None:
        for v in series.values():
            if hasattr(v, "unit") and getattr(v, "unit") in ("pct", "pp"):
                detected_pct = True
                break

    for fy in years:
        curr = _extract(series[fy])
        prev_year = fy - 1
        if prev_year not in series:
            prev = None
        else:
            prev = _extract(series[prev_year])

        if curr is None or prev is None:
            abs_change = None
            pct_change = None
            pp_change = None
        else:
            abs_change = float(curr - prev)
            if abs(prev) < 1e-12:
                pct_change = None
            else:
                pct_change = float(((curr - prev) / abs(prev)) * 100.0)

            if detected_pct:
                pp_change = float(curr - prev)
            else:
                pp_change = None

        result[fy] = {
            "abs_change": abs_change,
            "pct_change": pct_change,
            "pp_change": pp_change,
        }

    return result
