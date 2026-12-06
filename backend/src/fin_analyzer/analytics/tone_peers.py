"""Peer median of Item 7 net tone, using the peer groups from analytics/peers.py.

- The batch-built table is cached under ``tone_table_v1`` (TTL 365 days) as JSON
  ``{"<fy>": {"TICKER": net_tone_or_null}}`` (see scripts/build_tone_table.py).
- Peer group = ``peers.peer_group`` (same 2-digit SIC, widened to 1-digit SIC, then
  all non-financial companies), so tone peers match the ratio peers exactly.
- Null values are ignored. The median is null when fewer than 3 values remain.
"""

from __future__ import annotations

import json
import math
import statistics
from typing import Any

from fin_analyzer.analytics.peers import peer_group
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.storage.cache import Cache

TONE_TABLE_CACHE_KEY = "tone_table_v1"
TONE_TABLE_TTL_DAYS = 365
MIN_TONE_PEERS = 3

ToneTable = dict[str, dict[str, float | None]]


def _as_float(value: Any) -> float | None:
    """Return a finite float for numeric input, otherwise None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def load_tone_table(cache: Cache) -> ToneTable:
    """Read the cached tone table. Returns {} when absent or unreadable."""
    blob = cache.get(TONE_TABLE_CACHE_KEY)
    if not blob:
        return {}
    try:
        raw = json.loads(blob.decode("utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    table: ToneTable = {}
    for fy, per_ticker in raw.items():
        if not isinstance(per_ticker, dict):
            continue
        table[str(fy)] = {
            str(t).strip().upper(): _as_float(v) for t, v in per_ticker.items()
        }
    return table


def peer_tone_median(
    table: ToneTable | None,
    fy: int,
    ticker: str,
    coverage_list: list[Company],
) -> tuple[float | None, int]:
    """Median Item 7 net tone of the ticker's peer group for fiscal year ``fy``.

    Returns
    -------
    (peer_median, peer_count)
        peer_count is the number of non-null tone values in the peer group.
        peer_median is None when peer_count < 3, or when the ticker is not in
        coverage_list.
    """
    if not table:
        return (None, 0)
    clean = ticker.strip().upper()
    matches = [c for c in coverage_list if c.ticker.upper() == clean]
    if not matches:
        return (None, 0)

    per_ticker = table.get(str(fy), {})
    values: list[float] = []
    for peer in peer_group(matches[0], coverage_list):
        v = _as_float(per_ticker.get(peer.ticker.strip().upper()))
        if v is not None:
            values.append(v)

    count = len(values)
    if count < MIN_TONE_PEERS:
        return (None, count)
    return (round(float(statistics.median(values)), 4), count)
