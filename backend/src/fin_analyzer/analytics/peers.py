"""Peer group resolution, ratio benchmarking, and cohort percentile calculations.

Per Section 3 D7 and Task 14 of Financial AI Analyzer Design Document:
- Resolves peer groups by SIC code with widening logic (2-digit SIC -> 1-digit SIC -> all non-financial).
- Computes cross-sectional medians and mid-rank percentile ranks with tie handling.
- Excludes None, NaN, and missing values from cohort size n.
- PeerTable caches and serializes cross-sectional ratios in SQLite cache.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import statistics
from typing import Any

from fin_analyzer.analytics.ratios import RATIO_DEFS
from fin_analyzer.edgar.coverage_list import Company, is_financial, load_coverage_list
from fin_analyzer.storage.cache import Cache

PEER_TABLE_CACHE_KEY = "peer_table_ratios"


def _find_coverage_list_path() -> Path:
    """Resolve path to resources/coverage_list.csv."""
    candidates = [
        Path(__file__).resolve().parents[3] / "resources" / "coverage_list.csv",
        Path("resources/coverage_list.csv"),
        Path("backend/resources/coverage_list.csv"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return candidates[0]


@dataclass(frozen=True)
class PeerStat:
    """Benchmarking statistics for a single ratio against peer cohort."""

    value: float | None
    peer_median: float | None
    percentile: float | None
    n: int

    def to_dict(self) -> dict[str, Any]:
        """Convert peer stat to JSON-serializable dictionary."""
        return {
            "value": self.value,
            "peer_median": self.peer_median,
            "percentile": self.percentile,
            "n": self.n,
        }


class PeerTable:
    """In-memory ratio lookup table with SQLite cache persistence."""

    def __init__(
        self,
        data: dict[str, dict[int, dict[str, float | None]]] | None = None,
    ) -> None:
        self.data: dict[str, dict[int, dict[str, float | None]]] = data if data is not None else {}

    def get_ratios(self, ticker: str, fy: int) -> dict[str, float | None]:
        """Look up computed ratios dictionary for given ticker and fiscal year."""
        t = ticker.strip().upper()
        if t in self.data:
            if fy in self.data[t]:
                return self.data[t][fy]
            if str(fy) in self.data[t]:  # type: ignore[operator]
                return self.data[t][str(fy)]  # type: ignore[index]
        return {}

    def save(self, cache: Cache, ttl_days: int = 365) -> None:
        """Persist peer table to SQLite cache."""
        payload = json.dumps(self.data).encode("utf-8")
        cache.put(PEER_TABLE_CACHE_KEY, payload, ttl_days=ttl_days)

    @classmethod
    def load(cls, cache: Cache) -> PeerTable:
        """Load peer table from SQLite cache, returning empty table if not found."""
        blob = cache.get(PEER_TABLE_CACHE_KEY)
        if not blob:
            return cls({})
        try:
            raw = json.loads(blob.decode("utf-8"))
            data: dict[str, dict[int, dict[str, float | None]]] = {}
            for ticker, fy_dict in raw.items():
                if isinstance(fy_dict, dict):
                    data[ticker.upper()] = {
                        int(k): v
                        for k, v in fy_dict.items()
                        if isinstance(v, dict)
                    }
            return cls(data)
        except Exception:
            return cls({})


def peer_group(
    company: Company,
    coverage_list: list[Company],
    min_peers: int = 5,
) -> list[Company]:
    """Resolve peer cohort companies for a given company.

    Matching rule (§3 D7):
    - Filter coverage_list for non-financial companies with same 2-digit SIC:
      `c.sic // 100 == company.sic // 100`.
    - If `len(matches) < min_peers`, widen to same 1-digit SIC:
      `c.sic // 1000 == company.sic // 1000`.
    - If still `< min_peers`, fall back to all non-financial companies in coverage_list.
    """
    non_fin = [c for c in coverage_list if not is_financial(c.sic)]

    # 1. Same 2-digit SIC
    matches = [c for c in non_fin if (c.sic // 100) == (company.sic // 100)]
    if len(matches) >= min_peers:
        return matches

    # 2. Widen to same 1-digit SIC
    matches = [c for c in non_fin if (c.sic // 1000) == (company.sic // 1000)]
    if len(matches) >= min_peers:
        return matches

    # 3. Fallback to all non-financial companies
    return non_fin


def percentile_rank(values: list[float], target: float) -> float:
    """Compute standard mid-rank percentile rank with tie handling.

    Formula:
    `round(((sum(1 for v in values if v < target) + 0.5 * sum(1 for v in values if v == target)) / len(values)) * 100.0, 1)`
    """
    clean_values = [
        v for v in values
        if v is not None and not (isinstance(v, float) and math.isnan(v))
    ]
    if not clean_values or target is None or (isinstance(target, float) and math.isnan(target)):
        return 0.0

    less = sum(1 for v in clean_values if v < target)
    equal = sum(1 for v in clean_values if v == target)
    pct = ((less + 0.5 * equal) / len(clean_values)) * 100.0
    return round(pct, 1)


def peer_stats(
    ticker: str,
    fy: int,
    table: PeerTable,
    coverage_list: list[Company] | None = None,
) -> dict[str, PeerStat]:
    """Calculate cross-sectional peer median and percentile ranks for all available ratios.

    Algorithm:
    1. Find target company in coverage_list.
    2. Determine peer group using SIC-matching rules.
    3. Gather valid float values for each ratio across peer group (excluding None, NaN).
    4. Calculate median value.
    5. Calculate percentile rank for target value if present.
    6. Return mapping of ratio_id -> PeerStat.
    """
    if coverage_list is None:
        coverage_list_path = _find_coverage_list_path()
        coverage_list = load_coverage_list(coverage_list_path)

    clean_ticker = ticker.strip().upper()
    matches = [c for c in coverage_list if c.ticker.upper() == clean_ticker]
    if not matches:
        raise ValueError(f"Company '{ticker}' not found in coverage_list")
    target_company = matches[0]

    peers = peer_group(target_company, coverage_list)
    target_ratios = table.get_ratios(clean_ticker, fy)

    # Determine ratio keys to evaluate:
    # Union of RATIO_DEFS keys present in data or all keys present across cohort and target
    candidate_keys: set[str] = set()
    candidate_keys.update(target_ratios.keys())
    for p in peers:
        candidate_keys.update(table.get_ratios(p.ticker, fy).keys())

    # Order keys by RATIO_DEFS canonical order first, then any extra keys
    ordered_keys: list[str] = [r for r in RATIO_DEFS if r in candidate_keys]
    for k in sorted(candidate_keys):
        if k not in ordered_keys:
            ordered_keys.append(k)

    stats: dict[str, PeerStat] = {}
    for ratio_id in ordered_keys:
        # Gather valid float values from peer cohort
        valid_peers: list[float] = []
        for p in peers:
            p_ratios = table.get_ratios(p.ticker, fy)
            v = p_ratios.get(ratio_id)
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                valid_peers.append(float(v))

        # Target value
        t_val = target_ratios.get(ratio_id)
        if t_val is not None and (isinstance(t_val, float) and math.isnan(t_val)):
            t_val = None
        target_val = float(t_val) if t_val is not None else None

        # Median
        if valid_peers:
            median_val: float | None = round(float(statistics.median(valid_peers)), 4)
        else:
            median_val = None

        # Percentile rank
        if target_val is not None and valid_peers:
            pct: float | None = percentile_rank(valid_peers, target_val)
        else:
            pct = None

        stats[ratio_id] = PeerStat(
            value=target_val,
            peer_median=median_val,
            percentile=pct,
            n=len(valid_peers),
        )

    return stats
