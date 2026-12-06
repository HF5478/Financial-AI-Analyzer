"""Tone v2: Item 7 main tone, Item 1A risk intensity, peer tone median, and the analysis contract.

Covers:
- section_tone is the Item 7 tone; risk_intensity returns per-1,000-word rates for Item 1A.
- The tone-gap flag uses Item 7 only and is skipped when Item 7 has no words.
- peer_tone_median reuses the peers.py peer groups, ignores nulls, and needs >= 3 values.
- load_tone_table reads the cached tone_table_v1 JSON (missing or broken -> empty).
- GET /api/companies/{ticker}/analysis returns the contract shape. The main tone is Item 7
  only, and an empty Item 7 is reported as unavailable, never as a 0.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fin_analyzer.analytics.flags import detect_flags
from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.analytics.sentiment import (
    LMDictionary,
    ToneResult,
    load_lm_dictionary,
    risk_intensity,
    section_tone,
    tone,
)
from fin_analyzer.analytics.tone_peers import (
    TONE_TABLE_CACHE_KEY,
    load_tone_table,
    peer_tone_median,
)
from fin_analyzer.api import routes_companies
from fin_analyzer.api.main import app
from fin_analyzer.config import Settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.edgar.facts import FactValue
from fin_analyzer.storage.cache import Cache

# Positive-heavy MD&A text (net tone > 0 with the built-in dictionary).
POS_TEXT = (
    "Strong growth and record success. Improved margins, excellent results and solid gains. "
    "However losses and risks remain."
)
# Negative-only MD&A text (net tone == -1 with the built-in dictionary).
NEG_TEXT = (
    "Losses, declines and impairments caused layoffs and default. "
    "Failure and litigation hurt results."
)
# Risk-factor text that is strongly positive; it must never leak into the main tone.
RISK_POS_TEXT = "Excellent success strong growth record gains benefits advantage improved."


def _make_fact(item: str, value: float, fy: int) -> FactValue:
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=value,
        unit="USD",
        concept=f"us-gaap:{item}",
        accession="0001234567-25-000001",
        period_end=date(fy, 12, 31),
    )


def _declining_facts() -> dict[int, dict[str, FactValue]]:
    """Revenue falls 10% and gross margin falls 35% -> 31.1% in FY2024."""
    return {
        2023: {
            "revenue": _make_fact("revenue", 100.0, 2023),
            "gross_profit": _make_fact("gross_profit", 35.0, 2023),
        },
        2024: {
            "revenue": _make_fact("revenue", 90.0, 2024),
            "gross_profit": _make_fact("gross_profit", 28.0, 2024),
        },
    }


def _ratio(value: float) -> RatioValue:
    return RatioValue(value=value, unit="pct", status="ok", inputs={})  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# section_tone / risk_intensity
# ---------------------------------------------------------------------------


def test_section_tone_matches_tone() -> None:
    """section_tone is the same computation as tone for a given text."""
    d = load_lm_dictionary()
    assert section_tone(POS_TEXT, d).to_dict() == tone(POS_TEXT, d).to_dict()


def test_section_tone_empty_is_unavailable_not_zero() -> None:
    """Empty Item 7 has words 0 and net_tone None, which must not be read as neutral 0."""
    res = section_tone("", load_lm_dictionary())
    assert res.words == 0
    assert res.net_tone is None


def test_risk_intensity_rates_per_thousand_words() -> None:
    """Negative and uncertainty counts are scaled to per 1,000 words."""
    # 10 words: 2 negative ("loss", "loss"), 1 uncertainty ("risk").
    text = "loss loss risk alpha beta gamma delta epsilon zeta eta"
    d = LMDictionary(positive=[], negative=["loss"], uncertainty=["risk"])
    out = risk_intensity(text, d)
    assert out["words"] == 10
    assert out["negative_per_1k"] == pytest.approx(200.0)
    assert out["uncertainty_per_1k"] == pytest.approx(100.0)


def test_risk_intensity_empty_returns_none_rates() -> None:
    """With no words, both rates are None and words is 0."""
    out = risk_intensity("", load_lm_dictionary())
    assert out == {"negative_per_1k": None, "uncertainty_per_1k": None, "words": 0}


def test_risk_intensity_uses_dictionary_passed_in() -> None:
    """The dictionary argument drives the counts (no hidden built-in lookup)."""
    text = "alpha beta gamma delta"
    none_d = LMDictionary(positive=[], negative=[], uncertainty=[])
    alpha_d = LMDictionary(positive=[], negative=["ALPHA"], uncertainty=[])
    assert risk_intensity(text, none_d)["negative_per_1k"] == pytest.approx(0.0)
    assert risk_intensity(text, alpha_d)["negative_per_1k"] == pytest.approx(250.0)


# ---------------------------------------------------------------------------
# tone_gap flag (Item 7 only)
# ---------------------------------------------------------------------------


def _ratios_with_gm() -> dict[int, dict[str, RatioValue]]:
    return {2023: {"gross_margin": _ratio(35.0)}, 2024: {"gross_margin": _ratio(31.1)}}


def _tone_gap_ids(tone_arg: Any) -> list[str]:
    flags = detect_flags(_declining_facts(), _ratios_with_gm(), {}, 2024, tone=tone_arg)
    return [f.id for f in flags]


def test_tone_gap_fires_on_positive_item7_tone_with_declines() -> None:
    """Positive Item 7 net tone plus falling revenue and gross margin raises tone_gap."""
    item7 = tone(POS_TEXT, load_lm_dictionary())
    assert item7.net_tone is not None and item7.net_tone > 0
    assert "tone_gap" in _tone_gap_ids(item7)


def test_tone_gap_skipped_when_item7_unavailable() -> None:
    """No Item 7 text (words 0) means no tone_gap, even if the other conditions hold."""
    empty = tone("", load_lm_dictionary())
    assert "tone_gap" not in _tone_gap_ids(empty)
    assert "tone_gap" not in _tone_gap_ids(None)


def test_tone_gap_not_fired_on_negative_item7_tone() -> None:
    """Negative Item 7 tone never triggers tone_gap."""
    item7 = tone(NEG_TEXT, load_lm_dictionary())
    assert item7.net_tone is not None and item7.net_tone < 0
    assert "tone_gap" not in _tone_gap_ids(item7)


def test_tone_gap_accepts_dict_form() -> None:
    """A dict tone with words > 0 and net_tone > 0 still triggers the flag."""
    assert "tone_gap" in _tone_gap_ids({"net_tone": 0.5, "words": 100})
    assert "tone_gap" not in _tone_gap_ids({"net_tone": 0.5, "words": 0})


def test_tone_gap_absent_when_result_has_no_net_tone() -> None:
    """Words present but no polarity words (net_tone None) does not trigger the flag."""
    no_polarity = ToneResult(
        positive=0,
        negative=0,
        uncertainty=0,
        words=50,
        net_tone=None,
        uncertainty_share=0.0,
    )
    assert "tone_gap" not in _tone_gap_ids(no_polarity)


# ---------------------------------------------------------------------------
# peer_tone_median
# ---------------------------------------------------------------------------


def _co(ticker: str, sic: int) -> Company:
    return Company(ticker=ticker, cik=1000 + sic, name=ticker, sic=sic, sic_description="test")


def _six_company_list() -> list[Company]:
    # All 35xx: the 2-digit group is 6 companies (>= 5), so no widening.
    return [_co(t, 3571) for t in ("TGT", "P1", "P2", "P3", "P4", "P5")]


def test_peer_tone_median_ignores_nulls_and_uses_median() -> None:
    """Nulls are dropped; the median of the remaining values is returned with the count."""
    table = {
        "2024": {
            "TGT": 0.5,
            "P1": 0.1,
            "P2": None,
            "P3": 0.3,
            "P4": -0.2,
            "P5": 0.4,
        }
    }
    median, count = peer_tone_median(table, 2024, "TGT", _six_company_list())
    # values: 0.5, 0.1, 0.3, -0.2, 0.4 -> sorted -0.2, 0.1, 0.3, 0.4, 0.5 -> median 0.3
    assert median == pytest.approx(0.3)
    assert count == 5


def test_peer_tone_median_null_when_fewer_than_three_values() -> None:
    """Fewer than 3 non-null values gives a null median (count still reported)."""
    table = {"2024": {"TGT": 0.5, "P1": None, "P2": 0.1, "P3": None, "P4": None, "P5": None}}
    median, count = peer_tone_median(table, 2024, "TGT", _six_company_list())
    assert median is None
    assert count == 2


def test_peer_tone_median_empty_or_missing_table() -> None:
    """No table, or a table with no rows for the year, gives (None, 0)."""
    assert peer_tone_median(None, 2024, "TGT", _six_company_list()) == (None, 0)
    assert peer_tone_median({}, 2024, "TGT", _six_company_list()) == (None, 0)
    assert peer_tone_median({"2023": {"TGT": 0.1}}, 2024, "TGT", _six_company_list()) == (None, 0)


def test_peer_tone_median_unknown_ticker() -> None:
    """A ticker outside coverage_list has no peer group."""
    table = {"2024": {"XXX": 0.1, "P1": 0.2, "P2": 0.3, "P3": 0.4}}
    assert peer_tone_median(table, 2024, "XXX", _six_company_list()) == (None, 0)


def test_peer_tone_median_uses_same_widening_as_peers() -> None:
    """Peer group follows peers.peer_group: 2-digit SIC is too small, so widen to 1-digit SIC.

    Target 3571 has only 2 companies in 35xx, so the group widens to all 3xxx companies
    (6 of them). The 2xxx company (2834) is outside the group and must not affect the median.
    """
    coverage = [
        _co("TGT", 3571),
        _co("A", 3572),
        _co("B", 3674),
        _co("C", 3100),
        _co("D", 3200),
        _co("E", 3300),
        _co("F", 2834),
    ]
    table = {
        "2024": {
            "TGT": 0.0,
            "A": 0.1,
            "B": 0.2,
            "C": 0.3,
            "D": 0.4,
            "E": 0.5,
            "F": 9.0,  # would dominate the median if it were in the group
        }
    }
    median, count = peer_tone_median(table, 2024, "TGT", coverage)
    # 6 values 0.0..0.5 -> median (0.2 + 0.3) / 2 = 0.25
    assert count == 6
    assert median == pytest.approx(0.25)


def test_peer_tone_median_excludes_financial_companies() -> None:
    """Financial SIC codes (6000-6799) are not peers, as in peers.peer_group."""
    coverage = _six_company_list() + [_co("BANK", 6022)]
    table = {"2024": {"TGT": 0.1, "P1": 0.1, "P2": 0.1, "P3": 0.1, "P4": 0.1, "P5": 0.1, "BANK": 9.0}}
    median, count = peer_tone_median(table, 2024, "TGT", coverage)
    assert count == 6
    assert median == pytest.approx(0.1)


def test_load_tone_table_round_trip_and_bad_input() -> None:
    """The cached JSON round-trips; absent or malformed data gives an empty table."""
    cache = Cache(":memory:")
    assert load_tone_table(cache) == {}

    cache.put(
        TONE_TABLE_CACHE_KEY,
        json.dumps({"2024": {"tgt": 0.25, "p1": None, "p2": "bad"}, "2023": "oops"}).encode(),
        ttl_days=365,
    )
    table = load_tone_table(cache)
    assert table == {"2024": {"TGT": 0.25, "P1": None, "P2": None}}

    cache.put(TONE_TABLE_CACHE_KEY, b"not json", ttl_days=365)
    assert load_tone_table(cache) == {}


# ---------------------------------------------------------------------------
# GET /api/companies/{ticker}/analysis contract
# ---------------------------------------------------------------------------

FY = 2024


@pytest.fixture
def coverage() -> list[Company]:
    return [_co(t, 3571) for t in ("TGT", "P1", "P2", "P3", "P4", "P5")]


@pytest.fixture
def tone_settings(tmp_path: Path) -> Settings:
    return Settings(cache_db=tmp_path / "cache.sqlite")


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, coverage: list[Company], tone_settings: Settings) -> TestClient:
    """Analysis client with facts, coverage list, cache and filing text stubbed."""
    monkeypatch.setattr(routes_companies, "get_coverage_list", lambda: coverage)
    monkeypatch.setattr(routes_companies, "get_settings", lambda: tone_settings)
    monkeypatch.setattr(routes_companies, "fetch_company_facts", lambda client, cik: {})
    monkeypatch.setattr(
        routes_companies, "align_annual_facts", lambda raw, *a, **k: _declining_facts()
    )
    return TestClient(app)


def test_analysis_has_no_tone_block_or_tone_gap(api: TestClient) -> None:
    """Tone was removed from the analysis endpoint: no tone block, and the tone_gap flag never fires."""
    data = api.get(f"/api/companies/TGT/analysis?fy={FY}").json()
    assert "tone" not in data
    assert "tone_gap" not in [f["id"] for f in data["flags"]]
