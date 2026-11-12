"""Adversarial, boundary, fuzzing, and ledger-grounding test suite for Task 13: Red Flags.

Specification Under Test (per Financial AI Analyzer Design Document §5.1, §5.3, Task 13):
1. Data Model & Contract:
   - RedFlag(id: str, severity: Literal["info", "warning", "high"], title: str, evidence_ids: list[str])
   - detect_flags(facts: AnnualFacts | Mapping, ratios: Mapping, scores: Mapping, fy: int, tone: Any | None = None) -> list[RedFlag]

2. Rules & Strict Boundary Checks (§5.1):
   - Rule 1 (Receivables growth vs Revenue growth):
     * receivables_yoy_pct > revenue_yoy_pct
     * Equality (receivables_yoy == revenue_yoy) MUST NOT trigger.
     * Declining negative rates: when both decline, less negative outpaces more negative.
   - Rule 2 (Inventory growth vs Revenue growth):
     * inventory_yoy_pct > revenue_yoy_pct
     * Equality (inventory_yoy == revenue_yoy) MUST NOT trigger.
     * Missing inventory (service/software companies) MUST NOT throw and MUST NOT trigger.
   - Rule 3 (Positive Net Income with Negative Operating Cash Flow):
     * net_income > 0 AND operating_cash_flow < 0
     * Boundary: net_income == 0.0 with negative OCF is NOT positive net income -> MUST NOT trigger.
     * operating_cash_flow == 0.0 with positive NI is NOT negative OCF -> MUST NOT trigger.
     * Both negative or both positive -> MUST NOT trigger.
   - Rule 4 (Consecutive declines in gross margin):
     * 3-year consecutive decline: gross_margin(fy) < gross_margin(fy - 1) < gross_margin(fy - 2)
     * Equality in any step (flat margin) MUST NOT trigger.
     * Less than 3 years available -> MUST NOT trigger and MUST NOT throw.
   - Rule 5 (Interest coverage deteriorating below 1.5x):
     * interest_coverage < 1.5
     * Boundary: interest_coverage == 1.5 MUST NOT trigger (rule is strictly < 1.5).
     * Undefined coverage (zero interest expense, debt-free) MUST NOT throw and MUST NOT trigger.
   - Rule 6 (Altman Z″ in distress zone):
     * Altman Z″ < 1.10 (or label == "distress")
     * Boundary: Altman Z″ == 1.10 (grey zone boundary) MUST NOT trigger.
   - Rule 7 (Beneish M above threshold):
     * Beneish M > -1.78 (or label == "possible_manipulator")
     * Boundary: Beneish M == -1.78 (safe threshold boundary) MUST NOT trigger.
   - Rule 8 (Liabilities growing faster than assets):
     * liabilities_yoy_pct > assets_yoy_pct
     * Equality (liabilities_yoy == assets_yoy) MUST NOT trigger.

3. Ledger Alignment Guarantee:
   - For every detected RedFlag across synthetic and real fixtures, EVERY entry in
     flag.evidence_ids MUST exist in the ledger (by_id / ledger.entries).

4. API Contract & Schemas:
   - GET /api/companies/{ticker}/analysis?fy=... returns valid AnalysisResponse with flags array.

5. Real-World Grounding:
   - AAPL, MSFT, and WMT SEC EDGAR 10-K fixtures across all available years.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass
from datetime import date
import importlib
import json
import math
from pathlib import Path
from typing import Any, Literal
import pytest
from fastapi.testclient import TestClient

from fin_analyzer.analytics.ratios import RatioValue, compute_ratios
from fin_analyzer.analytics.scores import ScoreResult, compute_scores
from fin_analyzer.api.main import app
from fin_analyzer.api.schemas import AnalysisResponse
from fin_analyzer.edgar.facts import AnnualFacts, FactValue, align_annual_facts
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import build_ledger


# ============================================================================
# Dynamic imports of Task 13 symbols with graceful inspection
# ============================================================================

RedFlag: Any = None
detect_flags: Any = None
MODULE_IMPORT_ERROR: Exception | None = None

try:
    from fin_analyzer.analytics.flags import (
        RedFlag as _RedFlag,
        detect_flags as _detect_flags,
    )
    RedFlag = _RedFlag
    detect_flags = _detect_flags
except ImportError as _imp_err:
    try:
        from fin_analyzer.analytics import (
            RedFlag as _RedFlag,
            detect_flags as _detect_flags,
        )
        RedFlag = _RedFlag
        detect_flags = _detect_flags
    except ImportError:
        MODULE_IMPORT_ERROR = _imp_err


def _check_task13_available():
    """Verify that Task 13 modules have been implemented; fail early with clear diagnostic if not."""
    global RedFlag, detect_flags, MODULE_IMPORT_ERROR
    if any(x is None for x in (RedFlag, detect_flags)):
        try:
            for mod_name in ("fin_analyzer.analytics.flags", "fin_analyzer.analytics"):
                try:
                    mod = importlib.import_module(mod_name)
                    if hasattr(mod, "RedFlag"):
                        RedFlag = getattr(mod, "RedFlag")
                    if hasattr(mod, "detect_flags"):
                        detect_flags = getattr(mod, "detect_flags")
                except ImportError:
                    pass
        except Exception:
            pass

    if any(x is None for x in (RedFlag, detect_flags)):
        pytest.fail(f"Task 13 implementation missing (fin_analyzer.analytics.flags): {MODULE_IMPORT_ERROR}")


@pytest.fixture
def require_task13():
    """Fixture ensuring Task 13 symbols are present before running red flags unit tests."""
    _check_task13_available()


# ============================================================================
# Helpers & Synthetic Fixture Builders
# ============================================================================

def make_fact(item: str, val: float, fy: int = 2024, unit: str = "USD") -> FactValue:
    """Construct an immutable FactValue with standard XBRL metadata."""
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=float(val),
        unit=unit,
        concept=f"us-gaap:{item}",
        accession="0000000000-24-000001",
        period_end=date(fy, 12, 31),
    )


def make_ratio(val: float | None, unit: str = "pct", status: str = "ok") -> RatioValue:
    """Construct an immutable RatioValue."""
    return RatioValue(
        value=val,
        unit=unit,
        status=status,
        inputs={},
    )


def make_healthy_facts_pair(fy: int = 2024) -> AnnualFacts:
    """Construct a clean, robust, healthy two-year financial facts fixture."""
    prior = fy - 1
    return {
        prior: {
            "revenue": make_fact("revenue", 1000.0, prior),
            "cost_of_revenue": make_fact("cost_of_revenue", 500.0, prior),
            "gross_profit": make_fact("gross_profit", 500.0, prior),
            "operating_income": make_fact("operating_income", 200.0, prior),
            "net_income": make_fact("net_income", 150.0, prior),
            "operating_cash_flow": make_fact("operating_cash_flow", 180.0, prior),
            "receivables": make_fact("receivables", 100.0, prior),
            "inventory": make_fact("inventory", 80.0, prior),
            "total_assets": make_fact("total_assets", 1200.0, prior),
            "current_assets": make_fact("current_assets", 600.0, prior),
            "current_liabilities": make_fact("current_liabilities", 250.0, prior),
            "total_liabilities": make_fact("total_liabilities", 400.0, prior),
            "equity": make_fact("equity", 800.0, prior),
            "retained_earnings": make_fact("retained_earnings", 500.0, prior),
            "interest_expense": make_fact("interest_expense", 20.0, prior),
            "shares_outstanding": make_fact("shares_outstanding", 1000000.0, prior, unit="shares"),
        },
        fy: {
            "revenue": make_fact("revenue", 1100.0, fy),  # +10%
            "cost_of_revenue": make_fact("cost_of_revenue", 528.0, fy),
            "gross_profit": make_fact("gross_profit", 572.0, fy),  # Margin: 52% (up from 50%)
            "operating_income": make_fact("operating_income", 240.0, fy),
            "net_income": make_fact("net_income", 180.0, fy),
            "operating_cash_flow": make_fact("operating_cash_flow", 220.0, fy),  # OCF > NI > 0
            "receivables": make_fact("receivables", 105.0, fy),  # +5% (lags revenue +10%)
            "inventory": make_fact("inventory", 84.0, fy),  # +5% (lags revenue +10%)
            "total_assets": make_fact("total_assets", 1320.0, fy),  # +10%
            "current_assets": make_fact("current_assets", 660.0, fy),
            "current_liabilities": make_fact("current_liabilities", 260.0, fy),
            "total_liabilities": make_fact("total_liabilities", 420.0, fy),  # +5% (lags assets +10%)
            "equity": make_fact("equity", 900.0, fy),
            "retained_earnings": make_fact("retained_earnings", 600.0, fy),
            "interest_expense": make_fact("interest_expense", 20.0, fy),  # Coverage: 240/20 = 12x
            "shares_outstanding": make_fact("shares_outstanding", 1000000.0, fy, unit="shares"),
        },
    }


def make_healthy_ratios(fy: int = 2024) -> dict[int, dict[str, RatioValue]]:
    """Construct healthy ratios mapping for prior and current fiscal year."""
    prior = fy - 1
    return {
        prior: {
            "gross_margin": make_ratio(50.0, "pct"),
            "interest_coverage": make_ratio(10.0, "x"),
            "revenue_growth": make_ratio(8.0, "pct"),
        },
        fy: {
            "gross_margin": make_ratio(52.0, "pct"),
            "interest_coverage": make_ratio(12.0, "x"),
            "revenue_growth": make_ratio(10.0, "pct"),
        },
    }


def make_healthy_scores(fy: int = 2024) -> dict[str, ScoreResult]:
    """Construct healthy scores dictionary for current fiscal year."""
    return {
        "altman_z2": ScoreResult(
            name="altman_z2",
            value=4.50,
            label="safe",
            components={"X1": 0.3, "X2": 0.45, "X3": 0.18, "X4": 2.14},
            status="ok",
        ),
        "beneish_m": ScoreResult(
            name="beneish_m",
            value=-2.65,
            label="non_manipulator",
            components={"DSRI": 0.95, "GMI": 0.96, "AQI": 0.98, "SGI": 1.10, "DEPI": 1.0, "SGAI": 0.98, "LVGI": 0.95, "TATA": 0.02},
            status="ok",
        ),
        "piotroski_f": ScoreResult(
            name="piotroski_f",
            value=8.0,
            label="strong",
            components={},
            status="ok",
        ),
    }


@pytest.fixture
def real_fixtures() -> dict[str, Any]:
    """Load real trimmed companyfacts fixtures for AAPL, MSFT, and WMT."""
    fixtures_dir = Path(__file__).resolve().parent / "fixtures"
    data = {}
    for ticker in ("AAPL", "MSFT", "WMT"):
        fpath = fixtures_dir / f"{ticker}_companyfacts.json"
        if fpath.exists():
            with open(fpath, "r", encoding="utf-8") as f:
                data[ticker] = json.load(f)
    return data


def make_test_flag(
    id: str,
    severity: Literal["info", "warning", "high"],
    title: str,
    evidence_ids: list[str],
    description: str = "Test flag description",
) -> Any:
    """Instantiate RedFlag accommodating both 4-param and 5-param constructor signatures."""
    try:
        return RedFlag(
            id=id,
            severity=severity,
            title=title,
            description=description,
            evidence_ids=evidence_ids,
        )
    except TypeError:
        return RedFlag(
            id=id,
            severity=severity,
            title=title,
            evidence_ids=evidence_ids,
        )


# ============================================================================
# 1. Data Model Contracts & Attributes
# ============================================================================

@pytest.mark.usefixtures("require_task13")
class TestRedFlagContract:
    """Validate RedFlag data model properties and invariants."""

    def test_red_flag_attributes(self):
        """RedFlag must contain id, severity, title, and evidence_ids."""
        flag = make_test_flag(
            id="receivables_outpace_revenue",
            severity="warning",
            title="Receivables growing faster than revenue",
            evidence_ids=["receivables.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"],
        )
        assert flag.id == "receivables_outpace_revenue"
        assert flag.severity == "warning"
        assert flag.title == "Receivables growing faster than revenue"
        assert flag.evidence_ids == ["receivables.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"]

    def test_allowed_severities(self):
        """RedFlag severity must be one of info, warning, high."""
        for sev in ("info", "warning", "high"):
            f = make_test_flag(
                id=f"test_{sev}",
                severity=sev,
                title=f"Test {sev}",
                evidence_ids=["test.FY2024"],
            )
            assert f.severity == sev

    def test_detect_flags_signature_with_tone_optional(self):
        """detect_flags accepts facts, ratios, scores, fy, and optional tone."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)

        # Without tone
        flags1 = detect_flags(facts, ratios, scores, 2024)
        assert isinstance(flags1, list)

        # With tone=None
        flags2 = detect_flags(facts, ratios, scores, 2024, tone=None)
        assert isinstance(flags2, list)


