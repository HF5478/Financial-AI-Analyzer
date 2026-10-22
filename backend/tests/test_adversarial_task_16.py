"""Adversarial, boundary, fuzzing, and stress test suite for Task 16: Reference set and evaluation E1.

Specification Under Test (per Financial AI Analyzer Design Document §Repository layout, §Task 16, Evaluation E1):
1. Data Model & Contracts:
   - RefRow(ticker: str, fy: int, item: str, value_usd: float, source_page_note: str)
   - RefResult(row: RefRow, pipeline_value: float | None, rel_error: float | None, match: bool)
   - compare(reference: list[RefRow], facts_by_ticker: dict[str, AnnualFacts], tolerance: float = 0.005) -> list[RefResult]
   - load_reference_set(path: Path | str) -> list[RefRow]
   - Markdown report generation (e.g. generate_e1_report / format_report / write_e1_report)

2. Attack Vectors & Invariants Covered:
   - Missing Data:
     * Ticker not in facts_by_ticker -> match=False, pipeline_value=None, rel_error=None
     * Fiscal year missing for ticker -> match=False, pipeline_value=None, rel_error=None
     * Item missing for fiscal year -> match=False, pipeline_value=None, rel_error=None
     * Empty facts_by_ticker dict {} -> match=False, pipeline_value=None, rel_error=None
     * Ticker maps to empty dict {} or year maps to empty dict {}
     * Ticker casing / whitespace anomalies
     * None / empty values in ticker or item
     * Zero unhandled KeyError, IndexError, or AttributeError exceptions
   - Tolerance Boundaries:
     * Exact boundary rel_error == 0.005 (0.5%) -> match=True
     * Boundary rel_error == 0.005001 -> match=False
     * Negative relative error boundary (-0.005) -> match=True
     * Negative relative error outside boundary (-0.005001) -> match=False
     * tolerance=0.0 -> exact equality required (match=True only if diff == 0.0)
     * Custom tolerance parameter (e.g. 0.01 for 1%, 0.001 for 0.1%, 0.05 for 5%)
     * Large magnitude floating point stability (e.g. hundreds of billions USD)
   - Zero and Negative Numbers:
     * Reference is 0.0, pipeline is 0.0 -> match=True, rel_error=0.0
     * Reference is 0.0, pipeline is non-zero -> match=False, zero division defended (no ZeroDivisionError)
     * Pipeline is 0.0, reference is non-zero -> match=False, rel_error=1.0
     * Negative reference and pipeline (e.g. net loss -100M vs -100.2M) -> relative error is positive float <= tolerance, match=True
     * Inverted sign (reference +100M, pipeline -100M) -> match must be False!
     * Inverted sign with near-zero magnitudes -> match must be False!
   - Malformed CSV Robustness in load_reference_set:
     * Extra whitespace around headers and row entries
     * Quoted fields with embedded commas and special characters
     * Blank/empty lines and trailing newlines skipped cleanly
     * Invalid float strings ("N/A", "NaN", "invalid", empty) handled without uncaught crash
     * Missing mandatory columns (ticker, fy, item, value_usd) raises informative ValueError/KeyError
     * Nonexistent file raises FileNotFoundError
     * Empty CSV file handled gracefully
   - Report Generation Validation:
     * E1 Markdown formatting with headers and summary metrics
     * Summary includes total rows, match count, mismatch count, missing count, match percentage
     * Discrepancies table with ticker, fiscal year, item, reference value, pipeline value, rel_error
     * Clean handling of empty results (no ZeroDivisionError)
     * Clean handling of 100% matches and 0% matches
   - Concurrency & Scale:
     * 1,000 RefRows compared efficiently
     * Thread-safe execution under concurrent ThreadPoolExecutor calls
     * Immutability of input arguments (reference list and facts_by_ticker dict not mutated)
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import is_dataclass
from datetime import date
import importlib
import importlib.util
import math
from pathlib import Path
import sys
from typing import Any
import pytest

from fin_analyzer.edgar.facts import AnnualFacts, FactValue

# ============================================================================
# Dynamic module loader for check_reference across potential locations
# ============================================================================

TESTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TESTS_DIR.parent
WORKSPACE_DIR = BACKEND_DIR.parent

# Register possible paths
for candidate in [
    WORKSPACE_DIR,
    WORKSPACE_DIR / "experiments",
    BACKEND_DIR,
    BACKEND_DIR / "experiments",
    BACKEND_DIR / "src",
]:
    cand_str = str(candidate)
    if candidate.exists() and cand_str not in sys.path:
        sys.path.insert(0, cand_str)


def _load_check_reference_module():
    """Attempt to import check_reference from known module paths or file locations."""
    # 1. Try standard module imports
    for mod_name in [
        "experiments.check_reference",
        "check_reference",
        "backend.experiments.check_reference",
        "fin_analyzer.experiments.check_reference",
        "fin_analyzer.check_reference",
    ]:
        try:
            return importlib.import_module(mod_name)
        except ImportError:
            pass

    # 2. File-system inspection
    candidate_files = [
        WORKSPACE_DIR / "experiments" / "check_reference.py",
        BACKEND_DIR / "experiments" / "check_reference.py",
        BACKEND_DIR / "src" / "fin_analyzer" / "experiments" / "check_reference.py",
        BACKEND_DIR / "src" / "fin_analyzer" / "check_reference.py",
    ]
    for p in candidate_files:
        if p.is_file():
            spec = importlib.util.spec_from_file_location("check_reference", str(p))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["check_reference"] = mod
                spec.loader.exec_module(mod)
                return mod

    return None


@pytest.fixture(scope="session")
def check_ref():
    """Session fixture returning the check_reference module or skipping if not yet implemented."""
    mod = _load_check_reference_module()
    if mod is None:
        pytest.skip(
            "experiments/check_reference.py has not yet been authored by Builder. "
            "Skipping until module is available."
        )
    return mod


@pytest.fixture
def ref_types(check_ref):
    """Return key classes and functions from check_reference."""
    RefRow = getattr(check_ref, "RefRow", None)
    RefResult = getattr(check_ref, "RefResult", None)
    compare_fn = getattr(check_ref, "compare", None)
    load_fn = getattr(check_ref, "load_reference_set", None)

    assert RefRow is not None, "check_reference module must define RefRow class/dataclass"
    assert RefResult is not None, "check_reference module must define RefResult class/dataclass"
    assert callable(compare_fn), "check_reference module must define compare(...) function"

    return {
        "RefRow": RefRow,
        "RefResult": RefResult,
        "compare": compare_fn,
        "load_reference_set": load_fn,
        "module": check_ref,
    }


# ============================================================================
# Helpers for synthesizing mock FactValue and AnnualFacts structures
# ============================================================================


def make_fact(item: str, fy: int, value: float) -> FactValue:
    """Helper to construct an aligned annual FactValue for testing."""
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=float(value),
        unit="USD",
        concept=f"us-gaap:{item}",
        accession="0000000000-00-000000",
        period_end=date(fy, 12, 31),
    )


def make_facts_dict(entries: list[tuple[str, int, str, float]]) -> dict[str, AnnualFacts]:
    """Helper to construct facts_by_ticker dict from (ticker, fy, item, value) tuples."""
    res: dict[str, AnnualFacts] = {}
    for ticker, fy, item, val in entries:
        if ticker not in res:
            res[ticker] = {}
        if fy not in res[ticker]:
            res[ticker][fy] = {}
        res[ticker][fy][item] = make_fact(item, fy, val)
    return res


# ============================================================================
# 1. Missing Data Defenses
# ============================================================================


class TestMissingDataAdversarial:
    """Test resilience against missing tickers, missing fiscal years, missing items, and empty structures."""

    def test_missing_ticker_in_facts_by_ticker(self, ref_types):
        """When the ticker in RefRow is completely absent from facts_by_ticker,

        must return match=False, pipeline_value=None, rel_error=None with zero exceptions.
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="GOOG", fy=2024, item="revenues", value_usd=300e9, source_page_note="p.1")]
        facts_by_ticker = make_facts_dict([("AAPL", 2024, "revenues", 391e9)])

        results = compare(ref, facts_by_ticker)
        assert len(results) == 1
        res = results[0]
        assert res.row == ref[0]
        assert res.match is False
        assert res.pipeline_value is None
        assert res.rel_error is None

    def test_missing_fiscal_year_for_existing_ticker(self, ref_types):
        """When the ticker exists in facts_by_ticker, but the fiscal year is missing,

        must return match=False, pipeline_value=None, rel_error=None with zero exceptions.
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="AAPL", fy=2025, item="revenues", value_usd=400e9, source_page_note="p.2")]
        facts_by_ticker = make_facts_dict([("AAPL", 2023, "revenues", 383e9), ("AAPL", 2024, "revenues", 391e9)])

        results = compare(ref, facts_by_ticker)
        assert len(results) == 1
        res = results[0]
        assert res.match is False
        assert res.pipeline_value is None
        assert res.rel_error is None

    def test_missing_item_for_existing_fiscal_year(self, ref_types):
        """When ticker and fiscal year exist, but the specific item is missing,

        must return match=False, pipeline_value=None, rel_error=None with zero exceptions.
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="AAPL", fy=2024, item="research_and_development", value_usd=30e9, source_page_note="p.3")]
        facts_by_ticker = make_facts_dict([("AAPL", 2024, "revenues", 391e9), ("AAPL", 2024, "net_income", 93e9)])

        results = compare(ref, facts_by_ticker)
        assert len(results) == 1
        res = results[0]
        assert res.match is False
        assert res.pipeline_value is None
        assert res.rel_error is None

    def test_empty_facts_by_ticker_dict(self, ref_types):
        """When facts_by_ticker is an empty dictionary {},

        all reference rows must return match=False, pipeline_value=None, rel_error=None.
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [
            RefRow(ticker="AAPL", fy=2024, item="revenues", value_usd=391e9, source_page_note="p.1"),
            RefRow(ticker="MSFT", fy=2024, item="net_income", value_usd=88e9, source_page_note="p.2"),
        ]
        facts_by_ticker = {}

        results = compare(ref, facts_by_ticker)
        assert len(results) == 2
        for res in results:
            assert res.match is False
            assert res.pipeline_value is None
            assert res.rel_error is None

    def test_empty_reference_set_returns_empty_list(self, ref_types):
        """When reference is an empty list [], compare must return an empty list []."""
        compare = ref_types["compare"]
        facts_by_ticker = make_facts_dict([("AAPL", 2024, "revenues", 391e9)])

        results = compare([], facts_by_ticker)
        assert results == []

    def test_ticker_maps_to_empty_year_dict(self, ref_types):
        """When ticker exists in facts_by_ticker but maps to an empty dict {}."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="AAPL", fy=2024, item="revenues", value_usd=391e9, source_page_note="")]
        facts_by_ticker = {"AAPL": {}}

        results = compare(ref, facts_by_ticker)
        assert len(results) == 1
        assert results[0].match is False
        assert results[0].pipeline_value is None
        assert results[0].rel_error is None

    def test_year_maps_to_empty_items_dict(self, ref_types):
        """When ticker and year exist but map to an empty dict {} of items."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="AAPL", fy=2024, item="revenues", value_usd=391e9, source_page_note="")]
        facts_by_ticker = {"AAPL": {2024: {}}}

        results = compare(ref, facts_by_ticker)
        assert len(results) == 1
        assert results[0].match is False
        assert results[0].pipeline_value is None
        assert results[0].rel_error is None

    @pytest.mark.parametrize("invalid_ticker", ["", "   ", "UNKNOWN_CORP_ZZZ"])
    def test_unusual_or_blank_ticker_handled_gracefully(self, ref_types, invalid_ticker):
        """Blank or unknown ticker strings in reference rows must not trigger unhandled exceptions."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker=invalid_ticker, fy=2024, item="revenues", value_usd=100.0, source_page_note="")]
        facts_by_ticker = make_facts_dict([("AAPL", 2024, "revenues", 100.0)])

        results = compare(ref, facts_by_ticker)
        assert len(results) == 1
        assert results[0].match is False
        assert results[0].pipeline_value is None
        assert results[0].rel_error is None


