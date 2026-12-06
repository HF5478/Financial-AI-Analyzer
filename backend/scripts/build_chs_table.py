#!/usr/bin/env python3
"""Build and cache the Campbell-Hilscher-Szilagyi failure-probability table for the coverage list.

Stored under cache key ``chs_table_v1`` (TTL 365 days) as JSON::

    {"<fy>": {"TICKER": probability_or_null, ...}, ...}

Percentile ranks (overall and within SIC peers) are derived at request time from this table
(analytics/chs.py: ``apply_percentiles``). Prices come from yfinance in batched downloads
(cached per ticker for 1 day); XBRL facts come from the SEC client cache. Fiscal years whose
price history is too short produce ``null``.
"""

import argparse
import json
import logging
from pathlib import Path
import sys
from collections.abc import Callable

from fin_analyzer.analytics.chs import CHS_TABLE_CACHE_KEY, CHS_TABLE_TTL_DAYS, chs_score
from fin_analyzer.analytics.peers import _find_coverage_list_path
from fin_analyzer.config import get_settings
from fin_analyzer.edgar.coverage_list import load_coverage_list
from fin_analyzer.edgar.facts import align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.market.prices import INDEX_SYMBOL, Fetcher, get_prices
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

DEFAULT_FY_FROM = 2022
DEFAULT_FY_TO = 2025
PRICE_BATCH_SIZE = 40


def _load_existing(cache: Cache) -> dict[str, dict[str, float | None]]:
    raw = cache.get(CHS_TABLE_CACHE_KEY)
    if raw is None:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        logger.warning("Ignoring unreadable existing %s: %s", CHS_TABLE_CACHE_KEY, exc)
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(fy): dict(per) for fy, per in parsed.items() if isinstance(per, dict)}


def build_chs_table(
    coverage_list_path: Path | str | None = None,
    cache_db: Path | str | None = None,
    limit: int | None = None,
    tickers: list[str] | None = None,
    fy_from: int = DEFAULT_FY_FROM,
    fy_to: int = DEFAULT_FY_TO,
    client: SecClient | None = None,
    price_fetcher: Fetcher | None = None,
    facts_loader: Callable[[SecClient, object], dict] | None = None,
) -> dict[str, dict[str, float | None]]:
    """Compute CHS for each coverage company and fiscal year, then cache the table."""
    if fy_from > fy_to:
        raise ValueError(f"fy_from ({fy_from}) must be <= fy_to ({fy_to})")

    settings = get_settings()
    path = Path(coverage_list_path) if coverage_list_path else _find_coverage_list_path()
    db_path = Path(cache_db) if cache_db else settings.cache_db
    coverage_list = load_coverage_list(path)
    if tickers:
        wanted = {t.upper() for t in tickers}
        coverage_list = [c for c in coverage_list if c.ticker.upper() in wanted]
    if limit is not None and limit > 0:
        coverage_list = coverage_list[:limit]

    cache = Cache(db_path)
    close_client = False
    if client is None:
        client = SecClient(user_agent=settings.sec_user_agent, cache=cache)
        close_client = True
    loader = facts_loader or fetch_company_facts

    table = _load_existing(cache)
    computed = nulls = 0
    try:
        index = get_prices([INDEX_SYMBOL], cache=cache, fetcher=price_fetcher)[INDEX_SYMBOL]
        all_tickers = [c.ticker.upper() for c in coverage_list]
        prices: dict = {}
        for i in range(0, len(all_tickers), PRICE_BATCH_SIZE):
            batch = all_tickers[i : i + PRICE_BATCH_SIZE]
            logger.info("Fetching prices %d-%d of %d", i + 1, i + len(batch), len(all_tickers))
            prices.update(get_prices(batch, cache=cache, fetcher=price_fetcher))

        total = len(coverage_list)
        for idx, company in enumerate(coverage_list, start=1):
            ticker = company.ticker.upper()
            logger.info("[%d/%d] CHS for %s (FY%d-FY%d)", idx, total, ticker, fy_from, fy_to)
            try:
                facts = align_annual_facts(
                    loader(client, company.cik), years=range(fy_from, fy_to + 1)
                )
            except Exception as exc:
                logger.warning("Facts failed for %s: %s", ticker, exc)
                facts = {}
            for fy in range(fy_from, fy_to + 1):
                try:
                    res = chs_score(facts, fy, prices.get(ticker), index)
                    prob = res.value if res.status == "ok" else None
                    if prob is None:
                        logger.debug("%s FY%d: %s %s", ticker, fy, res.status, res.notes[-1:] )
                except Exception as exc:
                    logger.warning("CHS failed for %s FY%d: %s", ticker, fy, exc)
                    prob = None
                table.setdefault(str(fy), {})[ticker] = prob
                computed += 1
                nulls += prob is None

        cache.put(
            CHS_TABLE_CACHE_KEY,
            json.dumps(table, sort_keys=True).encode("utf-8"),
            ttl_days=CHS_TABLE_TTL_DAYS,
        )
        logger.info("Summary: companies=%d fy=%d..%d entries=%d null=%d", total, fy_from, fy_to, computed, nulls)
        return table
    finally:
        if close_client:
            client.close()
        cache.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Precompute and cache the CHS failure-probability table")
    parser.add_argument("--coverage_list", "-u", default=None, help="Path to coverage_list.csv")
    parser.add_argument("--cache-db", "-c", default=None, help="Path to SQLite cache DB")
    parser.add_argument("--limit", "-l", type=int, default=None, help="Limit number of companies")
    parser.add_argument("--tickers", "-t", nargs="*", default=None, help="Only these tickers")
    parser.add_argument("--fy-from", type=int, default=DEFAULT_FY_FROM)
    parser.add_argument("--fy-to", type=int, default=DEFAULT_FY_TO)
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    try:
        build_chs_table(
            coverage_list_path=args.coverage_list, cache_db=args.cache_db, limit=args.limit,
            tickers=args.tickers, fy_from=args.fy_from, fy_to=args.fy_to,
        )
        return 0
    except Exception as exc:
        logger.error("Failed to build CHS table: %s", exc, exc_info=args.verbose)
        return 1


if __name__ == "__main__":
    sys.exit(main())