# ============================================================================
# 2. Empty, Sparse, and Missing Fiscal Year Inputs
# ============================================================================

@pytest.mark.usefixtures("require_task13")
class TestEmptyAndSparseInputs:
    """Attack detect_flags with empty dictionaries, missing years, and sparse facts."""

    def test_completely_empty_inputs(self):
        """Empty facts={}, ratios={}, scores={} returns [] cleanly without exceptions."""
        flags = detect_flags({}, {}, {}, 2024)
        assert isinstance(flags, list)
        assert len(flags) == 0

    def test_empty_year_dicts(self):
        """Year present but inner dictionaries empty returns [] cleanly."""
        flags = detect_flags({2024: {}}, {2024: {}}, {}, 2024)
        assert isinstance(flags, list)
        assert len(flags) == 0

    def test_sparse_single_facts(self):
        """Facts dictionary with only one or two keys returns [] without KeyError."""
        sparse_facts = {
            2024: {
                "revenue": make_fact("revenue", 1000.0, 2024),
            }
        }
        flags = detect_flags(sparse_facts, {}, {}, 2024)
        assert isinstance(flags, list)
        assert len(flags) == 0

    def test_missing_prior_fiscal_year_single_year_only(self):
        """
        When only 1 fiscal year is present:
        YoY flags (receivables vs revenue, inventory vs revenue, liabilities vs assets)
        and 3-year margin flags do NOT trigger and do NOT throw.
        """
        facts_one_year = {
            2024: {
                "revenue": make_fact("revenue", 1000.0, 2024),
                "receivables": make_fact("receivables", 900.0, 2024),  # High receivables
                "inventory": make_fact("inventory", 800.0, 2024),      # High inventory
                "total_assets": make_fact("total_assets", 2000.0, 2024),
                "total_liabilities": make_fact("total_liabilities", 1800.0, 2024),
                "net_income": make_fact("net_income", 100.0, 2024),
                "operating_cash_flow": make_fact("operating_cash_flow", 200.0, 2024),
            }
        }
        ratios_one_year = {
            2024: {
                "gross_margin": make_ratio(30.0, "pct"),
                "interest_coverage": make_ratio(5.0, "x"),
            }
        }
        scores_one_year = make_healthy_scores(2024)

        flags = detect_flags(facts_one_year, ratios_one_year, scores_one_year, 2024)
        assert isinstance(flags, list)
        # Without prior year, no YoY growth can be computed -> no growth or 3-year margin flags
        flag_ids = [f.id for f in flags]
        assert not any("receivable" in i.lower() for i in flag_ids)
        assert not any("inventory" in i.lower() for i in flag_ids)
        assert not any("liabilit" in i.lower() for i in flag_ids)
        assert not any("margin" in i.lower() for i in flag_ids)

    def test_two_years_present_three_year_margin_cannot_trigger(self):
        """
        3-year consecutive gross margin decline requires 3 consecutive years.
        With only 2 years present, it must NOT trigger and must NOT throw.
        """
        facts = make_healthy_facts_pair(2024)
        # Margin declined in 2024 compared to 2023, but 2022 is missing
        ratios = {
            2023: {"gross_margin": make_ratio(50.0, "pct")},
            2024: {"gross_margin": make_ratio(40.0, "pct")},
        }
        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        margin_flags = [f for f in flags if "margin" in f.id.lower()]
        assert len(margin_flags) == 0, "3-year consecutive margin flag triggered with only 2 years!"

    def test_ratios_with_none_or_missing_status(self):
        """Ratios with status='missing_input' or value=None do not cause crashes or false positives."""
        facts = make_healthy_facts_pair(2024)
        ratios = {
            2023: {
                "gross_margin": make_ratio(None, "pct", status="missing_input"),
                "interest_coverage": make_ratio(None, "x", status="undefined"),
            },
            2024: {
                "gross_margin": make_ratio(None, "pct", status="missing_input"),
                "interest_coverage": make_ratio(None, "x", status="undefined"),
            },
        }
        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        cov_flags = [f for f in flags if "interest" in f.id.lower() or "coverage" in f.id.lower()]
        assert len(cov_flags) == 0


