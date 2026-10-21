"""
Adversarial and boundary test suite for Task 4:
- Ratio Engine (fin_analyzer.analytics.ratios)
- YoY Trends Engine (fin_analyzer.analytics.trends)

Focuses on:
1. Data Model Contracts & Immutability:
   - RatioValue is a frozen dataclass; attempting to mutate any field raises FrozenInstanceError.
   - RatioDef is a dataclass; RATIO_DEFS catalog contains >=19 canonical ratios from §5.1.
   - Strict Literal unit enforcement ("pct", "x", "USD", "days").
   - Strict Literal status enforcement ("ok", "missing_input", "undefined").
2. Zero Denominator Defenses (status="undefined", value=None, NEVER ZeroDivisionError):
   - equity == 0 (debt_to_equity, roe)
   - current_liabilities == 0 (current_ratio, quick_ratio, cash_ratio)
   - revenue == 0 (gross_margin, operating_margin, net_margin, ocf_margin, fcf_margin, asset_turnover)
   - interest_expense == 0 (interest_coverage)
   - total_assets == 0 (roa, asset_turnover, liabilities_to_assets)
   - inventory == 0 (inventory_turnover)
   - receivables == 0 (receivables_turnover / dso)
   - net_income == 0 (cash_conversion)
3. Missing Input Handling (status="missing_input", value=None, NEVER silent 0.0):
   - Missing revenue, GP, operating_income, net_income, total_assets, equity, capex, etc.
   - Partial inputs faithfully recorded in RatioValue.inputs dictionary.
4. Negative Financial Value Semantics:
   - Negative net income (losses) producing correct negative margins and negative ROA/ROE.
   - Negative equity (balance sheet deficits) producing correct negative ROE and D/E.
   - Negative operating cash flow and negative free cash flow.
5. Growth Ratios across Irregular / Non-Consecutive Years:
   - Single year -> missing_input.
   - Gap in years (e.g. FY2020 followed by FY2023) -> FY2023 growth is missing_input (requires consecutive FY2022).
   - Negative prior-year base: normalization via abs(prev_year) per formula (curr - prev) / abs(prev) * 100.
   - Zero prior-year base: undefined / None.
6. YoY Trends Engine (yoy):
   - Return dictionary keys: abs_change, pct_change, pp_change.
   - Percentage-point change (pp_change) only populated when is_pct=True or unit in ("pct", "pp"); None otherwise.
   - Absolute value normalization for negative base in pct_change.
   - Zero base handling (pct_change is None).
   - Empty series, single-year series, unordered dictionary keys, and series with None values.
7. Real-world 10-K Fixtures Grounding:
   - Apple (AAPL FY2024): Exact hand-verified gross margin (46.2063...%), missing interest_expense defense.
   - Microsoft (MSFT FY2024): Populated interest_coverage verification.
   - Walmart (WMT FY2025): Non-calendar fiscal year alignment and multi-year growth verification.
"""

from __future__ import annotations

import dataclasses
from datetime import date
import json
from pathlib import Path
from typing import Any

import pytest

from fin_analyzer.edgar.facts import AnnualFacts, FactValue, align_annual_facts
from fin_analyzer.analytics.ratios import (
    RATIO_DEFS,
    RatioDef,
    RatioValue,
    compute_ratios,
)
from fin_analyzer.analytics.trends import yoy


# ============================================================================
# Synthetic Test Helpers
# ============================================================================


def make_fact(item: str, fy: int, val: float, unit: str = "USD") -> FactValue:
    """Create a minimal valid FactValue for synthetic facts testing."""
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=float(val),
        unit=unit,
        concept=f"us-gaap:{item}",
        accession=f"0000000000-{fy % 100:02d}-000001",
        period_end=date(fy, 12, 31),
    )


def make_annual_facts(data: dict[int, dict[str, float]]) -> AnnualFacts:
    """
    Construct AnnualFacts from a simplified nested dict:
    {fiscal_year: {canonical_item: float_value}}.
    """
    facts: AnnualFacts = {}
    for fy, items in data.items():
        facts[fy] = {}
        for item, val in items.items():
            facts[fy][item] = make_fact(item, fy, val)
    return facts


def _find_ratio(ratios_dict: dict[str, RatioValue], *candidates: str) -> RatioValue:
    """Helper to retrieve a RatioValue given candidate canonical names / aliases."""
    for c in candidates:
        if c in ratios_dict:
            return ratios_dict[c]
    raise KeyError(
        f"None of {candidates} found in ratios dict. Available keys: {sorted(ratios_dict.keys())}"
    )


def _find_ratio_def(defs_dict: dict[str, RatioDef], *candidates: str) -> RatioDef:
    """Helper to retrieve a RatioDef given candidate canonical names / aliases."""
    for c in candidates:
        if c in defs_dict:
            return defs_dict[c]
    raise KeyError(
        f"None of {candidates} found in RATIO_DEFS. Available keys: {sorted(defs_dict.keys())}"
    )


# ============================================================================
# 1. Ratio Data Model Contracts & Immutability
# ============================================================================


