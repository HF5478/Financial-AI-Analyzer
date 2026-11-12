"""Tests for fact ledger and canonical value formatting.

Covers Task 5 specifications:
- test_format_usd_billions (383_285_000_000 -> "$383.3 billion")
- test_format_pct_and_pp
- test_format_negative_usd (−45_000_000 -> "−$45.0 million")
- test_format_other_units (x, score, count, days)
- test_ledger_contains_current_and_prior_year_and_yoy
- test_slice_only_section_tags
- test_ledger_ids_unique
- test_sections_definitions
- Real fixtures testing: AAPL, MSFT, WMT
- Extras handling (health scores, red flags, peers)
- Immutability guarantees
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date
import json
from pathlib import Path
import pytest

from fin_analyzer.analytics import compute_ratios
from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.edgar import align_annual_facts
from fin_analyzer.edgar.facts import FactValue
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import (
    Ledger,
    LedgerEntry,
    build_ledger,
    format_value,
)
from fin_analyzer.insight.sections import (
    SECTIONS,
    SECTIONS_BY_ID,
    Section,
    get_section,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

MINUS = "\u2212"


def _make_fact(item: str, val: float, fy: int, unit: str = "USD") -> FactValue:
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=val,
        unit=unit,
        concept=f"us-gaap:{item}",
        accession=f"0001-{str(fy)[-2:]}-0001",
        period_end=date(fy, 9, 30),
    )


# ======================================================================
# Formatting Tests
# ======================================================================


def test_format_usd_billions() -> None:
    """Requirement: 383_285_000_000 -> '$383.3 billion'."""
    assert format_value(383_285_000_000, "USD") == "$383.3 billion"
    assert format_value(1_000_000_000, "USD") == "$1.0 billion"
    assert format_value(12_400_000_000, "USD") == "$12.4 billion"


def test_format_pct_and_pp() -> None:
    """Requirement: pct and pp formatting with 1 decimal place and unicode minus."""
    # pct
    assert format_value(46.2, "pct") == "46.2%"
    assert format_value(0.0, "pct") == "0.0%"
    assert format_value(-5.1, "pct") == f"{MINUS}5.1%"
    assert format_value(-0.001, "pct") == "0.0%"

    # pp
    assert format_value(2.0, "pp") == "2.0 pp"
    assert format_value(0.0, "pp") == "0.0 pp"
    assert format_value(-1.5, "pp") == f"{MINUS}1.5 pp"
    assert format_value(-0.001, "pp") == "0.0 pp"


def test_format_negative_usd() -> None:
    """Requirement: −45_000_000 -> '−$45.0 million' (unicode minus before dollar sign)."""
    assert format_value(-45_000_000, "USD") == f"{MINUS}$45.0 million"
    assert format_value(-45_000_000_000, "USD") == f"{MINUS}$45.0 billion"
    assert format_value(-15.0, "USD") == f"{MINUS}$15.0"
    assert format_value(-12_500, "USD") == f"{MINUS}$12.5 thousand"
    assert format_value(-1_500_000_000_000, "USD") == f"{MINUS}$1.5 trillion"


def test_format_all_usd_scale_tiers() -> None:
    """Verify all USD scale tiers (trillion, billion, million, thousand, sub-thousand, zero)."""
    assert format_value(1_500_000_000_000, "USD") == "$1.5 trillion"
    assert format_value(45_000_000, "USD") == "$45.0 million"
    assert format_value(12_500, "USD") == "$12.5 thousand"
    assert format_value(500.0, "USD") == "$500.0"
    assert format_value(0.0, "USD") == "$0.0"
    assert format_value(0, "USD") == "$0.0"
    assert format_value(-0.001, "USD") == "$0.0"


def test_format_other_units() -> None:
    """Verify x, score, count, days, and fallback formatting."""
    # x (2 decimals)
    assert format_value(1.45, "x") == "1.45x"
    assert format_value(2.0, "x") == "2.00x"
    assert format_value(-1.45, "x") == f"{MINUS}1.45x"
    assert format_value(0.0, "x") == "0.00x"

    # score (2 decimals)
    assert format_value(2.61, "score") == "2.61"
    assert format_value(-1.78, "score") in ("-1.78", f"{MINUS}1.78")
    assert format_value(0.0, "score") == "0.00"

    # count (integer)
    assert format_value(9, "count") == "9"
    assert format_value(9.0, "count") == "9"
    assert format_value(0, "count") == "0"
    assert format_value(-3, "count") == f"{MINUS}3"

    # days
    assert format_value(42.1, "days") == "42.1 days"
    assert format_value(42, "days") == "42 days"
    assert format_value(0, "days") == "0 days"
    assert format_value(-5.2, "days") == f"{MINUS}5.2 days"


# ======================================================================
# Sections Definition Tests
# ======================================================================


def test_sections_definitions() -> None:
    """Requirement: 10 standard sections with proper tags and guidance."""
    expected_sections = {
        "overview": ("Executive Overview", {"overview"}),
        "profitability": ("Profitability & Margins", {"profitability"}),
        "liquidity": ("Liquidity & Working Capital", {"liquidity"}),
        "leverage": ("Solvency & Capital Structure", {"leverage", "solvency"}),
        "efficiency": ("Operating Efficiency", {"efficiency"}),
        "cash_flow": ("Cash Flow & Capital Allocation", {"cash_flow"}),
        "health_scores": ("Financial Health & Distress Scores", {"health_scores", "scores"}),
        "peers": ("Industry Peer Benchmarking", {"peers"}),
        "red_flags": ("Red Flags & Risk Signals", {"red_flags", "flags"}),
        "risks": ("Qualitative Risk Factors", {"risks", "risk_factors"}),
    }

    assert len(SECTIONS) == 10
    assert len(SECTIONS_BY_ID) == 10

    for sec_id, (expected_title, expected_tags) in expected_sections.items():
        assert sec_id in SECTIONS_BY_ID
        sec = get_section(sec_id)
        assert sec.title == expected_title
        assert sec.tags == expected_tags
        assert len(sec.guidance) > 10

    with pytest.raises(KeyError):
        get_section("non_existent_section")


# ======================================================================
# Ledger Construction & Invariants Tests
# ======================================================================


@pytest.fixture
def mock_company() -> Company:
    return Company(
        ticker="TEST",
        cik=123456,
        name="Test Corp",
        sic=7372,
        sic_description="Services-Prepackaged Software",
    )


@pytest.fixture
def mock_financials() -> tuple[dict[int, dict[str, FactValue]], dict[int, dict[str, RatioValue]]]:
    facts = {
        2023: {
            "revenue": _make_fact("revenue", 1000.0, 2023),
            "gross_profit": _make_fact("gross_profit", 400.0, 2023),
            "net_income": _make_fact("net_income", 100.0, 2023),
            "total_assets": _make_fact("total_assets", 2000.0, 2023),
            "current_assets": _make_fact("current_assets", 800.0, 2023),
            "current_liabilities": _make_fact("current_liabilities", 400.0, 2023),
            "operating_cash_flow": _make_fact("operating_cash_flow", 250.0, 2023),
            "capex": _make_fact("capex", 50.0, 2023),
        },
        2024: {
            "revenue": _make_fact("revenue", 1200.0, 2024),
            "gross_profit": _make_fact("gross_profit", 540.0, 2024),
            "net_income": _make_fact("net_income", 150.0, 2024),
            "total_assets": _make_fact("total_assets", 2400.0, 2024),
            "current_assets": _make_fact("current_assets", 960.0, 2024),
            "current_liabilities": _make_fact("current_liabilities", 400.0, 2024),
            "operating_cash_flow": _make_fact("operating_cash_flow", 300.0, 2024),
            "capex": _make_fact("capex", 60.0, 2024),
        },
    }
    ratios = {
        2023: {
            "gross_margin": RatioValue(value=40.0, unit="pct", status="ok", inputs={"gross_profit": 400.0, "revenue": 1000.0}),
            "current_ratio": RatioValue(value=2.0, unit="x", status="ok", inputs={"current_assets": 800.0, "current_liabilities": 400.0}),
            "free_cash_flow": RatioValue(value=200.0, unit="USD", status="ok", inputs={"operating_cash_flow": 250.0, "capex": 50.0}),
        },
        2024: {
            "gross_margin": RatioValue(value=45.0, unit="pct", status="ok", inputs={"gross_profit": 540.0, "revenue": 1200.0}),
            "current_ratio": RatioValue(value=2.4, unit="x", status="ok", inputs={"current_assets": 960.0, "current_liabilities": 400.0}),
            "free_cash_flow": RatioValue(value=240.0, unit="USD", status="ok", inputs={"operating_cash_flow": 300.0, "capex": 60.0}),
        },
    }
    return facts, ratios


def test_ledger_contains_current_and_prior_year_and_yoy(
    mock_company: Company,
    mock_financials: tuple[dict[int, dict[str, FactValue]], dict[int, dict[str, RatioValue]]],
) -> None:
    """Requirement: Ledger contains current year, prior year, and precomputed YoY entries."""
    facts, ratios = mock_financials
    ledger = build_ledger(mock_company, facts, ratios, fy=2024)

    entries_by_id = {e.id: e for e in ledger.entries}

    # 1. Current year fact and ratio
    assert "revenue.FY2024" in entries_by_id
    assert entries_by_id["revenue.FY2024"].value == 1200.0
    assert entries_by_id["revenue.FY2024"].display == "$1.2 thousand"

    assert "gross_margin.FY2024" in entries_by_id
    assert entries_by_id["gross_margin.FY2024"].value == 45.0
    assert entries_by_id["gross_margin.FY2024"].display == "45.0%"

    # 2. Prior year fact and ratio
    assert "revenue.FY2023" in entries_by_id
    assert entries_by_id["revenue.FY2023"].value == 1000.0

    assert "gross_margin.FY2023" in entries_by_id
    assert entries_by_id["gross_margin.FY2023"].value == 40.0

    # 3. YoY for facts
    assert "revenue.yoy_pct.FY2024" in entries_by_id
    # (1200 - 1000) / 1000 = +20.0%
    assert entries_by_id["revenue.yoy_pct.FY2024"].value == pytest.approx(20.0)
    assert entries_by_id["revenue.yoy_pct.FY2024"].display == "20.0%"

    assert "revenue.yoy_abs.FY2024" in entries_by_id
    assert entries_by_id["revenue.yoy_abs.FY2024"].value == pytest.approx(200.0)

    # 4. YoY for pct ratios (pp change and pct change)
    assert "gross_margin.yoy_pp.FY2024" in entries_by_id
    # 45.0 - 40.0 = +5.0 pp
    assert entries_by_id["gross_margin.yoy_pp.FY2024"].value == pytest.approx(5.0)
    assert entries_by_id["gross_margin.yoy_pp.FY2024"].display == "5.0 pp"

    assert "gross_margin.yoy_pct.FY2024" in entries_by_id
    # (45 - 40) / 40 = +12.5%
    assert entries_by_id["gross_margin.yoy_pct.FY2024"].value == pytest.approx(12.5)
    assert entries_by_id["gross_margin.yoy_pct.FY2024"].display == "12.5%"

    # 5. YoY for x-unit ratio
    assert "current_ratio.yoy_abs.FY2024" in entries_by_id
    # 2.4 - 2.0 = +0.40x
    assert entries_by_id["current_ratio.yoy_abs.FY2024"].value == pytest.approx(0.4)
    assert entries_by_id["current_ratio.yoy_abs.FY2024"].display == "0.40x"


def test_slice_only_section_tags(
    mock_company: Company,
    mock_financials: tuple[dict[int, dict[str, FactValue]], dict[int, dict[str, RatioValue]]],
) -> None:
    """Requirement: Slicing by tags returns only entries containing at least one matching tag."""
    facts, ratios = mock_financials
    ledger = build_ledger(mock_company, facts, ratios, fy=2024)

    # Slice profitability
    prof_slice = ledger.slice(tags={"profitability"}, fy=2024)
    assert len(prof_slice) > 0
    for e in prof_slice:
        assert "profitability" in e.tags
        assert e.period in ("FY2024", "FY2023") or "2024" in e.id or "2023" in e.id

    # Slice liquidity
    liq_slice = ledger.slice(tags={"liquidity"}, fy=2024)
    assert len(liq_slice) > 0
    for e in liq_slice:
        assert "liquidity" in e.tags

    # Slice overview
    ov_slice = ledger.slice(tags={"overview"}, fy=2024)
    assert len(ov_slice) > 0
    for e in ov_slice:
        assert "overview" in e.tags

    # Check key ratios have overview tag
    ov_ids = {e.id for e in ov_slice}
    assert "gross_margin.FY2024" in ov_ids
    assert "current_ratio.FY2024" in ov_ids
    assert "revenue.FY2024" in ov_ids


def test_ledger_ids_unique(
    mock_company: Company,
    mock_financials: tuple[dict[int, dict[str, FactValue]], dict[int, dict[str, RatioValue]]],
) -> None:
    """Requirement: STRICT ID UNIQUENESS GUARANTEE."""
    facts, ratios = mock_financials
    ledger = build_ledger(mock_company, facts, ratios, fy=2024)

    all_ids = [e.id for e in ledger.entries]
    unique_ids = set(all_ids)
    assert len(all_ids) == len(unique_ids), f"Duplicate IDs detected: {[x for x in all_ids if all_ids.count(x) > 1]}"


def test_extras_incorporation(mock_company: Company, mock_financials) -> None:
    """Test extras (health scores, red flags, peer benchmarks) incorporation into ledger."""
    facts, ratios = mock_financials
    extras = {
        "health_scores": {
            "altman_z": 2.61,
            "piotroski_f": 8,
        },
        "red_flags": {
            "receivables_divergence": {"value": 1.0, "unit": "count", "label": "Receivables Divergence Flag"},
        },
        "peers": {
            "gross_margin_percentile": 85.0,
        },
    }

    ledger = build_ledger(mock_company, facts, ratios, fy=2024, extras=extras)

    scores_slice = ledger.slice(tags={"health_scores", "scores"}, fy=2024)
    score_ids = {e.id for e in scores_slice}
    assert "altman_z.FY2024" in score_ids
    assert "piotroski_f.FY2024" in score_ids

    altman_entry = ledger.get("altman_z.FY2024")
    assert altman_entry is not None
    assert altman_entry.display == "2.61"
    assert altman_entry.unit == "score"

    piotroski_entry = ledger.get("piotroski_f.FY2024")
    assert piotroski_entry is not None
    assert piotroski_entry.display == "8"
    assert piotroski_entry.unit == "count"

    flags_slice = ledger.slice(tags={"red_flags", "flags"}, fy=2024)
    assert len(flags_slice) > 0


# ======================================================================
# Real Fixture Tests (AAPL, MSFT, WMT)
# ======================================================================


def test_ledger_with_fixture_aapl() -> None:
    """Comprehensive test using real AAPL companyfacts fixture."""
    fixture_path = FIXTURES_DIR / "AAPL_companyfacts.json"
    assert fixture_path.exists(), f"Fixture missing: {fixture_path}"

    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    facts = align_annual_facts(data)
    ratios = compute_ratios(facts)
    aapl = Company(ticker="AAPL", cik=320193, name="Apple Inc.", sic=3571, sic_description="Electronic Computers")

    ledger = build_ledger(aapl, facts, ratios, fy=2024)

    # 1. Strict ID uniqueness
    ids = [e.id for e in ledger.entries]
    assert len(ids) == len(set(ids))

    # 2. AAPL FY2024 hand-computed fact checks
    rev_2024 = ledger.get("revenue.FY2024")
    assert rev_2024 is not None
    assert rev_2024.value == 391_035_000_000.0
    assert rev_2024.display == "$391.0 billion"

    rev_2023 = ledger.get("revenue.FY2023")
    assert rev_2023 is not None
    assert rev_2023.value == 383_285_000_000.0
    assert rev_2023.display == "$383.3 billion"

    # 3. AAPL FY2024 YoY checks
    rev_yoy_pct = ledger.get("revenue.yoy_pct.FY2024")
    assert rev_yoy_pct is not None
    assert rev_yoy_pct.value == pytest.approx(2.021994, rel=1e-4)
    assert rev_yoy_pct.display == "2.0%"

    rev_yoy_abs = ledger.get("revenue.yoy_abs.FY2024")
    assert rev_yoy_abs is not None
    assert rev_yoy_abs.value == 7_750_000_000.0
    assert rev_yoy_abs.display == "$7.8 billion"

    # 4. Gross margin ratio and YoY
    gm_2024 = ledger.get("gross_margin.FY2024")
    assert gm_2024 is not None
    assert gm_2024.display == "46.2%"

    gm_yoy_pp = ledger.get("gross_margin.yoy_pp.FY2024")
    assert gm_yoy_pp is not None
    assert gm_yoy_pp.display == "2.1 pp"

    # 5. Section slicing
    for sec in SECTIONS:
        sec_slice = ledger.slice(tags=sec.tags, fy=2024)
        if sec.id in ("overview", "profitability", "liquidity", "leverage", "efficiency", "cash_flow"):
            assert len(sec_slice) > 0, f"Section '{sec.id}' should have matching entries in AAPL ledger"


def test_ledger_with_fixture_msft() -> None:
    """Comprehensive test using real MSFT companyfacts fixture."""
    fixture_path = FIXTURES_DIR / "MSFT_companyfacts.json"
    assert fixture_path.exists()

    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    facts = align_annual_facts(data)
    ratios = compute_ratios(facts)
    msft = Company(ticker="MSFT", cik=789019, name="Microsoft Corp", sic=7372, sic_description="Services-Prepackaged Software")

    ledger = build_ledger(msft, facts, ratios, fy=2024)

    # Uniqueness
    ids = [e.id for e in ledger.entries]
    assert len(ids) == len(set(ids))

    rev_2024 = ledger.get("revenue.FY2024")
    assert rev_2024 is not None
    assert rev_2024.unit == "USD"
    assert "billion" in rev_2024.display

    # Net margin ok and formatted
    nm_2024 = ledger.get("net_margin.FY2024")
    assert nm_2024 is not None
    assert "%" in nm_2024.display


def test_ledger_with_fixture_wmt() -> None:
    """Comprehensive test using real WMT companyfacts fixture."""
    fixture_path = FIXTURES_DIR / "WMT_companyfacts.json"
    assert fixture_path.exists()

    with open(fixture_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    facts = align_annual_facts(data)
    ratios = compute_ratios(facts)
    wmt = Company(ticker="WMT", cik=104169, name="Walmart Inc.", sic=5331, sic_description="Retail-Variety Stores")

    ledger = build_ledger(wmt, facts, ratios, fy=2024)

    ids = [e.id for e in ledger.entries]
    assert len(ids) == len(set(ids))

    rev_2024 = ledger.get("revenue.FY2024")
    assert rev_2024 is not None
    assert "billion" in rev_2024.display


def test_immutability() -> None:
    """Verify dataclasses are strictly frozen."""
    entry = LedgerEntry(
        id="test.FY2024",
        label="Test",
        value=10.0,
        unit="pct",
        period="FY2024",
        display="10.0%",
        source="test",
        tags=("test",),
    )
    with pytest.raises(FrozenInstanceError):
        entry.value = 20.0  # type: ignore

    ledger = Ledger(entries=[entry])
    with pytest.raises(FrozenInstanceError):
        ledger.entries = []  # type: ignore

    sec = Section(id="test", title="Test", tags={"test"}, guidance="Guidance")
    with pytest.raises(FrozenInstanceError):
        sec.title = "Modified"  # type: ignore
