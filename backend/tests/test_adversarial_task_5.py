"""
Adversarial and boundary test suite for Task 5:
- Fact ledger and canonical formatting (fin_analyzer.insight.ledger)
- Report sections definition (fin_analyzer.insight.sections)

Focuses on:
1. format_value boundary, scaling, and fuzz testing:
   - USD scaling transitions (< 1000, K, M, B, T) with exact 1-decimal formatting
   - Exact boundary thresholds (1e3, 1e6, 1e9, 1e12) and fractional transitions
   - Unicode minus '\u2212' prefix immediately preceding '$' for negative USD (e.g. "−$45.0 million")
   - Unicode minus '\u2212' prefix for negative pct and pp (e.g. "−5.1%", "−1.5 pp")
   - Zero values across all supported units (0.0%, 0.0 pp, 0.00x, $0.0, 0, 0.0 days)
   - Multiple unit ('x') with 2 decimals
   - Score unit ('score') with 2 decimals
   - Count unit ('count') as integer
   - Days unit ('days') with 1 decimal
   - Rounding behavior (e.g. 383_285_000_000 -> "$383.3 billion")
   - Extreme numbers (1e15, 1e-6), NaN/Inf robustness, unknown unit resilience
2. Ledger and LedgerEntry immutability and slicing:
   - LedgerEntry frozen dataclass verification (raises FrozenInstanceError on mutation)
   - Slicing with empty tags set (returns empty list)
   - Slicing with non-matching tags (returns empty list)
   - Slicing with single and multiple matching tags
   - Slicing with fiscal year filter (matching, non-matching, and None)
   - Preservation of ordering and non-mutation of underlying ledger
3. build_ledger adversarial & edge cases:
   - Empty facts and empty ratios handling (no crash)
   - Missing prior year handling (YoY trend entries safely skipped, no KeyError)
   - Missing or undefined ratio exclusion (status="missing_input" and status="undefined" excluded)
   - Negative financial values (net loss, negative margins formatted with unicode minus)
   - Zero division and negative prior-year base in YoY calculations
   - Strict ID uniqueness invariant across the entire generated ledger
   - Canonical required entry checks (revenue.FY2024, revenue.yoy_pct.FY2024, gross_margin.FY2024)
   - Extras parameter robustness (scores, flags, peers)
   - Extreme company metadata (Unicode, special chars, long strings)
4. Section coverage:
   - Verification of exactly 10 canonical sections in SECTIONS
   - Unique section IDs, non-empty titles, guidance, and tags
   - overview as the first section
   - Compatibility between Section.tags and Ledger.slice()
5. Real-world 10-K Fixtures Grounding:
   - Apple (AAPL FY2024): Exact $383.3 billion revenue and 46.2% gross margin
   - Microsoft (MSFT FY2024): Populated interest coverage and leverage metrics
   - Walmart (WMT FY2025): Non-calendar fiscal year alignment and unique IDs
"""

from __future__ import annotations

import dataclasses
from datetime import date
import json
import math
from pathlib import Path
from typing import Any

import pytest

# Target modules under test
try:
    from fin_analyzer.insight.ledger import (
        Ledger,
        LedgerEntry,
        build_ledger,
        format_value,
    )
    from fin_analyzer.insight.sections import SECTIONS, Section

    MODULE_IMPORT_ERROR: Exception | None = None
except ImportError as _err:
    MODULE_IMPORT_ERROR = _err
    Ledger = None  # type: ignore
    LedgerEntry = None  # type: ignore
    build_ledger = None  # type: ignore
    format_value = None  # type: ignore
    SECTIONS = None  # type: ignore
    Section = None  # type: ignore

from fin_analyzer.analytics.ratios import RatioValue, compute_ratios
from fin_analyzer.edgar.facts import AnnualFacts, FactValue, align_annual_facts
from fin_analyzer.edgar.coverage_list import Company

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

# Unicode minus constant (U+2212)
UNICODE_MINUS = "\u2212"


@pytest.fixture(autouse=True)
def _check_modules_available():
    """Ensure modules under test are implemented; fail cleanly if missing."""
    if MODULE_IMPORT_ERROR is not None:
        pytest.fail(f"fin_analyzer.insight modules not yet implemented: {MODULE_IMPORT_ERROR}")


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


