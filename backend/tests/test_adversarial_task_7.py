"""
Adversarial and boundary test suite for Task 7:
- Numeric grounding guard (fin_analyzer.insight.guard)

Focuses on:
1. Immutability & Dataclass Contract:
   - NumberMention, CheckedMention, and GuardResult frozen dataclass verification.
   - Mutation attempts raise FrozenInstanceError or AttributeError.
   - Equality, hashability, and repr properties.
2. Complex Regex & Extraction Adversarial Inputs:
   - Scale variations: K, k, thousand, thousands, M, m, million, millions, B, b, billion, billions, T, t, trillion, trillions.
   - Punctuation, spacing, and thousands separators: "$ 1.2 billion", "$1.2B", "$1.2 b", "$1,234,567,890.12".
   - Negative number representations: standard hyphen '-', unicode minus '\u2212', en-dash, em-dash, accounting parentheses "($45.0 million)", "(12.5)%".
   - Exact character span invariant: text[mention.start:mention.end] == mention.text.
   - Formatted contexts: markdown tables, bullets, quotes, citations ([E1]), URLs, footnote markers.
3. Ignored Entities vs Checkable Numbers:
   - 4-digit years: 1990 to 2100 without unit -> ignored.
   - Non-year 4-digit numbers: "$2024", "2024%", "2024x" -> checkable (not ignored).
   - Fiscal & period labels: "FY2024", "FY24", "FY 2024", "Q1"-"Q4", "10-K", "Item 1A", "Item 7" -> ignored.
   - Ordinals: "1st", "2nd", "3rd", "4th", "21st", "100th" -> ignored or skipped.
   - Unitless small integers <= 12: ignored unless matching a ledger entry (e.g. Piotroski F = 9).
   - Unitless integers > 12: unverified when not matching ledger.
4. Tolerance & Rounding Boundary Tests:
   - Half-unit rule boundary checks: diff == tolerance -> verified; diff == tolerance + eps -> unverified.
   - Decimals tracking: 0 decimals (0.5), 1 decimal (0.05), 2 decimals (0.005), scaled by magnitude.
   - Zero tolerance edge: 0.0%, $0.0, 0.0 pp, 0.00x vs 0.
5. Polarity & Losses:
   - Absolute value matching: net loss vs negative ledger entry, positive income vs negative entry.
6. Unit Compatibility Boundaries:
   - Rejection across incompatible units: pct vs USD, x vs pct, pp vs pct, USD vs score.
   - Plain numbers matching score / count / plain ledger entries.
7. Metric Calculation (unsupported_rate):
   - Zero checkable numbers -> None.
   - All verified -> 0.0, all unverified -> 1.0, mixed -> exact ratio.
8. Fuzzing, Stress & Real Fixtures:
   - Hundreds of numbers, large ledger stress, extreme scales ($999.9 trillion).
   - Real 10-K fixtures: Apple (AAPL FY2024), Microsoft (MSFT FY2024), Walmart (WMT FY2025).
"""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import pytest

# Target module under test
try:
    from fin_analyzer.insight.guard import (
        CheckedMention,
        GuardResult,
        NumberMention,
        extract_numbers,
        verify_numbers,
    )

    GUARD_IMPORT_ERROR: Exception | None = None
except ImportError as _err:
    GUARD_IMPORT_ERROR = _err
    CheckedMention = None  # type: ignore
    GuardResult = None  # type: ignore
    NumberMention = None  # type: ignore
    extract_numbers = None  # type: ignore
    verify_numbers = None  # type: ignore

from fin_analyzer.analytics.ratios import RatioValue, compute_ratios
from fin_analyzer.edgar.facts import AnnualFacts, FactValue, align_annual_facts
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import Ledger, LedgerEntry, build_ledger

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

UNICODE_MINUS = "\u2212"
EN_DASH = "\u2013"
EM_DASH = "\u2014"


@pytest.fixture(autouse=True)
def _ensure_guard_available():
    """Ensure fin_analyzer.insight.guard is available and imported; fail cleanly if missing."""
    global CheckedMention, GuardResult, NumberMention, extract_numbers, verify_numbers, GUARD_IMPORT_ERROR
    if GUARD_IMPORT_ERROR is not None:
        try:
            import importlib
            import fin_analyzer.insight.guard as g

            importlib.reload(g)
            CheckedMention = g.CheckedMention
            GuardResult = g.GuardResult
            NumberMention = g.NumberMention
            extract_numbers = g.extract_numbers
            verify_numbers = g.verify_numbers
            GUARD_IMPORT_ERROR = None
        except ImportError:
            pytest.fail(f"fin_analyzer.insight.guard not yet implemented: {GUARD_IMPORT_ERROR}")


def make_entry(
    id: str,
    val: float,
    unit: str,
    label: str = "Test Metric",
    period: str = "FY2024",
    display: str = "",
    source: str = "test",
    tags: tuple[str, ...] = ("overview",),
) -> LedgerEntry:
    """Helper to construct a LedgerEntry for test assertions."""
    return LedgerEntry(
        id=id,
        label=label,
        value=float(val),
        unit=unit,
        period=period,
        display=display or str(val),
        source=source,
        tags=tags,
    )


# ============================================================================
# Category 1: Dataclass & Immutability Contracts
# ============================================================================


