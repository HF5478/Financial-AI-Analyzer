"""Stock price history endpoint backed by the cached yfinance price module."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from fin_analyzer.api.routes_companies import get_coverage_list
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.facts import fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.market.prices import INDEX_SYMBOL, PriceSeries, get_prices
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["prices"])

RANGE_DAYS: dict[str, int | None] = {"1m": 31, "6m": 183, "1y": 365, "5y": 1826, "max": None}
MAX_POINTS = 800
SOURCE = "Yahoo Finance via yfinance"


def _slice(series: PriceSeries, start: date | None) -> list[int]:
    """Indices of bars on/after ``start`` (all bars when None)."""
    return [i for i, d in enumerate(series.dates) if start is None or d >= start]


def _downsample(indices: list[int], series: PriceSeries) -> list[int]:
    """Keep the last bar of each ISO week when there are more than MAX_POINTS bars."""
    if len(indices) <= MAX_POINTS:
        return indices
    kept: dict[tuple[int, int], int] = {}
    for i in indices:
        iso = series.dates[i].isocalendar()
        kept[(iso[0], iso[1])] = i
    return sorted(kept.values())


def _filing_events(raw_facts: dict[str, Any], start: date | None, end: date) -> list[dict[str, str]]:
    """10-K filing dates and fiscal-year ends from companyfacts, within [start, end]."""
    # Per 10-K accession: the filing date and the latest period end not after it
    # (later "ends" in a filing are forward-looking items such as debt maturities).
    per_accn: dict[str, dict[str, str]] = {}
    # us-gaap only: dei cover-page dates fall after the fiscal year end.
    for cdata in raw_facts.get("facts", {}).get("us-gaap", {}).values():
        for flist in cdata.get("units", {}).values():
            for f in flist:
                if str(f.get("form", "")).upper() not in ("10-K", "10-K/A") or f.get("fp") != "FY":
                    continue
                accn, filed_s, end_s = f.get("accn"), f.get("filed"), f.get("end")
                if not (accn and filed_s and end_s) or end_s > filed_s:
                    continue
                rec = per_accn.setdefault(accn, {"filed": filed_s, "end": end_s})
                if end_s > rec["end"]:
                    rec["end"] = end_s
    filed = {r["filed"] for r in per_accn.values()}
    ends = {r["end"] for r in per_accn.values()}
    events: list[dict[str, str]] = []
    for label, days in (("10-K filed", filed), ("Fiscal year end", ends)):
        for ds in days:
            try:
                d = date.fromisoformat(ds)
            except ValueError:
                continue
            if (start is None or d >= start) and d <= end:
                events.append({"date": ds, "label": label})
    return sorted(events, key=lambda e: (e["date"], e["label"]))


def build_price_payload(
    ticker: str,
    stock: PriceSeries,
    index: PriceSeries | None,
    range_key: str,
    events: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Assemble the JSON payload for one range from full-history series."""
    last_date = stock.dates[-1]
    days = RANGE_DAYS[range_key]
    start = None if days is None else last_date - timedelta(days=days)
    idx = _downsample(_slice(stock, start), stock)
    has_vol = len(stock.volume) == len(stock.dates)

    points = [
        {
            "date": stock.dates[i].isoformat(),
            "close": stock.close[i],
            "volume": stock.volume[i] if has_vol else None,
        }
        for i in idx
    ]
    benchmark: list[dict[str, Any]] = []
    if index is not None:
        for i in idx:
            v = index.close_on_or_before(stock.dates[i])
            if v is not None:
                benchmark.append({"date": stock.dates[i].isoformat(), "close": v})

    closes = [p["close"] for p in points]
    first, last = closes[0], closes[-1]
    bench_ret: float | None = None
    if len(benchmark) >= 2 and benchmark[0]["close"]:
        bench_ret = (benchmark[-1]["close"] / benchmark[0]["close"] - 1.0) * 100.0
    ret = (last / first - 1.0) * 100.0 if first else None
    return {
        "ticker": ticker,
        "currency": "USD",
        "range": range_key,
        "points": points,
        "benchmark": benchmark,
        "summary": {
            "last": last,
            "change_abs": last - first,
            "change_pct": ret,
            "high": max(closes),
            "low": min(closes),
            "period_return_pct": ret,
            "benchmark_return_pct": bench_ret,
        },
        "events": [e for e in (events or []) if points[0]["date"] <= e["date"] <= points[-1]["date"]],
        "as_of": last_date.isoformat(),
        "source": SOURCE,
    }


@router.get("/companies/{ticker}/prices")
def get_company_prices(
    ticker: str,
    range: str = Query(default="1y", pattern="^(1m|6m|1y|5y|max)$"),
    settings: Settings = Depends(get_settings),
) -> Any:
    """Price history for the chart. Returns 503 ``{"error": "prices_unavailable"}`` if Yahoo fails."""
    cfg = get_settings() if get_settings() is not settings else settings
    matches = [c for c in get_coverage_list() if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    company = matches[0]

    try:
        cache = Cache(cfg.cache_db)
        series = get_prices([company.ticker, INDEX_SYMBOL], cache=cache)
        stock = series.get(company.ticker.upper())
        if stock is None or len(stock) == 0:
            return JSONResponse(status_code=503, content={"error": "prices_unavailable"})

        events: list[dict[str, str]] = []
        try:
            sec_client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
            raw = fetch_company_facts(sec_client, company.cik)
            first_day = None if RANGE_DAYS[range] is None else stock.dates[-1] - timedelta(days=RANGE_DAYS[range])  # type: ignore[operator]
            events = _filing_events(raw, first_day, stock.dates[-1])
        except Exception as exc:  # SEC down: chart still works without markers
            logger.info("Filing events unavailable for %s: %s", company.ticker, exc)

        return build_price_payload(company.ticker, stock, series.get(INDEX_SYMBOL), range, events)
    except Exception as exc:
        logger.warning("Price endpoint failed for %s: %s", ticker, exc)
        return JSONResponse(status_code=503, content={"error": "prices_unavailable"})
