"""Glue: fetch prices (cached) and compute the CHS score for one company. Never raises."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from fin_analyzer.analytics.chs import apply_percentiles, chs_score, load_chs_table
from fin_analyzer.analytics.scores import ScoreResult
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.market.prices import INDEX_SYMBOL, get_prices
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)


def compute_chs_for_company(
    company: Company,
    facts: Mapping[int, Any],
    fy: int,
    cache: Cache | None,
    coverage_list: Sequence[Company] = (),
) -> ScoreResult:
    """CHS for ``company``/``fy`` with table percentiles when available.

    Network or computation errors degrade to a ``missing_input`` result with a note.
    """
    try:
        series = get_prices([company.ticker, INDEX_SYMBOL], cache=cache)
        res = chs_score(facts, fy, series.get(company.ticker.strip().upper()), series.get(INDEX_SYMBOL))
        table = load_chs_table(cache) if cache is not None else None
        return apply_percentiles(res, table, fy, company.ticker, coverage_list)
    except Exception as exc:
        logger.warning("CHS computation failed for %s FY%s: %s", company.ticker, fy, exc)
        return ScoreResult(
            name="chs", value=None, label=None, components={}, status="missing_input",
            notes=[f"CHS unavailable: {type(exc).__name__}"],
        )
