"""Expired price cache entries are kept and served when a refresh fails."""

from __future__ import annotations

import time
from datetime import date

from fin_analyzer.market.prices import PRICES_CACHE_PREFIX, PriceSeries, get_prices
from fin_analyzer.storage.cache import Cache


def _series() -> PriceSeries:
    return PriceSeries(
        dates=(date(2026, 1, 2), date(2026, 1, 5)),
        close=(100.0, 101.0),
        adj_close=(100.0, 101.0),
    )


def _expire(cache: Cache, key: str) -> None:
    with cache._conn:
        cache._conn.execute("UPDATE cache SET expires_at = ? WHERE key = ?", (time.time() - 10, key))


def test_stale_series_served_when_refresh_fails(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    key = PRICES_CACHE_PREFIX + "AAPL"
    cache.put(key, _series().to_json(), ttl_days=1)
    _expire(cache, key)

    out = get_prices(["AAPL"], cache=cache, fetcher=lambda syms, s, e: {})

    assert out["AAPL"] is not None
    assert out["AAPL"].close == (100.0, 101.0)
    data, expired = cache.get_with_expiry(key)
    assert data is not None and expired  # row kept, still marked expired


def test_fresh_fetch_replaces_stale(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    key = PRICES_CACHE_PREFIX + "AAPL"
    cache.put(key, _series().to_json(), ttl_days=1)
    _expire(cache, key)
    new = PriceSeries(dates=(date(2026, 2, 2),), close=(150.0,), adj_close=(150.0,))

    out = get_prices(["AAPL"], cache=cache, fetcher=lambda syms, s, e: {"AAPL": new})

    assert out["AAPL"].close == (150.0,)
    data, expired = cache.get_with_expiry(key)
    assert data is not None and not expired


def test_no_cache_no_fetch_is_none(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    out = get_prices(["ZZZZ"], cache=cache, fetcher=lambda syms, s, e: {})
    assert out["ZZZZ"] is None


def test_backoff_skips_yahoo_after_empty_fetch(tmp_path, monkeypatch):
    from fin_analyzer.market import prices

    calls = []

    def dead(symbols, s, e):
        calls.append(list(symbols))
        return {}

    monkeypatch.setattr(prices, "default_fetcher", dead)
    cache = Cache(tmp_path / "c.sqlite")
    key = PRICES_CACHE_PREFIX + "AAPL"
    cache.put(key, _series().to_json(), ttl_days=1)
    _expire(cache, key)

    first = get_prices(["AAPL"], cache=cache)
    second = get_prices(["AAPL"], cache=cache)

    assert len(calls) == 1  # second call skipped Yahoo
    assert first["AAPL"] is not None and second["AAPL"] is not None
    assert prices.backoff_active()


def test_backoff_expires_and_success_clears_it(tmp_path, monkeypatch):
    from fin_analyzer.market import prices

    new = PriceSeries(dates=(date(2026, 2, 2),), close=(150.0,), adj_close=(150.0,))
    monkeypatch.setattr(prices, "default_fetcher", lambda syms, s, e: {})
    cache = Cache(tmp_path / "c.sqlite")
    get_prices(["MSFT"], cache=cache)
    assert prices.backoff_active()

    monkeypatch.setattr(prices, "_backoff_until", 0.0)  # window elapsed
    monkeypatch.setattr(prices, "default_fetcher", lambda syms, s, e: {"MSFT": new})
    out = get_prices(["MSFT"], cache=cache)
    assert out["MSFT"].close == (150.0,)
    assert not prices.backoff_active()


def test_injected_fetcher_ignores_backoff(tmp_path, monkeypatch):
    from fin_analyzer.market import prices

    monkeypatch.setattr(prices, "_backoff_until", float("inf"))
    new = PriceSeries(dates=(date(2026, 2, 2),), close=(1.0,), adj_close=(1.0,))
    out = get_prices(["X"], cache=Cache(tmp_path / "c.sqlite"), fetcher=lambda s, a, b: {"X": new})
    assert out["X"] is not None