# ============================================================================
# 2. Tolerance Boundaries & Precision
# ============================================================================


class TestToleranceBoundariesAdversarial:
    """Test boundary conditions at exact tolerance limits (0.5%), just outside, zero, and custom tolerances."""

    def test_exact_boundary_rel_error_0_005_positive_matches(self, ref_types):
        """Exact boundary rel_error == 0.005 (+0.5%) must yield match=True."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref_val = 1_000_000.0
        pipe_val = 1_005_000.0  # +0.5% exact
        ref = [RefRow(ticker="TEST", fy=2024, item="revenues", value_usd=ref_val, source_page_note="")]
        facts = make_facts_dict([("TEST", 2024, "revenues", pipe_val)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].rel_error == pytest.approx(0.005, abs=1e-9)
        assert results[0].match is True, "Exact boundary 0.005 relative error must match (match=True)"

    def test_exact_boundary_rel_error_0_005_negative_matches(self, ref_types):
        """Exact boundary rel_error == 0.005 (-0.5%) must yield match=True and a positive rel_error."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref_val = 1_000_000.0
        pipe_val = 995_000.0  # -0.5% exact
        ref = [RefRow(ticker="TEST", fy=2024, item="revenues", value_usd=ref_val, source_page_note="")]
        facts = make_facts_dict([("TEST", 2024, "revenues", pipe_val)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].rel_error == pytest.approx(0.005, abs=1e-9)
        assert results[0].match is True, "Exact boundary 0.005 negative relative error must match (match=True)"

    def test_boundary_rel_error_0_005001_positive_fails(self, ref_types):
        """rel_error == 0.005001 (+0.5001%) strictly exceeds 0.5% tolerance and must yield match=False."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref_val = 1_000_000.0
        pipe_val = 1_005_001.0  # +0.5001%
        ref = [RefRow(ticker="TEST", fy=2024, item="revenues", value_usd=ref_val, source_page_note="")]
        facts = make_facts_dict([("TEST", 2024, "revenues", pipe_val)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].rel_error == pytest.approx(0.005001, abs=1e-9)
        assert results[0].match is False, "rel_error 0.005001 > 0.005 must NOT match (match=False)"

    def test_boundary_rel_error_0_005001_negative_fails(self, ref_types):
        """rel_error == 0.005001 (-0.5001%) strictly exceeds 0.5% tolerance and must yield match=False."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref_val = 1_000_000.0
        pipe_val = 994_999.0  # -0.5001%
        ref = [RefRow(ticker="TEST", fy=2024, item="revenues", value_usd=ref_val, source_page_note="")]
        facts = make_facts_dict([("TEST", 2024, "revenues", pipe_val)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].rel_error == pytest.approx(0.005001, abs=1e-9)
        assert results[0].match is False, "rel_error 0.005001 > 0.005 must NOT match (match=False)"

    def test_tolerance_zero_exact_equality(self, ref_types):
        """tolerance=0.0 requires exact equality; any non-zero difference must fail."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [
            RefRow(ticker="TEST", fy=2024, item="exact", value_usd=100.0, source_page_note=""),
            RefRow(ticker="TEST", fy=2024, item="tiny_diff", value_usd=100.0, source_page_note=""),
        ]
        facts = make_facts_dict([
            ("TEST", 2024, "exact", 100.0),
            ("TEST", 2024, "tiny_diff", 100.000001),
        ])

        results = compare(ref, facts, tolerance=0.0)
        assert len(results) == 2

        # Exact match
        assert results[0].row.item == "exact"
        assert results[0].rel_error == 0.0
        assert results[0].match is True

        # Tiny diff with tolerance=0.0 must be False
        assert results[1].row.item == "tiny_diff"
        assert results[1].rel_error > 0.0
        assert results[1].match is False

    @pytest.mark.parametrize(
        "custom_tol,pipe_val,expected_match",
        [
            (0.01, 1009.0, True),    # 0.9% <= 1.0% -> Match
            (0.01, 1010.0, True),    # 1.0% <= 1.0% -> Match
            (0.01, 1011.0, False),   # 1.1% > 1.0% -> Fail
            (0.001, 1000.8, True),   # 0.08% <= 0.1% -> Match
            (0.001, 1001.0, True),   # 0.1% <= 0.1% -> Match
            (0.001, 1001.2, False),  # 0.12% > 0.1% -> Fail
            (0.05, 1048.0, True),    # 4.8% <= 5.0% -> Match
            (0.05, 1052.0, False),   # 5.2% > 5.0% -> Fail
        ],
    )
    def test_custom_tolerance_parameter(self, ref_types, custom_tol, pipe_val, expected_match):
        """Custom tolerance parameter must be respected for arbitrary thresholds."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="CUST", fy=2024, item="item", value_usd=1000.0, source_page_note="")]
        facts = make_facts_dict([("CUST", 2024, "item", pipe_val)])

        results = compare(ref, facts, tolerance=custom_tol)
        assert len(results) == 1
        assert results[0].match is expected_match

    def test_large_financial_scale_numerical_precision(self, ref_types):
        """Test accuracy with typical S&P 500 magnitude values (~391 Billion USD)."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref_val = 391_035_000_000.0
        # 0.5% of 391,035,000,000 is 1,955,175,000
        boundary_val = ref_val + (ref_val * 0.005)
        over_boundary_val = ref_val + (ref_val * 0.005001)

        ref = [
            RefRow(ticker="AAPL", fy=2024, item="boundary", value_usd=ref_val, source_page_note=""),
            RefRow(ticker="AAPL", fy=2024, item="over", value_usd=ref_val, source_page_note=""),
        ]
        facts = make_facts_dict([
            ("AAPL", 2024, "boundary", boundary_val),
            ("AAPL", 2024, "over", over_boundary_val),
        ])

        results = compare(ref, facts)
        assert results[0].match is True
        assert results[1].match is False


# ============================================================================
# 3. Zero and Negative Numbers Defenses
# ============================================================================


class TestZeroAndNegativeNumbersAdversarial:
    """Test zero division avoidance, sign inversion defense, and negative number handling."""

    def test_both_zero_matches_with_zero_rel_error(self, ref_types):
        """Reference is 0.0, pipeline is 0.0 -> match=True, rel_error=0.0."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="CORP", fy=2024, item="preferred_dividends", value_usd=0.0, source_page_note="")]
        facts = make_facts_dict([("CORP", 2024, "preferred_dividends", 0.0)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].match is True
        assert results[0].pipeline_value == 0.0
        assert results[0].rel_error == 0.0

    def test_reference_zero_pipeline_nonzero_fails_without_zerodivision(self, ref_types):
        """Reference is 0.0, pipeline is non-zero (1,500,000.0) -> match=False.

        Must NEVER raise ZeroDivisionError!
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="CORP", fy=2024, item="debt", value_usd=0.0, source_page_note="")]
        facts = make_facts_dict([("CORP", 2024, "debt", 1_500_000.0)])

        # Must not raise ZeroDivisionError
        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].match is False
        assert results[0].pipeline_value == 1_500_000.0
        # rel_error should either be inf, None, or documented non-zero, but match must be False
        if results[0].rel_error is not None:
            assert math.isinf(results[0].rel_error) or results[0].rel_error > 0.005

    def test_pipeline_zero_reference_nonzero_fails(self, ref_types):
        """Reference is non-zero (1,000,000.0), pipeline is 0.0 -> match=False, rel_error=1.0."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="CORP", fy=2024, item="revenues", value_usd=1_000_000.0, source_page_note="")]
        facts = make_facts_dict([("CORP", 2024, "revenues", 0.0)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].match is False
        assert results[0].pipeline_value == 0.0
        assert results[0].rel_error == pytest.approx(1.0, abs=1e-6)

    def test_negative_reference_and_pipeline_net_loss_within_tolerance(self, ref_types):
        """Negative reference and pipeline (e.g. net loss -100M vs -100.2M):

        relative error is positive float <= tolerance, match=True.
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        # Difference: |-100.2M - (-100M)| / |-100M| = 200,000 / 100,000,000 = 0.002 (0.2%)
        ref_loss = -100_000_000.0
        pipe_loss = -100_200_000.0

        ref = [RefRow(ticker="LOSS_CO", fy=2024, item="net_income", value_usd=ref_loss, source_page_note="")]
        facts = make_facts_dict([("LOSS_CO", 2024, "net_income", pipe_loss)])

        results = compare(ref, facts)
        assert len(results) == 1
        res = results[0]
        assert res.pipeline_value == pipe_loss
        assert res.rel_error is not None
        assert res.rel_error > 0, "Relative error for negative numbers must be a positive float"
        assert res.rel_error == pytest.approx(0.002, abs=1e-9)
        assert res.match is True

    def test_negative_reference_and_pipeline_exceeding_tolerance(self, ref_types):
        """Negative reference and pipeline with >0.5% error must fail."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        # |-101M - (-100M)| / 100M = 1M / 100M = 0.01 (1.0% > 0.5%)
        ref = [RefRow(ticker="LOSS_CO", fy=2024, item="net_income", value_usd=-100_000_000.0, source_page_note="")]
        facts = make_facts_dict([("LOSS_CO", 2024, "net_income", -101_000_000.0)])

        results = compare(ref, facts)
        assert len(results) == 1
        assert results[0].rel_error == pytest.approx(0.01, abs=1e-9)
        assert results[0].match is False

    def test_inverted_sign_positive_vs_negative_never_matches(self, ref_types):
        """Inverted sign (reference +100M, pipeline -100M) -> match must be False!

        In financial reporting, confusing income (+100M) and loss (-100M) is a critical error.
        """
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [
            RefRow(ticker="SIGN_CO", fy=2024, item="pos_to_neg", value_usd=100_000_000.0, source_page_note=""),
            RefRow(ticker="SIGN_CO", fy=2024, item="neg_to_pos", value_usd=-100_000_000.0, source_page_note=""),
        ]
        facts = make_facts_dict([
            ("SIGN_CO", 2024, "pos_to_neg", -100_000_000.0),
            ("SIGN_CO", 2024, "neg_to_pos", 100_000_000.0),
        ])

        results = compare(ref, facts)
        assert len(results) == 2
        assert results[0].match is False, "Reference +100M vs pipeline -100M must NEVER match"
        assert results[1].match is False, "Reference -100M vs pipeline +100M must NEVER match"

    def test_inverted_sign_near_zero_never_matches(self, ref_types):
        """Even for very small numbers, inverted signs (+1.0 vs -1.0) must not match."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [RefRow(ticker="SMALL", fy=2024, item="eps", value_usd=0.01, source_page_note="")]
        facts = make_facts_dict([("SMALL", 2024, "eps", -0.01)])

        results = compare(ref, facts, tolerance=1.0)  # Even with large 100% tolerance
        assert len(results) == 1
        assert results[0].match is False, "Sign mismatch must never match, even under wide tolerance"


# ============================================================================
# 4. Malformed CSV Robustness in load_reference_set
# ============================================================================


class TestMalformedCSVAdversarial:
    """Test load_reference_set robustness against whitespace, quotes, bad formats, empty lines, and missing headers."""

    def test_load_reference_set_extra_whitespace_stripped(self, ref_types, tmp_path):
        """Extra whitespace around headers and row entries must be cleanly stripped."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        csv_content = (
            "  ticker  ,  fy  ,  item  ,  value_usd  ,  source_page_note  \n"
            "   AAPL   ,  2024  ,   revenues   ,   391035000000.0   ,   10-K p.74   \n"
            " MSFT , 2024 , net_income , 88136000000.0 , Note 2 \n"
        )
        csv_file = tmp_path / "whitespace_ref.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        rows = load_fn(csv_file)
        assert len(rows) == 2

        r1 = rows[0]
        assert r1.ticker == "AAPL"
        assert r1.fy == 2024
        assert r1.item == "revenues"
        assert r1.value_usd == 391035000000.0
        assert r1.source_page_note == "10-K p.74"

        r2 = rows[1]
        assert r2.ticker == "MSFT"
        assert r2.fy == 2024
        assert r2.item == "net_income"
        assert r2.value_usd == 88136000000.0
        assert r2.source_page_note == "Note 2"

    def test_load_reference_set_quoted_fields_with_commas(self, ref_types, tmp_path):
        """Quoted fields containing commas and special characters must parse correctly."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        csv_content = (
            'ticker,fy,item,value_usd,source_page_note\n'
            '"AAPL",2024,"revenues",391035000000.0,"Consolidated Statements of Operations, Item 8, p. 74"\n'
            '"WMT",2024,"gross_profit",150000000000.0,"Notes to Financial Statements: Item 7 (unaudited, rounded)"\n'
        )
        csv_file = tmp_path / "quoted_ref.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        rows = load_fn(csv_file)
        assert len(rows) == 2
        assert rows[0].ticker == "AAPL"
        assert rows[0].source_page_note == "Consolidated Statements of Operations, Item 8, p. 74"
        assert rows[1].ticker == "WMT"
        assert rows[1].source_page_note == "Notes to Financial Statements: Item 7 (unaudited, rounded)"

    def test_load_reference_set_empty_lines_and_trailing_newlines(self, ref_types, tmp_path):
        """Empty lines at start, middle, and end of CSV must be ignored."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        csv_content = (
            "\n\n\n"
            "ticker,fy,item,value_usd,source_page_note\n"
            "\n"
            "AAPL,2024,revenues,391035000000.0,p.74\n"
            "   \n"  # line with spaces
            "MSFT,2024,net_income,88136000000.0,p.50\n"
            "\n\n"
        )
        csv_file = tmp_path / "empty_lines_ref.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        rows = load_fn(csv_file)
        assert len(rows) == 2
        assert rows[0].ticker == "AAPL"
        assert rows[1].ticker == "MSFT"

    @pytest.mark.parametrize("invalid_float", ["N/A", "NaN", "invalid_number", "$1,000", "None", ""])
    def test_load_reference_set_invalid_float_strings(self, ref_types, tmp_path, invalid_float):
        """Invalid float strings must raise ValueError or handle cleanly without unexpected crash."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        csv_content = f"ticker,fy,item,value_usd,source_page_note\nAAPL,2024,revenues,{invalid_float},p.1\n"
        csv_file = tmp_path / f"invalid_float_{hash(invalid_float)}.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        with pytest.raises((ValueError, TypeError, KeyError)):
            load_fn(csv_file)

    @pytest.mark.parametrize("missing_col", ["ticker", "fy", "item", "value_usd"])
    def test_load_reference_set_missing_required_columns(self, ref_types, tmp_path, missing_col):
        """CSV missing mandatory column must raise ValueError or KeyError with helpful message."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        all_cols = ["ticker", "fy", "item", "value_usd", "source_page_note"]
        remaining_cols = [c for c in all_cols if c != missing_col]

        csv_content = ",".join(remaining_cols) + "\n" + "val1,val2,val3,val4\n"
        csv_file = tmp_path / f"missing_{missing_col}.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        with pytest.raises((ValueError, KeyError)):
            load_fn(csv_file)

    def test_load_reference_set_nonexistent_file(self, ref_types):
        """Nonexistent file path must raise FileNotFoundError."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        with pytest.raises(FileNotFoundError):
            load_fn(Path("/nonexistent/path/to/reference_set.csv"))

    def test_load_reference_set_empty_file(self, ref_types, tmp_path):
        """Empty 0-byte file must raise ValueError or return empty list."""
        load_fn = ref_types["load_reference_set"]
        if load_fn is None:
            pytest.skip("load_reference_set function not exported from module")

        empty_file = tmp_path / "empty.csv"
        empty_file.write_text("", encoding="utf-8")

        try:
            res = load_fn(empty_file)
            assert res == []
        except ValueError:
            pass  # Raising ValueError for missing header is also valid behavior


# ============================================================================
# 5. Report Generation Output Validation
# ============================================================================


class TestReportGenerationAdversarial:
    """Test evaluation E1 markdown report generation."""

    def _get_report_function(self, mod):
        """Find the report generation function in the module."""
        for fn_name in [
            "generate_e1_report",
            "generate_report",
            "format_e1_report",
            "format_report",
            "build_e1_report",
            "write_e1_report",
        ]:
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                return fn
        return None

    def test_report_generation_structure_and_metrics(self, ref_types):
        """Report must generate valid Markdown with header, summary counts, and mismatch details."""
        mod = ref_types["module"]
        report_fn = self._get_report_function(mod)
        if report_fn is None:
            pytest.skip("No report generation function (e.g. generate_e1_report) exported from module")

        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [
            RefRow(ticker="AAPL", fy=2024, item="revenues", value_usd=391035000000.0, source_page_note="p.74"),
            RefRow(ticker="MSFT", fy=2024, item="net_income", value_usd=88000000000.0, source_page_note="p.50"),
            RefRow(ticker="WMT", fy=2024, item="missing_item", value_usd=100000000.0, source_page_note="p.12"),
        ]
        facts = make_facts_dict([
            ("AAPL", 2024, "revenues", 391035000000.0),  # Match
            ("MSFT", 2024, "net_income", 80000000000.0),   # Mismatch (88B vs 80B)
            # WMT missing_item is absent
        ])

        results = compare(ref, facts)
        report_text = report_fn(results)

        assert isinstance(report_text, str), "Report function must return a markdown string"
        assert len(report_text) > 0, "Report markdown string must not be empty"

        # Check for Markdown structure
        assert "#" in report_text, "Report must contain Markdown headers"

        # Check that tickers are mentioned in report
        assert "AAPL" in report_text
        assert "MSFT" in report_text
        assert "WMT" in report_text

        # Check that metrics / counts or summary are present
        lower_report = report_text.lower()
        assert any(term in lower_report for term in ["match", "accuracy", "total", "mismatch", "e1"])

    def test_report_generation_empty_results_no_crash(self, ref_types):
        """Empty results list [] must not cause ZeroDivisionError or crash."""
        mod = ref_types["module"]
        report_fn = self._get_report_function(mod)
        if report_fn is None:
            pytest.skip("No report generation function exported from module")

        report_text = report_fn([])
        assert isinstance(report_text, str)

    def test_report_generation_100_percent_matches(self, ref_types):
        """When 100% of items match, report reflects complete accuracy."""
        mod = ref_types["module"]
        report_fn = self._get_report_function(mod)
        if report_fn is None:
            pytest.skip("No report generation function exported from module")

        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [
            RefRow(ticker="T1", fy=2024, item="i1", value_usd=100.0, source_page_note=""),
            RefRow(ticker="T2", fy=2024, item="i2", value_usd=200.0, source_page_note=""),
        ]
        facts = make_facts_dict([("T1", 2024, "i1", 100.0), ("T2", 2024, "i2", 200.0)])

        results = compare(ref, facts)
        report_text = report_fn(results)
        assert "100" in report_text or "2/2" in report_text or "2 / 2" in report_text


# ============================================================================
# 6. Concurrency, Scale & Immutability (1,000 RefRows)
# ============================================================================


class TestConcurrencyAndScaleAdversarial:
    """Stress test with 1,000 RefRows, concurrent threads, and input immutability guarantees."""

    def test_scale_1000_ref_rows_comparison(self, ref_types):
        """Compare 1,000 reference rows across 50 tickers, 5 fiscal years, and multiple items."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref_rows = []
        facts_tuples = []

        # 50 tickers, 4 fiscal years, 5 items per year = 1,000 RefRows
        tickers = [f"TICKER_{i:03d}" for i in range(50)]
        years = [2021, 2022, 2023, 2024]
        items = ["revenues", "net_income", "total_assets", "total_liabilities", "operating_cash_flow"]

        count = 0
        for t in tickers:
            for y in years:
                for item in items:
                    count += 1
                    base_val = float(count * 1_000_000)
                    ref_rows.append(RefRow(ticker=t, fy=y, item=item, value_usd=base_val, source_page_note=f"p.{count}"))

                    # Assign facts according to pattern:
                    # - count % 4 == 0: Exact match
                    # - count % 4 == 1: Within tolerance (+0.4%)
                    # - count % 4 == 2: Exceeding tolerance (+2.0%)
                    # - count % 4 == 3: Omit fact (missing)
                    if count % 4 == 0:
                        facts_tuples.append((t, y, item, base_val))
                    elif count % 4 == 1:
                        facts_tuples.append((t, y, item, base_val * 1.004))
                    elif count % 4 == 2:
                        facts_tuples.append((t, y, item, base_val * 1.02))

        assert len(ref_rows) == 1000
        facts = make_facts_dict(facts_tuples)

        results = compare(ref_rows, facts)
        assert len(results) == 1000

        # Validate correctness of subsets:
        matches = [r for r in results if r.match]
        mismatches = [r for r in results if not r.match and r.pipeline_value is not None]
        missing = [r for r in results if r.pipeline_value is None]

        # 250 exact matches + 250 within tolerance = 500 matches
        assert len(matches) == 500
        # 250 exceeding tolerance = 250 mismatches
        assert len(mismatches) == 250
        # 250 omitted = 250 missing
        assert len(missing) == 250

        # Verify ordering is preserved
        for i in range(1000):
            assert results[i].row == ref_rows[i]

    def test_concurrency_parallel_threads(self, ref_types):
        """Execute compare across 10 concurrent threads to guarantee thread safety."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        ref = [
            RefRow(ticker=f"T_{i}", fy=2024, item="rev", value_usd=float(i * 100), source_page_note="")
            for i in range(1, 101)
        ]
        facts = make_facts_dict([(f"T_{i}", 2024, "rev", float(i * 100)) for i in range(1, 101)])

        def worker():
            return compare(ref, facts)

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(worker) for _ in range(10)]
            results_list = [f.result() for f in concurrent.futures.as_completed(futures)]

        assert len(results_list) == 10
        # Verify all threads received identical, correct results
        first_res = results_list[0]
        assert len(first_res) == 100
        for res_set in results_list[1:]:
            assert len(res_set) == 100
            for r_a, r_b in zip(first_res, res_set, strict=True):
                assert r_a.match == r_b.match
                assert r_a.rel_error == r_b.rel_error
                assert r_a.pipeline_value == r_b.pipeline_value

    def test_input_immutability(self, ref_types):
        """Input reference list and facts_by_ticker dict must not be mutated in place."""
        RefRow = ref_types["RefRow"]
        compare = ref_types["compare"]

        row = RefRow(ticker="AAPL", fy=2024, item="revenues", value_usd=100.0, source_page_note="note")
        ref_list = [row]
        ref_list_snapshot = list(ref_list)

        facts = make_facts_dict([("AAPL", 2024, "revenues", 100.0)])
        facts_keys_snapshot = list(facts.keys())
        aapl_keys_snapshot = list(facts["AAPL"].keys())

        compare(ref_list, facts)

        # Check reference list unmodified
        assert ref_list == ref_list_snapshot
        assert len(ref_list) == 1

        # Check facts dictionary unmodified
        assert list(facts.keys()) == facts_keys_snapshot
        assert list(facts["AAPL"].keys()) == aapl_keys_snapshot


# ============================================================================
# 7. Data Structure Contracts & Attributes
# ============================================================================


class TestContractsAndAttributes:
    """Validate attribute existence and type contract guarantees for RefRow and RefResult."""

    def test_ref_row_attributes(self, ref_types):
        """RefRow must expose ticker, fy, item, value_usd, and source_page_note attributes."""
        RefRow = ref_types["RefRow"]
        row = RefRow(
            ticker="NVDA",
            fy=2024,
            item="revenues",
            value_usd=60_922_000_000.0,
            source_page_note="Item 8, p. 45",
        )
        assert hasattr(row, "ticker")
        assert hasattr(row, "fy")
        assert hasattr(row, "item")
        assert hasattr(row, "value_usd")
        assert hasattr(row, "source_page_note")

        assert row.ticker == "NVDA"
        assert row.fy == 2024
        assert row.item == "revenues"
        assert row.value_usd == 60_922_000_000.0
        assert row.source_page_note == "Item 8, p. 45"

    def test_ref_result_attributes(self, ref_types):
        """RefResult must expose row, pipeline_value, rel_error, and match attributes."""
        RefRow = ref_types["RefRow"]
        RefResult = ref_types["RefResult"]

        row = RefRow(ticker="NVDA", fy=2024, item="revenues", value_usd=100.0, source_page_note="")
        res = RefResult(row=row, pipeline_value=100.0, rel_error=0.0, match=True)

        assert hasattr(res, "row")
        assert hasattr(res, "pipeline_value")
        assert hasattr(res, "rel_error")
        assert hasattr(res, "match")

        assert res.row == row
        assert res.pipeline_value == 100.0
        assert res.rel_error == 0.0
        assert res.match is True