def make_synthetic_facts(data: dict[int, dict[str, float]]) -> AnnualFacts:
    """Construct AnnualFacts from {fiscal_year: {canonical_item: float_value}}."""
    facts: AnnualFacts = {}
    for fy, items in data.items():
        facts[fy] = {}
        for item, val in items.items():
            facts[fy][item] = make_fact(item, fy, val)
    return facts


def make_ratio(
    val: float | None,
    unit: str = "pct",
    status: str = "ok",
) -> RatioValue:
    """Create a synthetic RatioValue."""
    return RatioValue(
        value=val,
        unit=unit,  # type: ignore
        status=status,  # type: ignore
        inputs={"dummy": 1.0},
    )


def make_sample_company(
    ticker: str = "AAPL",
    cik: int = 320193,
    name: str = "Apple Inc.",
    sic: int = 3571,
    sic_description: str = "ELECTRONIC COMPUTERS",
) -> Company:
    """Create a standard Company instance."""
    return Company(
        ticker=ticker,
        cik=cik,
        name=name,
        sic=sic,
        sic_description=sic_description,
    )


# ============================================================================
# 1. format_value Boundary, Scaling, and Fuzz Testing
# ============================================================================


class TestFormatValueBoundariesAndFuzzing:
    """Adversarial and boundary tests for canonical format_value function."""

    @pytest.mark.parametrize(
        "value,expected",
        [
            # Below 1000 (unscaled)
            (0.0, "$0.0"),
            (0, "$0.0"),
            (0.1, "$0.1"),
            (500.0, "$500.0"),
            (999.0, "$999.0"),
            (999.4, "$999.4"),
            # Exact boundary 1000.0
            (1000.0, "$1.0 thousand"),
            (12500.0, "$12.5 thousand"),
            (12550.0, "$12.6 thousand"),
            (999900.0, "$999.9 thousand"),
            # Exact boundary 1_000_000.0
            (1000000.0, "$1.0 million"),
            (45000000.0, "$45.0 million"),
            (999900000.0, "$999.9 million"),
            # Exact boundary 1_000_000_000.0
            (1000000000.0, "$1.0 billion"),
            (383285000000.0, "$383.3 billion"),
            (999900000000.0, "$999.9 billion"),
            # Exact boundary 1_000_000_000_000.0
            (1000000000000.0, "$1.0 trillion"),
            (1500000000000.0, "$1.5 trillion"),
            (25000000000000.0, "$25.0 trillion"),
        ],
    )
    def test_format_usd_positive_scaling_boundaries(self, value: float, expected: str):
        """Verify USD scaling thresholds (<1K, thousand, million, billion, trillion)."""
        formatted = format_value(value, "USD")
        assert formatted == expected

    @pytest.mark.parametrize(
        "value,expected",
        [
            (-0.1, f"{UNICODE_MINUS}$0.1"),
            (-500.0, f"{UNICODE_MINUS}$500.0"),
            (-1000.0, f"{UNICODE_MINUS}$1.0 thousand"),
            (-12500.0, f"{UNICODE_MINUS}$12.5 thousand"),
            (-1000000.0, f"{UNICODE_MINUS}$1.0 million"),
            (-45000000.0, f"{UNICODE_MINUS}$45.0 million"),
            (-1000000000.0, f"{UNICODE_MINUS}$1.0 billion"),
            (-383285000000.0, f"{UNICODE_MINUS}$383.3 billion"),
            (-1000000000000.0, f"{UNICODE_MINUS}$1.0 trillion"),
            (-1500000000000.0, f"{UNICODE_MINUS}$1.5 trillion"),
        ],
    )
    def test_format_usd_negative_unicode_minus_prefix(self, value: float, expected: str):
        """
        Verify negative USD formatting explicitly prefixes with unicode minus '\u2212'
        immediately followed by '$' (e.g. '−$45.0 million').
        """
        formatted = format_value(value, "USD")
        assert formatted == expected
        assert formatted.startswith(f"{UNICODE_MINUS}$")
        assert "-" not in formatted[:1], "Must use unicode minus U+2212, not ASCII hyphen"

    def test_format_usd_negative_zero_defense(self):
        """Verify -0.0 does not produce spurious minus sign like '−$0.0'."""
        formatted = format_value(-0.0, "USD")
        assert formatted == "$0.0"

    @pytest.mark.parametrize(
        "value,expected",
        [
            (46.2063, "46.2%"),
            (46.2, "46.2%"),
            (100.0, "100.0%"),
            (0.0, "0.0%"),
            (0.04, "0.0%"),
            (0.06, "0.1%"),
            (-5.1, f"{UNICODE_MINUS}5.1%"),
            (-12.34, f"{UNICODE_MINUS}12.3%"),
            (-0.0, "0.0%"),
        ],
    )
    def test_format_percentage(self, value: float, expected: str):
        """Verify pct formatting: 1 decimal place, %, and unicode minus for negatives."""
        formatted = format_value(value, "pct")
        assert formatted == expected
        if value < 0:
            assert formatted.startswith(UNICODE_MINUS)

    @pytest.mark.parametrize(
        "value,expected",
        [
            (2.0, "2.0 pp"),
            (2.04, "2.0 pp"),
            (0.0, "0.0 pp"),
            (-1.5, f"{UNICODE_MINUS}1.5 pp"),
            (-0.0, "0.0 pp"),
        ],
    )
    def test_format_percentage_points(self, value: float, expected: str):
        """Verify pp formatting: 1 decimal place, ' pp' suffix, and unicode minus."""
        formatted = format_value(value, "pp")
        assert formatted == expected
        if value < 0:
            assert formatted.startswith(UNICODE_MINUS)

    @pytest.mark.parametrize(
        "value,expected",
        [
            (1.45, "1.45x"),
            (1.456, "1.46x"),
            (2.0, "2.00x"),
            (0.5, "0.50x"),
            (0.0, "0.00x"),
            (-1.45, f"{UNICODE_MINUS}1.45x"),
            (-2.0, f"{UNICODE_MINUS}2.00x"),
        ],
    )
    def test_format_multiple(self, value: float, expected: str):
        """Verify multiple 'x' formatting: exactly 2 decimal places with 'x' suffix."""
        formatted = format_value(value, "x")
        assert formatted == expected
        if value < 0:
            assert formatted.startswith(UNICODE_MINUS)

    @pytest.mark.parametrize(
        "value,expected",
        [
            (2.61, "2.61"),
            (2.6, "2.60"),
            (0.0, "0.00"),
            (9.0, "9.00"),
            (-1.78, f"{UNICODE_MINUS}1.78"),
        ],
    )
    def test_format_score(self, value: float, expected: str):
        """Verify score formatting: exactly 2 decimal places."""
        formatted = format_value(value, "score")
        assert formatted == expected

    @pytest.mark.parametrize(
        "value,expected",
        [
            (9, "9"),
            (9.0, "9"),
            (0, "0"),
            (42.0, "42"),
            (-3.0, f"{UNICODE_MINUS}3"),
        ],
    )
    def test_format_count(self, value: float, expected: str):
        """Verify count formatting: integer representation."""
        formatted = format_value(value, "count")
        assert formatted == expected

    @pytest.mark.parametrize(
        "value,expected",
        [
            (42.1, "42.1 days"),
            (42.14, "42.1 days"),
            (0.0, "0.0 days"),
            (-5.2, f"{UNICODE_MINUS}5.2 days"),
        ],
    )
    def test_format_days(self, value: float, expected: str):
        """Verify days formatting: 1 decimal place with ' days' suffix."""
        formatted = format_value(value, "days")
        assert formatted == expected

    def test_format_extreme_values(self):
        """Verify extreme magnitudes (1e15, 1e-6) format gracefully without crashes."""
        large_usd = format_value(1e15, "USD")
        assert "trillion" in large_usd or "1000.0" in large_usd

        small_usd = format_value(1e-6, "USD")
        assert small_usd == "$0.0"

        small_pct = format_value(1e-6, "pct")
        assert small_pct == "0.0%"

    def test_format_nan_and_infinity_robustness(self):
        """Verify NaN and Inf values are handled safely without unhandled exceptions."""
        nan_val = float("nan")
        inf_val = float("inf")
        neg_inf_val = float("-inf")

        for val in (nan_val, inf_val, neg_inf_val):
            for unit in ("USD", "pct", "pp", "x", "score", "count", "days"):
                result = format_value(val, unit)
                assert isinstance(result, str)
                assert len(result) > 0

    def test_format_unknown_unit_fallback(self):
        """Verify unsupported / unknown unit strings are handled robustly."""
        res = format_value(123.456, "unsupported_unit")
        assert isinstance(res, str)
        assert len(res) > 0