class TestDataclassContracts:
    """Verifies frozen immutability, equality, hashability, and repr for all guard data structures."""

    def test_number_mention_immutability(self):
        m = NumberMention(
            text="$383.3 billion",
            start=10,
            end=24,
            value=383.3e9,
            unit="USD",
            decimals=1,
        )
        assert m.text == "$383.3 billion"
        assert m.start == 10
        assert m.end == 24
        assert m.value == 383.3e9
        assert m.unit == "USD"
        assert m.decimals == 1

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            m.value = 400.0e9  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            m.text = "$400 billion"  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            m.start = 0  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            m.end = 12  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            m.unit = "plain"  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            m.decimals = 0  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            del m.text  # type: ignore

    def test_number_mention_equality_and_hashability(self):
        m1 = NumberMention(text="46.2%", start=0, end=5, value=46.2, unit="pct", decimals=1)
        m2 = NumberMention(text="46.2%", start=0, end=5, value=46.2, unit="pct", decimals=1)
        m3 = NumberMention(text="46.2%", start=5, end=10, value=46.2, unit="pct", decimals=1)

        assert m1 == m2
        assert m1 != m3
        assert hash(m1) == hash(m2)
        # Verify usable in set and dict key
        mention_set = {m1, m2, m3}
        assert len(mention_set) == 2
        mention_dict = {m1: "first", m3: "second"}
        assert mention_dict[m2] == "first"

    def test_checked_mention_immutability(self):
        m = NumberMention(text="46.2%", start=0, end=5, value=46.2, unit="pct", decimals=1)
        cm = CheckedMention(mention=m, status="verified", entry_id="gross_margin.FY2024")

        assert cm.mention == m
        assert cm.status == "verified"
        assert cm.entry_id == "gross_margin.FY2024"

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            cm.status = "unverified"  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            cm.entry_id = None  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            cm.mention = m  # type: ignore

    def test_checked_mention_equality_and_hashability(self):
        m = NumberMention(text="46.2%", start=0, end=5, value=46.2, unit="pct", decimals=1)
        cm1 = CheckedMention(mention=m, status="verified", entry_id="gross_margin.FY2024")
        cm2 = CheckedMention(mention=m, status="verified", entry_id="gross_margin.FY2024")
        cm3 = CheckedMention(mention=m, status="unverified", entry_id=None)

        assert cm1 == cm2
        assert cm1 != cm3
        assert hash(cm1) == hash(cm2)
        assert len({cm1, cm2, cm3}) == 2

    def test_guard_result_immutability(self):
        m = NumberMention(text="46.2%", start=0, end=5, value=46.2, unit="pct", decimals=1)
        cm = CheckedMention(mention=m, status="verified", entry_id="gross_margin.FY2024")
        gr = GuardResult(mentions=[cm], unsupported_rate=0.0)

        assert len(gr.mentions) == 1
        assert gr.unsupported_rate == 0.0

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            gr.unsupported_rate = 1.0  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            gr.mentions = []  # type: ignore

    def test_guard_result_repr_and_none_rate(self):
        gr = GuardResult(mentions=[], unsupported_rate=None)
        rep = repr(gr)
        assert "GuardResult" in rep
        assert "unsupported_rate=None" in rep or "None" in rep


# ============================================================================
# Category 2: Complex Regex & Extraction Adversarial Inputs
# ============================================================================


