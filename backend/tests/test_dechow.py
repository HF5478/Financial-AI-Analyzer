"""Tests for the Dechow, Ge, Larson & Sloan (2011) F-score, Model 1 (analytics/dechow.py).

Expected values are hand-computed from the Model 1 equation on the synthetic inputs below
(cross-checked with an independent calculation outside the module).

Base example, fiscal year 2024 (t), with 2023 (t-1) and 2022 (t-2) for lagged items:
    TA:  t=1000, t-1=900, t-2=800          CA: 400 / 350        CL: 200 / 180
    TL:  400 / 360 (equity 600 / 540)      cash: 50 / 40        receivables: 100 / 80 (t-2: 70)
    revenue: 800 / 700                     NI: 40 / 30          PPE: 300 / 280
    inventory: 50 / 40                     no investments, debt in current liabilities,
                                           long-term debt, preferred stock or issuance

    avgTA_t = 950, avgTA_{t-1} = 850
    WC:  350 - 200 = 150 (t);  310 - 180 = 130 (t-1);  dWC = 20
    NCO: 600 - 200 = 400 (t);  550 - 180 = 370 (t-1);  dNCO = 30;  FIN = 0, dFIN = 0
    rsst_acc = 50 / 950            = 0.0526315789
    ch_rec   = 20 / 950            = 0.0210526316
    ch_inv   = 10 / 950            = 0.0105263158
    soft     = (1000 - 300 - 50) / 1000 = 0.65
    cash sales: t = 800 - 20 = 780; t-1 = 700 - 10 = 690; ch_cs = 90 / 690 = 0.1304347826
    ch_roa   = 40/950 - 30/850     = 0.0068111455
    issue = 0
    x = -7.893 + 0.790*0.0526316 + 2.518*0.0210526 + 1.191*0.0105263 + 1.979*0.65
        + 0.171*0.1304348 - 0.932*0.0068111 = -6.4835673
    F = (exp(x) / (1 + exp(x))) / 0.0037 = 0.4124369
"""

from __future__ import annotations

import pytest

from fin_analyzer.analytics.dechow import _f_label, dechow_f
from fin_analyzer.analytics.scores import ScoreResult

FY = 2024

BASE_T = {
    "total_assets": 1000.0,
    "current_assets": 400.0,
    "current_liabilities": 200.0,
    "total_liabilities": 400.0,
    "cash": 50.0,
    "receivables": 100.0,
    "revenue": 800.0,
    "net_income": 40.0,
    "ppe_net": 300.0,
    "inventory": 50.0,
}
BASE_P = {
    "total_assets": 900.0,
    "current_assets": 350.0,
    "current_liabilities": 180.0,
    "total_liabilities": 360.0,
    "cash": 40.0,
    "receivables": 80.0,
    "revenue": 700.0,
    "net_income": 30.0,
    "ppe_net": 280.0,
    "inventory": 40.0,
}
BASE_PP = {"total_assets": 800.0, "receivables": 70.0}

OPTIONAL_NAMES = (
    "short_term_investments",
    "long_term_investments",
    "debt_current",
    "long_term_debt",
    "preferred_stock",
    "inventory",
    "proceeds_debt_issuance",
    "proceeds_stock_issuance",
)

# High-risk example: 2024 accruals and issuance push x to about -4.0877.
HIGH_T = {
    "total_assets": 1000.0,
    "current_assets": 300.0,
    "current_liabilities": 100.0,
    "total_liabilities": 500.0,
    "cash": 0.0,
    "receivables": 400.0,
    "revenue": 1000.0,
    "net_income": -100.0,
    "ppe_net": 0.0,
    "inventory": 0.0,
}
HIGH_P = {
    "total_assets": 1000.0,
    "current_assets": 300.0,
    "current_liabilities": 100.0,
    "total_liabilities": 500.0,
    "cash": 0.0,
    "receivables": 100.0,
    "revenue": 1000.0,
    "net_income": 0.0,
    "ppe_net": 0.0,
    "inventory": 0.0,
}
HIGH_PP = {"total_assets": 1000.0, "receivables": 100.0}


def _facts(t: dict, p: dict, pp: dict | None = None) -> dict[int, dict]:
    facts: dict[int, dict] = {FY: t, FY - 1: p}
    if pp is not None:
        facts[FY - 2] = pp
    return facts