class TestRatioDataModelContracts:
    """Verify dataclass schemas, immutability, literal bounds, and RATIO_DEFS catalog."""

    def test_ratio_value_is_frozen_dataclass(self):
        """RatioValue must be a frozen dataclass preventing mutation of all attributes."""
        assert dataclasses.is_dataclass(RatioValue), "RatioValue must be a dataclass"

        rv = RatioValue(
            value=46.2,
            unit="pct",
            status="ok",
            inputs={"revenue": 100.0, "gross_profit": 46.2},
        )

        with pytest.raises(dataclasses.FrozenInstanceError):
            rv.value = 50.0  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            rv.unit = "x"  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            rv.status = "undefined"  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            rv.inputs = {}  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(rv, "new_arbitrary_field", "forbidden")

    def test_ratio_value_valid_literals(self):
        """Verify valid units ('pct', 'x', 'USD', 'days') and statuses ('ok', 'missing_input', 'undefined')."""
        valid_units = ["pct", "x", "USD", "days"]
        valid_statuses = ["ok", "missing_input", "undefined"]

        for u in valid_units:
            for s in valid_statuses:
                val = 100.0 if s == "ok" else None
                rv = RatioValue(value=val, unit=u, status=s, inputs={})  # type: ignore
                assert rv.unit == u
                assert rv.status == s
                assert rv.value == val

    def test_ratio_value_equality(self):
        """RatioValue instances with identical fields must compare equal."""
        rv1 = RatioValue(value=10.0, unit="x", status="ok", inputs={"a": 1.0})
        rv2 = RatioValue(value=10.0, unit="x", status="ok", inputs={"a": 1.0})
        rv3 = RatioValue(value=None, unit="x", status="missing_input", inputs={})

        assert rv1 == rv2
        assert rv1 != rv3
        assert rv2 != rv3

    def test_ratio_def_is_dataclass(self):
        """RatioDef must be a dataclass defining ratio metadata."""
        assert dataclasses.is_dataclass(RatioDef), "RatioDef must be a dataclass"

    def test_ratio_defs_catalog_completeness(self):
        """
        Verify RATIO_DEFS catalog contains all 19+ required ratios from Section 5.1
        with valid units ('pct', 'x', 'USD', 'days').
        """
        assert isinstance(RATIO_DEFS, dict), "RATIO_DEFS must be a dict"
        assert len(RATIO_DEFS) >= 19, f"RATIO_DEFS must contain >=19 ratios, found {len(RATIO_DEFS)}"

        required_ratios = [
            ("gross_margin",),
            ("operating_margin",),
            ("net_margin",),
            ("roa", "return_on_assets"),
            ("roe", "return_on_equity"),
            ("current_ratio",),
            ("quick_ratio",),
            ("cash_ratio",),
            ("debt_to_equity",),
            ("liabilities_to_assets",),
            ("interest_coverage",),
            ("asset_turnover",),
            ("inventory_turnover",),
            ("receivables_turnover", "dso"),
            ("operating_cash_flow_margin", "ocf_margin"),
            ("free_cash_flow", "fcf"),
            ("fcf_margin",),
            ("cash_conversion",),
            ("revenue_growth",),
            ("net_income_growth",),
        ]

        valid_units = {"pct", "x", "USD", "days"}

        for candidates in required_ratios:
            rdef = _find_ratio_def(RATIO_DEFS, *candidates)
            assert isinstance(rdef, RatioDef), f"Ratio definition {candidates} must be a RatioDef instance"
            assert hasattr(rdef, "unit"), f"RatioDef for {candidates} must have a 'unit' attribute"
            assert rdef.unit in valid_units, f"RatioDef unit '{rdef.unit}' for {candidates} must be in {valid_units}"


# ============================================================================
# 2. Zero Denominator Defenses (status="undefined", value=None)
# ============================================================================


