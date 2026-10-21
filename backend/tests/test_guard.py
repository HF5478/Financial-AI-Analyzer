"""Tests for deterministic numeric grounding guard.

Per Section 5.2 and Task 7 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

import pytest

from fin_analyzer.insight.guard import (
    CheckedMention,
    GuardResult,
    NumberMention,
    extract_numbers,
    verify_numbers,
)
from fin_analyzer.insight.ledger import LedgerEntry


def test_extract_currency_with_scale() -> None:
    """Test extracting currency with scale: '$383.3 billion' -> 383.3e9, USD, decimals 1."""
    text = "Revenue reached $383.3 billion in the fiscal year."
    mentions = extract_numbers(text)

    # Should find $383.3 billion
    currency_mentions = [m for m in mentions if m.unit == "USD"]
    assert len(currency_mentions) == 1
    m = currency_mentions[0]
    assert m.text == "$383.3 billion"
    assert m.value == pytest.approx(383.3e9)
    assert m.unit == "USD"
    assert m.decimals == 1
    assert text[m.start : m.end] == "$383.3 billion"


def test_extract_percent_and_pp() -> None:
    """Test extracting percentages and percentage points."""
    text = "Gross margin was 12.5%, widening by 2.0 pp (or 2.0 percentage points)."
    mentions = extract_numbers(text)

    pct_mentions = [m for m in mentions if m.unit == "pct"]
    assert len(pct_mentions) == 1
    m_pct = pct_mentions[0]
    assert m_pct.text == "12.5%"
    assert m_pct.value == pytest.approx(12.5)
    assert m_pct.unit == "pct"
    assert m_pct.decimals == 1
    assert text[m_pct.start : m_pct.end] == "12.5%"

    pp_mentions = [m for m in mentions if m.unit == "pp"]
    assert len(pp_mentions) == 2
    assert pp_mentions[0].text == "2.0 pp"
    assert pp_mentions[0].value == pytest.approx(2.0)
    assert pp_mentions[0].decimals == 1

    assert pp_mentions[1].text == "2.0 percentage points"
    assert pp_mentions[1].value == pytest.approx(2.0)
    assert pp_mentions[1].decimals == 1


def test_extract_parentheses_negative() -> None:
    """Test extracting accounting parentheses negative numbers: '(45.0) million' -> -45e6."""
    text = "The firm incurred a net loss of (45.0) million during the period."
    mentions = extract_numbers(text)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.text == "(45.0) million"
    assert m.value == pytest.approx(-45.0e6)
    assert m.unit == "plain"
    assert m.decimals == 1
    assert text[m.start : m.end] == "(45.0) million"

    # Also test ($45.0) million and ($45.0 million)
    text2 = "Losses were ($45.0) million and ($45.0 million) and (45.0)."
    m2 = extract_numbers(text2)
    assert len(m2) == 3
    assert m2[0].value == pytest.approx(-45.0e6)
    assert m2[0].unit == "USD"
    assert m2[1].value == pytest.approx(-45.0e6)
    assert m2[1].unit == "USD"
    assert m2[2].value == pytest.approx(-45.0)
    assert m2[2].unit == "plain"


def test_years_and_fiscal_labels_ignored() -> None:
    """Test that years and fiscal labels are classified as ignored: 'in FY2024 and 2023'."""
    text = "in FY2024 and 2023"
    entries: list[LedgerEntry] = []
    result = verify_numbers(text, entries)

    assert len(result.mentions) == 2
    assert all(m.status == "ignored" for m in result.mentions)
    assert all(m.entry_id is None for m in result.mentions)
    # Ignored mentions do not contribute to unsupported rate
    assert result.unsupported_rate is None


def test_guard_rounding_and_scale_tolerance() -> None:
    """Test scale-aware rounding tolerance:
    - '12.5%' vs 12.46 -> verified
    - '$1.2 billion' vs 1_213_000_000 -> verified
    - '12.7%' vs 12.46 -> unverified
    """
    entries = [
        LedgerEntry(
            id="margin.FY2024",
            label="Gross Margin",
            value=12.46,
            unit="pct",
            period="FY2024",
            display="12.5%",
            source="test",
        ),
        LedgerEntry(
            id="revenue.FY2024",
            label="Revenue",
            value=1_213_000_000.0,
            unit="USD",
            period="FY2024",
            display="$1.2 billion",
            source="test",
        ),
    ]

    # 1. '12.5%' vs 12.46 -> diff 0.04 <= tolerance 0.05 -> verified
    res1 = verify_numbers("Operating margin reached 12.5%.", entries)
    pct_checked = [m for m in res1.mentions if m.mention.unit == "pct"]
    assert len(pct_checked) == 1
    assert pct_checked[0].status == "verified"
    assert pct_checked[0].entry_id == "margin.FY2024"

    # 2. '$1.2 billion' vs 1,213,000,000 -> diff 1.3e7 <= tolerance 5e7 -> verified
    res2 = verify_numbers("Revenue stood at $1.2 billion.", entries)
    usd_checked = [m for m in res2.mentions if m.mention.unit == "USD"]
    assert len(usd_checked) == 1
    assert usd_checked[0].status == "verified"
    assert usd_checked[0].entry_id == "revenue.FY2024"

    # 3. '12.7%' vs 12.46 -> diff 0.24 > tolerance 0.05 -> unverified
    res3 = verify_numbers("Operating margin reached 12.7%.", entries)
    pct_checked3 = [m for m in res3.mentions if m.mention.unit == "pct"]
    assert len(pct_checked3) == 1
    assert pct_checked3[0].status == "unverified"
    assert pct_checked3[0].entry_id is None
    assert res3.unsupported_rate == pytest.approx(1.0)


def test_guard_matches_absolute_value_of_losses() -> None:
    """Test comparing absolute values: 'a loss of $45 million' matches ledger entry with value -45e6."""
    entries = [
        LedgerEntry(
            id="net_income.FY2024",
            label="Net Income",
            value=-45_000_000.0,
            unit="USD",
            period="FY2024",
            display="−$45.0 million",
            source="test",
        )
    ]

    # Statement describes positive dollar mention with loss in context
    res1 = verify_numbers("The company reported a loss of $45 million.", entries)
    assert len(res1.mentions) == 1
    assert res1.mentions[0].status == "verified"
    assert res1.mentions[0].entry_id == "net_income.FY2024"

    # Statement with accounting parentheses
    res2 = verify_numbers("Net income was (45.0) million.", entries)
    assert len(res2.mentions) == 1
    assert res2.mentions[0].status == "verified"
    assert res2.mentions[0].entry_id == "net_income.FY2024"


def test_unit_mismatch_not_verified() -> None:
    """Test that unit mismatch prevents verification: '1.45%' vs entry 1.45 x -> unverified."""
    entries = [
        LedgerEntry(
            id="pe_ratio.FY2024",
            label="P/E Ratio",
            value=1.45,
            unit="x",
            period="FY2024",
            display="1.45x",
            source="test",
        )
    ]

    # Mention has unit 'pct', entry has unit 'x'
    res = verify_numbers("The valuation multiple was 1.45%.", entries)
    assert len(res.mentions) == 1
    assert res.mentions[0].status == "unverified"
    assert res.mentions[0].entry_id is None
    assert res.unsupported_rate == pytest.approx(1.0)


def test_unsupported_rate_none_when_no_checkable_numbers() -> None:
    """Test unsupported_rate is None when there are no checkable numbers."""
    entries = [
        LedgerEntry(
            id="revenue.FY2024",
            label="Revenue",
            value=100_000_000.0,
            unit="USD",
            period="FY2024",
            display="$100.0 million",
            source="test",
        )
    ]

    # Case 1: Pure text without numbers
    res1 = verify_numbers("The company experienced broad growth across segments.", entries)
    assert len(res1.mentions) == 0
    assert res1.unsupported_rate is None

    # Case 2: Only ignored mentions (years, fiscal labels)
    res2 = verify_numbers("In FY2024 and 2023 the company expanded.", entries)
    assert len(res2.mentions) == 2
    assert all(m.status == "ignored" for m in res2.mentions)
    assert res2.unsupported_rate is None


def test_ordinals_and_small_integers() -> None:
    """Test ordinals are ignored, and unitless integers <= 12 are verified if matching, else ignored."""
    entries = [
        LedgerEntry(
            id="piotroski_score.FY2024",
            label="Piotroski F-Score",
            value=9.0,
            unit="count",
            period="FY2024",
            display="9",
            source="test",
        )
    ]

    # Piotroski score 9 matches entry -> verified
    # '3 quarters' has 3 (unitless int <= 12 matching no entry) -> ignored
    # '1st' is an ordinal -> ignored
    text = "In the 1st quarter, Piotroski score was 9 across 3 quarters."
    result = verify_numbers(text, entries)

    by_text = {m.mention.text: m for m in result.mentions}
    assert "1st" in by_text
    assert by_text["1st"].status == "ignored"

    assert "9" in by_text
    assert by_text["9"].status == "verified"
    assert by_text["9"].entry_id == "piotroski_score.FY2024"

    assert "3" in by_text
    assert by_text["3"].status == "ignored"

    # Unsupported rate: 1 verified, 0 unverified -> 0.0
    assert result.unsupported_rate == pytest.approx(0.0)


def test_unicode_minus_sign() -> None:
    """Test negative numbers using Unicode minus sign \u2212."""
    text = "Net change was −$45.0 million and margin fell −1.5 pp."
    mentions = extract_numbers(text)

    assert len(mentions) == 2
    assert mentions[0].value == pytest.approx(-45.0e6)
    assert mentions[0].unit == "USD"
    assert mentions[1].value == pytest.approx(-1.5)
    assert mentions[1].unit == "pp"


def test_mixed_unsupported_rate_calculation() -> None:
    """Test unsupported_rate calculation: unverified / (verified + unverified)."""
    entries = [
        LedgerEntry(
            id="rev.FY2024",
            label="Revenue",
            value=100.0,
            unit="USD",
            period="FY2024",
            display="$100.0",
            source="test",
        )
    ]
    # $100 is verified; $200 is unverified; FY2024 is ignored
    text = "Revenue was $100 in FY2024, but target was $200."
    res = verify_numbers(text, entries)

    assert len(res.mentions) == 3
    # 1 verified ($100), 1 unverified ($200), 1 ignored (FY2024)
    # unsupported_rate = 1 / (1 + 1) = 0.5
    assert res.unsupported_rate == pytest.approx(0.5)