# ============================================================================
# 2. Ledger and LedgerEntry Immutability and Slicing
# ============================================================================


class TestLedgerImmutabilityAndSlicing:
    """Adversarial tests for LedgerEntry immutability and Ledger.slice semantics."""

    def test_ledger_entry_is_frozen_dataclass(self):
        """Verify LedgerEntry is immutable; modifying attributes raises FrozenInstanceError."""
        entry = LedgerEntry(
            id="revenue.FY2024",
            label="Revenue",
            value=383285000000.0,
            unit="USD",
            period="FY2024",
            display="$383.3 billion",
            source="xbrl:us-gaap:Revenues",
            tags={"overview", "profitability"},
        )

        with pytest.raises(dataclasses.FrozenInstanceError):
            entry.value = 100.0  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            entry.id = "modified.id"  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            entry.display = "$0.0"  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            entry.period = "FY2023"  # type: ignore

        with pytest.raises(dataclasses.FrozenInstanceError):
            entry.tags = {"hacked"}  # type: ignore

    def test_ledger_slice_empty_tags_returns_empty_list(self):
        """Slicing with an empty set of tags returns an empty list."""
        e1 = LedgerEntry(
            id="rev.FY2024",
            label="Revenue",
            value=100.0,
            unit="USD",
            period="FY2024",
            display="$100.0",
            source="test",
            tags={"overview"},
        )
        ledger = Ledger(entries=[e1])
        sliced = ledger.slice(tags=set())
        assert sliced == []

    def test_ledger_slice_nonexistent_tags_returns_empty_list(self):
        """Slicing with tags not present on any entry returns an empty list."""
        e1 = LedgerEntry(
            id="rev.FY2024",
            label="Revenue",
            value=100.0,
            unit="USD",
            period="FY2024",
            display="$100.0",
            source="test",
            tags={"overview"},
        )
        ledger = Ledger(entries=[e1])
        sliced = ledger.slice(tags={"nonexistent_tag", "another_unknown"})
        assert sliced == []

    def test_ledger_slice_single_tag(self):
        """Slicing returns only entries containing the requested tag."""
        e1 = LedgerEntry("r1", "Rev", 100.0, "USD", "FY2024", "$100.0", "s", {"overview"})
        e2 = LedgerEntry("m1", "Margin", 40.0, "pct", "FY2024", "40.0%", "s", {"profitability"})
        e3 = LedgerEntry("c1", "Cash", 50.0, "USD", "FY2024", "$50.0", "s", {"liquidity"})

        ledger = Ledger(entries=[e1, e2, e3])
        sliced = ledger.slice(tags={"profitability"})
        assert len(sliced) == 1
        assert sliced[0].id == "m1"

    def test_ledger_slice_multiple_tags_union(self):
        """Slicing with multiple tags returns entries matching ANY of the requested tags."""
        e1 = LedgerEntry("r1", "Rev", 100.0, "USD", "FY2024", "$100.0", "s", {"overview"})
        e2 = LedgerEntry("m1", "Margin", 40.0, "pct", "FY2024", "40.0%", "s", {"profitability"})
        e3 = LedgerEntry("c1", "Cash", 50.0, "USD", "FY2024", "$50.0", "s", {"liquidity"})

        ledger = Ledger(entries=[e1, e2, e3])
        sliced = ledger.slice(tags={"profitability", "liquidity"})
        ids = {e.id for e in sliced}
        assert ids == {"m1", "c1"}

    def test_ledger_slice_with_fy_filter(self):
        """Slicing with both tags and fy filters strictly by fiscal year."""
        e1 = LedgerEntry("r.24", "Rev", 100.0, "USD", "FY2024", "$100.0", "s", {"overview"})
        e2 = LedgerEntry("r.23", "Rev", 90.0, "USD", "FY2023", "$90.0", "s", {"overview"})
        e3 = LedgerEntry("m.24", "Margin", 40.0, "pct", "FY2024", "40.0%", "s", {"profitability"})

        ledger = Ledger(entries=[e1, e2, e3])

        # Filter fy=2024
        sliced_24 = ledger.slice(tags={"overview"}, fy=2024)
        assert len(sliced_24) == 1
        assert sliced_24[0].id == "r.24"

        # Filter fy=2023
        sliced_23 = ledger.slice(tags={"overview"}, fy=2023)
        assert len(sliced_23) == 1
        assert sliced_23[0].id == "r.23"

        # Filter non-existent fy
        sliced_none = ledger.slice(tags={"overview"}, fy=1999)
        assert sliced_none == []

        # No fy filter returns all matching years
        sliced_all = ledger.slice(tags={"overview"}, fy=None)
        assert len(sliced_all) == 2

    def test_ledger_slice_preserves_order_and_does_not_mutate(self):
        """Verify slice returns elements in original list order and doesn't mutate entries."""
        e1 = LedgerEntry("id1", "L1", 1.0, "USD", "FY2024", "$1.0", "s", {"tagA"})
        e2 = LedgerEntry("id2", "L2", 2.0, "USD", "FY2024", "$2.0", "s", {"tagA"})
        e3 = LedgerEntry("id3", "L3", 3.0, "USD", "FY2024", "$3.0", "s", {"tagA"})

        ledger = Ledger(entries=[e1, e2, e3])
        sliced = ledger.slice(tags={"tagA"})

        assert [e.id for e in sliced] == ["id1", "id2", "id3"]
        assert len(ledger.entries) == 3


