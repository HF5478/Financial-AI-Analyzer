"""Unit tests for the AI analyst tools (offline: fixtures, synthetic prices, canned 10-K text)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fin_analyzer.agent import tools
from fin_analyzer.agent.tools import TOOLS, ToolContext, openai_tool_schemas
from fin_analyzer.analytics.peers import PeerTable
from fin_analyzer.api.routes_models import ML_PREDICTIONS_CACHE_KEY
from fin_analyzer.config import Settings
from fin_analyzer.storage.cache import Cache
from tests.agent_fakes import offline_data  # noqa: F401  (fixture)


@pytest.fixture
def ctx(tmp_path: Path) -> ToolContext:
    context = ToolContext(settings=Settings(cache_db=tmp_path / "cache.sqlite", openrouter_api_key=None,
                                            tavily_api_key=None))
    yield context
    context.close()


def test_schemas_are_openai_style() -> None:
    schemas = openai_tool_schemas()
    names = {s["function"]["name"] for s in schemas}
    assert names == {
        "resolve_company", "get_financials", "compare_companies", "get_scores", "get_price_history",
        "get_quote", "earnings_outlook", "search_10k", "screen", "web_search",
    }
    for s in schemas:
        assert s["type"] == "function"
        assert s["function"]["parameters"]["type"] == "object"


def test_resolve_company_fuzzy(ctx: ToolContext) -> None:
    result, view, cits = tools.resolve_company(ctx, "micro")
    assert result["ok"] is True
    assert any(m["ticker"] == "MSFT" for m in result["matches"])
    assert view is None and cits == []


def test_compare_three_companies_builds_compare_table(ctx: ToolContext, offline_data: None) -> None:
    result, view, _ = tools.compare_companies(ctx, ["aapl", "MSFT", "NVDA"])
    assert result["ok"] is True
    assert result["tickers"] == ["AAPL", "MSFT", "NVDA"]
    assert set(result["fy"]) == {"AAPL", "MSFT", "NVDA"}
    assert view is not None
    assert view["id"] == "compare:AAPL-MSFT-NVDA"
    assert view["type"] == "compare_table"
    data = view["data"]
    assert data["tickers"] == ["AAPL", "MSFT", "NVDA"]
    gm = next(r for r in data["rows"] if r["metric"] == "gross_margin")
    assert gm["unit"] == "pct" and gm["better"] == "higher"
    assert set(gm["values"]) == {"AAPL", "MSFT", "NVDA"}
    dte = next(r for r in data["rows"] if r["metric"] == "debt_to_equity")
    assert dte["unit"] == "x" and dte["better"] == "lower"


def test_compare_rejects_single_ticker(ctx: ToolContext, offline_data: None) -> None:
    with pytest.raises(ValueError, match="between 2 and 8"):
        tools.compare_companies(ctx, ["AAPL"])


def test_unknown_ticker_is_a_clear_error(ctx: ToolContext, offline_data: None) -> None:
    with pytest.raises(ValueError, match="Unknown ticker"):
        tools.get_financials(ctx, "ZZZZ")


def test_get_financials_table(ctx: ToolContext, offline_data: None) -> None:
    result, view, _ = tools.get_financials(ctx, "AAPL", years=3)
    assert view is not None and view["type"] == "financials_table"
    assert len(result["years"]) == 3
    assert view["data"]["years"] == result["years"]
    labels = [r["label"] for r in view["data"]["rows"]]
    assert "Revenue" in labels


def test_price_history_rebased_and_summary(ctx: ToolContext, offline_data: None) -> None:
    result, view, _ = tools.get_price_history(ctx, ["AAPL", "MSFT"], range="1y", rebased=True)
    assert view is not None and view["type"] == "price_chart"
    series = view["data"]["series"]
    assert [s["ticker"] for s in series] == ["AAPL", "MSFT"]
    assert series[0]["points"][0]["value"] == pytest.approx(100.0)
    assert series[0]["change_pct"] > 0
    # The LLM only gets the summary, not every point.
    assert "points" not in result["series"][0]
    assert result["series"][0]["last_close"] > 0


def test_price_history_rejects_bad_range(ctx: ToolContext, offline_data: None) -> None:
    with pytest.raises(ValueError, match="range must be one of"):
        tools.get_price_history(ctx, ["AAPL"], range="10y")


def test_quote_kpi(ctx: ToolContext, offline_data: None) -> None:
    result, view, _ = tools.get_quote(ctx, "AAPL")
    assert view is not None and view["type"] == "kpi"
    labels = [i["label"] for i in view["data"]["items"]]
    assert labels == ["Last close", "1-year change", "5-year change"]
    assert result["ok"] is True


def test_scores_panel_shape(ctx: ToolContext, offline_data: None) -> None:
    _, view, _ = tools.get_scores(ctx, ["AAPL"])
    assert view is not None and view["type"] == "scores_panel"
    aapl = view["data"]["scores"]["AAPL"]
    for key in ("altman_z2", "piotroski_f", "beneish_m", "dechow_f"):
        assert set(aapl[key]) == {"value", "label"}
    assert set(aapl["chs"]) == {"value", "label", "percentile"}


def test_earnings_outlook_without_cache_returns_no_view(ctx: ToolContext) -> None:
    result, view, _ = tools.earnings_outlook(ctx, ["AAPL"])
    assert view is None
    assert result["missing"] == ["AAPL"]
    assert "note" in result


def test_earnings_outlook_from_cache(ctx: ToolContext) -> None:
    payload = {"earnings": {"model_version": "earn-v1", "trained_at": "2026-11-30", "metrics": {"auc": 0.66},
                            "by_ticker": {"AAPL": {"fy": 2025, "prob_up": 0.72,
                                                   "drivers": [{"feature": "roa", "label": "ROA", "contribution": -0.05}]}}}}
    import json
    ctx.cache.put(ML_PREDICTIONS_CACHE_KEY, json.dumps(payload).encode(), ttl_days=30)
    _, view, _ = tools.earnings_outlook(ctx, ["AAPL", "WMT"])
    assert view is not None and view["type"] == "earnings_outlook"
    item = view["data"]["items"][0]
    assert item["ticker"] == "AAPL" and item["prob_up"] == 0.72
    assert item["drivers"][0] == {"label": "ROA", "contribution": -0.05}
    assert view["data"]["metrics"] == {"auc": 0.66}


def test_search_10k_returns_quotes_and_citations(ctx: ToolContext, offline_data: None) -> None:
    result, view, cits = tools.search_10k(ctx, "AAPL", "supply chain concentration Asia", fy=2025)
    assert view is not None and view["type"] == "filing_quotes"
    assert cits and cits[0]["kind"] == "10k"
    assert cits[0]["ticker"] == "AAPL" and cits[0]["fy"] == 2025
    assert cits[0]["section"] in ("1A", "7")
    quote = view["data"]["quotes"][0]
    assert quote["citation_id"] == cits[0]["id"]
    assert result["quotes"][0]["citation_id"] == cits[0]["id"]


def test_search_10k_without_text_is_not_an_error(ctx: ToolContext, offline_data: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "get_10k_sections", lambda *a, **k: {"1A": "", "7": ""})
    result, view, cits = tools.search_10k(ctx, "AAPL", "anything", fy=2025)
    assert result["ok"] is True and result["quotes"] == [] and view is None and cits == []


def test_screen_on_peer_table(ctx: ToolContext) -> None:
    table = PeerTable({
        "AAPL": {2025: {"gross_margin": 46.0, "debt_to_equity": 1.5}},
        "WMT": {2025: {"gross_margin": 24.0, "debt_to_equity": 0.7}},
        "MSFT": {2025: {"gross_margin": 69.0, "debt_to_equity": 0.4}},
    })
    table.save(ctx.cache)
    result, view, _ = tools.screen(ctx, [{"metric": "gross_margin", "op": ">", "value": 40}], limit=10)
    tickers = [r["ticker"] for r in result["rows"]]
    assert tickers == ["AAPL", "MSFT"]
    assert view is not None and view["type"] == "screen_results"
    assert result["matched"] == 2


def test_screen_without_table_reports_unavailable(ctx: ToolContext) -> None:
    result, view, _ = tools.screen(ctx, [{"metric": "roe", "op": ">", "value": 10}])
    assert result["ok"] is False and result["error"] == "screen_unavailable"
    assert view is None


def test_screen_rejects_unknown_metric(ctx: ToolContext) -> None:
    with pytest.raises(ValueError, match="Unknown metric"):
        tools.screen(ctx, [{"metric": "vibes", "op": ">", "value": 1}])


def test_web_search_unavailable_without_keys(ctx: ToolContext) -> None:
    result, view, cits = tools.web_search(ctx, "apple news")
    assert result == {"ok": False, "error": "web_search_unavailable",
                      "message": result["message"]}
    assert view is None and cits == []


def test_web_search_uses_tavily_when_configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "_tavily_search", lambda q, key: [
        {"title": "Apple results", "url": "https://example.com/a", "snippet": "Revenue rose 5%."}
    ])
    context = ToolContext(settings=Settings(cache_db=tmp_path / "c.sqlite", tavily_api_key="tvly-test",
                                            openrouter_api_key=None))
    result, view, cits = tools.web_search(context, "apple results")
    assert result["ok"] is True
    assert view is not None and view["type"] == "web_results"
    assert cits[0]["kind"] == "web" and cits[0]["url"] == "https://example.com/a"
    assert result["results"][0]["citation_id"] == cits[0]["id"]
    context.close()


def test_web_search_tavily_http_error_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def boom(q: str, key: str) -> list:
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(tools, "_tavily_search", boom)
    context = ToolContext(settings=Settings(cache_db=tmp_path / "c.sqlite", tavily_api_key="k", openrouter_api_key=None))
    result, view, _ = tools.web_search(context, "x")
    assert result["ok"] is False and result["error"] == "web_search_failed"
    assert view is None
    context.close()


def test_every_tool_is_registered_with_matching_name() -> None:
    for name, tool in TOOLS.items():
        assert tool.name == name
        assert callable(tool.fn)
    assert isinstance(TOOLS["compare_companies"].parameters, dict)
    assert Any is not None
