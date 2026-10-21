"""Tests for financial ratio engine and YoY trends.

Acceptance criteria:
- test_gross_margin_value (rev 100, GP 40 -> 40.0 pct)
- test_current_ratio_value
- test_ratio_missing_revenue_is_missing_not_zero
- test_division_by_zero_is_undefined (equity 0 -> D/E undefined)
- test_yoy_pct_and_pp_change (margin 40->42 -> pp_change 2.0, pct_change 5.0)
- test_ratios_on_fixture_apple_fy2024 (gross margin equals hand-computed value from fixture to 1e-9)
- all ratios in RATIO_DEFS
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date
import json
from pathlib import Path
import pytest

from fin_analyzer.analytics import (
    RATIO_ALIASES,
    RATIO_DEFS,
    RatioDef,
    RatioValue,
    compute_ratios,
    yoy,
)
from fin_analyzer.edgar import align_annual_facts
from fin_analyzer.edgar.facts import FactValue


FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _make_fact(item: str, val: float, fy: int = 2024) -> FactValue:
    """Helper to create a FactValue instance."""
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=val,
        unit="USD",
        concept=f"us-gaap:{item}",
        accession="0001-24-0001",
        period_end=date(fy, 9, 30),
    )


def test_gross_margin_value() -> None:
    """Verify gross margin calculation: rev 100, GP 40 -> 40.0 pct."""
    facts = {
        2024: {
            "revenue": _make_fact("revenue", 100.0),
            "gross_profit": _make_fact("gross_profit", 40.0),
        }
    }
    ratios = compute_ratios(facts)
    assert 2024 in ratios
    gm = ratios[2024]["gross_margin"]
    assert gm.status == "ok"
    assert gm.value == pytest.approx(40.0)
    assert gm.unit == "pct"
    assert gm.inputs == {"gross_profit": 40.0, "revenue": 100.0}


def test_current_ratio_value() -> None:
    """Verify current ratio calculation: CA 150, CL 75 -> 2.0 x."""
    facts = {
        2024: {
            "current_assets": _make_fact("current_assets", 150.0),
            "current_liabilities": _make_fact("current_liabilities", 75.0),
        }
    }
    ratios = compute_ratios(facts)
    assert 2024 in ratios
    cr = ratios[2024]["current_ratio"]
    assert cr.status == "ok"
    assert cr.value == pytest.approx(2.0)
    assert cr.unit == "x"
    assert cr.inputs == {"current_assets": 150.0, "current_liabilities": 75.0}


def test_ratio_missing_revenue_is_missing_not_zero() -> None:
    """When revenue is missing, ratio has status missing_input and value None (never 0.0)."""
    facts = {
        2024: {
            "gross_profit": _make_fact("gross_profit", 40.0),
            # revenue is omitted
        }
    }
    ratios = compute_ratios(facts)
    assert 2024 in ratios
    gm = ratios[2024]["gross_margin"]
    assert gm.status == "missing_input"
    assert gm.value is None
    assert gm.value != 0.0
    assert gm.unit == "pct"
    assert gm.inputs == {"gross_profit": 40.0}


def test_division_by_zero_is_undefined() -> None:
    """When denominator is 0 (or abs < 1e-12), status is undefined and value is None."""
    facts = {
        2024: {
            "long_term_debt": _make_fact("long_term_debt", 50.0),
            "equity": _make_fact("equity", 0.0),
        }
    }
    ratios = compute_ratios(facts)
    assert 2024 in ratios
    de = ratios[2024]["debt_to_equity"]
    assert de.status == "undefined"
    assert de.value is None
    assert de.unit == "x"
    assert de.inputs == {"long_term_debt": 50.0, "equity": 0.0}


def test_yoy_pct_and_pp_change() -> None:
    """Verify YoY calculation: margin 40 -> 42 -> pp_change 2.0, pct_change 5.0."""
    series = {
        2023: 40.0,
        2024: 42.0,
    }
    trends = yoy(series, is_pct=True)
    assert 2023 in trends
    assert trends[2023]["abs_change"] is None
    assert trends[2023]["pct_change"] is None
    assert trends[2023]["pp_change"] is None

    assert 2024 in trends
    assert trends[2024]["abs_change"] == pytest.approx(2.0)
    assert trends[2024]["pct_change"] == pytest.approx(5.0)
    assert trends[2024]["pp_change"] == pytest.approx(2.0)

    # When is_pct is False and unit is "USD", pp_change should be None
    trends_usd = yoy(series, is_pct=False, unit="USD")
    assert trends_usd[2024]["abs_change"] == pytest.approx(2.0)
    assert trends_usd[2024]["pct_change"] == pytest.approx(5.0)
    assert trends_usd[2024]["pp_change"] is None

    # When unit is "pct", pp_change should be populated
    trends_pct = yoy(series, unit="pct")
    assert trends_pct[2024]["pp_change"] == pytest.approx(2.0)


def test_ratios_on_fixture_apple_fy2024() -> None:
    """Verify gross margin equals hand-computed value from fixture to 1e-9."""
    aapl_fixture_path = FIXTURES_DIR / "AAPL_companyfacts.json"
    with open(aapl_fixture_path, "r", encoding="utf-8") as f:
        aapl_facts = json.load(f)

    aligned = align_annual_facts(aapl_facts, years=range(2023, 2025))
    ratios = compute_ratios(aligned)
    assert 2024 in ratios

    fy24_facts = aligned[2024]
    hand_rev = fy24_facts["revenue"].value
    hand_gp = fy24_facts["gross_profit"].value
    hand_computed_gm = (hand_gp / hand_rev) * 100.0

    gm = ratios[2024]["gross_margin"]
    assert gm.status == "ok"
    assert abs(gm.value - hand_computed_gm) < 1e-9

    # Check additional Apple FY2024 ratios against hand-computed values
    hand_op = fy24_facts["operating_income"].value
    hand_computed_op_margin = (hand_op / hand_rev) * 100.0
    assert abs(ratios[2024]["operating_margin"].value - hand_computed_op_margin) < 1e-9

    hand_ni = fy24_facts["net_income"].value
    hand_computed_net_margin = (hand_ni / hand_rev) * 100.0
    assert abs(ratios[2024]["net_margin"].value - hand_computed_net_margin) < 1e-9

    hand_ta = fy24_facts["total_assets"].value
    hand_computed_roa = (hand_ni / hand_ta) * 100.0
    assert abs(ratios[2024]["roa"].value - hand_computed_roa) < 1e-9

    hand_eq = fy24_facts["equity"].value
    hand_computed_roe = (hand_ni / hand_eq) * 100.0
    assert abs(ratios[2024]["roe"].value - hand_computed_roe) < 1e-9

    # Quick ratio fallback / primary check
    hand_cash = fy24_facts["cash"].value
    hand_rec = fy24_facts["receivables"].value
    hand_cl = fy24_facts["current_liabilities"].value
    hand_computed_qr = (hand_cash + hand_rec) / hand_cl
    assert abs(ratios[2024]["quick_ratio"].value - hand_computed_qr) < 1e-9

    # Free cash flow
    hand_ocf = fy24_facts["operating_cash_flow"].value
    hand_capex = fy24_facts["capex"].value
    hand_computed_fcf = hand_ocf - hand_capex
    assert abs(ratios[2024]["free_cash_flow"].value - hand_computed_fcf) < 1e-9

    # Revenue growth from FY2023 to FY2024
    hand_rev_23 = aligned[2023]["revenue"].value
    hand_rev_growth = ((hand_rev - hand_rev_23) / abs(hand_rev_23)) * 100.0
    assert abs(ratios[2024]["revenue_growth"].value - hand_rev_growth) < 1e-9


def test_all_ratios_in_ratio_defs() -> None:
    """Verify all 21 ratios are defined in RATIO_DEFS with valid fields and computed in compute_ratios."""
    expected_ratio_ids = [
        "gross_margin",
        "operating_margin",
        "net_margin",
        "roa",
        "roe",
        "current_ratio",
        "quick_ratio",
        "cash_ratio",
        "debt_to_equity",
        "liabilities_to_assets",
        "interest_coverage",
        "asset_turnover",
        "inventory_turnover",
        "receivables_turnover",
        "dso",
        "operating_cash_flow_margin",
        "free_cash_flow",
        "fcf_margin",
        "cash_conversion",
        "revenue_growth",
        "net_income_growth",
    ]

    assert len(expected_ratio_ids) == 21
    assert len(RATIO_DEFS) == 21

    for rid in expected_ratio_ids:
        assert rid in RATIO_DEFS, f"Missing {rid} from RATIO_DEFS"
        rdef = RATIO_DEFS[rid]
        assert isinstance(rdef, RatioDef)
        assert rdef.id == rid
        assert isinstance(rdef.label, str) and len(rdef.label) > 0
        assert rdef.category in ("profitability", "liquidity", "leverage", "efficiency", "cash_flow", "growth")
        assert rdef.unit in ("pct", "x", "USD", "days")
        assert isinstance(rdef.inputs, list) and len(rdef.inputs) > 0
        assert isinstance(rdef.description, str) and len(rdef.description) > 0

    # Ensure compute_ratios outputs every ratio in RATIO_DEFS
    facts = {2024: {}}
    res = compute_ratios(facts)
    assert 2024 in res
    for rid in expected_ratio_ids:
        assert rid in res[2024]
        rv = res[2024][rid]
        assert isinstance(rv, RatioValue)
        assert rv.unit == RATIO_DEFS[rid].unit
        assert rv.status == "missing_input"
        assert rv.value is None


def test_ratio_value_immutability() -> None:
    """RatioValue must be an immutable frozen dataclass."""
    rv = RatioValue(value=40.0, unit="pct", status="ok", inputs={"gross_profit": 40.0})
    with pytest.raises((FrozenInstanceError, AttributeError)):
        rv.value = 50.0  # type: ignore[misc]


def test_quick_ratio_fallback_current_assets_minus_inventory() -> None:
    """When cash or receivables is missing, quick ratio falls back to (CA - inventory) / CL."""
    facts = {
        2024: {
            "current_assets": _make_fact("current_assets", 200.0),
            "inventory": _make_fact("inventory", 50.0),
            "current_liabilities": _make_fact("current_liabilities", 100.0),
            # cash and receivables are omitted
        }
    }
    ratios = compute_ratios(facts)
    qr = ratios[2024]["quick_ratio"]
    assert qr.status == "ok"
    assert qr.value == pytest.approx(1.5)  # (200 - 50) / 100
    assert qr.unit == "x"
    assert "current_assets" in qr.inputs
    assert "inventory" in qr.inputs


def test_quick_ratio_missing_when_both_methods_incomplete() -> None:
    """When neither (cash+rec) nor (CA-inv) is complete, quick ratio is missing_input."""
    facts = {
        2024: {
            "cash": _make_fact("cash", 50.0),
            # receivables missing, inventory missing
            "current_assets": _make_fact("current_assets", 200.0),
            "current_liabilities": _make_fact("current_liabilities", 100.0),
        }
    }
    ratios = compute_ratios(facts)
    qr = ratios[2024]["quick_ratio"]
    assert qr.status == "missing_input"
    assert qr.value is None


def test_growth_ratios_missing_prior_year() -> None:
    """Growth ratios return missing_input when prior year is absent from facts."""
    facts = {
        2024: {
            "revenue": _make_fact("revenue", 100.0),
            "net_income": _make_fact("net_income", 20.0),
        }
    }
    ratios = compute_ratios(facts)
    rg = ratios[2024]["revenue_growth"]
    assert rg.status == "missing_input"
    assert rg.value is None

    nig = ratios[2024]["net_income_growth"]
    assert nig.status == "missing_input"
    assert nig.value is None


def test_growth_ratios_zero_prior_year_is_undefined() -> None:
    """Growth ratios return undefined when prior year is 0."""
    facts = {
        2023: {
            "revenue": _make_fact("revenue", 0.0, fy=2023),
            "net_income": _make_fact("net_income", 0.0, fy=2023),
        },
        2024: {
            "revenue": _make_fact("revenue", 100.0, fy=2024),
            "net_income": _make_fact("net_income", 20.0, fy=2024),
        },
    }
    ratios = compute_ratios(facts)
    assert ratios[2024]["revenue_growth"].status == "undefined"
    assert ratios[2024]["revenue_growth"].value is None
    assert ratios[2024]["net_income_growth"].status == "undefined"
    assert ratios[2024]["net_income_growth"].value is None


def test_liabilities_to_assets_alias() -> None:
    """Verify alias access for liabilities_to_assets via debt_ratio."""
    facts = {
        2024: {
            "total_liabilities": _make_fact("total_liabilities", 60.0),
            "total_assets": _make_fact("total_assets", 100.0),
        }
    }
    ratios = compute_ratios(facts)
    la = ratios[2024]["liabilities_to_assets"]
    assert la.status == "ok"
    assert la.value == pytest.approx(60.0)
    assert la.unit == "pct"

    # Alias access
    assert ratios[2024]["debt_ratio"].value == pytest.approx(60.0)
    assert "debt_ratio" in ratios[2024]
    assert RATIO_DEFS["debt_ratio"].id == "liabilities_to_assets"


def test_yoy_non_consecutive_years() -> None:
    """YoY returns None when prior consecutive year is not in series."""
    series = {
        2021: 100.0,
        2024: 120.0,
    }
    trends = yoy(series)
    assert trends[2021]["abs_change"] is None
    assert trends[2024]["abs_change"] is None
    assert trends[2024]["pct_change"] is None


def test_yoy_zero_previous_value() -> None:
    """YoY returns None for pct_change when previous value is zero."""
    series = {
        2023: 0.0,
        2024: 10.0,
    }
    trends = yoy(series, is_pct=True)
    assert trends[2024]["abs_change"] == pytest.approx(10.0)
    assert trends[2024]["pct_change"] is None
    assert trends[2024]["pp_change"] == pytest.approx(10.0)


def test_yoy_with_ratio_values() -> None:
    """YoY extracts values directly from RatioValue objects."""
    series = {
        2023: RatioValue(value=30.0, unit="pct", status="ok", inputs={}),
        2024: RatioValue(value=35.0, unit="pct", status="ok", inputs={}),
    }
    trends = yoy(series)
    assert trends[2024]["abs_change"] == pytest.approx(5.0)
    assert trends[2024]["pct_change"] == pytest.approx((5.0 / 30.0) * 100.0)
    # Auto-detected percentage unit from RatioValue
    assert trends[2024]["pp_change"] == pytest.approx(5.0)