class TestZeroDenominatorAdversarial:
    """
    Adversarial zero denominator tests:
    Under NO circumstances may ZeroDivisionError be raised.
    The ratio status must be 'undefined', value must be None, and inputs must be preserved.
    """

    def test_zero_equity_debt_to_equity_and_roe(self):
        """When equity is 0.0, debt_to_equity and ROE must be status='undefined', value=None."""
        facts = make_annual_facts({
            2024: {
                "equity": 0.0,
                "long_term_debt": 500.0,
                "total_liabilities": 800.0,
                "net_income": 100.0,
            }
        })
        res = compute_ratios(facts)[2024]

        de = _find_ratio(res, "debt_to_equity")
        assert de.status == "undefined", f"Expected undefined, got {de.status}"
        assert de.value is None
        assert de.unit == "x"
        assert de.inputs.get("equity") == 0.0

        roe = _find_ratio(res, "roe", "return_on_equity")
        assert roe.status == "undefined"
        assert roe.value is None
        assert roe.unit == "pct"
        assert roe.inputs.get("equity") == 0.0
        assert roe.inputs.get("net_income") == 100.0

    def test_zero_current_liabilities_liquidity_ratios(self):
        """When current_liabilities is 0.0, current_ratio, quick_ratio, and cash_ratio must be undefined."""
        facts = make_annual_facts({
            2024: {
                "current_assets": 1000.0,
                "inventory": 200.0,
                "cash": 300.0,
                "receivables": 400.0,
                "current_liabilities": 0.0,
            }
        })
        res = compute_ratios(facts)[2024]

        cr = _find_ratio(res, "current_ratio")
        assert cr.status == "undefined"
        assert cr.value is None
        assert cr.unit == "x"
        assert cr.inputs.get("current_liabilities") == 0.0

        qr = _find_ratio(res, "quick_ratio")
        assert qr.status == "undefined"
        assert qr.value is None
        assert qr.unit == "x"
        assert qr.inputs.get("current_liabilities") == 0.0

        cash_r = _find_ratio(res, "cash_ratio")
        assert cash_r.status == "undefined"
        assert cash_r.value is None
        assert cash_r.unit == "x"
        assert cash_r.inputs.get("current_liabilities") == 0.0

    def test_zero_revenue_margins_and_turnover(self):
        """When revenue is 0.0, all revenue-denominated margins and turnovers must be undefined."""
        facts = make_annual_facts({
            2024: {
                "revenue": 0.0,
                "gross_profit": 50.0,
                "operating_income": 20.0,
                "net_income": 10.0,
                "operating_cash_flow": 15.0,
                "capex": 5.0,
                "total_assets": 500.0,
                "receivables": 100.0,
            }
        })
        res = compute_ratios(facts)[2024]

        gm = _find_ratio(res, "gross_margin")
        assert gm.status == "undefined"
        assert gm.value is None
        assert gm.unit == "pct"
        assert gm.inputs.get("revenue") == 0.0

        om = _find_ratio(res, "operating_margin")
        assert om.status == "undefined"
        assert om.value is None
        assert om.unit == "pct"

        nm = _find_ratio(res, "net_margin")
        assert nm.status == "undefined"
        assert nm.value is None
        assert nm.unit == "pct"

        ocfm = _find_ratio(res, "operating_cash_flow_margin", "ocf_margin")
        assert ocfm.status == "undefined"
        assert ocfm.value is None
        assert ocfm.unit == "pct"

        fcfm = _find_ratio(res, "fcf_margin")
        assert fcfm.status == "undefined"
        assert fcfm.value is None
        assert fcfm.unit == "pct"

        # If receivables turnover is defined as DSO = receivables / revenue * 365
        # or if revenue is denominator, it must be undefined
        if "dso" in res and res["dso"].unit == "days":
            dso = res["dso"]
            assert dso.status == "undefined"
            assert dso.value is None

    def test_zero_interest_expense_interest_coverage(self):
        """When interest_expense is 0.0, interest_coverage must be undefined."""
        facts = make_annual_facts({
            2024: {
                "operating_income": 500.0,
                "interest_expense": 0.0,
            }
        })
        res = compute_ratios(facts)[2024]

        ic = _find_ratio(res, "interest_coverage")
        assert ic.status == "undefined"
        assert ic.value is None
        assert ic.unit == "x"
        assert ic.inputs.get("interest_expense") == 0.0

    def test_zero_total_assets_roa_and_asset_turnover(self):
        """When total_assets is 0.0, roa, asset_turnover, liabilities_to_assets must be undefined."""
        facts = make_annual_facts({
            2024: {
                "total_assets": 0.0,
                "net_income": 100.0,
                "revenue": 500.0,
                "total_liabilities": 200.0,
            }
        })
        res = compute_ratios(facts)[2024]

        roa = _find_ratio(res, "roa", "return_on_assets")
        assert roa.status == "undefined"
        assert roa.value is None
        assert roa.unit == "pct"
        assert roa.inputs.get("total_assets") == 0.0

        at = _find_ratio(res, "asset_turnover")
        assert at.status == "undefined"
        assert at.value is None
        assert at.unit == "x"

        lta = _find_ratio(res, "liabilities_to_assets")
        assert lta.status == "undefined"
        assert lta.value is None

    def test_zero_inventory_inventory_turnover(self):
        """When inventory is 0.0, inventory_turnover must be undefined."""
        facts = make_annual_facts({
            2024: {
                "cost_of_revenue": 400.0,
                "revenue": 600.0,
                "inventory": 0.0,
            }
        })
        res = compute_ratios(facts)[2024]

        it = _find_ratio(res, "inventory_turnover")
        assert it.status == "undefined"
        assert it.value is None
        assert it.unit == "x"
        assert it.inputs.get("inventory") == 0.0

    def test_zero_receivables_receivables_turnover(self):
        """When receivables is 0.0, receivables turnover (revenue / receivables) must be undefined."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "receivables": 0.0,
            }
        })
        res = compute_ratios(facts)[2024]

        rt = _find_ratio(res, "receivables_turnover", "dso")
        if rt.unit == "x":
            assert rt.status == "undefined"
            assert rt.value is None

    def test_zero_net_income_cash_conversion(self):
        """When net_income is 0.0, cash_conversion (OCF / net_income) must be undefined."""
        facts = make_annual_facts({
            2024: {
                "operating_cash_flow": 250.0,
                "net_income": 0.0,
            }
        })
        res = compute_ratios(facts)[2024]

        cc = _find_ratio(res, "cash_conversion")
        assert cc.status == "undefined"
        assert cc.value is None
        assert cc.inputs.get("net_income") == 0.0

    def test_zero_numerator_and_zero_denominator_both_zero(self):
        """When both numerator and denominator are 0.0, status must be undefined, NEVER ZeroDivisionError."""
        facts = make_annual_facts({
            2024: {
                "revenue": 0.0,
                "gross_profit": 0.0,
                "net_income": 0.0,
                "equity": 0.0,
                "operating_income": 0.0,
                "interest_expense": 0.0,
            }
        })
        res = compute_ratios(facts)[2024]

        assert res["gross_margin"].status == "undefined"
        assert res["gross_margin"].value is None

        roe = _find_ratio(res, "roe", "return_on_equity")
        assert roe.status == "undefined"
        assert roe.value is None

        ic = _find_ratio(res, "interest_coverage")
        assert ic.status == "undefined"
        assert ic.value is None


# ============================================================================
# 3. Missing Input Handling (status="missing_input", value=None)
# ============================================================================


class TestMissingInputsAdversarial:
    """
    Missing inputs must yield status='missing_input' and value=None.
    NEVER may a missing input default to 0.0 or calculate a silent bogus ratio.
    """

    def test_missing_revenue_infects_all_revenue_ratios(self):
        """If revenue is absent, all ratios requiring revenue must have status='missing_input'."""
        facts = make_annual_facts({
            2024: {
                "gross_profit": 500.0,
                "operating_income": 200.0,
                "net_income": 150.0,
                "operating_cash_flow": 180.0,
                "capex": 40.0,
                "total_assets": 2000.0,
            }
        })
        res = compute_ratios(facts)[2024]

        gm = _find_ratio(res, "gross_margin")
        assert gm.status == "missing_input"
        assert gm.value is None
        assert gm.value != 0.0
        assert "revenue" not in gm.inputs
        assert gm.inputs.get("gross_profit") == 500.0

        om = _find_ratio(res, "operating_margin")
        assert om.status == "missing_input"
        assert om.value is None

        nm = _find_ratio(res, "net_margin")
        assert nm.status == "missing_input"
        assert nm.value is None

        ocfm = _find_ratio(res, "operating_cash_flow_margin", "ocf_margin")
        assert ocfm.status == "missing_input"
        assert ocfm.value is None

        fcfm = _find_ratio(res, "fcf_margin")
        assert fcfm.status == "missing_input"
        assert fcfm.value is None

        at = _find_ratio(res, "asset_turnover")
        assert at.status == "missing_input"
        assert at.value is None

        rev_growth = _find_ratio(res, "revenue_growth")
        assert rev_growth.status == "missing_input"
        assert rev_growth.value is None

    def test_missing_gross_profit_is_missing_not_zero(self):
        """If gross_profit is absent, gross_margin must be missing_input, not 0.0%."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
            }
        })
        res = compute_ratios(facts)[2024]

        gm = _find_ratio(res, "gross_margin")
        assert gm.status == "missing_input"
        assert gm.value is None
        assert gm.inputs.get("revenue") == 1000.0
        assert "gross_profit" not in gm.inputs

    def test_missing_operating_income(self):
        """If operating_income is absent, operating_margin and interest_coverage must be missing_input."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "interest_expense": 50.0,
            }
        })
        res = compute_ratios(facts)[2024]

        om = _find_ratio(res, "operating_margin")
        assert om.status == "missing_input"
        assert om.value is None

        ic = _find_ratio(res, "interest_coverage")
        assert ic.status == "missing_input"
        assert ic.value is None

    def test_missing_net_income(self):
        """If net_income is absent, net_margin, roa, roe, cash_conversion must be missing_input."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "total_assets": 2000.0,
                "equity": 800.0,
                "operating_cash_flow": 200.0,
            }
        })
        res = compute_ratios(facts)[2024]

        assert _find_ratio(res, "net_margin").status == "missing_input"
        assert _find_ratio(res, "roa", "return_on_assets").status == "missing_input"
        assert _find_ratio(res, "roe", "return_on_equity").status == "missing_input"
        assert _find_ratio(res, "cash_conversion").status == "missing_input"
        assert _find_ratio(res, "net_income_growth").status == "missing_input"

    def test_missing_capex_handles_fcf(self):
        """If capex is missing, free_cash_flow and fcf_margin must be missing_input."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "operating_cash_flow": 300.0,
            }
        })
        res = compute_ratios(facts)[2024]

        fcf = _find_ratio(res, "free_cash_flow", "fcf")
        assert fcf.status == "missing_input"
        assert fcf.value is None

        fcfm = _find_ratio(res, "fcf_margin")
        assert fcfm.status == "missing_input"
        assert fcfm.value is None

    def test_missing_current_liabilities_handles_liquidity(self):
        """If current_liabilities is missing, liquidity ratios must be missing_input."""
        facts = make_annual_facts({
            2024: {
                "current_assets": 1000.0,
                "cash": 300.0,
                "inventory": 200.0,
            }
        })
        res = compute_ratios(facts)[2024]

        assert _find_ratio(res, "current_ratio").status == "missing_input"
        assert _find_ratio(res, "quick_ratio").status == "missing_input"
        assert _find_ratio(res, "cash_ratio").status == "missing_input"

    def test_missing_inputs_never_inject_silent_zero(self):
        """Verify across all computed ratios: if status is missing_input, value is strictly None."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
            }
        })
        res = compute_ratios(facts)[2024]

        for r_name, rv in res.items():
            if rv.status == "missing_input":
                assert rv.value is None, f"Ratio {r_name} had missing_input status but value={rv.value} (must be None)"
                assert rv.value != 0.0, f"Ratio {r_name} injected silent zero!"