class TestExtractNumbersAdversarial:
    """Rigorous extraction tests for regex scales, units, signs, punctuation, and spans."""

    @pytest.mark.parametrize(
        "text,expected_val,expected_unit,expected_dec",
        [
            ("$1.2 thousand", 1200.0, "USD", 1),
            ("$1.2 thousands", 1200.0, "USD", 1),
            ("$1.2K", 1200.0, "USD", 1),
            ("$1.2k", 1200.0, "USD", 1),
            ("$500 thousand", 500000.0, "USD", 0),
            ("$45.0 million", 45.0e6, "USD", 1),
            ("$45.0 millions", 45.0e6, "USD", 1),
            ("$45.0M", 45.0e6, "USD", 1),
            ("$45.0m", 45.0e6, "USD", 1),
            ("$45 million", 45.0e6, "USD", 0),
            ("$383.3 billion", 383.3e9, "USD", 1),
            ("$383.3 billions", 383.3e9, "USD", 1),
            ("$383.3B", 383.3e9, "USD", 1),
            ("$383.3b", 383.3e9, "USD", 1),
            ("$383 billion", 383.0e9, "USD", 0),
            ("$2.5 trillion", 2.5e12, "USD", 1),
            ("$2.5 trillions", 2.5e12, "USD", 1),
            ("$2.5T", 2.5e12, "USD", 1),
            ("$2.5t", 2.5e12, "USD", 1),
            ("$2 trillion", 2.0e12, "USD", 0),
        ],
    )
    def test_currency_scale_variations(
        self, text: str, expected_val: float, expected_unit: str, expected_dec: int
    ):
        mentions = extract_numbers(text)
        assert len(mentions) == 1, f"Expected 1 mention for {text!r}, got {mentions}"
        m = mentions[0]
        assert m.text == text
        assert math.isclose(m.value, expected_val, rel_tol=1e-7)
        assert m.unit == expected_unit
        assert m.decimals == expected_dec
        assert text[m.start : m.end] == m.text

    @pytest.mark.parametrize(
        "text,expected_val,expected_dec",
        [
            ("1.2 thousand", 1200.0, 1),
            ("1.2 million", 1.2e6, 1),
            ("1.2 billion", 1.2e9, 1),
            ("1.2 trillion", 1.2e12, 1),
            ("500 million", 500.0e6, 0),
        ],
    )
    def test_plain_scale_words(self, text: str, expected_val: float, expected_dec: int):
        mentions = extract_numbers(text)
        assert len(mentions) == 1
        m = mentions[0]
        assert math.isclose(m.value, expected_val, rel_tol=1e-7)
        assert m.unit == "plain"
        assert m.decimals == expected_dec
        assert text[m.start : m.end] == m.text

    @pytest.mark.parametrize(
        "text,expected_val,expected_unit,expected_dec",
        [
            ("$ 1.2 billion", 1.2e9, "USD", 1),
            ("$  1.2  billion", 1.2e9, "USD", 1),
            ("$1.2 B", 1.2e9, "USD", 1),
            ("$1.2 b", 1.2e9, "USD", 1),
            ("$ 50M", 50.0e6, "USD", 0),
        ],
    )
    def test_spacing_and_punctuation_variations(
        self, text: str, expected_val: float, expected_unit: str, expected_dec: int
    ):
        mentions = extract_numbers(text)
        assert len(mentions) == 1
        m = mentions[0]
        assert math.isclose(m.value, expected_val, rel_tol=1e-7)
        assert m.unit == expected_unit
        assert m.decimals == expected_dec
        assert text[m.start : m.end] == m.text

    @pytest.mark.parametrize(
        "text,expected_val,expected_unit,expected_dec",
        [
            ("$1,234,567,890.12", 1234567890.12, "USD", 2),
            ("$10,000,000", 10000000.0, "USD", 0),
            ("1,000%", 1000.0, "pct", 0),
            ("1,000.5 pp", 1000.5, "pp", 1),
            ("1,234.56 percentage points", 1234.56, "pp", 2),
            ("1,000,000x", 1000000.0, "x", 0),
        ],
    )
    def test_thousands_separators(
        self, text: str, expected_val: float, expected_unit: str, expected_dec: int
    ):
        mentions = extract_numbers(text)
        assert len(mentions) == 1
        m = mentions[0]
        assert math.isclose(m.value, expected_val, rel_tol=1e-7)
        assert m.unit == expected_unit
        assert m.decimals == expected_dec
        assert text[m.start : m.end] == m.text

    @pytest.mark.parametrize(
        "text,expected_val,expected_unit,expected_dec",
        [
            ("46%", 46.0, "pct", 0),
            ("46.2%", 46.2, "pct", 1),
            ("46.20%", 46.2, "pct", 2),
            ("46.205%", 46.205, "pct", 3),
            ("0.0%", 0.0, "pct", 1),
            ("0%", 0.0, "pct", 0),
            ("2.0 pp", 2.0, "pp", 1),
            ("2 pp", 2.0, "pp", 0),
            ("2.5 percentage points", 2.5, "pp", 1),
            ("0.0 pp", 0.0, "pp", 1),
            ("1.45x", 1.45, "x", 2),
            ("1.45X", 1.45, "x", 2),
            ("1.45×", 1.45, "x", 2),
            ("2x", 2.0, "x", 0),
            ("0.00x", 0.0, "x", 2),
            ("$15.0", 15.0, "USD", 1),
            ("$0.0", 0.0, "USD", 1),
            ("$0", 0.0, "USD", 0),
        ],
    )
    def test_units_and_decimals_tracking(
        self, text: str, expected_val: float, expected_unit: str, expected_dec: int
    ):
        mentions = extract_numbers(text)
        assert len(mentions) == 1
        m = mentions[0]
        assert math.isclose(m.value, expected_val, rel_tol=1e-7)
        assert m.unit == expected_unit
        assert m.decimals == expected_dec
        assert text[m.start : m.end] == m.text

    @pytest.mark.parametrize(
        "text,expected_val,expected_unit",
        [
            # Standard hyphen
            ("-$45.0 million", -45.0e6, "USD"),
            ("-45.0 million", -45.0e6, "plain"),
            ("-12.5%", -12.5, "pct"),
            ("-1.45x", -1.45, "x"),
            ("-2.0 pp", -2.0, "pp"),
            # Unicode minus U+2212
            (f"{UNICODE_MINUS}$45.0 million", -45.0e6, "USD"),
            (f"{UNICODE_MINUS}45.0 million", -45.0e6, "plain"),
            (f"{UNICODE_MINUS}12.5%", -12.5, "pct"),
            (f"{UNICODE_MINUS}1.45x", -1.45, "x"),
            (f"{UNICODE_MINUS}2.0 pp", -2.0, "pp"),
            # En-dash U+2013
            (f"{EN_DASH}$45.0 million", -45.0e6, "USD"),
            (f"{EN_DASH}12.5%", -12.5, "pct"),
            # Em-dash U+2014
            (f"{EM_DASH}$45.0 million", -45.0e6, "USD"),
            (f"{EM_DASH}12.5%", -12.5, "pct"),
            # Accounting parentheses
            ("($45.0 million)", -45.0e6, "USD"),
            ("($45.0) million", -45.0e6, "USD"),
            ("(45.0) million", -45.0e6, "plain"),
            ("($45.0M)", -45.0e6, "USD"),
            ("(12.5)%", -12.5, "pct"),
            ("(12.5%)", -12.5, "pct"),
            ("(1.45x)", -1.45, "x"),
            ("(1.45)x", -1.45, "x"),
            ("(2.0 pp)", -2.0, "pp"),
            ("(2.0) pp", -2.0, "pp"),
        ],
    )
    def test_negative_number_representations(
        self, text: str, expected_val: float, expected_unit: str
    ):
        mentions = extract_numbers(text)
        assert len(mentions) >= 1, f"Failed to extract negative number from {text!r}"
        m = mentions[0]
        assert math.isclose(m.value, expected_val, rel_tol=1e-7)
        assert m.unit == expected_unit
        assert text[m.start : m.end] == m.text

    def test_exact_character_spans_in_complex_sentences(self):
        sentence = (
            'In fiscal 2024, total net revenue reached $383.3 billion ("$383,285M"), '
            "expanding gross margin to 46.2% (an increase of 2.1 pp). Operating income "
            "fell by −$5.4 billion while debt-to-equity settled at 1.45x."
        )
        mentions = extract_numbers(sentence)
        assert len(mentions) >= 6

        for m in mentions:
            # Span invariant: slicing text by start:end must exactly yield mention.text
            assert sentence[m.start : m.end] == m.text
            # No trailing punctuation leaking into text
            assert not m.text.endswith(".")
            assert not m.text.endswith(",")
            assert not m.text.endswith(";")
            assert not m.text.endswith(")")
            assert not m.text.startswith("(") or m.text.endswith(")")

    def test_markdown_and_citations_spans(self):
        text = (
            "| Revenue | $383.3 billion | 46.2% |\n"
            "* Net margin: **15.2%**\n"
            "* Cash flow: `$112.0 billion`\n"
            "Reference citation [E1] indicates interest coverage of 14.5x."
        )
        mentions = extract_numbers(text)
        for m in mentions:
            assert text[m.start : m.end] == m.text
            assert not m.text.startswith("|")
            assert not m.text.endswith("|")
            assert not m.text.startswith("*")
            assert not m.text.endswith("*")
            assert not m.text.startswith("`")
            assert not m.text.endswith("`")
            assert not m.text.startswith("[")
            assert not m.text.endswith("]")

    def test_extraction_ordering_and_non_overlap(self):
        text = "10.0%, 20.0%, 30.0%, 40.0%, $50.0M, 60.0 pp"
        mentions = extract_numbers(text)
        assert len(mentions) == 6
        for i in range(len(mentions) - 1):
            assert mentions[i].start < mentions[i].end
            assert mentions[i].end <= mentions[i + 1].start
            assert text[mentions[i].start : mentions[i].end] == mentions[i].text


