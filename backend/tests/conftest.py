

import pytest as _pytest_lm


@_pytest_lm.fixture(autouse=True)
def _builtin_lm_dictionary(request, monkeypatch):
    """Tests run against the built-in fallback word list, not the git-ignored official CSV."""
    if request.node.get_closest_marker("official_lm"):
        return
    from fin_analyzer.analytics import sentiment

    monkeypatch.setattr(sentiment, "_OFFICIAL_CACHE", [None])


@_pytest_lm.fixture(autouse=True)
def _no_network_prices(monkeypatch):
    """Tests must never hit Yahoo Finance: the default price fetcher returns no data."""
    from fin_analyzer.market import prices

    monkeypatch.setattr(prices, "default_fetcher", lambda symbols, start, end: {})
    prices.reset_backoff()
    yield
    prices.reset_backoff()