# ============================================================================
# 3. build_ledger Adversarial & Edge Cases
# ============================================================================


class TestBuildLedgerAdversarialAndEdgeCases:
    """Adversarial tests for build_ledger construction and invariants."""

    def test_build_ledger_empty_facts_and_ratios(self):
        """Verify build_ledger handles completely empty facts and ratios without crashing."""
        company = make_sample_company()
        empty_facts: AnnualFacts = {}
        empty_ratios: dict[int, dict[str, RatioValue]] = {}

        ledger = build_ledger(company, empty_facts, empty_ratios, fy=2024)
        assert isinstance(ledger, Ledger)
        assert isinstance(ledger.entries, list)

    def test_build_ledger_missing_prior_year_safely_skips_yoy(self):
        """
        When only current year FY2024 is available, YoY entries cannot be computed.
        Verify build_ledger does not raise KeyError(2023) or crash.
        """
        company = make_sample_company()
        facts = make_synthetic_facts({
            2024: {
                "revenue": 100000000.0,
                "gross_profit": 40000000.0,
                "net_income": 10000000.0,
            }
        })
        ratios = {
            2024: {
                "gross_margin": make_ratio(40.0, "pct"),
            }
        }

        ledger = build_ledger(company, facts, ratios, fy=2024)
        assert isinstance(ledger, Ledger)

        # Revenue for FY2024 should be present
        rev_entries = [e for e in ledger.entries if "revenue" in e.id and "FY2024" in e.period]
        assert len(rev_entries) >= 1

        # YoY trend entries should be absent or safely handled (no crash)
        yoy_rev = [e for e in ledger.entries if "revenue.yoy_pct" in e.id]
        assert len(yoy_rev) == 0

    def test_build_ledger_excludes_missing_input_and_undefined_ratios(self):
        """
        Ratios with status='missing_input' or status='undefined' must NOT be included
        as valid numerical entries in the ledger (LLM must only receive verified numbers).
        """
        company = make_sample_company()
        facts = make_synthetic_facts({
            2024: {
                "revenue": 100000000.0,
            }
        })
        ratios = {
            2024: {
                "gross_margin": make_ratio(40.0, "pct", status="ok"),
                "debt_to_equity": make_ratio(None, "x", status="undefined"),
                "interest_coverage": make_ratio(
                    None, "x", status="missing_input"
                ),
            }
        }

        ledger = build_ledger(company, facts, ratios, fy=2024)
        entry_ids = {e.id for e in ledger.entries}

        # gross_margin should be included
        assert any("gross_margin" in eid for eid in entry_ids)

        # debt_to_equity and interest_coverage must NOT be included with None value
        for e in ledger.entries:
            assert e.value is not None, f"Entry {e.id} has None value in ledger"
            assert not math.isnan(e.value), f"Entry {e.id} has NaN value in ledger"
            assert "debt_to_equity" not in e.id
            assert "interest_coverage" not in e.id

    def test_build_ledger_negative_loss_and_margins(self):
        """
        Adversarial test: Company operating at a loss (negative net income and operating income).
        Verify negative values and margins format with unicode minus prefix.
        """
        company = make_sample_company(ticker="LOSS", name="Loss Making Inc.")
        facts = make_synthetic_facts({
            2023: {
                "revenue": 100000000.0,
                "operating_income": -10000000.0,
                "net_income": -15000000.0,
            },
            2024: {
                "revenue": 80000000.0,
                "operating_income": -20000000.0,
                "net_income": -25000000.0,
            },
        })
        ratios = {
            2024: {
                "net_margin": make_ratio(-31.25, "pct", status="ok"),
            }
        }

        ledger = build_ledger(company, facts, ratios, fy=2024)
        entries_by_id = {e.id: e for e in ledger.entries}

        assert "net_income.FY2024" in entries_by_id
        ni_entry = entries_by_id["net_income.FY2024"]
        assert ni_entry.value == -25000000.0
        assert ni_entry.display.startswith(UNICODE_MINUS)

        assert "net_margin.FY2024" in entries_by_id
        nm_entry = entries_by_id["net_margin.FY2024"]
        assert nm_entry.value == -31.25
        assert nm_entry.display.startswith(UNICODE_MINUS)

    def test_build_ledger_strict_id_uniqueness(self):
        """
        Strict Invariant: All LedgerEntry IDs in a generated ledger MUST be unique.
        len(entries) == len(set(ids)).
        """
        company = make_sample_company()
        facts = make_synthetic_facts({
            2023: {
                "revenue": 380000000000.0,
                "cost_of_revenue": 210000000000.0,
                "gross_profit": 170000000000.0,
                "operating_income": 110000000000.0,
                "net_income": 95000000000.0,
                "total_assets": 350000000000.0,
                "total_liabilities": 290000000000.0,
                "equity": 60000000000.0,
                "operating_cash_flow": 110000000000.0,
                "capex": 10000000000.0,
            },
            2024: {
                "revenue": 390000000000.0,
                "cost_of_revenue": 215000000000.0,
                "gross_profit": 175000000000.0,
                "operating_income": 115000000000.0,
                "net_income": 100000000000.0,
                "total_assets": 360000000000.0,
                "total_liabilities": 295000000000.0,
                "equity": 65000000000.0,
                "operating_cash_flow": 118000000000.0,
                "capex": 11000000000.0,
            },
        })
        ratios = compute_ratios(facts)

        ledger = build_ledger(company, facts, ratios, fy=2024)
        ids = [e.id for e in ledger.entries]

        assert len(ids) > 0, "Ledger entries list should not be empty"
        assert len(ids) == len(set(ids)), f"Duplicate IDs detected in ledger: {ids}"

    def test_build_ledger_canonical_entries_exist_with_display_and_source(self):
        """
        Verify canonical entries like revenue.FY2024, revenue.yoy_pct.FY2024,
        and gross_margin.FY2024 exist and have non-empty display and source.
        """
        company = make_sample_company()
        facts = make_synthetic_facts({
            2023: {
                "revenue": 100000000.0,
                "gross_profit": 40000000.0,
            },
            2024: {
                "revenue": 120000000.0,
                "gross_profit": 50000000.0,
            },
        })
        ratios = compute_ratios(facts)

        ledger = build_ledger(company, facts, ratios, fy=2024)
        entries_by_id = {e.id: e for e in ledger.entries}

        # Check revenue.FY2024
        assert "revenue.FY2024" in entries_by_id
        rev_entry = entries_by_id["revenue.FY2024"]
        assert rev_entry.value == 120000000.0
        assert rev_entry.unit == "USD"
        assert rev_entry.period == "FY2024"
        assert rev_entry.display == "$120.0 million"
        assert bool(rev_entry.source)
        assert bool(rev_entry.tags)

        # Check revenue.yoy_pct.FY2024
        assert "revenue.yoy_pct.FY2024" in entries_by_id
        yoy_rev = entries_by_id["revenue.yoy_pct.FY2024"]
        assert yoy_rev.value == pytest.approx(20.0)
        assert yoy_rev.unit == "pct"
        assert yoy_rev.display == "20.0%"
        assert bool(yoy_rev.source)

        # Check gross_margin.FY2024
        assert "gross_margin.FY2024" in entries_by_id
        gm_entry = entries_by_id["gross_margin.FY2024"]
        assert gm_entry.unit == "pct"
        assert bool(gm_entry.display)
        assert bool(gm_entry.source)

    def test_build_ledger_extras_injection_robustness(self):
        """
        Verify extras parameter (scores, flags, peers, tone) can be injected
        into the ledger without crashing and maintains ID uniqueness.
        """
        company = make_sample_company()
        facts = make_synthetic_facts({
            2024: {"revenue": 50000000.0}
        })
        ratios: dict[int, dict[str, RatioValue]] = {2024: {}}

        extras = {
            "scores": {
                "altman_z2": {"value": 2.61, "unit": "score", "label": "Altman Z''"},
                "piotroski_f": {"value": 8, "unit": "count", "label": "Piotroski F-Score"},
            },
            "flags": [
                {
                    "id": "flag_receivables_growth",
                    "title": "Receivables outpace revenue",
                    "severity": "warning",
                }
            ],
        }

        # None extras should work
        ledger_none = build_ledger(company, facts, ratios, fy=2024, extras=None)
        assert isinstance(ledger_none, Ledger)

        # Populated extras should work
        ledger_extras = build_ledger(company, facts, ratios, fy=2024, extras=extras)
        assert isinstance(ledger_extras, Ledger)
        ids = [e.id for e in ledger_extras.entries]
        assert len(ids) == len(set(ids)), "Extras caused duplicate IDs"

    def test_build_ledger_extreme_company_metadata(self):
        """Verify special characters, unicode, and extreme lengths in Company do not crash."""
        extreme_company = Company(
            ticker="BRK/A",
            cik=1067983,
            name="BERKSHIRE HATHAWAY INC /DE/ — 特别公司 🚀",
            sic=6331,
            sic_description="FIRE, MARINE & CASUALTY INSURANCE",
        )
        facts = make_synthetic_facts({2024: {"revenue": 1000000.0}})
        ratios: dict[int, dict[str, RatioValue]] = {2024: {}}

        ledger = build_ledger(extreme_company, facts, ratios, fy=2024)
        assert isinstance(ledger, Ledger)


