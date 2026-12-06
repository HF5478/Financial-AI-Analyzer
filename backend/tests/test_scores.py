"""Unit and property tests for composite health and distress scores.

Per Section 5.1 and Task 12 of Financial AI Analyzer Design Document:
- Altman Z''-Score (formula, safe/grey/distress zones, zero-division, missing inputs).
- Piotroski F-Score (9 binary signals, prior year requirement, debt fallback, labels).
- Beneish M-Score (8 variables, formula, manipulation threshold > -1.78, zero-division).
- compute_scores orchestration.
- Integration tests using real aligned SEC XBRL facts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import pytest

from fin_analyzer.analytics.scores import (
    ScoreResult,
    altman_z2,
    beneish_m,
    compute_scores,
    piotroski_f,
)
from fin_analyzer.edgar.facts import align_annual_facts


# ============================================================================
# Helpers & Fixtures
# ============================================================================


def make_facts_dict(facts_by_year: dict[int, dict[str, float]]) -> dict[int, dict[str, float]]:
    """Helper to structure test numeric facts."""
    return facts_by_year


@pytest.fixture
def aapl_facts() -> dict[str, Any]:
    """Load real AAPL company facts fixture."""
    fixture_path = Path(__file__).parent / "fixtures" / "AAPL_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================================
# Altman Z'' Tests
# ============================================================================


def test_altman_z2_formula_and_zones() -> None:
    """Verify Altman Z'' exact calculation and threshold zones."""
    # X1 = (100 - 40) / 200 = 0.30
    # X2 = 80 / 200 = 0.40
    # X3 = 50 / 200 = 0.25
    # X4 = 120 / 60 = 2.0
    # Z'' = 3.25 + 6.56*0.30 + 3.26*0.40 + 6.72*0.25 + 1.05*2.0
    #     = 3.25 + 1.968 + 1.304 + 1.680 + 2.100 = 10.302
    facts = {
        2024: {
            "current_assets": 100.0,
            "current_liabilities": 40.0,
            "total_assets": 200.0,
            "retained_earnings": 80.0,
            "operating_income": 50.0,
            "equity": 120.0,
            "total_liabilities": 60.0,
        }
    }

    res = altman_z2(facts, 2024)
    assert res.name == "altman_z2"
    assert res.status == "ok"
    assert res.value == pytest.approx(10.302, abs=1e-4)
    assert res.label == "safe"
    assert res.components["X1"] == pytest.approx(0.30, abs=1e-4)
    assert res.components["X2"] == pytest.approx(0.40, abs=1e-4)
    assert res.components["X3"] == pytest.approx(0.25, abs=1e-4)
    assert res.components["X4"] == pytest.approx(2.0, abs=1e-4)


def test_altman_z2_zone_boundaries() -> None:
    """Verify zone classification boundaries: > 2.60 safe, 1.10-2.60 grey, < 1.10 distress."""
    # Construct facts yielding specific Z'' targets:
    # Z'' = 3.25 + 6.72*X3 + 1.05*X4 with X1 = X2 = 0 and X4 = 1.
    def make_z_facts(target_z: float) -> dict[int, dict[str, float]]:
        x3 = (target_z - 3.25 - 1.05) / 6.72
        return {
            2024: {
                "current_assets": 50.0,
                "current_liabilities": 50.0,  # X1 = 0
                "total_assets": 100.0,
                "retained_earnings": 0.0,      # X2 = 0
                "operating_income": x3 * 100.0,  # X3 = x3
                "equity": 10.0,                  # X4 = 1
                "total_liabilities": 10.0,
            }
        }

    # Safe: Z'' = 2.61 (> 2.60)
    res_safe = altman_z2(make_z_facts(2.61), 2024)
    assert res_safe.label == "safe"

    # Grey boundary: Z'' = 2.60
    res_grey_upper = altman_z2(make_z_facts(2.60), 2024)
    assert res_grey_upper.label == "grey"

    # Grey mid: Z'' = 1.85
    res_grey_mid = altman_z2(make_z_facts(1.85), 2024)
    assert res_grey_mid.label == "grey"

    # Grey boundary: Z'' = 1.10
    res_grey_lower = altman_z2(make_z_facts(1.10), 2024)
    assert res_grey_lower.label == "grey"

    # Distress: Z'' = 1.0 (< 1.10)
    res_distress = altman_z2(make_z_facts(1.0), 2024)
    assert res_distress.label == "distress"


def test_altman_z2_missing_input() -> None:
    """Verify status='missing_input' and None values when inputs are incomplete."""
    # Missing year
    res_no_year = altman_z2({}, 2024)
    assert res_no_year.status == "missing_input"
    assert res_no_year.value is None
    assert res_no_year.label is None

    # Incomplete inputs (missing retained_earnings)
    incomplete_facts = {
        2024: {
            "current_assets": 100.0,
            "current_liabilities": 40.0,
            "total_assets": 200.0,
            "operating_income": 50.0,
            "equity": 120.0,
            "total_liabilities": 60.0,
        }
    }
    res_inc = altman_z2(incomplete_facts, 2024)
    assert res_inc.status == "missing_input"
    assert res_inc.value is None
    assert res_inc.label is None
    assert res_inc.components["X1"] is None


def test_altman_z2_undefined() -> None:
    """Verify status='undefined' when total_assets <= 0 or total_liabilities <= 0."""
    facts_zero_assets = {
        2024: {
            "current_assets": 10.0,
            "current_liabilities": 5.0,
            "total_assets": 0.0,
            "retained_earnings": 0.0,
            "operating_income": 0.0,
            "equity": 10.0,
            "total_liabilities": 10.0,
        }
    }
    res = altman_z2(facts_zero_assets, 2024)
    assert res.status == "undefined"
    assert res.value is None
    assert res.label is None

    facts_neg_liab = {
        2024: {
            "current_assets": 10.0,
            "current_liabilities": 5.0,
            "total_assets": 100.0,
            "retained_earnings": 10.0,
            "operating_income": 10.0,
            "equity": 10.0,
            "total_liabilities": -5.0,
        }
    }
    res_neg = altman_z2(facts_neg_liab, 2024)
    assert res_neg.status == "undefined"
    assert res_neg.value is None


# ============================================================================
# Piotroski F Tests
# ============================================================================


def test_piotroski_counts_nine_signals() -> None:
    """Verify Piotroski F scores all 9 signals when all criteria pass."""
    # Year 2023 (prior) vs 2024 (current)
    # 1. ROA > 0: 15 / 100 = 0.15 > 0 (1)
    # 2. CFO > 0: 20 > 0 (1)
    # 3. ΔROA > 0: 15/100 (0.15) > 10/100 (0.10) (1)
    # 4. Accrual: CFO (20) > NI (15) (1)
    # 5. Δleverage <= 0: 10/100 (0.10) <= 20/100 (0.20) (1)
    # 6. Δcurrent_ratio > 0: 40/20 (2.0) > 30/20 (1.5) (1)
    # 7. No dilution: 1000 <= 1000 (1)
    # 8. Δgross_margin > 0: 60/100 (0.60) > 50/100 (0.50) (1)
    # 9. Δasset_turnover > 0: 120/100 (1.2) > 100/100 (1.0) (1)
    facts = {
        2023: {
            "net_income": 10.0,
            "total_assets": 100.0,
            "operating_cash_flow": 12.0,
            "current_assets": 30.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 1000.0,
            "revenue": 100.0,
            "gross_profit": 50.0,
            "long_term_debt": 20.0,
        },
        2024: {
            "net_income": 15.0,
            "total_assets": 100.0,
            "operating_cash_flow": 20.0,
            "current_assets": 40.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 1000.0,
            "revenue": 120.0,
            "gross_profit": 72.0,  # 72 / 120 = 0.60 > 0.50
            "long_term_debt": 10.0,
        },
    }

    res = piotroski_f(facts, 2024)
    assert res.name == "piotroski_f"
    assert res.status == "ok"
    assert res.value == 9.0
    assert res.label == "strong"
    assert all(val == 1.0 for val in res.components.values())


def test_piotroski_counts_zero_signals() -> None:
    """Verify Piotroski F scores 0 when all criteria fail."""
    # Reverse all 9 criteria
    facts = {
        2023: {
            "net_income": 50.0,
            "total_assets": 100.0,
            "operating_cash_flow": 60.0,
            "current_assets": 80.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 1000.0,
            "revenue": 200.0,
            "gross_profit": 160.0,  # 80%
            "long_term_debt": 10.0,  # 0.10
        },
        2024: {
            "net_income": -10.0,   # ROA <= 0 (0)
            "total_assets": 100.0,
            "operating_cash_flow": -15.0,  # CFO <= 0 (0), and CFO < NI (-15 < -10) (0)
            "current_assets": 20.0,
            "current_liabilities": 20.0,   # CR: 1.0 < 4.0 (0)
            "shares_outstanding": 1500.0,  # Dilution: 1500 > 1000 (0)
            "revenue": 100.0,
            "gross_profit": 30.0,   # GM: 30% < 80% (0)
            "long_term_debt": 50.0, # Lev: 0.50 > 0.10 (0)
        },
    }

    res = piotroski_f(facts, 2024)
    assert res.status == "ok"
    assert res.value == 0.0
    assert res.label == "weak"
    assert all(val == 0.0 for val in res.components.values())


def test_piotroski_needs_prior_year() -> None:
    """Verify status='missing_input' if prior year fy-1 is absent from facts."""
    facts = {
        2024: {
            "net_income": 100.0,
            "total_assets": 1000.0,
            "operating_cash_flow": 120.0,
            "current_assets": 300.0,
            "current_liabilities": 200.0,
            "shares_outstanding": 1000.0,
            "revenue": 1000.0,
            "gross_profit": 500.0,
        }
    }
    res = piotroski_f(facts, 2024)
    assert res.status == "missing_input"
    assert res.value is None
    assert res.label is None


def test_piotroski_labels() -> None:
    """Verify score labels: >= 8 strong, 2-7 moderate, <= 1 weak."""
    # We can verify score labels by varying passing signals
    def make_n_signal_facts(n_passing: int) -> dict[int, dict[str, float]]:
        # Signals order:
        # 1. ROA > 0 (ni_t > 0)
        # 2. CFO > 0 (ocf_t > 0)
        # 3. ΔROA > 0 (ni_t/ta_t > ni_p/ta_p)
        # 4. Accrual (ocf_t > ni_t)
        # 5. Δleverage <= 0 (ltd_t/ta_t <= ltd_p/ta_p)
        # 6. Δcurrent_ratio > 0 (ca_t/cl_t > ca_p/cl_p)
        # 7. No dilution (so_t <= so_p)
        # 8. Δgross_margin > 0 (gp_t/rev_t > gp_p/rev_p)
        # 9. Δasset_turnover > 0 (rev_t/ta_t > rev_p/ta_p)

        # Baseline: all fail (0)
        t = {
            "net_income": -10.0,
            "total_assets": 100.0,
            "operating_cash_flow": -20.0,
            "current_assets": 10.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 2000.0,
            "revenue": 50.0,
            "gross_profit": 10.0,
            "long_term_debt": 50.0,
        }
        p = {
            "net_income": 50.0,
            "total_assets": 100.0,
            "operating_cash_flow": 60.0,
            "current_assets": 50.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 1000.0,
            "revenue": 100.0,
            "gross_profit": 50.0,
            "long_term_debt": 10.0,
        }

        # Selectively flip up to n_passing signals to pass:
        if n_passing >= 1:  # 1. ROA > 0
            t["net_income"] = 60.0
        if n_passing >= 2:  # 2. CFO > 0
            t["operating_cash_flow"] = 40.0
        if n_passing >= 3:  # 3. ΔROA > 0 (60/100 > 50/100)
            pass  # already 60 > 50
        if n_passing >= 4:  # 4. Accrual (CFO > NI)
            t["operating_cash_flow"] = 70.0  # 70 > 60
        if n_passing >= 5:  # 5. Δleverage <= 0
            t["long_term_debt"] = 5.0  # 0.05 <= 0.10
        if n_passing >= 6:  # 6. Δcurrent_ratio > 0
            t["current_assets"] = 60.0  # 60/20=3.0 > 50/20=2.5
        if n_passing >= 7:  # 7. No dilution
            t["shares_outstanding"] = 900.0  # 900 <= 1000
        if n_passing >= 8:  # 8. Δgross_margin > 0
            t["gross_profit"] = 35.0  # 35/50=0.70 > 50/100=0.50
        if n_passing >= 9:  # 9. Δasset_turnover > 0
            t["revenue"] = 150.0  # 150/100=1.5 > 100/100=1.0
            t["gross_profit"] = 120.0  # keep GM high

        return {2023: p, 2024: t}

    seen = set()
    for n in range(10):
        res = piotroski_f(make_n_signal_facts(n), 2024)
        expected = "strong" if res.value >= 8 else "weak" if res.value <= 1 else "moderate"
        assert res.label == expected
        seen.add(res.label)
    assert {"strong", "moderate"} <= seen


def test_piotroski_debt_graceful_fallback() -> None:
    """Verify missing long_term_debt fact is gracefully handled as 0.0."""
    facts = {
        2023: {
            "net_income": 10.0,
            "total_assets": 100.0,
            "operating_cash_flow": 12.0,
            "current_assets": 30.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 1000.0,
            "revenue": 100.0,
            "gross_profit": 50.0,
            # no debt in 2023
        },
        2024: {
            "net_income": 15.0,
            "total_assets": 100.0,
            "operating_cash_flow": 20.0,
            "current_assets": 40.0,
            "current_liabilities": 20.0,
            "shares_outstanding": 1000.0,
            "revenue": 120.0,
            "gross_profit": 72.0,
            # no debt in 2024
        },
    }
    res = piotroski_f(facts, 2024)
    assert res.status == "ok"
    assert res.components["delta_leverage"] == 1.0  # 0.0 <= 0.0
    assert any("long-term debt" in n for n in res.notes)  # default is disclosed, not silent


# ============================================================================
# Beneish M Tests
# ============================================================================


def test_beneish_formula_baseline() -> None:
    """Verify Beneish M formula: when all indices=1 and TATA=0, M=-2.48."""
    # From specification:
    # Beneish M = -4.84 + 0.920*DSRI + 0.528*GMI + 0.404*AQI + 0.892*SGI + 0.115*DEPI - 0.172*SGAI + 4.679*TATA - 0.327*LVGI
    # When DSRI=GMI=AQI=SGI=DEPI=SGAI=LVGI=1.0 and TATA=0.0:
    # M = -4.84 + 0.920 + 0.528 + 0.404 + 0.892 + 0.115 - 0.172 + 0 - 0.327 = -2.48
    facts = {
        2023: {
            "receivables": 10.0,
            "revenue": 100.0,
            "cost_of_revenue": 60.0,
            "current_assets": 40.0,
            "ppe_net": 30.0,
            "total_assets": 100.0,
            "d_and_a": 10.0,
            "sga": 20.0,
            "total_liabilities": 50.0,
            "net_income": 15.0,
            "operating_cash_flow": 15.0,
        },
        2024: {
            # Identical values to yield all indices = 1.0
            "receivables": 10.0,
            "revenue": 100.0,
            "cost_of_revenue": 60.0,
            "current_assets": 40.0,
            "ppe_net": 30.0,
            "total_assets": 100.0,
            "d_and_a": 10.0,
            "sga": 20.0,
            "total_liabilities": 50.0,
            "net_income": 15.0,
            "operating_cash_flow": 15.0,  # NI - OCF = 0 => TATA = 0
        },
    }

    res = beneish_m(facts, 2024)
    assert res.name == "beneish_m"
    assert res.status == "ok"
    assert res.value == pytest.approx(-2.48, abs=1e-3)
    assert res.label == "non_manipulator"
    assert res.components["DSRI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["GMI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["AQI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["SGI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["DEPI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["SGAI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["LVGI"] == pytest.approx(1.0, abs=1e-3)
    assert res.components["TATA"] == pytest.approx(0.0, abs=1e-3)


def test_beneish_flag_above_threshold() -> None:
    """Verify Beneish M > -1.78 produces label='possible_manipulator'."""
    # Huge spike in receivables and accruals to push M above -1.78
    facts = {
        2023: {
            "receivables": 10.0,
            "revenue": 100.0,
            "cost_of_revenue": 60.0,
            "current_assets": 40.0,
            "ppe_net": 30.0,
            "total_assets": 100.0,
            "d_and_a": 10.0,
            "sga": 20.0,
            "total_liabilities": 50.0,
            "net_income": 15.0,
            "operating_cash_flow": 15.0,
        },
        2024: {
            "receivables": 50.0,  # DSRI = 5.0
            "revenue": 100.0,
            "cost_of_revenue": 60.0,
            "current_assets": 40.0,
            "ppe_net": 30.0,
            "total_assets": 100.0,
            "d_and_a": 10.0,
            "sga": 20.0,
            "total_liabilities": 50.0,
            "net_income": 40.0,
            "operating_cash_flow": -10.0,  # TATA = 50 / 100 = 0.50
        },
    }

    res = beneish_m(facts, 2024)
    assert res.status == "ok"
    assert res.value is not None
    assert res.value > -1.78
    assert res.label == "possible_manipulator"


def test_beneish_missing_input_and_undefined() -> None:
    """Verify missing inputs and division by zero protection in Beneish M."""
    # Missing prior year
    res_no_prior = beneish_m({2024: {"revenue": 100.0}}, 2024)
    assert res_no_prior.status == "missing_input"
    assert res_no_prior.value is None

    # Zero assets
    facts_zero_assets = {
        2023: {
            "receivables": 10.0,
            "revenue": 100.0,
            "cost_of_revenue": 60.0,
            "current_assets": 40.0,
            "ppe_net": 30.0,
            "total_assets": 0.0,
            "d_and_a": 10.0,
            "sga": 20.0,
            "total_liabilities": 50.0,
            "net_income": 15.0,
            "operating_cash_flow": 15.0,
        },
        2024: {
            "receivables": 10.0,
            "revenue": 100.0,
            "cost_of_revenue": 60.0,
            "current_assets": 40.0,
            "ppe_net": 30.0,
            "total_assets": 100.0,
            "d_and_a": 10.0,
            "sga": 20.0,
            "total_liabilities": 50.0,
            "net_income": 15.0,
            "operating_cash_flow": 15.0,
        },
    }
    res_zero = beneish_m(facts_zero_assets, 2024)
    assert res_zero.status == "undefined"
    assert res_zero.value is None


# ============================================================================
# compute_scores Orchestration Tests
# ============================================================================


def test_compute_scores_dict_structure() -> None:
    """Verify compute_scores returns all 3 expected keys with ScoreResult instances."""
    facts = {
        2023: {
            "revenue": 100.0,
            "cost_of_revenue": 50.0,
            "gross_profit": 50.0,
            "net_income": 10.0,
            "operating_cash_flow": 15.0,
            "total_assets": 100.0,
            "current_assets": 40.0,
            "current_liabilities": 20.0,
            "total_liabilities": 50.0,
            "equity": 50.0,
            "retained_earnings": 30.0,
            "operating_income": 15.0,
            "shares_outstanding": 100.0,
            "receivables": 10.0,
            "ppe_net": 30.0,
            "d_and_a": 5.0,
            "sga": 15.0,
            "long_term_debt": 10.0,
        },
        2024: {
            "revenue": 120.0,
            "cost_of_revenue": 60.0,
            "gross_profit": 60.0,
            "net_income": 15.0,
            "operating_cash_flow": 20.0,
            "total_assets": 120.0,
            "current_assets": 50.0,
            "current_liabilities": 25.0,
            "total_liabilities": 60.0,
            "equity": 60.0,
            "retained_earnings": 40.0,
            "operating_income": 20.0,
            "shares_outstanding": 100.0,
            "receivables": 12.0,
            "ppe_net": 35.0,
            "d_and_a": 6.0,
            "sga": 18.0,
            "long_term_debt": 8.0,
        },
    }

    scores = compute_scores(facts, 2024)
    assert set(scores.keys()) == {"altman_z2", "piotroski_f", "beneish_m", "dechow_f"}
    # Dechow needs extra items and FY-1 data that this minimal fixture lacks.
    assert isinstance(scores["dechow_f"], ScoreResult)
    assert scores["dechow_f"].status == "missing_input"
    for k, v in scores.items():
        if k == "dechow_f":
            continue
        assert isinstance(v, ScoreResult)
        assert v.status == "ok"
        assert v.value is not None
        assert v.label is not None
        dict_repr = v.to_dict()
        assert dict_repr["name"] == k
        assert dict_repr["value"] == v.value


def test_scores_with_real_aapl_facts(aapl_facts: dict[str, Any]) -> None:
    """Verify compute_scores against real aligned AAPL annual facts."""
    annual_facts = align_annual_facts(aapl_facts)
    assert 2024 in annual_facts
    assert 2023 in annual_facts

    scores = compute_scores(annual_facts, 2024)
    altman = scores["altman_z2"]
    piotroski = scores["piotroski_f"]
    beneish = scores["beneish_m"]

    assert altman.status == "ok"
    assert altman.value is not None
    assert altman.label in ("safe", "grey", "distress")

    assert piotroski.status == "ok"
    assert piotroski.value is not None
    assert 0 <= piotroski.value <= 9
    assert piotroski.label in ("strong", "moderate", "weak")

    assert beneish.status == "ok"
    assert beneish.value is not None
    assert beneish.label in ("possible_manipulator", "non_manipulator")


# ============================================================================
# Piotroski (2000) alignment, Altman not_meaningful, Beneish SGI caveat
# ============================================================================


def _pio_year(ni, ta, rev, ltd=None, ocf=20.0, ca=40.0, cl=20.0, so=1000.0, gp=None):
    d = {
        "net_income": ni,
        "total_assets": ta,
        "operating_cash_flow": ocf,
        "current_assets": ca,
        "current_liabilities": cl,
        "shares_outstanding": so,
        "revenue": rev,
        "gross_profit": gp if gp is not None else rev * 0.5,
    }
    if ltd is not None:
        d["long_term_debt"] = ltd
    return d


def test_piotroski_uses_beginning_of_year_assets_for_roa() -> None:
    """ROA_t = NI_t / TA_{t-1}; ROA_{t-1} = NI_{t-1} / TA_{t-2}."""
    # End-of-year ROA: 10/200=0.05 (t) vs 9/100=0.09 (t-1) -> delta_roa would be 0.
    # Beginning-of-year ROA: 10/100=0.10 (t) vs 9/150=0.06 (t-1) -> delta_roa is 1.
    facts = {
        2022: _pio_year(5.0, 150.0, 100.0),
        2023: _pio_year(9.0, 100.0, 100.0),
        2024: _pio_year(10.0, 200.0, 100.0),
    }
    res = piotroski_f(facts, 2024)
    assert res.status == "ok"
    assert res.components["roa"] == 1.0
    assert res.components["delta_roa"] == 1.0
    assert not any('FY' in n for n in res.notes)


def test_piotroski_beginning_of_year_asset_turnover() -> None:
    # rev/TA_{t-1}: 120/100=1.2 (t) vs 100/150=0.667 (t-1) -> 1
    # End-of-year would be 120/200=0.6 vs 100/100=1.0 -> 0
    facts = {
        2022: _pio_year(5.0, 150.0, 100.0),
        2023: _pio_year(9.0, 100.0, 100.0),
        2024: _pio_year(10.0, 200.0, 120.0),
    }
    res = piotroski_f(facts, 2024)
    assert res.components["delta_asset_turnover"] == 1.0


def test_piotroski_leverage_strict_decrease_and_average_assets() -> None:
    # t: 30 / avg(200,100)=150 -> 0.20 ; t-1: 30 / avg(100,100)=100 -> 0.30 -> decreased
    facts = {
        2022: _pio_year(5.0, 100.0, 100.0, ltd=30.0),
        2023: _pio_year(9.0, 100.0, 100.0, ltd=30.0),
        2024: _pio_year(10.0, 200.0, 100.0, ltd=30.0),
    }
    assert piotroski_f(facts, 2024).components["delta_leverage"] == 1.0

    # Equal leverage is NOT a strict decrease: 30/100 == 30/100
    facts[2024] = _pio_year(10.0, 100.0, 100.0, ltd=30.0)
    assert piotroski_f(facts, 2024).components["delta_leverage"] == 0.0

    # Increase -> 0
    facts[2024] = _pio_year(10.0, 100.0, 100.0, ltd=40.0)
    assert piotroski_f(facts, 2024).components["delta_leverage"] == 0.0


def test_piotroski_leverage_zero_debt_exception() -> None:
    # Zero debt in both years (missing or explicit) -> signal 1
    facts = {
        2022: _pio_year(5.0, 100.0, 100.0),
        2023: _pio_year(9.0, 100.0, 100.0, ltd=0.0),
        2024: _pio_year(10.0, 100.0, 100.0),
    }
    assert piotroski_f(facts, 2024).components["delta_leverage"] == 1.0

    # Debt appears this year only -> leverage increased -> 0
    facts[2024] = _pio_year(10.0, 100.0, 100.0, ltd=5.0)
    assert piotroski_f(facts, 2024).components["delta_leverage"] == 0.0


def test_piotroski_two_year_fallback_records_note() -> None:
    facts = {
        2023: _pio_year(9.0, 100.0, 100.0),
        2024: _pio_year(10.0, 200.0, 100.0),
    }
    res = piotroski_f(facts, 2024)
    assert res.status == "ok"
    assert res.value is not None
    fy_notes = [n for n in res.notes if "FY2022" in n]
    assert len(fy_notes) == 1
    assert res.to_dict()["notes"] == res.notes
    # Old end-of-year behaviour: ROA 10/200=0.05 < 9/100=0.09
    assert res.components["delta_roa"] == 0.0


def test_altman_negative_equity_is_not_meaningful() -> None:
    facts = {
        2024: {
            "total_assets": 50000.0,
            "current_assets": 5000.0,
            "current_liabilities": 4000.0,
            "total_liabilities": 53000.0,
            "equity": -3000.0,
            "retained_earnings": 40000.0,
            "operating_income": 12000.0,
        }
    }
    res = altman_z2(facts, 2024)
    assert res.status == "ok"
    assert res.value is not None
    assert res.label == "not_meaningful"
    assert res.components["X4"] < 0
    assert len(res.notes) == 1 and "equity" in res.notes[0].lower()


def test_altman_positive_equity_has_no_notes() -> None:
    facts = {
        2024: {
            "total_assets": 1000.0,
            "current_assets": 500.0,
            "current_liabilities": 100.0,
            "total_liabilities": 400.0,
            "equity": 600.0,
            "retained_earnings": 300.0,
            "operating_income": 150.0,
        }
    }
    res = altman_z2(facts, 2024)
    assert res.label == "safe"
    assert res.notes == []


def test_beneish_high_sgi_note_when_flagged() -> None:
    base = {
        "receivables": 10.0,
        "cost_of_revenue": 60.0,
        "current_assets": 40.0,
        "ppe_net": 30.0,
        "total_assets": 100.0,
        "d_and_a": 10.0,
        "sga": 20.0,
        "total_liabilities": 50.0,
    }
    facts = {
        2023: {**base, "revenue": 100.0, "net_income": 15.0, "operating_cash_flow": 15.0},
        2024: {
            **base,
            "revenue": 150.0,
            "cost_of_revenue": 90.0,
            "receivables": 15.0,
            "sga": 30.0,
            "net_income": 40.0,
            "operating_cash_flow": 0.0,
        },
    }
    res = beneish_m(facts, 2024)
    assert res.label == "possible_manipulator"
    assert res.components["SGI"] > 1.20
    assert len(res.notes) == 1
    assert "false-positive" in res.notes[0]
    assert "not a verdict" in res.notes[0]


def test_beneish_no_note_when_not_flagged() -> None:
    base = {
        "receivables": 10.0, "cost_of_revenue": 60.0, "current_assets": 40.0,
        "ppe_net": 30.0, "total_assets": 100.0, "d_and_a": 10.0, "sga": 20.0,
        "total_liabilities": 50.0, "net_income": 15.0, "operating_cash_flow": 15.0,
    }
    facts = {2023: {**base, "revenue": 100.0}, 2024: {**base, "revenue": 100.0}}
    assert beneish_m(facts, 2024).notes == []
