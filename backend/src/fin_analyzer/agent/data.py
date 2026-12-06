"""Data access seams for the AI analyst tools.

Every network-capable lookup lives here so tests can monkeypatch one function per data source.
Everything prefers the local SQLite cache; SEC and Yahoo calls only happen on a cache miss.
"""

from __future__ import annotations

from pathlib import Path

from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.api.routes_companies import get_coverage_list
from fin_analyzer.config import Settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.edgar.facts import AnnualFacts, align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.storage.cache import Cache


def open_cache(settings: Settings) -> Cache:
    return Cache(Path(settings.cache_db))


def coverage() -> list[Company]:
    return get_coverage_list()


def get_company(ticker: str) -> Company:
    """Exact (case-insensitive) ticker lookup over the 405-company coverage list."""
    clean = ticker.strip().upper()
    for c in coverage():
        if c.ticker.upper() == clean:
            return c
    raise ValueError(f"Unknown ticker '{ticker}'. Use resolve_company to find the right ticker.")


def load_facts(company: Company, settings: Settings, cache: Cache | None) -> AnnualFacts:
    """Aligned annual XBRL facts (SEC companyfacts, cached)."""
    client = SecClient(user_agent=settings.sec_user_agent, cache=cache)
    return align_annual_facts(fetch_company_facts(client, company.cik))


def load_ratios(facts: AnnualFacts) -> dict:
    return compute_ratios(facts)