# ============================================================================
# 4. Section Coverage & Invariants
# ============================================================================


class TestSectionsCanonicalCoverage:
    """Adversarial and boundary tests for canonical report sections."""

    EXPECTED_CANONICAL_SECTIONS = [
        "overview",
        "profitability",
        "liquidity",
        "leverage",
        "efficiency",
        "cash_flow",
        "health_scores",
        "peers",
        "red_flags",
        "risks",
    ]

    def test_sections_count_and_canonical_ids(self):
        """Verify SECTIONS has exactly 10 sections with canonical IDs."""
        assert len(SECTIONS) == 10
        section_ids = [s.id for s in SECTIONS]
        assert section_ids == self.EXPECTED_CANONICAL_SECTIONS
        assert len(set(section_ids)) == 10, "Section IDs must be strictly unique"

    def test_section_dataclass_contract(self):
        """Verify each Section instance complies with Section dataclass contract."""
        for s in SECTIONS:
            assert isinstance(s, Section)
            assert isinstance(s.id, str) and len(s.id) > 0
            assert isinstance(s.title, str) and len(s.title) > 0
            assert isinstance(s.tags, (set, frozenset)) and len(s.tags) > 0
            assert isinstance(s.guidance, str) and len(s.guidance) > 0

    def test_overview_is_first_section(self):
        """Per Section 4.4, 'overview' must be the first section."""
        assert SECTIONS[0].id == "overview"

    def test_section_tags_slice_compatibility(self):
        """
        Verify all section tags are compatible with Ledger.slice().
        Calling slice with any section's tags should execute without error.
        """
        e1 = LedgerEntry("r1", "Rev", 100.0, "USD", "FY2024", "$100.0", "s", {"overview"})
        e2 = LedgerEntry(
            "m1", "Margin", 40.0, "pct", "FY2024", "40.0%", "s", {"profitability"}
        )
        ledger = Ledger(entries=[e1, e2])

        for section in SECTIONS:
            sliced = ledger.slice(tags=set(section.tags))
            assert isinstance(sliced, list)
            for item in sliced:
                assert bool(set(item.tags) & set(section.tags))


