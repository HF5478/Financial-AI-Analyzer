"""Tests for the Campbell-Hilscher-Szilagyi score, price module, and CHS/Dechow API wiring."""

from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fin_analyzer.analytics import chs as chsmod
from fin_analyzer.analytics.chs import (
    PHI,
    apply_percentiles,
    chs_score,
    label_from_percentile,
    weighted_exret,
    weighted_nimta,
)
from fin_analyzer.api.main import app
from fin_analyzer.config import Settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.edgar.facts import FactValue, align_annual_facts
from fin_analyzer.insight.ledger import build_ledger
from fin_analyzer.market import prices as pricemod
from fin_analyzer.market.prices import PriceSeries, get_prices, to_yahoo_symbol
from fin_analyzer.storage.cache import Cache

FY_END = date(2024, 12, 31)


def make_series(start: date, end: date, fn=lambda i, d: 100.0, volume: float = 1000.0) -> PriceSeries:
    dates: list[date] = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            dates.append(d)
        d += timedelta(days=1)
    closes = tuple(fn(i, dd) for i, dd in enumerate(dates))
    return PriceSeries(
        dates=tuple(dates), close=closes, adj_close=closes, volume=tuple(volume for _ in dates)
    )


def fv(item: str, value: float, fy: int = 2024) -> FactValue:
    return FactValue(item=item, fiscal_year=fy, value=value, unit="USD", concept="us-gaap:X",
                     accession="a", period_end=FY_END if fy == 2024 else date(fy, 12, 31))


def make_facts(**overrides: float) -> dict[int, dict[str, FactValue]]:
    items = {
        "common_shares_outstanding": 1e9,
        "total_liabilities": 5e10,
        "equity": 1e10,
        "total_assets": 6e10,
        "net_income": 6e9,
        "cash": 1.5e10,
    }
    items.update(overrides)
    return {2024: {k: fv(k, v) for k, v in items.items() if v is not None}}


FLAT_STOCK = make_series(date(2023, 6, 1), date(2025, 1, 31))
FLAT_INDEX = make_series(date(2023, 6, 1), date(2025, 1, 31), lambda i, d: 4000.0)


def test_chs_hand_computed_flat_prices() -> None:
    res = chs_score(make_facts(), 2024, FLAT_STOCK, FLAT_INDEX)
    assert res.status == "ok"
    me, tl, eq, cash = 100.0 * 1e9, 5e10, 1e10, 1.5e10
    mta = me + tl
    adj_be = eq + 0.1 * (me - eq)
    x = (
        -9.164
        - 20.264 * (6e9 / 4 / mta)  # equal quarters: weights sum to 1 -> NIMTAAVG = NI_q/MTA
        + 1.416 * (tl / mta)
        - 7.129 * 0.0  # flat prices: zero excess return
        + 1.411 * 0.0  # flat prices: zero volatility
        - 0.045 * math.log(me / (4000.0 * 8.5e9))
        - 2.132 * (cash / mta)
        + 0.075 * (me / adj_be)
        - 0.058 * math.log(15.0)
    )
    assert res.value == pytest.approx(1 / (1 + math.exp(-x)), abs=1e-6)
    assert res.components["logit_x"] == pytest.approx(x, abs=1e-9)
    assert res.components["NIMTAAVG"] == pytest.approx(6e9 / 4 / mta, abs=1e-12)
    assert res.components["PRICE"] == pytest.approx(math.log(15.0))
    assert res.label is None  # no cross-sectional table yet


def test_quarterly_fallback_note_and_override() -> None:
    res = chs_score(make_facts(), 2024, FLAT_STOCK, FLAT_INDEX)
    assert any("annual net income / 4" in n for n in res.notes)
    res2 = chs_score(make_facts(), 2024, FLAT_STOCK, FLAT_INDEX, quarterly_ni=[2e9, 1e9, 1e9, 0.0])
    assert not any("annual net income / 4" in n for n in res2.notes)
    mta = 100.0 * 1e9 + 5e10
    assert res2.components["NIMTAAVG"] == pytest.approx(
        weighted_nimta([2e9 / mta, 1e9 / mta, 1e9 / mta, 0.0])
    )