# ============================================================================
# 4. Negative Financial Value Semantics
# ============================================================================


class TestNegativeValuesAdversarial:
    """
    Real-world financial filings frequently have negative values:
    net losses, operating losses, negative cash flows, book equity deficits.
    Verify engine calculates mathematically exact negative ratios.
    """

    def test_negative_net_income_losses(self):
        """Negative net income (net loss) produces correct negative margins, ROA, ROE, cash conversion."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "net_income": -250.0,
                "total_assets": 2000.0,
                "equity": 500.0,
                "operating_cash_flow": 125.0,
            }
        })
        res = compute_ratios(facts)[2024]

        nm = _find_ratio(res, "net_margin")
        assert nm.status == "ok"
        assert nm.value == pytest.approx(-25.0)
        assert nm.unit == "pct"

        roa = _find_ratio(res, "roa", "return_on_assets")
        assert roa.status == "ok"
        assert roa.value == pytest.approx(-12.5)
        assert roa.unit == "pct"

        roe = _find_ratio(res, "roe", "return_on_equity")
        assert roe.status == "ok"
        assert roe.value == pytest.approx(-50.0)
        assert roe.unit == "pct"

        cc = _find_ratio(res, "cash_conversion")
        assert cc.status == "ok"
        assert cc.value == pytest.approx(125.0 / -250.0)

    def test_negative_equity_balance_sheet_deficit(self):
        """Negative equity (accumulated deficit exceeding capital) produces negative ROE and D/E."""
        facts = make_annual_facts({
            2024: {
                "equity": -400.0,
                "net_income": 100.0,
                "long_term_debt": 800.0,
                "total_liabilities": 1200.0,
            }
        })
        res = compute_ratios(facts)[2024]

        roe = _find_ratio(res, "roe", "return_on_equity")
        assert roe.status == "ok"
        # 100.0 / -400.0 * 100 = -25.0%
        assert roe.value == pytest.approx(-25.0)

        de = _find_ratio(res, "debt_to_equity")
        assert de.status == "ok"
        # long_term_debt / equity: 800 / -400 = -2.0x (or total_liabilities / equity: 1200 / -400 = -3.0x)
        assert de.value in (pytest.approx(-2.0), pytest.approx(-3.0))

    def test_negative_operating_income_operating_loss(self):
        """Negative operating income produces negative operating margin and negative interest coverage."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "operating_income": -120.0,
                "interest_expense": 40.0,
            }
        })
        res = compute_ratios(facts)[2024]

        om = _find_ratio(res, "operating_margin")
        assert om.status == "ok"
        assert om.value == pytest.approx(-12.0)

        ic = _find_ratio(res, "interest_coverage")
        assert ic.status == "ok"
        assert ic.value == pytest.approx(-3.0)

    def test_negative_operating_cash_flow_cash_burn(self):
        """Negative operating cash flow produces negative OCF margin, negative FCF, and negative FCF margin."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "operating_cash_flow": -150.0,
                "capex": 50.0,
            }
        })
        res = compute_ratios(facts)[2024]

        ocfm = _find_ratio(res, "operating_cash_flow_margin", "ocf_margin")
        assert ocfm.status == "ok"
        assert ocfm.value == pytest.approx(-15.0)

        fcf = _find_ratio(res, "free_cash_flow", "fcf")
        assert fcf.status == "ok"
        # OCF - capex = -150 - 50 = -200
        assert fcf.value == pytest.approx(-200.0)
        assert fcf.unit == "USD"

        fcfm = _find_ratio(res, "fcf_margin")
        assert fcfm.status == "ok"
        # -200 / 1000 * 100 = -20%
        assert fcfm.value == pytest.approx(-20.0)

    def test_negative_gross_profit(self):
        """When cost of revenue exceeds revenue, gross profit is negative and gross margin is negative."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "gross_profit": -50.0,
            }
        })
        res = compute_ratios(facts)[2024]

        gm = _find_ratio(res, "gross_margin")
        assert gm.status == "ok"
        assert gm.value == pytest.approx(-5.0)