# ============================================================================
# Category 3: Ignored Entities vs Checkable Numbers
# ============================================================================


class TestIgnoredEntitiesVsCheckable:
    """Verifies that years, fiscal labels, ordinals, and small unitless counts are ignored."""

    @pytest.mark.parametrize(
        "year_str",
        ["1990", "1995", "1999", "2000", "2020", "2024", "2025", "2030", "2099", "2100"],
    )
    def test_four_digit_years_ignored_when_unitless(self, year_str: str):
        text = f"In {year_str}, the company reported annual revenue."
        result = verify_numbers(text, entries=[])
        mentions = [cm for cm in result.mentions if cm.mention.text == year_str]
        assert len(mentions) == 1
        assert mentions[0].status == "ignored"
        assert mentions[0].entry_id is None

    @pytest.mark.parametrize("year_str", ["1989", "2101", "2500"])
    def test_four_digit_numbers_outside_year_window_are_not_ignored(self, year_str: str):
        text = f"The index measured {year_str} points in aggregate."
        result = verify_numbers(text, entries=[])
        mentions = [cm for cm in result.mentions if cm.mention.text == year_str]
        assert len(mentions) == 1
        # Outside 1990-2100, unitless integer > 12 -> must be checkable (unverified if not in ledger)
        assert mentions[0].status == "unverified"

    @pytest.mark.parametrize(
        "text,val,unit",
        [
            ("$2024", 2024.0, "USD"),
            ("2024%", 2024.0, "pct"),
            ("2024x", 2024.0, "x"),
            ("2024 pp", 2024.0, "pp"),
            ("$1999", 1999.0, "USD"),
        ],
    )
    def test_four_digit_numbers_with_units_are_checkable(
        self, text: str, val: float, unit: str
    ):
        """Even if the number is in 1990-2100, if it has a unit ($2024 or 2024%), it is checkable!"""
        entry = make_entry(id=f"metric.{unit}", val=val, unit=unit)
        result = verify_numbers(f"The metric was {text}.", entries=[entry])
        matching = [cm for cm in result.mentions if math.isclose(cm.mention.value, val)]
        assert len(matching) == 1
        assert matching[0].status == "verified"
        assert matching[0].entry_id == f"metric.{unit}"

    @pytest.mark.parametrize(
        "label",
        [
            "FY2024",
            "FY24",
            "FY 2024",
            "Q1",
            "Q2",
            "Q3",
            "Q4",
            "10-K",
            "10-Q",
            "Item 1A",
            "Item 7",
            "Item 8",
        ],
    )
    def test_fiscal_and_filing_labels_ignored(self, label: str):
        text = f"Reported in {label} filing according to {label} disclosures."
        result = verify_numbers(text, entries=[])
        # Numbers embedded in fiscal labels must be ignored (or not treated as checkable numbers)
        for cm in result.mentions:
            if label in text[max(0, cm.mention.start - 5) : cm.mention.end + 5]:
                assert cm.status == "ignored"

    @pytest.mark.parametrize(
        "ordinal",
        ["1st", "2nd", "3rd", "4th", "5th", "21st", "100th"],
    )
    def test_ordinals_ignored_or_skipped(self, ordinal: str):
        text = f"The firm achieved the {ordinal} position among peers."
        result = verify_numbers(text, entries=[])
        for cm in result.mentions:
            if cm.mention.text == ordinal or ordinal.startswith(cm.mention.text):
                assert cm.status == "ignored"

    @pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])
    def test_unitless_small_integers_ignored_when_no_ledger_match(self, n: int):
        text = f"Growth occurred over {n} quarters of continuous operation."
        result = verify_numbers(text, entries=[])
        matching = [
            cm
            for cm in result.mentions
            if cm.mention.value == float(n) and cm.mention.unit == "plain"
        ]
        if matching:
            assert matching[0].status == "ignored"

    def test_unitless_small_integer_verified_when_matching_ledger_entry(self):
        """If ledger has Piotroski score = 9 (count/score/plain), text 'score of 9' MUST verify."""
        entry = make_entry(
            id="piotroski_f.FY2024",
            val=9.0,
            unit="count",
            label="Piotroski F-Score",
        )
        text = "Apple achieved a Piotroski F-score of 9 in FY2024."
        result = verify_numbers(text, entries=[entry])

        matching = [cm for cm in result.mentions if cm.mention.value == 9.0]
        assert len(matching) == 1
        assert matching[0].status == "verified"
        assert matching[0].entry_id == "piotroski_f.FY2024"

    def test_unitless_integer_greater_than_12_unverified_when_not_in_ledger(self):
        text = "The firm operated 42 distribution centers across the continent."
        result = verify_numbers(text, entries=[])
        matching = [cm for cm in result.mentions if cm.mention.value == 42.0]
        assert len(matching) == 1
        assert matching[0].status == "unverified"
        assert matching[0].entry_id is None