def test_nimta_weighting() -> None:
    assert weighted_nimta([0.01] * 4) == pytest.approx(0.01, abs=1e-12)
    # Most recent quarter carries the largest weight.
    scale = (1 - PHI**3) / (1 - PHI**12)
    assert weighted_nimta([1.0, 0, 0, 0]) == pytest.approx(scale)
    assert weighted_nimta([1.0, 0, 0, 0]) > weighted_nimta([0, 0, 0, 1.0])
    assert weighted_nimta([0, 0, 0, 1.0]) == pytest.approx(scale * PHI**9)
    with pytest.raises(ValueError):
        weighted_nimta([1.0])


def test_exret_weighting() -> None:
    assert weighted_exret([0.02] * 12) == pytest.approx(0.02, abs=1e-12)
    scale = (1 - PHI) / (1 - PHI**12)
    one_recent = [1.0] + [0.0] * 11
    one_old = [0.0] * 11 + [1.0]
    assert weighted_exret(one_recent) == pytest.approx(scale)
    assert weighted_exret(one_old) == pytest.approx(scale * PHI**11)


def test_exretavg_and_sigma_from_prices() -> None:
    # Stock +1% per business day, flat index: monthly excess return > 0, sigma ~ 0 (constant return).
    stock = make_series(date(2023, 6, 1), date(2025, 1, 31), lambda i, d: 100.0 * 1.001**i)
    res = chs_score(make_facts(), 2024, stock, FLAT_INDEX)
    assert res.status == "ok"
    assert res.components["EXRETAVG"] > 0
    assert res.components["SIGMA"] == pytest.approx(0.0, abs=1e-6)
    flat = chs_score(make_facts(), 2024, FLAT_STOCK, FLAT_INDEX)
    assert res.value < flat.value or res.components["MB"] != flat.components["MB"]


def test_missing_prices_is_missing_input() -> None:
    for stock, index in ((None, FLAT_INDEX), (FLAT_STOCK, None), (None, None)):
        res = chs_score(make_facts(), 2024, stock, index)
        assert res.status == "missing_input"
        assert res.value is None
        assert res.notes
    short = make_series(date(2024, 9, 1), date(2025, 1, 31))
    assert chs_score(make_facts(), 2024, short, FLAT_INDEX).status == "missing_input"


def test_missing_facts_and_undefined() -> None:
    assert chs_score(make_facts(cash=None), 2024, FLAT_STOCK, FLAT_INDEX).status == "missing_input"
    assert chs_score(make_facts(), 2023, FLAT_STOCK, FLAT_INDEX).status == "missing_input"
    assert chs_score(make_facts(common_shares_outstanding=0.0), 2024, FLAT_STOCK, FLAT_INDEX).status == "undefined"


def test_shares_fallback_and_non_positive_book_equity() -> None:
    f = make_facts(common_shares_outstanding=None, shares_outstanding=1e9)
    res = chs_score(f, 2024, FLAT_STOCK, FLAT_INDEX)
    assert res.status == "ok"
    assert any("cover-page" in n for n in res.notes)
    # Negative equity so large that BE + 0.1 (ME - BE) <= 0 -> $1 floor.
    neg = chs_score(make_facts(equity=-1e12), 2024, FLAT_STOCK, FLAT_INDEX)
    assert neg.status == "ok"
    assert neg.components["MB"] == pytest.approx(neg.components["ME"] / 1.0)
    assert any("$1" in n for n in neg.notes)


def test_unadjusted_price_undoes_later_splits() -> None:
    s = PriceSeries(
        dates=(date(2024, 12, 30), date(2025, 1, 2)), close=(10.0, 10.0), adj_close=(10.0, 10.0),
        splits=((date(2025, 1, 1), 10.0),),
    )
    assert s.unadjusted_close_on_or_before(date(2024, 12, 31)) == 100.0
    assert s.close_on_or_before(date(2024, 12, 31)) == 10.0


def test_percentiles_and_labels() -> None:
    assert [label_from_percentile(p) for p in (0, 49.9, 50, 89.9, 90, 97.4, 97.5, 100)] == [
        "low", "low", "moderate", "moderate", "elevated", "elevated", "high", "high"]
    base = chs_score(make_facts(), 2024, FLAT_STOCK, FLAT_INDEX)
    cov = [Company("AAA", 1, "A", 2834, "Pharma")] + [
        Company(f"P{i}", 10 + i, f"P{i}", 2834, "Pharma") for i in range(5)]
    table = {"2024": {"AAA": base.value, **{f"P{i}": base.value * (0.2 + i) for i in range(5)}}}
    res = apply_percentiles(base, table, 2024, "AAA", cov)
    assert res.components["percentile_all"] is not None
    assert res.components["percentile_peers"] is not None
    assert res.label in {"low", "moderate", "elevated", "high"}
    none = apply_percentiles(base, {}, 2024, "AAA", cov)
    assert none.label is None and any("No CHS coverage table" in n for n in none.notes)