# ============================================================================
# 5. Growth Ratios across Missing / Non-Consecutive Years
# ============================================================================


class TestGrowthRatiosAdversarial:
    """
    Multi-year growth ratios (revenue_growth, net_income_growth):
    - First available year has no prior year -> missing_input.
    - Non-consecutive years (FY2020 followed by FY2023 without FY2022) -> FY2023 is missing_input!
    - Negative base year normalization: (curr - prev) / abs(prev) * 100.
    - Zero base year -> undefined.
    - Unordered dict keys must be sorted chronologically.
    """

    def test_growth_first_year_in_facts_is_missing_input(self):
        """The earliest fiscal year in facts has no prior year, so growth ratios must be missing_input."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "net_income": 200.0,
            }
        })
        res = compute_ratios(facts)[2024]

        rg = _find_ratio(res, "revenue_growth")
        assert rg.status == "missing_input"
        assert rg.value is None

        nig = _find_ratio(res, "net_income_growth")
        assert nig.status == "missing_input"
        assert nig.value is None

    def test_growth_across_non_consecutive_years_missing_intermediate(self):
        """
        FY2020 followed directly by FY2023 (missing FY2021 and FY2022).
        FY2023 revenue_growth MUST be missing_input because the consecutive prior year (FY2022) is absent.
        It must NEVER erroneously compute 3-year growth as annual YoY growth.
        """
        facts = make_annual_facts({
            2020: {
                "revenue": 100.0,
                "net_income": 20.0,
            },
            2023: {
                "revenue": 180.0,
                "net_income": 50.0,
            },
        })
        all_ratios = compute_ratios(facts)

        assert all_ratios[2020]["revenue_growth"].status == "missing_input"
        assert all_ratios[2020]["net_income_growth"].status == "missing_input"

        assert all_ratios[2023]["revenue_growth"].status == "missing_input"
        assert all_ratios[2023]["revenue_growth"].value is None
        assert all_ratios[2023]["net_income_growth"].status == "missing_input"
        assert all_ratios[2023]["net_income_growth"].value is None

    def test_growth_consecutive_years_normal(self):
        """Consecutive fiscal years compute exact percentage YoY growth."""
        facts = make_annual_facts({
            2021: {
                "revenue": 1000.0,
                "net_income": 200.0,
            },
            2022: {
                "revenue": 1250.0,
                "net_income": 260.0,
            },
        })
        res = compute_ratios(facts)

        rg_2022 = _find_ratio(res[2022], "revenue_growth")
        assert rg_2022.status == "ok"
        # (1250 - 1000) / 1000 * 100 = 25.0%
        assert rg_2022.value == pytest.approx(25.0)
        assert rg_2022.unit == "pct"

        nig_2022 = _find_ratio(res[2022], "net_income_growth")
        assert nig_2022.status == "ok"
        # (260 - 200) / 200 * 100 = 30.0%
        assert nig_2022.value == pytest.approx(30.0)
        assert nig_2022.unit == "pct"

    def test_growth_prior_year_base_negative_normalized(self):
        """
        When prior-year base is negative (e.g. net income −100 to +50):
        pct_change = (50 - (-100)) / abs(-100) * 100 = +150.0%.
        Formula MUST use abs(prior) to correctly reflect positive improvement.
        """
        facts = make_annual_facts({
            2021: {
                "net_income": -100.0,
            },
            2022: {
                "net_income": 50.0,
            },
        })
        res = compute_ratios(facts)

        nig = _find_ratio(res[2022], "net_income_growth")
        assert nig.status == "ok"
        assert nig.value == pytest.approx(150.0)

    def test_growth_prior_year_base_zero_undefined(self):
        """When prior-year base is 0.0, growth ratio status must be undefined, value must be None."""
        facts = make_annual_facts({
            2021: {
                "revenue": 0.0,
            },
            2022: {
                "revenue": 100.0,
            },
        })
        res = compute_ratios(facts)

        rg = _find_ratio(res[2022], "revenue_growth")
        assert rg.status == "undefined"
        assert rg.value is None

    def test_growth_unordered_input_years(self):
        """Providing fiscal years in reverse or random dict order must still compute accurate growth."""
        facts = make_annual_facts({
            2023: {"revenue": 150.0},
            2021: {"revenue": 100.0},
            2022: {"revenue": 120.0},
        })
        res = compute_ratios(facts)

        assert res[2021]["revenue_growth"].status == "missing_input"
        assert res[2022]["revenue_growth"].status == "ok"
        assert res[2022]["revenue_growth"].value == pytest.approx(20.0)
        assert res[2023]["revenue_growth"].status == "ok"
        assert res[2023]["revenue_growth"].value == pytest.approx(25.0)


# ============================================================================
# 6. YoY Trends Engine (yoy)
# ============================================================================


class TestYoYTrendsAdversarial:
    """
    Adversarial tests for fin_analyzer.analytics.trends.yoy:
    Signature: yoy(series: dict[int, float | None], is_pct: bool = False, unit: str | None = None)
    Returns: dict[int, dict[str, float | None]] with keys:
             abs_change, pct_change, pp_change.
    """

    def test_yoy_empty_series(self):
        """Empty series input returns empty dict."""
        assert yoy({}) == {}

    def test_yoy_single_year(self):
        """Single year has no prior year, so all change fields must be None."""
        res = yoy({2024: 100.0})
        assert 2024 in res
        assert res[2024]["abs_change"] is None
        assert res[2024]["pct_change"] is None
        assert res[2024]["pp_change"] is None

    def test_yoy_standard_consecutive_series(self):
        """Standard positive series calculates abs_change and pct_change; pp_change is None when not pct."""
        series = {2020: 100.0, 2021: 150.0}
        res = yoy(series)

        assert res[2020]["abs_change"] is None
        assert res[2020]["pct_change"] is None
        assert res[2020]["pp_change"] is None

        assert res[2021]["abs_change"] == pytest.approx(50.0)
        assert res[2021]["pct_change"] == pytest.approx(50.0)
        assert res[2021]["pp_change"] is None

    def test_yoy_is_pct_true_computes_pp_change(self):
        """When is_pct=True, pp_change is computed as (curr - prev)."""
        # Margin increases from 40.0% to 42.0%:
        # pp_change = 2.0 pp
        # pct_change = (42 - 40) / 40 * 100 = 5.0%
        series = {2020: 40.0, 2021: 42.0}
        res = yoy(series, is_pct=True)

        assert res[2021]["pp_change"] == pytest.approx(2.0)
        assert res[2021]["pct_change"] == pytest.approx(5.0)
        assert res[2021]["abs_change"] == pytest.approx(2.0)

    def test_yoy_unit_pct_and_unit_pp_compute_pp_change(self):
        """When unit='pct' or unit='pp', pp_change must be computed."""
        series = {2020: 25.0, 2021: 30.0}

        res_pct = yoy(series, unit="pct")
        assert res_pct[2021]["pp_change"] == pytest.approx(5.0)
        assert res_pct[2021]["pct_change"] == pytest.approx(20.0)

        res_pp = yoy(series, unit="pp")
        assert res_pp[2021]["pp_change"] == pytest.approx(5.0)

    def test_yoy_non_pct_units_pp_change_strictly_none(self):
        """When unit is 'USD', 'x', 'days', or None (and is_pct=False), pp_change MUST be None."""
        series = {2020: 100.0, 2021: 150.0}

        for u in ["USD", "x", "days", None]:
            res = yoy(series, is_pct=False, unit=u)
            assert res[2021]["pp_change"] is None, f"pp_change must be None for unit={u}"
            assert res[2021]["abs_change"] == pytest.approx(50.0)
            assert res[2021]["pct_change"] == pytest.approx(50.0)

    def test_yoy_negative_base_normalization(self):
        """
        Prior-year base negative in pct_change:
        (curr - prev) / abs(prev) * 100
        """
        # Case A: -100 to +50 -> (50 - (-100)) / 100 * 100 = +150%
        res_a = yoy({2020: -100.0, 2021: 50.0})
        assert res_a[2021]["abs_change"] == pytest.approx(150.0)
        assert res_a[2021]["pct_change"] == pytest.approx(150.0)

        # Case B: -100 to -150 -> (-150 - (-100)) / 100 * 100 = -50%
        res_b = yoy({2020: -100.0, 2021: -150.0})
        assert res_b[2021]["abs_change"] == pytest.approx(-50.0)
        assert res_b[2021]["pct_change"] == pytest.approx(-50.0)

        # Case C: -100 to -50 -> (-50 - (-100)) / 100 * 100 = +50%
        res_c = yoy({2020: -100.0, 2021: -50.0})
        assert res_c[2021]["abs_change"] == pytest.approx(50.0)
        assert res_c[2021]["pct_change"] == pytest.approx(50.0)

        # Case D: +100 to -50 -> (-50 - 100) / 100 * 100 = -150%
        res_d = yoy({2020: 100.0, 2021: -50.0})
        assert res_d[2021]["abs_change"] == pytest.approx(-150.0)
        assert res_d[2021]["pct_change"] == pytest.approx(-150.0)

    def test_yoy_zero_base_pct_change_is_none(self):
        """When prior year is 0.0, pct_change is division by zero -> must be None, NOT ZeroDivisionError."""
        series = {2020: 0.0, 2021: 50.0}
        res = yoy(series)

        assert res[2021]["abs_change"] == pytest.approx(50.0)
        assert res[2021]["pct_change"] is None

        # Zero to zero
        res_zeros = yoy({2020: 0.0, 2021: 0.0})
        assert res_zeros[2021]["abs_change"] == pytest.approx(0.0)
        assert res_zeros[2021]["pct_change"] is None

    def test_yoy_gap_in_years_yields_none(self):
        """Gaps in series (non-consecutive years e.g. 2020 -> 2023) yield None for all change fields."""
        series = {2020: 100.0, 2023: 150.0}
        res = yoy(series)

        assert res[2020]["abs_change"] is None
        assert res[2023]["abs_change"] is None
        assert res[2023]["pct_change"] is None
        assert res[2023]["pp_change"] is None

    def test_yoy_none_values_in_series(self):
        """Years with None values in series return None for all changes and do not break subsequent years."""
        series = {2020: 100.0, 2021: None, 2022: 120.0, 2023: 150.0}
        res = yoy(series)

        assert res[2021]["abs_change"] is None
        assert res[2021]["pct_change"] is None

        # 2022 has prior year 2021 as None -> all None
        assert res[2022]["abs_change"] is None
        assert res[2022]["pct_change"] is None

        # 2023 has valid prior year 2022 -> valid changes
        assert res[2023]["abs_change"] == pytest.approx(30.0)
        assert res[2023]["pct_change"] == pytest.approx(25.0)

    def test_yoy_unordered_keys_processed_chronologically(self):
        """Unordered dictionary keys are processed in sorted fiscal year order."""
        series = {2023: 300.0, 2021: 100.0, 2022: 200.0}
        res = yoy(series)

        assert res[2021]["abs_change"] is None
        assert res[2022]["abs_change"] == pytest.approx(100.0)
        assert res[2022]["pct_change"] == pytest.approx(100.0)
        assert res[2023]["abs_change"] == pytest.approx(100.0)
        assert res[2023]["pct_change"] == pytest.approx(50.0)


# ============================================================================
# 7. Structural Integrity & Boundary Resiliency
# ============================================================================


class TestComputeRatiosStructuralAdversarial:
    """Boundary conditions on compute_ratios facts input."""

    def test_empty_facts_returns_empty_dict(self):
        """Passing an empty facts dictionary returns an empty dictionary."""
        assert compute_ratios({}) == {}

    def test_year_with_empty_items(self):
        """Passing a fiscal year with no canonical items returns all ratios as missing_input."""
        facts: AnnualFacts = {2024: {}}
        res = compute_ratios(facts)

        assert 2024 in res
        assert len(res[2024]) >= 19
        for r_name, rv in res[2024].items():
            assert rv.status == "missing_input", f"{r_name} should be missing_input"
            assert rv.value is None

    def test_facts_with_extraneous_items_ignored(self):
        """Extraneous or unknown canonical facts do not break computation."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1000.0,
                "gross_profit": 400.0,
                "cryptocurrency_holdings": 999999.0,
                "random_tag": 42.0,
            }
        })
        res = compute_ratios(facts)[2024]
        gm = _find_ratio(res, "gross_margin")
        assert gm.status == "ok"
        assert gm.value == pytest.approx(40.0)

    def test_extreme_floating_point_bounds(self):
        """Extremely large financial numbers (e.g. 1e14) compute without overflow."""
        facts = make_annual_facts({
            2024: {
                "revenue": 1e12,
                "gross_profit": 4e11,
            }
        })
        res = compute_ratios(facts)[2024]
        gm = _find_ratio(res, "gross_margin")
        assert gm.status == "ok"
        assert gm.value == pytest.approx(40.0)