# ============================================================================
# 3. Boundary Checks & Fuzzing
# ============================================================================

@pytest.mark.usefixtures("require_task13")
class TestBoundaryChecks:
    """Strict edge-case boundary checks for every red-flag rule in §5.1."""

    # ------------------------------------------------------------------------
    # Rule 1: Receivables YoY vs Revenue YoY
    # ------------------------------------------------------------------------

    def test_receivables_yoy_equals_revenue_yoy_boundary(self):
        """
        Boundary Check: Receivables YoY == Revenue YoY.
        Both grew by exactly 10.0%. Equality should NOT trigger receivables outpace flag.
        """
        facts = make_healthy_facts_pair(2024)
        # 2023: Rev=1000, Rec=100
        # 2024: Rev=1100 (+10%), Rec=110 (+10%)
        facts[2024]["receivables"] = make_fact("receivables", 110.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        rec_flags = [f for f in flags if "receivable" in f.id.lower()]
        assert len(rec_flags) == 0, f"Equality triggered flag: {rec_flags}"

    def test_receivables_yoy_strictly_greater_triggers(self):
        """Receivables YoY (+10.01%) > Revenue YoY (+10.00%) strictly triggers."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["receivables"] = make_fact("receivables", 110.1, 2024)  # +10.1%

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        rec_flags = [f for f in flags if "receivable" in f.id.lower()]
        assert len(rec_flags) == 1
        assert rec_flags[0].severity in ("warning", "high", "info")

    def test_negative_growth_rates_where_both_are_declining(self):
        """
        Boundary Check: Negative growth rates where both are declining.
        Revenue declined by 10% (-10.0% YoY: 1000 -> 900)
        Receivables declined by 2% (-2.0% YoY: 100 -> 98)
        Neither is growing (receivables YoY <= 0). The rule requires growth outpace.
        Negative contraction rates where both decline must NOT trigger false positive flag!
        """
        facts = make_healthy_facts_pair(2024)
        facts[2024]["revenue"] = make_fact("revenue", 900.0, 2024)
        facts[2024]["receivables"] = make_fact("receivables", 98.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        rec_flags = [f for f in flags if "receivable" in f.id.lower()]
        assert len(rec_flags) == 0, f"Declining rates triggered flag: {rec_flags}"

    def test_receivables_negative_growth_lagging_declining_revenue(self):
        """
        Negative growth rates:
        Revenue declined by 2% (-2.0% YoY: 1000 -> 980)
        Receivables declined by 10% (-10.0% YoY: 100 -> 90)
        -10.0% < -2.0%: Receivables declined faster than revenue -> should NOT trigger.
        """
        facts = make_healthy_facts_pair(2024)
        facts[2024]["revenue"] = make_fact("revenue", 980.0, 2024)
        facts[2024]["receivables"] = make_fact("receivables", 90.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        rec_flags = [f for f in flags if "receivable" in f.id.lower()]
        assert len(rec_flags) == 0

    # ------------------------------------------------------------------------
    # Rule 2: Inventory YoY vs Revenue YoY
    # ------------------------------------------------------------------------

    def test_inventory_yoy_equals_revenue_yoy_boundary(self):
        """
        Boundary Check: Inventory YoY == Revenue YoY.
        Both grew by exactly 10.0%. Equality should NOT trigger inventory outpace flag.
        """
        facts = make_healthy_facts_pair(2024)
        # 2023: Rev=1000, Inv=80
        # 2024: Rev=1100 (+10%), Inv=88 (+10%)
        facts[2024]["inventory"] = make_fact("inventory", 88.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        inv_flags = [f for f in flags if "inventory" in f.id.lower()]
        assert len(inv_flags) == 0, f"Equality triggered flag: {inv_flags}"

    def test_inventory_yoy_strictly_greater_triggers(self):
        """Inventory YoY (+25.0%) > Revenue YoY (+10.0%) triggers."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["inventory"] = make_fact("inventory", 100.0, 2024)  # 80 -> 100 (+25%)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        inv_flags = [f for f in flags if "inventory" in f.id.lower()]
        assert len(inv_flags) == 1

    def test_inventory_missing_software_company_no_crash(self):
        """Companies with no inventory (software / services) do not trigger or crash."""
        facts = make_healthy_facts_pair(2024)
        del facts[2023]["inventory"]
        del facts[2024]["inventory"]

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        inv_flags = [f for f in flags if "inventory" in f.id.lower()]
        assert len(inv_flags) == 0

    # ------------------------------------------------------------------------
    # Rule 3: Positive Net Income with Negative Operating Cash Flow
    # ------------------------------------------------------------------------

    def test_positive_ni_negative_ocf_standard_trigger(self):
        """Standard trigger: Net Income > 0 and Operating Cash Flow < 0."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["net_income"] = make_fact("net_income", 150.0, 2024)
        facts[2024]["operating_cash_flow"] = make_fact("operating_cash_flow", -50.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        ocf_flags = [
            f for f in flags
            if ("cash" in f.id.lower() or "ocf" in f.id.lower() or "income" in f.id.lower())
            and ("divergence" in f.id.lower() or "negative" in f.id.lower() or "ni" in f.id.lower())
        ]
        assert len(ocf_flags) == 1
        assert ocf_flags[0].severity in ("warning", "high")

    def test_net_income_zero_with_negative_ocf_boundary(self):
        """
        Boundary Check: Net Income == 0.0 with Negative Operating Cash Flow (-50.0).
        0.0 is NOT positive net income (rule specifies positive net income).
        Must NOT trigger!
        """
        facts = make_healthy_facts_pair(2024)
        facts[2024]["net_income"] = make_fact("net_income", 0.0, 2024)
        facts[2024]["operating_cash_flow"] = make_fact("operating_cash_flow", -50.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        ocf_flags = [
            f for f in flags
            if ("cash" in f.id.lower() or "ocf" in f.id.lower() or "income" in f.id.lower())
            and ("divergence" in f.id.lower() or "negative" in f.id.lower() or "ni" in f.id.lower())
        ]
        assert len(ocf_flags) == 0, f"NI=0 triggered flag: {ocf_flags}"

    def test_both_net_income_and_ocf_negative(self):
        """When both Net Income and OCF are negative (-50 and -100), rule should NOT trigger."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["net_income"] = make_fact("net_income", -50.0, 2024)
        facts[2024]["operating_cash_flow"] = make_fact("operating_cash_flow", -100.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        ocf_flags = [
            f for f in flags
            if ("divergence" in f.id.lower() or "ni" in f.id.lower()) and "cash" in f.id.lower()
        ]
        assert len(ocf_flags) == 0

    def test_operating_cash_flow_zero_boundary(self):
        """Boundary: OCF == 0.0 is not strictly negative (< 0) -> should NOT trigger."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["net_income"] = make_fact("net_income", 100.0, 2024)
        facts[2024]["operating_cash_flow"] = make_fact("operating_cash_flow", 0.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        ocf_flags = [
            f for f in flags
            if ("cash" in f.id.lower() or "ocf" in f.id.lower() or "income" in f.id.lower())
            and ("divergence" in f.id.lower() or "negative" in f.id.lower() or "ni" in f.id.lower())
        ]
        assert len(ocf_flags) == 0

    # ------------------------------------------------------------------------
    # Rule 4: Consecutive Declines in Gross Margin
    # ------------------------------------------------------------------------

    def test_consecutive_gross_margin_declines_three_years(self):
        """3-year consecutive decline: 2022: 45.0% > 2023: 42.0% > 2024: 38.0% -> triggers."""
        facts = make_healthy_facts_pair(2024)
        facts[2022] = facts[2023]  # Dummy facts for 2022
        ratios = {
            2022: {"gross_margin": make_ratio(45.0, "pct")},
            2023: {"gross_margin": make_ratio(42.0, "pct")},
            2024: {"gross_margin": make_ratio(38.0, "pct")},
        }

        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        margin_flags = [f for f in flags if "margin" in f.id.lower()]
        assert len(margin_flags) == 1

    def test_gross_margin_flat_boundary_no_trigger(self):
        """
        Boundary Check: Margin flat in year 2 (45.0% -> 45.0% -> 42.0%).
        Consecutive strict decline requirement is not met -> must NOT trigger.
        """
        facts = make_healthy_facts_pair(2024)
        facts[2022] = facts[2023]
        ratios = {
            2022: {"gross_margin": make_ratio(45.0, "pct")},
            2023: {"gross_margin": make_ratio(45.0, "pct")},  # Flat
            2024: {"gross_margin": make_ratio(42.0, "pct")},
        }

        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        margin_flags = [f for f in flags if "margin" in f.id.lower()]
        assert len(margin_flags) == 0, f"Flat margin triggered: {margin_flags}"

    # ------------------------------------------------------------------------
    # Rule 5: Interest Coverage Deteriorating Below 1.5x
    # ------------------------------------------------------------------------

    def test_interest_coverage_exact_boundary_1_5(self):
        """
        Boundary Check: interest_coverage == 1.500x.
        Rule specifies deteriorating BELOW 1.5x (coverage < 1.5).
        Coverage == 1.5 must NOT trigger.
        """
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        ratios[2024]["interest_coverage"] = make_ratio(1.5, "x")

        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        cov_flags = [f for f in flags if "coverage" in f.id.lower() or "interest" in f.id.lower()]
        assert len(cov_flags) == 0, f"Coverage=1.5 triggered flag: {cov_flags}"

    def test_interest_coverage_below_1_5_triggers(self):
        """Interest coverage of 1.49x (< 1.5x) triggers flag."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        ratios[2024]["interest_coverage"] = make_ratio(1.49, "x")

        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        cov_flags = [f for f in flags if "coverage" in f.id.lower() or "interest" in f.id.lower()]
        assert len(cov_flags) == 1
        assert cov_flags[0].severity in ("warning", "high")

    def test_interest_coverage_negative_operating_loss(self):
        """Negative interest coverage (e.g. -2.5x from operating loss) triggers (< 1.5x)."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        ratios[2024]["interest_coverage"] = make_ratio(-2.5, "x")

        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        cov_flags = [f for f in flags if "coverage" in f.id.lower() or "interest" in f.id.lower()]
        assert len(cov_flags) == 1

    # ------------------------------------------------------------------------
    # Rule 6: Altman Z″ in Distress Zone
    # ------------------------------------------------------------------------

    def test_altman_z2_exact_boundary_1_10(self):
        """
        Boundary Check: Altman Z″ == 1.10.
        Per §5.1: safe > 2.60, grey 1.10-2.60, distress < 1.10.
        At Z″ = 1.10, the company is in the GREY zone, not distress.
        Must NOT trigger distress flag!
        """
        facts = make_healthy_facts_pair(2024)
        scores = make_healthy_scores(2024)
        scores["altman_z2"] = ScoreResult(
            name="altman_z2",
            value=1.10,
            label="grey",
            components={},
            status="ok",
        )

        flags = detect_flags(facts, make_healthy_ratios(2024), scores, 2024)
        z_flags = [f for f in flags if "altman" in f.id.lower() or "z2" in f.id.lower() or "distress" in f.id.lower()]
        assert len(z_flags) == 0, f"Z=1.10 triggered distress: {z_flags}"

    def test_altman_z2_strictly_below_1_10_triggers(self):
        """Altman Z″ = 1.09 (< 1.10) in distress zone triggers flag."""
        facts = make_healthy_facts_pair(2024)
        scores = make_healthy_scores(2024)
        scores["altman_z2"] = ScoreResult(
            name="altman_z2",
            value=1.09,
            label="distress",
            components={},
            status="ok",
        )

        flags = detect_flags(facts, make_healthy_ratios(2024), scores, 2024)
        z_flags = [f for f in flags if "altman" in f.id.lower() or "distress" in f.id.lower()]
        assert len(z_flags) == 1
        assert z_flags[0].severity == "high"

    # ------------------------------------------------------------------------
    # Rule 7: Beneish M-Score Above Threshold
    # ------------------------------------------------------------------------

    def test_beneish_m_exact_boundary_minus_1_78(self):
        """
        Boundary Check: Beneish M == -1.78.
        Per §5.1: flag when M > -1.78.
        At M = -1.78, score is at the safe threshold (non_manipulator).
        Must NOT trigger!
        """
        facts = make_healthy_facts_pair(2024)
        scores = make_healthy_scores(2024)
        scores["beneish_m"] = ScoreResult(
            name="beneish_m",
            value=-1.78,
            label="non_manipulator",
            components={},
            status="ok",
        )

        flags = detect_flags(facts, make_healthy_ratios(2024), scores, 2024)
        m_flags = [f for f in flags if "beneish" in f.id.lower() or "manipulat" in f.id.lower()]
        assert len(m_flags) == 0, f"M=-1.78 triggered flag: {m_flags}"

    def test_beneish_m_strictly_above_minus_1_78_triggers(self):
        """Beneish M = -1.77 (> -1.78) possible manipulator triggers flag."""
        facts = make_healthy_facts_pair(2024)
        scores = make_healthy_scores(2024)
        scores["beneish_m"] = ScoreResult(
            name="beneish_m",
            value=-1.77,
            label="possible_manipulator",
            components={},
            status="ok",
        )

        flags = detect_flags(facts, make_healthy_ratios(2024), scores, 2024)
        m_flags = [f for f in flags if "beneish" in f.id.lower() or "manipulat" in f.id.lower()]
        assert len(m_flags) == 1

    # ------------------------------------------------------------------------
    # Rule 8: Liabilities Growing Faster Than Assets
    # ------------------------------------------------------------------------

    def test_liabilities_yoy_equals_assets_yoy_boundary(self):
        """
        Boundary Check: Liabilities YoY == Assets YoY.
        Both grew by exactly 10.0%. Equality should NOT trigger liabilities outpace flag.
        """
        facts = make_healthy_facts_pair(2024)
        # 2023: Assets=1200, Liab=400
        # 2024: Assets=1320 (+10%), Liab=440 (+10%)
        facts[2024]["total_liabilities"] = make_fact("total_liabilities", 440.0, 2024)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        liab_flags = [f for f in flags if "liabilit" in f.id.lower()]
        assert len(liab_flags) == 0, f"Equality triggered flag: {liab_flags}"

    def test_liabilities_yoy_strictly_greater_triggers(self):
        """Liabilities YoY (+25.0%) > Assets YoY (+10.0%) triggers flag."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["total_liabilities"] = make_fact("total_liabilities", 500.0, 2024)  # 400 -> 500 (+25%)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        liab_flags = [f for f in flags if "liabilit" in f.id.lower()]
        assert len(liab_flags) == 1


# ============================================================================
# 4. Strict Ledger Alignment Test (CRITICAL CONTRACT)
# ============================================================================

@pytest.mark.usefixtures("require_task13")
class TestLedgerAlignment:
    """
    CRITICAL INVARIANT:
    For EVERY generated RedFlag across various test fixtures,
    call build_ledger and verify that EVERY evidence_id in flag.evidence_ids
    is present in ledger.by_id (or {e.id: e for e in ledger.entries})!
    """

    @pytest.fixture
    def test_company(self) -> Company:
        return Company(
            ticker="TEST",
            cik=999999,
            name="Test Corp",
            sic=3571,
            sic_description="Electronic Computers",
        )

    def _verify_alignment(self, company: Company, facts: AnnualFacts, ratios: dict, scores: dict, fy: int):
        flags = detect_flags(facts, ratios, scores, fy)
        assert isinstance(flags, list)

        # Build complete fact ledger with scores in extras
        ledger = build_ledger(
            company=company,
            facts=facts,
            ratios=ratios,
            fy=fy,
            extras={"health_scores": scores},
        )

        ledger_by_id = getattr(ledger, "by_id", {e.id: e for e in ledger.entries})

        for flag in flags:
            assert isinstance(flag.evidence_ids, (list, tuple))
            assert len(flag.evidence_ids) > 0, f"Flag '{flag.id}' has empty evidence_ids!"
            for eid in flag.evidence_ids:
                assert eid in ledger_by_id, (
                    f"Evidence ID '{eid}' of flag '{flag.id}' is NOT present in the ledger! "
                    f"Available entries: {list(ledger_by_id.keys())[:15]}..."
                )

    def test_ledger_alignment_receivables_flag(self, test_company: Company):
        """Receivables divergence flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["receivables"] = make_fact("receivables", 150.0, 2024)  # +50% growth
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_inventory_flag(self, test_company: Company):
        """Inventory buildup flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["inventory"] = make_fact("inventory", 140.0, 2024)  # +75% growth
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_cash_flow_divergence_flag(self, test_company: Company):
        """Positive NI with negative OCF flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["net_income"] = make_fact("net_income", 200.0, 2024)
        facts[2024]["operating_cash_flow"] = make_fact("operating_cash_flow", -80.0, 2024)
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_liabilities_flag(self, test_company: Company):
        """Liabilities growth flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["total_liabilities"] = make_fact("total_liabilities", 600.0, 2024)  # +50% growth
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_interest_coverage_flag(self, test_company: Company):
        """Interest coverage flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        ratios[2024]["interest_coverage"] = make_ratio(0.85, "x")
        scores = make_healthy_scores(2024)
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_altman_distress_flag(self, test_company: Company):
        """Altman Z″ distress flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)
        scores["altman_z2"] = ScoreResult(
            name="altman_z2",
            value=0.82,
            label="distress",
            components={},
            status="ok",
        )
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_beneish_manipulator_flag(self, test_company: Company):
        """Beneish M manipulation flag evidence IDs must exist in ledger."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)
        scores["beneish_m"] = ScoreResult(
            name="beneish_m",
            value=-1.45,
            label="possible_manipulator",
            components={},
            status="ok",
        )
        self._verify_alignment(test_company, facts, ratios, scores, 2024)

    def test_ledger_alignment_multi_flag_cascade(self, test_company: Company):
        """Multi-flag cascade fixture: multiple flags simultaneously triggered, all evidence valid."""
        facts = make_healthy_facts_pair(2024)
        facts[2022] = facts[2023]
        facts[2024]["receivables"] = make_fact("receivables", 160.0, 2024)
        facts[2024]["inventory"] = make_fact("inventory", 150.0, 2024)
        facts[2024]["net_income"] = make_fact("net_income", 100.0, 2024)
        facts[2024]["operating_cash_flow"] = make_fact("operating_cash_flow", -25.0, 2024)
        facts[2024]["total_liabilities"] = make_fact("total_liabilities", 550.0, 2024)

        ratios = {
            2022: {"gross_margin": make_ratio(50.0, "pct"), "interest_coverage": make_ratio(5.0, "x")},
            2023: {"gross_margin": make_ratio(45.0, "pct"), "interest_coverage": make_ratio(3.0, "x")},
            2024: {"gross_margin": make_ratio(39.0, "pct"), "interest_coverage": make_ratio(1.1, "x")},
        }

        scores = {
            "altman_z2": ScoreResult(name="altman_z2", value=0.75, label="distress", components={}, status="ok"),
            "beneish_m": ScoreResult(name="beneish_m", value=-1.20, label="possible_manipulator", components={}, status="ok"),
        }

        self._verify_alignment(test_company, facts, ratios, scores, 2024)


# ============================================================================
# 5. FastAPI API Contract & Schema Verification
# ============================================================================

class TestApiContractTask13:
    """Verify integration with FastAPI GET /api/companies/{ticker}/analysis."""

    @pytest.fixture
    def client(self) -> TestClient:
        return TestClient(app)

    def test_api_analysis_endpoint_returns_flags_array(self, client: TestClient):
        """GET /api/companies/AAPL/analysis?fy=2024 returns valid flags array in AnalysisResponse."""
        resp = client.get("/api/companies/AAPL/analysis?fy=2024")
        assert resp.status_code == 200
        data = resp.json()
        assert "flags" in data
        assert isinstance(data["flags"], list)

        # Validate each returned flag structure
        for item in data["flags"]:
            assert isinstance(item, dict)
            assert "id" in item and isinstance(item["id"], str)
            assert "severity" in item and item["severity"] in ("info", "warning", "high")
            assert "title" in item and isinstance(item["title"], str)
            assert "evidence_ids" in item and isinstance(item["evidence_ids"], list)

    def test_api_analysis_endpoint_unknown_ticker(self, client: TestClient):
        """Unknown ticker returns HTTP 404."""
        resp = client.get("/api/companies/NONEXISTENT_TICKER/analysis?fy=2024")
        assert resp.status_code == 404

    def test_api_analysis_endpoint_missing_fy(self, client: TestClient):
        """Missing fy parameter returns HTTP 422."""
        resp = client.get("/api/companies/AAPL/analysis")
        assert resp.status_code == 422

    def test_api_analysis_endpoint_invalid_fy(self, client: TestClient):
        """Malformed fy parameter returns HTTP 422."""
        resp = client.get("/api/companies/AAPL/analysis?fy=not_a_year")
        assert resp.status_code == 422


# ============================================================================
# 6. Real-World Fixtures Grounding (AAPL, MSFT, WMT)
# ============================================================================

@pytest.mark.usefixtures("require_task13")
class TestRealWorldFixturesFlags:
    """Grounding test on actual trimmed SEC EDGAR 10-K companyfacts JSON fixtures."""

    def _test_company_fixture(self, ticker: str, real_fixtures: dict[str, Any]):
        if ticker not in real_fixtures:
            pytest.skip(f"{ticker} fixture missing")

        annual_facts = align_annual_facts(real_fixtures[ticker])
        years = sorted(annual_facts.keys())
        assert len(years) >= 2, f"Need at least 2 aligned years for {ticker}"

        company = Company(
            ticker=ticker,
            cik=100000,
            name=f"{ticker} Inc",
            sic=7372 if ticker != "WMT" else 5331,
            sic_description="Technology / Retail",
        )

        ratios = compute_ratios(annual_facts)

        for fy in years[-3:]:  # Test the latest available years
            scores = compute_scores(annual_facts, fy)
            flags = detect_flags(annual_facts, ratios, scores, fy)
            assert isinstance(flags, list)

            # Build ledger and verify evidence alignment
            ledger = build_ledger(company, annual_facts, ratios, fy, extras={"health_scores": scores})
            ledger_by_id = getattr(ledger, "by_id", {e.id: e for e in ledger.entries})

            for flag in flags:
                assert flag.severity in ("info", "warning", "high")
                assert len(flag.title) > 0
                for eid in flag.evidence_ids:
                    assert eid in ledger_by_id, f"Evidence '{eid}' in {ticker} FY{fy} missing from ledger!"

    def test_apple_fixture_flags(self, real_fixtures: dict[str, Any]):
        """Apple (AAPL) realistic flags verification."""
        self._test_company_fixture("AAPL", real_fixtures)

    def test_microsoft_fixture_flags(self, real_fixtures: dict[str, Any]):
        """Microsoft (MSFT) realistic flags verification."""
        self._test_company_fixture("MSFT", real_fixtures)

    def test_walmart_fixture_flags(self, real_fixtures: dict[str, Any]):
        """Walmart (WMT) realistic flags verification."""
        self._test_company_fixture("WMT", real_fixtures)


# ============================================================================
# 7. Stress, Fuzzing & Concurrency Defenses
# ============================================================================

@pytest.mark.usefixtures("require_task13")
class TestAdversarialStressAndFuzzing:
    """Stress testing detect_flags under floating point extremes and multi-threaded concurrency."""

    def test_floating_point_extremes_nan_inf(self):
        """NaN and Inf values in facts and ratios do NOT crash detect_flags."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["revenue"] = make_fact("revenue", float("nan"), 2024)
        facts[2024]["receivables"] = make_fact("receivables", float("inf"), 2024)

        ratios = make_healthy_ratios(2024)
        ratios[2024]["interest_coverage"] = make_ratio(float("-inf"), "x")

        # Must not raise unhandled exceptions
        flags = detect_flags(facts, ratios, make_healthy_scores(2024), 2024)
        assert isinstance(flags, list)

    def test_extreme_orders_of_magnitude(self):
        """Very large and very small numbers do not cause overflow crashes."""
        facts = make_healthy_facts_pair(2024)
        facts[2024]["revenue"] = make_fact("revenue", 1e25, 2024)
        facts[2023]["revenue"] = make_fact("revenue", 1e-25, 2023)

        flags = detect_flags(facts, make_healthy_ratios(2024), make_healthy_scores(2024), 2024)
        assert isinstance(flags, list)

    def test_concurrent_flag_detection(self):
        """detect_flags must be purely functional, stateless, and thread-safe."""
        facts = make_healthy_facts_pair(2024)
        ratios = make_healthy_ratios(2024)
        scores = make_healthy_scores(2024)

        def worker(seed: int) -> int:
            f = detect_flags(facts, ratios, scores, 2024)
            return len(f)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(worker, i) for i in range(40)]
            results = [fut.result() for fut in concurrent.futures.as_completed(futures)]

        assert len(results) == 40
        # All thread executions must yield identical deterministic results
        assert len(set(results)) == 1
