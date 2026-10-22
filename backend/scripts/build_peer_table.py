#!/usr/bin/env python3
"""Build and cache cross-sectional peer ratio table for tracked universe."""

import argparse
import logging
from pathlib import Path
import sys
from typing import Any

from fin_analyzer.analytics.peers import PeerTable, _find_universe_path
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.config import get_settings
from fin_analyzer.edgar.facts import align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.universe import Company, load_universe
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)


def build_peer_table(
    universe_path: Path | str | None = None,
    cache_db: Path | str | None = None,
    limit: int | None = None,
    client: SecClient | None = None,
) -> PeerTable:
    """Load universe, compute ratios for all companies and years, and cache PeerTable."""
    settings = get_settings()
    path = Path(universe_path) if universe_path else _find_universe_path()
    db_path = Path(cache_db) if cache_db else settings.cache_db

    logger.info("Loading universe from %s", path)
    universe = load_universe(path)
    if limit is not None and limit > 0:
        logger.info("Limiting universe to %d companies", limit)
        universe = universe[:limit]

    cache = Cache(db_path)
    close_client = False
    if client is None:
        client = SecClient(user_agent=settings.sec_user_agent, cache=cache)
        close_client = True

    data: dict[str, dict[int, dict[str, float | None]]] = {}

    try:
        total = len(universe)
        for idx, company in enumerate(universe, start=1):
            ticker = company.ticker.upper()
            logger.info("[%d/%d] Fetching facts and computing ratios for %s (CIK %010d)", idx, total, ticker, company.cik)
            try:
                raw_facts = fetch_company_facts(client, company.cik)
                annual_facts = align_annual_facts(raw_facts)
                computed_ratios = compute_ratios(annual_facts)

                data[ticker] = {}
                for fy, rv_dict in computed_ratios.items():
                    data[ticker][fy] = {
                        r_name: rv.value
                        for r_name, rv in rv_dict.items()
                    }
            except Exception as exc:
                logger.warning("Failed computing ratios for %s: %s", ticker, exc)
                data[ticker] = {}

        table = PeerTable(data)
        logger.info("Saving PeerTable with %d companies to %s", len(data), db_path)
        table.save(cache)
        return table
    finally:
        if close_client:
            client.close()
        cache.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building peer table."""
    parser = argparse.ArgumentParser(description="Precompute and cache peer ratio table")
    parser.add_argument("--universe", "-u", default=None, help="Path to universe.csv")
    parser.add_argument("--cache-db", "-c", default=None, help="Path to SQLite cache DB")
    parser.add_argument("--limit", "-l", type=int, default=None, help="Limit number of companies processed")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    args = parser.parse_args(argv)
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    try:
        build_peer_table(
            universe_path=args.universe,
            cache_db=args.cache_db,
            limit=args.limit,
        )
        logger.info("Successfully built and saved peer table.")
        return 0
    except Exception as exc:
        logger.error("Failed to build peer table: %s", exc, exc_info=args.verbose)
        return 1


if __name__ == "__main__":
    sys.exit(main())