def _with(base: dict, **changes: float | None) -> dict:
    out = dict(base)
    for key, value in changes.items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = value
    return out


# ---------------------------------------------------------------------------
# Hand-computed values
# ---------------------------------------------------------------------------


def test_base_example_matches_hand_computed_f() -> None:
    result = dechow_f(_facts(BASE_T, BASE_P, BASE_PP), FY)

    assert isinstance(result, ScoreResult)
    assert result.name == "dechow_f"
    assert result.status == "ok"
    assert result.value == pytest.approx(0.4124369032, abs=1e-6)
    assert result.label == "normal"

    c = result.components
    assert c["RSST_ACC"] == pytest.approx(0.0526315789, abs=1e-6)
    assert c["CH_REC"] == pytest.approx(0.0210526316, abs=1e-6)
    assert c["CH_INV"] == pytest.approx(0.0105263158, abs=1e-6)
    assert c["SOFT_ASSETS"] == pytest.approx(0.65, abs=1e-6)
    assert c["CH_CS"] == pytest.approx(0.1304347826, abs=1e-6)
    assert c["CH_ROA"] == pytest.approx(0.0068111455, abs=1e-6)
    assert c["ISSUE"] == 0.0
    assert c["PROB"] == pytest.approx(0.0015260165, abs=1e-6)


def test_high_risk_example_with_debt_issuance() -> None:
    """x = -7.893 + 2.518*0.3 + 1.979 - 0.171*0.3 + 0.932*0.1 + 1.029 = -4.0877 exactly."""
    t = dict(HIGH_T, proceeds_debt_issuance=50.0)
    result = dechow_f(_facts(t, HIGH_P, HIGH_PP), FY)

    assert result.status == "ok"
    assert result.value == pytest.approx(4.4597105883, abs=1e-6)
    assert result.label == "high"
    assert result.components["ISSUE"] == 1.0
    assert result.components["CH_REC"] == pytest.approx(0.3, abs=1e-6)
    assert result.components["SOFT_ASSETS"] == pytest.approx(1.0, abs=1e-6)
    assert result.components["CH_ROA"] == pytest.approx(-0.1, abs=1e-6)
    assert result.components["CH_CS"] == pytest.approx(-0.3, abs=1e-6)


def test_stock_issuance_alone_sets_issue_flag() -> None:
    t = dict(HIGH_T, proceeds_stock_issuance=10.0)
    result = dechow_f(_facts(t, HIGH_P, HIGH_PP), FY)
    assert result.components["ISSUE"] == 1.0


def test_no_issuance_sets_issue_flag_to_zero() -> None:
    result = dechow_f(_facts(HIGH_T, HIGH_P, HIGH_PP), FY)
    assert result.components["ISSUE"] == 0.0


def test_preferred_stock_change_enters_fin() -> None:
    """Preferred stock of 25 in t (0 in t-1) lowers FIN_t, so rsst_acc drops to 25/950."""
    t = dict(BASE_T, preferred_stock=25.0)
    p = dict(BASE_P, preferred_stock=0.0)
    result = dechow_f(_facts(t, p, BASE_PP), FY)

    assert result.value == pytest.approx(0.4039637542, abs=1e-6)
    assert result.components["RSST_ACC"] == pytest.approx(0.0263157895, abs=1e-6)
    assert result.components["defaulted_preferred_stock"] == 0.0


# ---------------------------------------------------------------------------
# Optional-item defaults and flags
# ---------------------------------------------------------------------------


def test_omitted_optional_items_default_to_zero_and_are_flagged() -> None:
    result = dechow_f(_facts(BASE_T, BASE_P, BASE_PP), FY)
    for name in OPTIONAL_NAMES:
        expected = 0.0 if name == "inventory" else 1.0
        assert result.components[f"defaulted_{name}"] == expected, name
    assert result.components["fallback_ta_t2"] == 0.0
    assert result.components["fallback_cash_sales_t1"] == 0.0