# ---------------------------------------------------------------- prices module

def test_ticker_mapping() -> None:
    assert to_yahoo_symbol("BRK.B") == "BRK-B"
    assert to_yahoo_symbol(" bf.b ") == "BF-B"
    assert to_yahoo_symbol("^GSPC") == "^GSPC"
    assert to_yahoo_symbol("AAPL") == "AAPL"


def test_get_prices_batches_and_caches(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def fetcher(symbols, start, end):
        calls.append(list(symbols))
        return {s: (FLAT_STOCK if s != "MISSING" else None) for s in symbols}

    cache = Cache(tmp_path / "c.sqlite")
    out = get_prices(["BRK.B", "AAPL", "MISSING"], cache=cache, fetcher=fetcher)
    assert calls == [["AAPL", "BRK-B", "MISSING"]]  # one batch call, Yahoo symbols
    assert out["BRK.B"] is not None and out["MISSING"] is None
    again = get_prices(["BRK.B", "AAPL", "MISSING"], cache=cache, fetcher=fetcher)
    assert calls[1] == ["MISSING"]  # only the failed one is refetched
    assert again["AAPL"].close == FLAT_STOCK.close
    assert again["AAPL"].volume == FLAT_STOCK.volume


def test_get_prices_fetcher_exception_returns_none() -> None:
    def boom(symbols, start, end):
        raise RuntimeError("yahoo down")

    assert get_prices(["AAPL"], fetcher=boom) == {"AAPL": None}


# ---------------------------------------------------------------- API

COVERAGE = [Company("AAPL", 320193, "Apple Inc", 3571, "Electronic Computers")]


@pytest.fixture
def api_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    fixture = json.loads((Path(__file__).parent / "fixtures" / "AAPL_companyfacts.json").read_text())
    settings = Settings(cache_db=tmp_path / "api.sqlite")
    monkeypatch.setattr("fin_analyzer.api.routes_companies.get_settings", lambda: settings)
    monkeypatch.setattr("fin_analyzer.api.routes_prices.get_settings", lambda: settings)
    monkeypatch.setattr("fin_analyzer.api.routes_companies.fetch_company_facts", lambda c, cik: fixture)
    monkeypatch.setattr("fin_analyzer.api.routes_prices.fetch_company_facts", lambda c, cik: fixture)
    monkeypatch.setattr("fin_analyzer.api.routes_companies.get_coverage_list", lambda: COVERAGE)
    monkeypatch.setattr("fin_analyzer.api.routes_prices.get_coverage_list", lambda: COVERAGE)
    facts = align_annual_facts(fixture)
    fy = max(facts)
    end = facts[fy]["total_assets"].period_end
    stock = make_series(end - timedelta(days=500), end + timedelta(days=60),
                        lambda i, d: 150.0 + (i % 7))
    index = make_series(end - timedelta(days=500), end + timedelta(days=60), lambda i, d: 4500.0 + i)
    state = {"fetches": 0, "fail": False}

    def fetcher(symbols, start, end_):
        state["fetches"] += 1
        if state["fail"]:
            raise RuntimeError("Yahoo down")
        return {s: (index if s.startswith("^") else stock) for s in symbols}

    monkeypatch.setattr(pricemod, "default_fetcher", fetcher)
    return {"fy": fy, "state": state, "end": end, "settings": settings}


def test_analysis_returns_dechow_and_chs(api_env: dict[str, Any]) -> None:
    resp = TestClient(app).get(f"/api/companies/AAPL/analysis?fy={api_env['fy']}")
    assert resp.status_code == 200
    scores = resp.json()["scores"]
    assert scores["dechow_f"]["name"] == "dechow_f"
    chs = scores["chs"]
    assert chs["name"] == "chs"
    assert chs["status"] == "ok", chs
    assert 0.0 < chs["value"] < 1.0
    assert set(chs["components"]) >= {"NIMTAAVG", "TLMTA", "EXRETAVG", "SIGMA", "RSIZE", "CASHMTA", "MB", "PRICE"}
    assert chs["label"] is None  # no coverage table in the temp cache


def test_analysis_does_not_500_when_yahoo_down(api_env: dict[str, Any]) -> None:
    api_env["state"]["fail"] = True
    resp = TestClient(app).get(f"/api/companies/AAPL/analysis?fy={api_env['fy']}")
    assert resp.status_code == 200
    chs = resp.json()["scores"]["chs"]
    assert chs["status"] == "missing_input" and chs["value"] is None and chs["notes"]


def test_analysis_reads_percentiles_from_table(api_env: dict[str, Any]) -> None:
    fy = api_env["fy"]
    cache = Cache(api_env["settings"].cache_db)
    cache.put(chsmod.CHS_TABLE_CACHE_KEY, json.dumps({str(fy): {"AAPL": 0.5, "X": 0.001, "Y": 0.002, "Z": 0.003}}).encode(), 365)
    cache.close()
    chs = TestClient(app).get(f"/api/companies/AAPL/analysis?fy={fy}").json()["scores"]["chs"]
    assert chs["components"]["percentile_all"] is not None
    assert chs["label"] in {"low", "moderate", "elevated", "high"}


def test_ledger_contains_dechow_and_chs_for_guard() -> None:
    from fin_analyzer.analytics.scores import ScoreResult
    from fin_analyzer.insight.guard import verify_numbers

    chs_res = ScoreResult(name="chs", value=0.000123, label="low",
                          components={"percentile_all": 41.2}, status="ok")
    dec = ScoreResult(name="dechow_f", value=1.2345, label="above_normal", components={}, status="ok")
    ledger = build_ledger(COVERAGE[0], {}, {}, 2024, extras={"scores": {"chs": chs_res, "dechow_f": dec}})
    e = ledger.get("chs.FY2024")
    assert e is not None and e.unit == "pct" and e.display == "0.0123%"
    assert ledger.get("dechow_f.FY2024").display == "1.23"
    assert ledger.get("chs_percentile_all.FY2024").display == "41.2%"
    res = verify_numbers("The failure probability is 0.0123% and Dechow F is 1.23.", ledger.entries)
    assert all(m.status == "verified" for m in res.mentions), res


# ---------------------------------------------------------------- price endpoint

def test_prices_endpoint_ranges_and_summary(api_env: dict[str, Any]) -> None:
    c = TestClient(app)
    r = c.get("/api/companies/AAPL/prices?range=6m")
    assert r.status_code == 200
    d = r.json()
    assert d["ticker"] == "AAPL" and d["source"].startswith("Yahoo")
    assert len(d["points"]) > 50 and len(d["benchmark"]) == len(d["points"])
    assert set(d["points"][0]) == {"date", "close", "volume"}
    s = d["summary"]
    assert s["high"] >= s["last"] >= s["low"]
    assert s["change_abs"] == pytest.approx(d["points"][-1]["close"] - d["points"][0]["close"])
    assert d["as_of"] == d["points"][-1]["date"]
    assert any(e["label"] == "10-K filed" for e in c.get("/api/companies/AAPL/prices?range=max").json()["events"])
    one_m = c.get("/api/companies/AAPL/prices?range=1m").json()
    assert 15 <= len(one_m["points"]) <= 25
    fetches = api_env["state"]["fetches"]
    c.get("/api/companies/AAPL/prices?range=1y")
    assert api_env["state"]["fetches"] == fetches  # served from cache


def test_prices_endpoint_default_range_and_validation(api_env: dict[str, Any]) -> None:
    c = TestClient(app)
    assert c.get("/api/companies/AAPL/prices").json()["range"] == "1y"
    assert c.get("/api/companies/AAPL/prices?range=bogus").status_code == 422
    assert c.get("/api/companies/NOPE/prices").status_code == 404


def test_prices_endpoint_downsamples_long_history(monkeypatch: pytest.MonkeyPatch) -> None:
    from fin_analyzer.api.routes_prices import MAX_POINTS, build_price_payload

    long = make_series(date(2010, 1, 1), date(2024, 12, 31), lambda i, d: 100.0 + i * 0.01)
    payload = build_price_payload("AAPL", long, long, "max")
    assert len(payload["points"]) <= MAX_POINTS < len(long)
    assert payload["points"][-1]["date"] == long.dates[-1].isoformat()


def test_prices_endpoint_unavailable_is_503_json(api_env: dict[str, Any]) -> None:
    api_env["state"]["fail"] = True
    r = TestClient(app).get("/api/companies/AAPL/prices?range=1y")
    assert r.status_code == 503
    assert r.json() == {"error": "prices_unavailable"}
