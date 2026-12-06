#!/usr/bin/env python3
"""Build and cache Item 7 net-tone table for tracked coverage_list.

The table is stored under cache key ``tone_table_v1`` (TTL 365 days) as JSON::

    {"<fy>": {"TICKER": net_tone_or_null, ...}, ...}

``net_tone`` is the Loughran-McDonald net tone of 10-K Item 7 (MD&A). It is
``null`` when Item 7 is unavailable or empty. Peer medians are computed
elsewhere (analytics/peers.py) from this table.
"""

import argparse
import json
import logging
from pathlib import Path
import sys

from fin_analyzer.analytics.peers import _find_coverage_list_path
from fin_analyzer.analytics.sentiment import load_lm_dictionary, tone
from fin_analyzer.config import get_settings
from fin_analyzer.edgar.coverage_list import load_coverage_list
from fin_analyzer.edgar.filing_text import get_10k_text
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

TONE_TABLE_CACHE_KEY = "tone_table_v1"
TONE_TABLE_TTL_DAYS = 365
DEFAULT_FY_FROM = 2022
DEFAULT_FY_TO = 2025


def _load_existing_table(cache: Cache) -> dict[str, dict[str, float | None]]:
    """Return the previously cached table, or an empty dict if absent or unreadable."""
    raw = cache.get(TONE_TABLE_CACHE_KEY)
    if raw is None:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        logger.warning("Ignoring unreadable existing %s: %s", TONE_TABLE_CACHE_KEY, exc)
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(fy): dict(per_ticker) for fy, per_ticker in parsed.items() if isinstance(per_ticker, dict)}


def build_tone_table(
    coverage_list_path: Path | str | None = None,
    cache_db: Path | str | None = None,
    limit: int | None = None,
    fy_from: int = DEFAULT_FY_FROM,
    fy_to: int = DEFAULT_FY_TO,
    client: SecClient | None = None,
) -> dict[str, dict[str, float | None]]:
    """Compute Item 7 net tone for every coverage company and fiscal year, then cache it.

    Entries for fiscal years outside [fy_from, fy_to] that are already cached are kept.
    Returns the full table that was written to the cache.
    """
    if fy_from > fy_to:
        raise ValueError(f"fy_from ({fy_from}) must be <= fy_to ({fy_to})")

    settings = get_settings()
    path = Path(coverage_list_path) if coverage_list_path else _find_coverage_list_path()
    db_path = Path(cache_db) if cache_db else settings.cache_db

    logger.info("Loading coverage_list from %s", path)
    coverage_list = load_coverage_list(path)
    if limit is not None and limit > 0:
        logger.info("Limiting coverage_list to %d companies", limit)
        coverage_list = coverage_list[:limit]

    fiscal_years = list(range(fy_from, fy_to + 1))
    d = load_lm_dictionary()

    cache = Cache(db_path)
    close_client = False
    if client is None:
        client = SecClient(user_agent=settings.sec_user_agent, cache=cache)
        close_client = True

    table = _load_existing_table(cache)
    computed = 0
    nulls = 0

    try:
        total = len(coverage_list)
        for idx, company in enumerate(coverage_list, start=1):
            ticker = company.ticker.upper()
            logger.info("[%d/%d] Computing Item 7 tone for %s (FY%d-FY%d)", idx, total, ticker, fy_from, fy_to)
            for fy in fiscal_years:
                net_tone: float | None
                try:
                    filing = get_10k_text(ticker, fy, cache=cache, client=client, company=company)
                    item7 = filing.sections.get("7", "") if filing.available else ""
                    net_tone = tone(item7, d).net_tone if item7.strip() else None
                except Exception as exc:
                    logger.warning("Tone failed for %s FY%d: %s", ticker, fy, exc)
                    net_tone = None

                table.setdefault(str(fy), {})[ticker] = net_tone
                computed += 1
                if net_tone is None:
                    nulls += 1
                    logger.debug("No Item 7 net tone for %s FY%d", ticker, fy)

        logger.info("Saving tone table to cache key %s in %s", TONE_TABLE_CACHE_KEY, db_path)
        cache.put(
            TONE_TABLE_CACHE_KEY,
            json.dumps(table, sort_keys=True).encode("utf-8"),
            ttl_days=TONE_TABLE_TTL_DAYS,
        )
        logger.info(
            "Summary: companies=%d fy=%d..%d entries=%d null=%d",
            total,
            fy_from,
            fy_to,
            computed,
            nulls,
        )
        return table
    finally:
        if close_client:
            client.close()
        cache.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building the tone table."""
    parser = argparse.ArgumentParser(description="Precompute and cache Item 7 net-tone table")
    parser.add_argument("--coverage_list", "-u", default=None, help="Path to coverage_list.csv")
    parser.add_argument("--cache-db", "-c", default=None, help="Path to SQLite cache DB")
    parser.add_argument("--limit", "-l", type=int, default=None, help="Limit number of companies processed")
    parser.add_argument("--fy-from", type=int, default=DEFAULT_FY_FROM, help="First fiscal year (default 2022)")
    parser.add_argument("--fy-to", type=int, default=DEFAULT_FY_TO, help="Last fiscal year (default 2025)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    args = parser.parse_args(argv)
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    try:
        build_tone_table(
            coverage_list_path=args.coverage_list,
            cache_db=args.cache_db,
            limit=args.limit,
            fy_from=args.fy_from,
            fy_to=args.fy_to,
        )
        logger.info("Successfully built and saved tone table.")
        return 0
    except Exception as exc:
        logger.error("Failed to build tone table: %s", exc, exc_info=args.verbose)
        return 1


if __name__ == "__main__":
    sys.exit(main())