# ============================================================================
# Category 4: Tolerance & Rounding Boundary Tests
# ============================================================================


class TestToleranceAndRoundingBoundaries:
    """Verifies half-unit rule of last digit shown, decimals scaling, and epsilon boundaries."""

    def test_percent_zero_decimals_tolerance(self):
        # "46%" has 0 decimals -> tolerance = 0.5
        entry = make_entry("gm.FY2024", 46.2, "pct")
        result = verify_numbers("Gross margin was 46%.", [entry])
        assert len(result.mentions) == 1
        assert result.mentions[0].status == "verified"
        assert result.mentions[0].entry_id == "gm.FY2024"

        # Boundary checks: [45.5, 46.5]
        assert verify_numbers("46%", [make_entry("e", 46.5, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("46%", [make_entry("e", 45.5, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("46%", [make_entry("e", 46.501, "pct")]).mentions[0].status == "unverified"
        assert verify_numbers("46%", [make_entry("e", 45.499, "pct")]).mentions[0].status == "unverified"

    def test_percent_one_decimal_tolerance(self):
        # "12.5%" has 1 decimal -> tolerance = 0.05
        # 12.46 is within [12.45, 12.55]
        assert verify_numbers("12.5%", [make_entry("e", 12.46, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("12.5%", [make_entry("e", 12.54, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("12.5%", [make_entry("e", 12.55, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("12.5%", [make_entry("e", 12.45, "pct")]).mentions[0].status == "verified"

        # 12.7% vs 12.46 -> diff 0.24 > 0.05 -> unverified
        assert verify_numbers("12.7%", [make_entry("e", 12.46, "pct")]).mentions[0].status == "unverified"
        assert verify_numbers("12.5%", [make_entry("e", 12.551, "pct")]).mentions[0].status == "unverified"
        assert verify_numbers("12.5%", [make_entry("e", 12.449, "pct")]).mentions[0].status == "unverified"

    def test_percent_two_decimals_tolerance(self):
        # "46.20%" has 2 decimals -> tolerance = 0.005
        # Range: [46.195, 46.205]
        assert verify_numbers("46.20%", [make_entry("e", 46.204, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("46.20%", [make_entry("e", 46.196, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("46.20%", [make_entry("e", 46.206, "pct")]).mentions[0].status == "unverified"
        assert verify_numbers("46.20%", [make_entry("e", 46.194, "pct")]).mentions[0].status == "unverified"

    def test_currency_scale_multiplied_tolerance(self):
        # "$1.2 billion" -> decimals=1, scale=1e9 -> tolerance = 0.05 * 1e9 = 50,000,000
        # Range: [1.150e9, 1.250e9]
        # Spec test: 1,213,000,000 vs "$1.2 billion" -> diff 13,000,000 <= 50,000,000 -> verified!
        entry_spec = make_entry("rev", 1_213_000_000.0, "USD")
        res = verify_numbers("Revenue was $1.2 billion.", [entry_spec])
        assert res.mentions[0].status == "verified"
        assert res.mentions[0].entry_id == "rev"

        # Boundary checks
        assert verify_numbers("$1.2 billion", [make_entry("e", 1_250_000_000.0, "USD")]).mentions[0].status == "verified"
        assert verify_numbers("$1.2 billion", [make_entry("e", 1_150_000_000.0, "USD")]).mentions[0].status == "verified"
        assert verify_numbers("$1.2 billion", [make_entry("e", 1_250_000_001.0, "USD")]).mentions[0].status == "unverified"
        assert verify_numbers("$1.2 billion", [make_entry("e", 1_149_999_999.0, "USD")]).mentions[0].status == "unverified"

    def test_currency_zero_decimals_scale_tolerance(self):
        # "$1 billion" -> decimals=0, scale=1e9 -> tolerance = 0.5 * 1e9 = 500,000,000
        # Range: [500,000,000, 1,500,000,000]
        assert verify_numbers("$1 billion", [make_entry("e", 1_499_000_000.0, "USD")]).mentions[0].status == "verified"
        assert verify_numbers("$1 billion", [make_entry("e", 501_000_000.0, "USD")]).mentions[0].status == "verified"
        assert verify_numbers("$1 billion", [make_entry("e", 1_500_000_001.0, "USD")]).mentions[0].status == "unverified"

    def test_apple_real_revenue_rounding_grounding(self):
        # Apple FY2024 revenue: 383,285,000,000. Text says "$383.3 billion".
        # decimals=1, scale=1e9 -> tolerance = 50,000,000.
        # diff = |383.3e9 - 383.285e9| = 15,000,000 <= 50,000,000 -> verified!
        aapl_rev = make_entry("revenue.FY2024", 383_285_000_000.0, "USD")
        res = verify_numbers("Apple reported revenue of $383.3 billion.", [aapl_rev])
        mention = [cm for cm in res.mentions if cm.mention.unit == "USD"][0]
        assert mention.status == "verified"
        assert mention.entry_id == "revenue.FY2024"

    def test_zero_tolerance_edges(self):
        # Zero values should match zero in ledger
        assert verify_numbers("0.0%", [make_entry("e", 0.0, "pct")]).mentions[0].status == "verified"
        assert verify_numbers("$0.0", [make_entry("e", 0.0, "USD")]).mentions[0].status == "verified"
        assert verify_numbers("0.0 pp", [make_entry("e", 0.0, "pp")]).mentions[0].status == "verified"
        assert verify_numbers("0.00x", [make_entry("e", 0.0, "x")]).mentions[0].status == "verified"

        # Large non-zero should not match zero
        assert verify_numbers("$0.0", [make_entry("e", 1000.0, "USD")]).mentions[0].status == "unverified"


# ============================================================================
# Category 5: Polarity & Losses
# ============================================================================


class TestPolarityAndLosses:
    """Verifies §5.2 absolute-value matching (direction is the judge's job)."""

    def test_net_loss_negative_entry_and_positive_text(self):
        # Ledger has negative net income: -45.0 million
        loss_entry = make_entry("net_income.FY2024", -45_000_000.0, "USD", label="Net income")

        # Text mentions "net loss of $45.0 million" (extracted as positive $45.0M)
        res1 = verify_numbers("The company recorded a net loss of $45.0 million.", [loss_entry])
        m1 = [cm for cm in res1.mentions if cm.mention.unit == "USD"][0]
        assert m1.status == "verified"
        assert m1.entry_id == "net_income.FY2024"

        # Text mentions "operating loss of −$45.0 million" (extracted as negative -45.0M)
        res2 = verify_numbers(f"The loss was {UNICODE_MINUS}$45.0 million.", [loss_entry])
        m2 = [cm for cm in res2.mentions if cm.mention.unit == "USD"][0]
        assert m2.status == "verified"
        assert m2.entry_id == "net_income.FY2024"

        # Text mentions "(45.0) million"
        res3 = verify_numbers("Operating results were ($45.0 million).", [loss_entry])
        m3 = [cm for cm in res3.mentions if cm.mention.unit == "USD"][0]
        assert m3.status == "verified"
        assert m3.entry_id == "net_income.FY2024"

    def test_loss_entry_with_conflicting_text_wording_still_verified(self):
        """Even if text says 'positive income of $45.0 million' against -45M, guard verifies absolute value."""
        loss_entry = make_entry("net_income.FY2024", -45_000_000.0, "USD")
        res = verify_numbers("Generated positive income of $45.0 million.", [loss_entry])
        m = [cm for cm in res.mentions if cm.mention.unit == "USD"][0]
        assert m.status == "verified"

    def test_negative_percentage_and_pp(self):
        margin_down = make_entry("ebit_margin.FY2024", -5.1, "pct")
        res = verify_numbers("Margin was −5.1%.", [margin_down])
        assert res.mentions[0].status == "verified"

        # Comparing absolute value
        res_abs = verify_numbers("Margin contracted by 5.1%.", [margin_down])
        assert res_abs.mentions[0].status == "verified"


# ============================================================================
# Category 6: Unit Compatibility Boundaries
# ============================================================================


class TestUnitCompatibilityBoundaries:
    """Verifies that mentions and ledger entries with incompatible units never verify."""

    @pytest.mark.parametrize(
        "text,mention_unit,entry_val,entry_unit",
        [
            ("15.0%", "pct", 15.0, "USD"),
            ("15.0%", "pct", 15.0, "x"),
            ("15.0%", "pct", 15.0, "pp"),
            ("15.0 pp", "pp", 15.0, "pct"),
            ("15.0 pp", "pp", 15.0, "USD"),
            ("1.45x", "x", 1.45, "pct"),
            ("1.45x", "x", 1.45, "USD"),
            ("1.45x", "x", 1.45, "pp"),
            ("$15.0", "USD", 15.0, "pct"),
            ("$15.0", "USD", 15.0, "x"),
            ("$15.0", "USD", 15.0, "pp"),
            ("$15.0", "USD", 15.0, "score"),
            ("$15.0", "USD", 15.0, "count"),
        ],
    )
    def test_incompatible_units_never_verified(
        self, text: str, mention_unit: str, entry_val: float, entry_unit: str
    ):
        entry = make_entry(id="incompatible.entry", val=entry_val, unit=entry_unit)
        result = verify_numbers(f"Reported value was {text}.", [entry])
        checked = [cm for cm in result.mentions if cm.mention.unit == mention_unit]
        assert len(checked) == 1
        assert checked[0].status == "unverified"
        assert checked[0].entry_id is None

    def test_plain_number_matches_score_and_count(self):
        score_entry = make_entry("altman_z.FY2024", 2.61, "score")
        res1 = verify_numbers("Altman Z-score stood at 2.61.", [score_entry])
        m1 = [cm for cm in res1.mentions if math.isclose(cm.mention.value, 2.61)][0]
        assert m1.status == "verified"
        assert m1.entry_id == "altman_z.FY2024"

        count_entry = make_entry("red_flags.count", 3.0, "count")
        res2 = verify_numbers("Triggered 3 red flags.", [count_entry])
        m2 = [cm for cm in res2.mentions if cm.mention.value == 3.0][0]
        assert m2.status == "verified"
        assert m2.entry_id == "red_flags.count"


# ============================================================================
# Category 7: Metric Calculation (unsupported_rate)
# ============================================================================


class TestUnsupportedRateMetric:
    """Verifies unsupported_number_rate = unverified / (verified + unverified)."""

    def test_empty_and_no_numbers_unsupported_rate_none(self):
        assert verify_numbers("", []).unsupported_rate is None
        assert verify_numbers("   \n\t  ", []).unsupported_rate is None
        assert verify_numbers("No financial numbers are cited here.", []).unsupported_rate is None

    def test_only_ignored_entities_unsupported_rate_none(self):
        text = "In FY2024 and 2023, during Q1 across 3 quarters, Item 1A was updated."
        result = verify_numbers(text, entries=[])
        assert len(result.mentions) > 0
        assert all(cm.status == "ignored" for cm in result.mentions)
        assert result.unsupported_rate is None

    def test_all_verified_unsupported_rate_zero(self):
        e1 = make_entry("e1", 100.0e6, "USD")
        e2 = make_entry("e2", 20.0, "pct")
        text = "Revenue was $100.0 million and margin was 20.0% in 2024."
        result = verify_numbers(text, [e1, e2])
        # 2 verified, 1 ignored (2024)
        assert result.unsupported_rate == 0.0

    def test_all_unverified_unsupported_rate_one(self):
        text = "Revenue was $999.0 million and margin was 99.0% in 2024."
        result = verify_numbers(text, [])
        # 2 unverified, 1 ignored (2024)
        assert result.unsupported_rate == 1.0

    @pytest.mark.parametrize(
        "n_ver,n_unver,n_ign,expected_rate",
        [
            (1, 1, 0, 0.5),
            (1, 1, 5, 0.5),
            (1, 3, 2, 0.75),
            (3, 1, 4, 0.25),
            (2, 8, 1, 0.8),
            (9, 1, 0, 0.1),
        ],
    )
    def test_mixed_unsupported_rates(
        self, n_ver: int, n_unver: int, n_ign: int, expected_rate: float
    ):
        # Build synthetic entries for n_ver
        entries = [make_entry(f"e_{i}", float(10 + i), "pct") for i in range(n_ver)]

        # Construct text containing n_ver matching, n_unver hallucinated, and n_ign years
        ver_texts = [f"{10 + i}.0%" for i in range(n_ver)]
        unver_texts = [f"{500 + i}.0%" for i in range(n_unver)]
        ign_texts = [f"{2000 + i}" for i in range(n_ign)]

        full_text = " ".join(ver_texts + unver_texts + ign_texts)
        result = verify_numbers(full_text, entries)

        assert result.unsupported_rate is not None
        assert math.isclose(result.unsupported_rate, expected_rate, rel_tol=1e-5)


# ============================================================================
# Category 8: Fuzzing, Stress & Real Fixtures
# ============================================================================


class TestFuzzingStressAndFixtures:
    """Stress testing with extreme numbers, large ledger corpora, and real 10-K fixtures."""

    def test_extreme_magnitude_scales(self):
        text = (
            "The market reached $999.9 trillion, micro-cost $0.001 million, "
            "growth of 0.0001%, and multiple 0.001x."
        )
        mentions = extract_numbers(text)
        assert len(mentions) == 4
        assert any(math.isclose(m.value, 999.9e12) for m in mentions)

        # Spans invariant
        for m in mentions:
            assert text[m.start : m.end] == m.text

    def test_large_corpus_stress_and_performance(self):
        # 100 paragraphs with numbers and a 500-entry ledger
        entries = [
            make_entry(f"entry_{i}", float(i * 100), "USD" if i % 2 == 0 else "pct")
            for i in range(500)
        ]

        text_parts = []
        for i in range(100):
            if i % 2 == 0:
                text_parts.append(f"Section {i}: value was ${i * 100}.0 with 2024 milestone.")
            else:
                text_parts.append(f"Section {i}: margin reached {i * 100}.0% with unknown 999999.0%.")

        corpus = "\n".join(text_parts)
        result = verify_numbers(corpus, entries)

        assert len(result.mentions) >= 200
        assert result.unsupported_rate is not None
        assert 0.0 < result.unsupported_rate < 1.0

    def test_real_fixture_apple_grounding(self):
        aapl_path = FIXTURES_DIR / "AAPL_companyfacts.json"
        if not aapl_path.exists():
            pytest.skip("AAPL fixture not found")

        with open(aapl_path, encoding="utf-8") as f:
            data = json.load(f)

        facts = align_annual_facts(data)
        ratios = compute_ratios(facts)
        aapl = Company(
            ticker="AAPL",
            cik=320193,
            name="Apple Inc.",
            sic=3571,
            sic_description="Electronic Computers",
        )
        extras = {
            "scores": {
                "altman_z": 8.52,
                "piotroski_f": 7,
            }
        }
        ledger = build_ledger(aapl, facts, ratios, fy=2024, extras=extras)

        # Analyst report paragraph for AAPL FY2024
        analyst_text = (
            "In FY2024, Apple Inc. reported total revenue of $383.3 billion, "
            "delivering a robust gross margin of 46.2%. Operating cash flow stood "
            "strong, while the company scored 7 on the Piotroski scale. However, "
            "unsupported rumors claimed long-term debt skyrocketed to $999.9 billion "
            "with net margins collapsing to 1.1%."
        )

        result = verify_numbers(analyst_text, ledger.entries)

        # 1. FY2024 -> ignored
        fy_mentions = [cm for cm in result.mentions if "2024" in cm.mention.text]
        assert all(cm.status == "ignored" for cm in fy_mentions)

        # 2. $383.3 billion -> verified to revenue.FY2024
        rev_m = [cm for cm in result.mentions if "$383.3 billion" in cm.mention.text][0]
        assert rev_m.status == "verified"
        assert rev_m.entry_id == "revenue.FY2024"

        # 3. 46.2% -> verified to gross_margin.FY2024
        gm_m = [cm for cm in result.mentions if "46.2%" in cm.mention.text][0]
        assert gm_m.status == "verified"
        assert gm_m.entry_id == "gross_margin.FY2024"

        # 4. 7 -> verified to piotroski_f.FY2024
        pio_m = [cm for cm in result.mentions if cm.mention.value == 7.0][0]
        assert pio_m.status == "verified"
        assert pio_m.entry_id == "piotroski_f.FY2024"

        # 5. Hallucinated numbers -> unverified
        hallucinations = [
            cm
            for cm in result.mentions
            if cm.mention.text in ("$999.9 billion", "1.1%")
        ]
        assert len(hallucinations) == 2
        assert all(cm.status == "unverified" for cm in hallucinations)
        assert all(cm.entry_id is None for cm in hallucinations)

        # 6. Unsupported rate is strictly between 0 and 1
        assert result.unsupported_rate is not None
        assert 0.0 < result.unsupported_rate < 1.0

    def test_real_fixture_microsoft_grounding(self):
        msft_path = FIXTURES_DIR / "MSFT_companyfacts.json"
        if not msft_path.exists():
            pytest.skip("MSFT fixture not found")

        with open(msft_path, encoding="utf-8") as f:
            data = json.load(f)

        facts = align_annual_facts(data)
        ratios = compute_ratios(facts)
        msft = Company(
            ticker="MSFT",
            cik=789019,
            name="Microsoft Corp",
            sic=7372,
            sic_description="Services-Prepackaged Software",
        )
        ledger = build_ledger(msft, facts, ratios, fy=2024)

        # Get MSFT revenue and gross margin canonical displays from ledger
        rev_entry = ledger.get("revenue.FY2024")
        gm_entry = ledger.get("gross_margin.FY2024")
        assert rev_entry is not None
        assert gm_entry is not None

        text = f"Microsoft generated {rev_entry.display} with gross margin at {gm_entry.display}."
        result = verify_numbers(text, ledger.entries)

        verified = [cm for cm in result.mentions if cm.status == "verified"]
        assert len(verified) == 2
        assert result.unsupported_rate == 0.0

    def test_real_fixture_walmart_grounding(self):
        wmt_path = FIXTURES_DIR / "WMT_companyfacts.json"
        if not wmt_path.exists():
            pytest.skip("WMT fixture not found")

        with open(wmt_path, encoding="utf-8") as f:
            data = json.load(f)

        facts = align_annual_facts(data)
        ratios = compute_ratios(facts)
        wmt = Company(
            ticker="WMT",
            cik=104169,
            name="Walmart Inc.",
            sic=5331,
            sic_description="Retail-Variety Stores",
        )
        ledger = build_ledger(wmt, facts, ratios, fy=2025)

        rev_entry = ledger.get("revenue.FY2025")
        assert rev_entry is not None

        # Compare valid vs invalid number
        text = f"In FY2025, Walmart achieved revenue of {rev_entry.display}, beating hallucinated $1.0 trillion."
        result = verify_numbers(text, ledger.entries)

        assert any(cm.status == "verified" and cm.entry_id == "revenue.FY2025" for cm in result.mentions)
        assert any(cm.status == "unverified" for cm in result.mentions)