def test_explicit_zero_optional_items_match_omitted() -> None:
    zeros = {name: 0.0 for name in OPTIONAL_NAMES if name != "inventory"}
    t = {**BASE_T, **zeros}
    p = {**BASE_P, **zeros}
    explicit = dechow_f(_facts(t, p, BASE_PP), FY)
    omitted = dechow_f(_facts(BASE_T, BASE_P, BASE_PP), FY)

    assert explicit.value == pytest.approx(omitted.value, abs=1e-9)
    assert explicit.status == "ok"
    for name in OPTIONAL_NAMES:
        assert explicit.components[f"defaulted_{name}"] == 0.0, name


def test_missing_fy2_uses_documented_fallbacks() -> None:
    """Without 2022 facts: avgTA_{t-1} = TA_{t-1} = 900, cash_sales_{t-1} = revenue_{t-1} = 700.

    ch_cs = 80 / 700 = 0.1142857143; ch_roa = 40/950 - 30/900 = 0.0087719298.
    """
    result = dechow_f(_facts(BASE_T, BASE_P), FY)

    assert result.status == "ok"
    assert result.value == pytest.approx(0.4105514588, abs=1e-6)
    assert result.components["CH_CS"] == pytest.approx(0.1142857143, abs=1e-6)
    assert result.components["CH_ROA"] == pytest.approx(0.0087719298, abs=1e-6)
    assert result.components["fallback_ta_t2"] == 1.0
    assert result.components["fallback_cash_sales_t1"] == 1.0


def test_total_liabilities_falls_back_to_assets_minus_equity() -> None:
    t = _with(BASE_T, total_liabilities=None, equity=600.0)
    p = _with(BASE_P, total_liabilities=None, equity=540.0)
    result = dechow_f(_facts(t, p, BASE_PP), FY)

    assert result.status == "ok"
    assert result.value == pytest.approx(0.4124369032, abs=1e-6)


# ---------------------------------------------------------------------------
# missing_input
# ---------------------------------------------------------------------------


def test_missing_prior_year_is_missing_input() -> None:
    result = dechow_f({FY: BASE_T}, FY)

    assert result.status == "missing_input"
    assert result.value is None
    assert result.label is None
    assert all(v is None for v in result.components.values())


def test_missing_current_year_is_missing_input() -> None:
    result = dechow_f({FY - 1: BASE_P}, FY)
    assert result.status == "missing_input"


def test_missing_core_item_in_current_year_is_missing_input() -> None:
    t = _with(BASE_T, receivables=None)
    result = dechow_f(_facts(t, BASE_P, BASE_PP), FY)
    assert result.status == "missing_input"
    assert result.value is None


def test_missing_core_item_in_prior_year_is_missing_input() -> None:
    p = _with(BASE_P, cash=None)
    result = dechow_f(_facts(BASE_T, p, BASE_PP), FY)
    assert result.status == "missing_input"


def test_missing_total_liabilities_without_equity_is_missing_input() -> None:
    t = _with(BASE_T, total_liabilities=None)
    result = dechow_f(_facts(t, BASE_P, BASE_PP), FY)
    assert result.status == "missing_input"


# ---------------------------------------------------------------------------
# undefined
# ---------------------------------------------------------------------------


def test_zero_average_total_assets_is_undefined() -> None:
    t = _with(BASE_T, total_assets=0.0)
    p = _with(BASE_P, total_assets=0.0)
    result = dechow_f(_facts(t, p), FY)

    assert result.status == "undefined"
    assert result.value is None
    assert result.label is None


def test_non_positive_prior_cash_sales_is_undefined() -> None:
    """cash_sales_{t-1} = revenue_{t-1} - (rec_{t-1} - rec_{t-2}) = 100 - (150 - 50) = 0."""
    p = _with(BASE_P, revenue=100.0, receivables=150.0)
    pp = {"total_assets": 800.0, "receivables": 50.0}
    result = dechow_f(_facts(BASE_T, p, pp), FY)

    assert result.status == "undefined"
    assert result.value is None


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("f_score", "expected"),
    [
        (0.0, "normal"),
        (0.9999999, "normal"),
        (1.0, "above_normal"),
        (1.5, "above_normal"),
        (1.8499999, "above_normal"),
        (1.85, "substantial"),
        (2.2, "substantial"),
        (2.4499999, "substantial"),
        (2.45, "high"),
        (7.0, "high"),
    ],
)
def test_label_thresholds(f_score: float, expected: str) -> None:
    assert _f_label(f_score) == expected
