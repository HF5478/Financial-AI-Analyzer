#!/usr/bin/env python3
"""Build the non-financial company coverage_list from an S&P 500 snapshot and SEC EDGAR data."""

import argparse
import csv
import logging
from pathlib import Path
import sys
from typing import Any

from fin_analyzer.config import get_settings
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import is_financial
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

DEFAULT_RESOURCES_DIR = Path(__file__).resolve().parent.parent / "resources"
DEFAULT_INPUT_PATH = DEFAULT_RESOURCES_DIR / "sp500_snapshot_2026-11.csv"
DEFAULT_OUTPUT_PATH = DEFAULT_RESOURCES_DIR / "coverage_list.csv"

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSION_URL_TEMPLATE = "https://data.sec.gov/submissions/CIK{cik:010d}.json"

# Tickers whose entry in company_tickers.json points to a new holding company with no 10-K
# history; the operating registrant that files the 10-K is used instead.
CIK_OVERRIDES: dict[str, int] = {"XOM": 34088}


def fetch_ticker_to_cik(client: SecClient) -> dict[str, int]:
    """Fetch ticker to CIK mapping from SEC EDGAR."""
    logger.info("Fetching ticker -> CIK mapping from %s", SEC_TICKERS_URL)
    data = client.get_json(SEC_TICKERS_URL)

    mapping: dict[str, int] = {}
    for entry in data.values():
        raw_ticker = str(entry.get("ticker", "")).strip().upper()
        if not raw_ticker:
            continue
        cik = int(entry["cik_str"])
        mapping[raw_ticker] = cik
        # Also map alternative separator formats (e.g., BRK.B <-> BRK-B)
        if "-" in raw_ticker:
            mapping[raw_ticker.replace("-", ".")] = cik
        if "." in raw_ticker:
            mapping[raw_ticker.replace(".", "-")] = cik

    mapping.update(CIK_OVERRIDES)
    logger.info("Loaded %d ticker-to-CIK entries", len(mapping))
    return mapping


def load_snapshot_companies(snapshot_path: Path | str) -> list[tuple[str, str]]:
    """Load (ticker, name) tuples from the snapshot CSV."""
    path = Path(snapshot_path)
    if not path.is_file():
        raise FileNotFoundError(f"Snapshot file not found: {path}")

    companies: list[tuple[str, str]] = []
    with path.open("r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            clean = {k.strip().lower(): v.strip() for k, v in row.items() if k and v}
            ticker = clean.get("ticker", "").upper()
            name = clean.get("name", "")
            if ticker:
                companies.append((ticker, name))
    return companies


def build_coverage_list(
    snapshot_path: Path | str = DEFAULT_INPUT_PATH,
    output_path: Path | str = DEFAULT_OUTPUT_PATH,
    client: SecClient | None = None,
    limit: int | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Fetch SEC metadata for snapshot companies, filter financials, and write coverage_list CSV."""
    snapshot_companies = load_snapshot_companies(snapshot_path)
    if limit is not None and limit > 0:
        snapshot_companies = snapshot_companies[:limit]

    should_close_client = False
    if client is None:
        settings = get_settings()
        cache = Cache(settings.cache_db)
        client = SecClient(user_agent=settings.sec_user_agent, cache=cache)
        should_close_client = True

    try:
        ticker_to_cik = fetch_ticker_to_cik(client)
        coverage_list_records: list[dict[str, Any]] = []
        excluded_financials: list[str] = []
        not_found_tickers: list[str] = []

        for ticker, snapshot_name in snapshot_companies:
            cik = ticker_to_cik.get(ticker)
            if cik is None:
                # Try variations
                cik = ticker_to_cik.get(ticker.replace(".", "-")) or ticker_to_cik.get(ticker.replace("-", "."))

            if cik is None:
                logger.warning("CIK not found for ticker %s, skipping", ticker)
                not_found_tickers.append(ticker)
                continue

            sub_url = SEC_SUBMISSION_URL_TEMPLATE.format(cik=cik)
            try:
                sub_data = client.get_json(sub_url)
            except Exception as e:
                logger.error("Failed fetching submission for %s (CIK %010d): %s", ticker, cik, e)
                continue

            raw_sic = sub_data.get("sic")
            try:
                sic = int(raw_sic) if raw_sic is not None else 0
            except (ValueError, TypeError):
                sic = 0

            sic_desc = str(sub_data.get("sicDescription") or "Unknown").strip()
            official_name = str(sub_data.get("name") or snapshot_name).strip()

            if is_financial(sic):
                logger.info("Excluding financial company %s (SIC %d: %s)", ticker, sic, sic_desc)
                excluded_financials.append(ticker)
                continue

            coverage_list_records.append(
                {
                    "ticker": ticker,
                    "cik": cik,
                    "name": official_name,
                    "sic": sic,
                    "sic_description": sic_desc,
                }
            )

        logger.info(
            "Processed %d companies: %d included, %d financial excluded, %d not found",
            len(snapshot_companies),
            len(coverage_list_records),
            len(excluded_financials),
            len(not_found_tickers),
        )

        if not dry_run:
            out = Path(output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=["ticker", "cik", "name", "sic", "sic_description"],
                )
                writer.writeheader()
                for record in coverage_list_records:
                    writer.writerow(record)
            logger.info("Saved coverage_list CSV to %s (%d companies)", out, len(coverage_list_records))

        return coverage_list_records

    finally:
        if should_close_client:
            client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build S&P 500 non-financial company coverage_list from SEC data.")
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT_PATH,
        help=f"Path to input snapshot CSV (default: {DEFAULT_INPUT_PATH})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Path to output coverage_list CSV (default: {DEFAULT_OUTPUT_PATH})",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of snapshot companies to process (useful for testing)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Process data without writing output coverage_list CSV",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging",
    )

    args = parser.parse_args(argv)
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    try:
        build_coverage_list(
            snapshot_path=args.input,
            output_path=args.output,
            limit=args.limit,
            dry_run=args.dry_run,
        )
        return 0
    except Exception as e:
        logger.exception("Failed to build coverage_list: %s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