# ============================================================================
# 8. Real-world 10-K Fixture Verification
# ============================================================================


@pytest.fixture(scope="module")
def apple_facts() -> AnnualFacts:
    fixture_path = Path(__file__).parent / "fixtures" / "AAPL_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return align_annual_facts(data)


@pytest.fixture(scope="module")
def msft_facts() -> AnnualFacts:
    fixture_path = Path(__file__).parent / "fixtures" / "MSFT_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return align_annual_facts(data)


@pytest.fixture(scope="module")
def wmt_facts() -> AnnualFacts:
    fixture_path = Path(__file__).parent / "fixtures" / "WMT_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return align_annual_facts(data)


class TestRealFixturesIntegration:
    """
    Integration verification on real 10-K fixtures:
    tests/fixtures/{AAPL,MSFT,WMT}_companyfacts.json aligned via align_annual_facts.
    """

    def test_apple_fixture_fy2024_exact_values_and_missing_interest(self, apple_facts: AnnualFacts):
        """
        Verify Apple FY2024:
        - Hand-computed gross margin equals fixture values to 1e-9 per Task 4 spec.
        - Apple FY2024 does not report interest_expense -> interest_coverage MUST be missing_input, value=None.
        - Other canonical ratios compute with status='ok'.
        """
        ratios = compute_ratios(apple_facts)
        assert 2024 in ratios
        fy24 = ratios[2024]

        # In AAPL FY2024: revenue=391,035,000,000; gross_profit=180,683,000,000
        expected_gm = (180_683_000_000.0 / 391_035_000_000.0) * 100.0
        gm = _find_ratio(fy24, "gross_margin")
        assert gm.status == "ok"
        assert gm.unit == "pct"
        assert gm.value == pytest.approx(expected_gm, abs=1e-9)

        # Current ratio: current_assets=152,987,000,000; current_liabilities=176,392,000,000
        expected_cr = 152_987_000_000.0 / 176_392_000_000.0
        cr = _find_ratio(fy24, "current_ratio")
        assert cr.status == "ok"
        assert cr.unit == "x"
        assert cr.value == pytest.approx(expected_cr, rel=1e-6)

        # Net margin: net_income=93,736,000,000 / 391,035,000,000 * 100
        expected_nm = (93_736_000_000.0 / 391_035_000_000.0) * 100.0
        nm = _find_ratio(fy24, "net_margin")
        assert nm.status == "ok"
        assert nm.value == pytest.approx(expected_nm, rel=1e-6)

        # Free cash flow: OCF=118,254,000,000 - capex=9,447,000,000 = 108,807,000,000
        expected_fcf = 118_254_000_000.0 - 9_447_000_000.0
        fcf = _find_ratio(fy24, "free_cash_flow", "fcf")
        assert fcf.status == "ok"
        assert fcf.unit == "USD"
        assert fcf.value == pytest.approx(expected_fcf, rel=1e-6)

        # Apple FY2024 has no interest_expense -> interest_coverage MUST be missing_input!
        ic = _find_ratio(fy24, "interest_coverage")
        assert ic.status == "missing_input"
        assert ic.value is None

    def test_microsoft_fixture_fy2024_interest_coverage_ok(self, msft_facts: AnnualFacts):
        """
        Verify Microsoft FY2024:
        MSFT reports interest_expense (2,935,000,000) and operating_income (109,433,000,000).
        interest_coverage must be status='ok'.
        """
        ratios = compute_ratios(msft_facts)
        assert 2024 in ratios
        fy24 = ratios[2024]

        ic = _find_ratio(fy24, "interest_coverage")
        assert ic.status == "ok"
        assert ic.unit == "x"
        expected_ic = 109_433_000_000.0 / 2_935_000_000.0
        assert ic.value == pytest.approx(expected_ic, rel=1e-5)

    def test_walmart_fixture_non_calendar_and_yoy_pipeline(self, wmt_facts: AnnualFacts):
        """
        Verify Walmart (WMT):
        - Non-calendar fiscal year ending Jan 31 is aligned to FY2025.
        - compute_ratios handles all years (2019-2025).
        - YoY trends pipeline operates cleanly on Walmart revenue series.
        """
        ratios = compute_ratios(wmt_facts)
        assert 2025 in ratios
        fy25 = ratios[2025]

        # Extract revenue across years to run yoy()
        rev_series: dict[int, float | None] = {}
        for y, items in wmt_facts.items():
            if "revenue" in items:
                rev_series[y] = items["revenue"].value

        trends = yoy(rev_series, unit="USD")
        assert 2025 in trends
        assert trends[2025]["abs_change"] is not None
        assert trends[2025]["pct_change"] is not None
        assert trends[2025]["pp_change"] is None  # unit="USD"