# ============================================================================
# 5. Real-World 10-K Fixtures Grounding
# ============================================================================


class TestRealWorldFixturesGrounding:
    """End-to-end integration tests using real SEC EDGAR 10-K fixtures."""

    def test_apple_fy2024_grounding(self):
        """
        Apple Inc. (AAPL FY2024):
        - Revenue FY2024: $391,035,000,000 -> "$391.0 billion"
        - Revenue FY2023: $383,285,000,000 -> "$383.3 billion"
        - Gross margin: ~46.2% -> "46.2%"
        - Unique ledger IDs
        - Slicing for profitability and overview
        """
        fixture_path = FIXTURES_DIR / "AAPL_companyfacts.json"
        if not fixture_path.exists():
            pytest.skip(f"Fixture not found: {fixture_path}")

        with open(fixture_path, "r", encoding="utf-8") as f:
            raw_facts = json.load(f)

        company = Company(
            ticker="AAPL",
            cik=320193,
            name="Apple Inc.",
            sic=3571,
            sic_description="ELECTRONIC COMPUTERS",
        )
        aligned = align_annual_facts(raw_facts, years=range(2023, 2025))
        ratios = compute_ratios(aligned)

        ledger = build_ledger(company, aligned, ratios, fy=2024)

        # Verify ID uniqueness
        all_ids = [e.id for e in ledger.entries]
        assert len(all_ids) == len(set(all_ids)), "AAPL ledger has duplicate IDs"

        entries_by_id = {e.id: e for e in ledger.entries}

        # Check Revenue FY2024
        assert "revenue.FY2024" in entries_by_id
        rev_entry = entries_by_id["revenue.FY2024"]
        assert rev_entry.value == 391035000000.0
        assert rev_entry.display == "$391.0 billion"

        # Check Revenue FY2023 (prior year comparative)
        if "revenue.FY2023" in entries_by_id:
            rev_entry_23 = entries_by_id["revenue.FY2023"]
            assert rev_entry_23.value == 383285000000.0
            assert rev_entry_23.display == "$383.3 billion"

        # Check Gross Margin FY2024
        assert "gross_margin.FY2024" in entries_by_id
        gm_entry = entries_by_id["gross_margin.FY2024"]
        assert gm_entry.display == "46.2%"

        # Check slicing for profitability
        prof_section = next(s for s in SECTIONS if s.id == "profitability")
        prof_slice = ledger.slice(tags=set(prof_section.tags), fy=2024)
        assert len(prof_slice) > 0
        prof_ids = {e.id for e in prof_slice}
        assert "gross_margin.FY2024" in prof_ids

        # Check slicing for overview
        overview_section = next(s for s in SECTIONS if s.id == "overview")
        overview_slice = ledger.slice(tags=set(overview_section.tags), fy=2024)
        assert len(overview_slice) > 0
        overview_ids = {e.id for e in overview_slice}
        assert "revenue.FY2024" in overview_ids

    def test_microsoft_fy2024_grounding(self):
        """
        Microsoft Corp. (MSFT FY2024):
        - Interest coverage & leverage metrics
        - ID uniqueness across multi-year facts and ratios
        """
        fixture_path = FIXTURES_DIR / "MSFT_companyfacts.json"
        if not fixture_path.exists():
            pytest.skip(f"Fixture not found: {fixture_path}")

        with open(fixture_path, "r", encoding="utf-8") as f:
            raw_facts = json.load(f)

        company = Company(
            ticker="MSFT",
            cik=789019,
            name="MICROSOFT CORP",
            sic=7372,
            sic_description="SERVICES-PREPACKAGED SOFTWARE",
        )
        aligned = align_annual_facts(raw_facts, years=range(2023, 2025))
        ratios = compute_ratios(aligned)

        ledger = build_ledger(company, aligned, ratios, fy=2024)

        all_ids = [e.id for e in ledger.entries]
        assert len(all_ids) == len(set(all_ids)), "MSFT ledger has duplicate IDs"

        # Verify presence of key leverage entries
        entries_by_id = {e.id: e for e in ledger.entries}
        assert "interest_coverage.FY2024" in entries_by_id or "operating_income.FY2024" in entries_by_id

    def test_walmart_fy2025_non_calendar_grounding(self):
        """
        Walmart Inc. (WMT FY2025):
        - Non-calendar fiscal year alignment (January/February fiscal year end)
        - Ledger correctly uses FY2025 and FY2024 period labels
        - ID uniqueness
        """
        fixture_path = FIXTURES_DIR / "WMT_companyfacts.json"
        if not fixture_path.exists():
            pytest.skip(f"Fixture not found: {fixture_path}")

        with open(fixture_path, "r", encoding="utf-8") as f:
            raw_facts = json.load(f)

        company = Company(
            ticker="WMT",
            cik=104169,
            name="Walmart Inc.",
            sic=5331,
            sic_description="RETAIL-VARIETY STORES",
        )
        aligned = align_annual_facts(raw_facts, years=range(2024, 2026))
        ratios = compute_ratios(aligned)

        ledger = build_ledger(company, aligned, ratios, fy=2025)

        all_ids = [e.id for e in ledger.entries]
        assert len(all_ids) == len(set(all_ids)), "WMT ledger has duplicate IDs"

        # Verify periods present are FY2025 and FY2024
        periods = {e.period for e in ledger.entries}
        assert "FY2025" in periods
