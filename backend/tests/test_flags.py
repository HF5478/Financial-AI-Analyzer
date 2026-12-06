"""Tests for rule-based red flags and risk signals detection.

Per Section 5.1 and Task 13 of Financial AI Analyzer Design Document.
"""

from datetime import date
from typing import Any
import pytest

from fin_analyzer.analytics.flags import RedFlag, detect_flags
from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.analytics.scores import ScoreResult
from fin_analyzer.edgar.facts import FactValue
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import build_ledger


def make_fact(item: str, value: float, fy: int, unit: str = "USD") -> FactValue:
    """Helper to create a valid FactValue."""
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=value,
        unit=unit,
        concept=f"us-gaap:{item}",
        accession="0001234567-24-000001",
        period_end=date(fy, 12, 31),
    )


def make_ratio(value: float | None, unit: str = "pct", status: str = "ok") -> RatioValue:
    """Helper to create a valid RatioValue."""
    return RatioValue(
        value=value,
        unit=unit,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        inputs={},
    )


def test_red_flag_dataclass_and_to_dict():
    """Verify RedFlag dataclass properties, immutability, and to_dict serialization."""
    flag = RedFlag(
        id="receivables_outpace_revenue",
        severity="warning",
        title="Receivables Outpacing Revenue",
        description="Accounts receivable grew faster than revenue.",
        evidence_ids=["receivables.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"],
    )
    assert flag.id == "receivables_outpace_revenue"
    assert flag.severity == "warning"
    assert flag.evidence_ids == ["receivables.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"]

    d = flag.to_dict()
    assert d == {
        "id": "receivables_outpace_revenue",
        "severity": "warning",
        "title": "Receivables Outpacing Revenue",
        "description": "Accounts receivable grew faster than revenue.",
        "evidence_ids": ["receivables.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"],
    }

    # Frozen check
    with pytest.raises(Exception):
        flag.id = "new_id"  # type: ignore[misc]


# =============================================================================
# Rule 1: Receivables outpace revenue
# =============================================================================


def test_receivables_outpace_revenue_flag():
    """Trigger: Receivables YoY % > Revenue YoY % (with receivables YoY > 0)."""
    # 2023 -> 2024:
    # Receivables: 100 -> 130 (+30%)
    # Revenue: 1000 -> 1100 (+10%)
    facts = {
        2023: {
            "receivables": make_fact("receivables", 100.0, 2023),
            "revenue": make_fact("revenue", 1000.0, 2023),
        },
        2024: {
            "receivables": make_fact("receivables", 130.0, 2024),
            "revenue": make_fact("revenue", 1100.0, 2024),
        },
    }
    flags = detect_flags(facts, ratios={}, scores={}, fy=2024)
    flag_ids = [f.id for f in flags]
    assert "receivables_outpace_revenue" in flag_ids

    flag = next(f for f in flags if f.id == "receivables_outpace_revenue")
    assert flag.severity == "warning"
    assert flag.evidence_ids == ["receivables.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"]
    assert "30.0%" in flag.description
    assert "10.0%" in flag.description


def test_receivables_outpace_revenue_non_trigger():
    """Non-trigger: Receivables growing slower than revenue, or receivables shrinking."""
    # Slower growth: rec +5%, rev +10%
    facts_slower = {
        2023: {
            "receivables": make_fact("receivables", 100.0, 2023),
            "revenue": make_fact("revenue", 1000.0, 2023),
        },
        2024: {
            "receivables": make_fact("receivables", 105.0, 2024),
            "revenue": make_fact("revenue", 1100.0, 2024),
        },
    }
    flags = detect_flags(facts_slower, ratios={}, scores={}, fy=2024)
    assert "receivables_outpace_revenue" not in [f.id for f in flags]

    # Negative growth: rec -5%, rev -10% -> rec YoY > rev YoY but rec YoY <= 0
    facts_shrinking = {
        2023: {
            "receivables": make_fact("receivables", 100.0, 2023),
            "revenue": make_fact("revenue", 1000.0, 2023),
        },
        2024: {
            "receivables": make_fact("receivables", 95.0, 2024),
            "revenue": make_fact("revenue", 900.0, 2024),
        },
    }
    flags2 = detect_flags(facts_shrinking, ratios={}, scores={}, fy=2024)
    assert "receivables_outpace_revenue" not in [f.id for f in flags2]


# =============================================================================
# Rule 2: Inventory outpace revenue
# =============================================================================


def test_inventory_outpace_revenue_flag():
    """Trigger: Inventory YoY % > Revenue YoY % (with inventory YoY > 0)."""
    # Inventory: 200 -> 260 (+30%), Revenue: 1000 -> 1100 (+10%)
    facts = {
        2023: {
            "inventory": make_fact("inventory", 200.0, 2023),
            "revenue": make_fact("revenue", 1000.0, 2023),
        },
        2024: {
            "inventory": make_fact("inventory", 260.0, 2024),
            "revenue": make_fact("revenue", 1100.0, 2024),
        },
    }
    flags = detect_flags(facts, ratios={}, scores={}, fy=2024)
    assert "inventory_outpace_revenue" in [f.id for f in flags]

    flag = next(f for f in flags if f.id == "inventory_outpace_revenue")
    assert flag.severity == "warning"
    assert flag.evidence_ids == ["inventory.yoy_pct.FY2024", "revenue.yoy_pct.FY2024"]


def test_inventory_outpace_revenue_non_trigger():
    """Non-trigger: Inventory grows less than revenue, or inventory shrinks."""
    facts = {
        2023: {
            "inventory": make_fact("inventory", 200.0, 2023),
            "revenue": make_fact("revenue", 1000.0, 2023),
        },
        2024: {
            "inventory": make_fact("inventory", 210.0, 2024),
            "revenue": make_fact("revenue", 1200.0, 2024),
        },
    }
    flags = detect_flags(facts, ratios={}, scores={}, fy=2024)
    assert "inventory_outpace_revenue" not in [f.id for f in flags]


# =============================================================================
# Rule 3: Positive Net Income with Negative Operating Cash Flow
# =============================================================================


def test_ni_positive_ocf_negative_flag():
    """Trigger: Net income > 0 and Operating cash flow < 0 in year fy."""
    facts = {
        2024: {
            "net_income": make_fact("net_income", 150.0, 2024),
            "operating_cash_flow": make_fact("operating_cash_flow", -45.0, 2024),
        }
    }
    flags = detect_flags(facts, ratios={}, scores={}, fy=2024)
    assert "ni_positive_ocf_negative" in [f.id for f in flags]

    flag = next(f for f in flags if f.id == "ni_positive_ocf_negative")
    assert flag.severity == "high"
    assert flag.evidence_ids == ["net_income.FY2024", "operating_cash_flow.FY2024"]


def test_ni_positive_ocf_negative_non_trigger():
    """Non-trigger: Both positive, or both negative."""
    # Both positive
    facts_healthy = {
        2024: {
            "net_income": make_fact("net_income", 150.0, 2024),
            "operating_cash_flow": make_fact("operating_cash_flow", 200.0, 2024),
        }
    }
    flags = detect_flags(facts_healthy, ratios={}, scores={}, fy=2024)
    assert "ni_positive_ocf_negative" not in [f.id for f in flags]

    # Both negative
    facts_loss = {
        2024: {
            "net_income": make_fact("net_income", -50.0, 2024),
            "operating_cash_flow": make_fact("operating_cash_flow", -20.0, 2024),
        }
    }
    flags2 = detect_flags(facts_loss, ratios={}, scores={}, fy=2024)
    assert "ni_positive_ocf_negative" not in [f.id for f in flags2]


# =============================================================================
# Rule 4: Gross Margin Contraction
# =============================================================================


def test_gross_margin_contraction_flag():
    """Trigger: Consecutive declines in gross margin (GM_fy < GM_{fy-1} < GM_{fy-2})."""
    ratios = {
        2022: {"gross_margin": make_ratio(45.0)},
        2023: {"gross_margin": make_ratio(42.0)},
        2024: {"gross_margin": make_ratio(38.0)},
    }
    flags = detect_flags(facts={}, ratios=ratios, scores={}, fy=2024)
    assert "gross_margin_contraction" in [f.id for f in flags]

    flag = next(f for f in flags if f.id == "gross_margin_contraction")
    assert flag.severity == "warning"
    assert flag.evidence_ids == ["gross_margin.FY2024", "gross_margin.FY2023", "gross_margin.FY2022"]
    assert "45.0%" in flag.description
    assert "42.0%" in flag.description
    assert "38.0%" in flag.description


def test_gross_margin_contraction_non_trigger():
    """Non-trigger: Margin rose between year -2 and -1 or stabilized."""
    ratios_rebound = {
        2022: {"gross_margin": make_ratio(40.0)},
        2023: {"gross_margin": make_ratio(43.0)},
        2024: {"gross_margin": make_ratio(41.0)},
    }
    flags = detect_flags(facts={}, ratios=ratios_rebound, scores={}, fy=2024)
    assert "gross_margin_contraction" not in [f.id for f in flags]


# =============================================================================
# Rule 5: Interest Coverage Deteriorating
# =============================================================================


def test_interest_coverage_deteriorating_flag():
    """Trigger: Interest coverage < 1.5. Severity: 'high' if < 1.0 else 'warning'."""
    # Warning: 1.2x (< 1.5, >= 1.0)
    ratios_warning = {
        2024: {"interest_coverage": make_ratio(1.2, unit="x")},
    }
    flags_w = detect_flags(facts={}, ratios=ratios_warning, scores={}, fy=2024)
    flag_w = next(f for f in flags_w if f.id == "interest_coverage_deteriorating")
    assert flag_w.severity == "warning"
    assert flag_w.evidence_ids == ["interest_coverage.FY2024"]

    # High: 0.8x (< 1.0)
    ratios_high = {
        2024: {"interest_coverage": make_ratio(0.8, unit="x")},
    }
    flags_h = detect_flags(facts={}, ratios=ratios_high, scores={}, fy=2024)
    flag_h = next(f for f in flags_h if f.id == "interest_coverage_deteriorating")
    assert flag_h.severity == "high"


def test_interest_coverage_non_trigger():
    """Non-trigger: Interest coverage >= 1.5."""
    ratios_safe = {
        2024: {"interest_coverage": make_ratio(4.5, unit="x")},
    }
    flags = detect_flags(facts={}, ratios=ratios_safe, scores={}, fy=2024)
    assert "interest_coverage_deteriorating" not in [f.id for f in flags]


# =============================================================================
# Rule 6: Altman Distress
# =============================================================================


def test_altman_distress_flag():
    """Trigger: Altman Z″ score < 1.10 (or label == 'distress')."""
    scores = {
        "altman_z2": ScoreResult(
            name="altman_z2",
            value=0.85,
            label="distress",
            components={},
            status="ok",
        )
    }
    flags = detect_flags(facts={}, ratios={}, scores=scores, fy=2024)
    assert "altman_distress" in [f.id for f in flags]

    flag = next(f for f in flags if f.id == "altman_distress")
    assert flag.severity == "high"
    assert flag.evidence_ids == ["altman_z2.FY2024"]


def test_altman_distress_non_trigger():
    """Non-trigger: Altman Z″ in safe or grey zone (>= 1.10)."""
    scores = {
        "altman_z2": ScoreResult(
            name="altman_z2",
            value=2.85,
            label="safe",
            components={},
            status="ok",
        )
    }
    flags = detect_flags(facts={}, ratios={}, scores=scores, fy=2024)
    assert "altman_distress" not in [f.id for f in flags]


# =============================================================================
# Rule 7: Beneish Manipulation
# =============================================================================


def test_beneish_manipulation_flag():
    """Trigger: Beneish M score > -1.78 (or label == 'possible_manipulator')."""
    scores = {
        "beneish_m": ScoreResult(
            name="beneish_m",
            value=-1.45,
            label="possible_manipulator",
            components={},
            status="ok",
        )
    }
    flags = detect_flags(facts={}, ratios={}, scores=scores, fy=2024)
    assert "beneish_manipulation" in [f.id for f in flags]

    flag = next(f for f in flags if f.id == "beneish_manipulation")
    assert flag.severity == "high"
    assert flag.evidence_ids == ["beneish_m.FY2024"]


def test_beneish_manipulation_non_trigger():
    """Non-trigger: Beneish M score <= -1.78 (non_manipulator)."""
    scores = {
        "beneish_m": ScoreResult(
            name="beneish_m",
            value=-2.60,
            label="non_manipulator",
            components={},
            status="ok",
        )
    }
    flags = detect_flags(facts={}, ratios={}, scores=scores, fy=2024)
    assert "beneish_manipulation" not in [f.id for f in flags]


# =============================================================================
# Rule 8: Liabilities outpace assets
# =============================================================================


def test_liabilities_outpace_assets_flag():
    """Trigger: Total liabilities YoY % > Total assets YoY % (with liabilities YoY > 0)."""
    # Liabilities: 500 -> 650 (+30%), Assets: 1000 -> 1100 (+10%)
    facts = {
        2023: {
            "total_liabilities": make_fact("total_liabilities", 500.0, 2023),
            "total_assets": make_fact("total_assets", 1000.0, 2023),
        },
        2024: {
            "total_liabilities": make_fact("total_liabilities", 650.0, 2024),
            "total_assets": make_fact("total_assets", 1100.0, 2024),
        },
    }
    flags = detect_flags(facts, ratios={}, scores={}, fy=2024)
    assert "liabilities_outpace_assets" in [f.id for f in flags]

    flag = next(f for f in flags if f.id == "liabilities_outpace_assets")
    assert flag.severity == "warning"
    assert flag.evidence_ids == ["total_liabilities.yoy_pct.FY2024", "total_assets.yoy_pct.FY2024"]


def test_liabilities_outpace_assets_non_trigger():
    """Non-trigger: Liabilities grow slower than assets or decrease."""
    facts = {
        2023: {
            "total_liabilities": make_fact("total_liabilities", 500.0, 2023),
            "total_assets": make_fact("total_assets", 1000.0, 2023),
        },
        2024: {
            "total_liabilities": make_fact("total_liabilities", 510.0, 2024),
            "total_assets": make_fact("total_assets", 1100.0, 2024),
        },
    }
    flags = detect_flags(facts, ratios={}, scores={}, fy=2024)
    assert "liabilities_outpace_assets" not in [f.id for f in flags]


# =============================================================================
# Healthy Fixture & Safeguard Tests
# =============================================================================


def test_no_flags_on_healthy_fixture():
    """Verify healthy company fixture with strong fundamentals triggers zero red flags."""
    facts = {
        2022: {
            "revenue": make_fact("revenue", 1000.0, 2022),
            "gross_profit": make_fact("gross_profit", 400.0, 2022),
            "net_income": make_fact("net_income", 100.0, 2022),
            "operating_cash_flow": make_fact("operating_cash_flow", 150.0, 2022),
            "receivables": make_fact("receivables", 100.0, 2022),
            "inventory": make_fact("inventory", 80.0, 2022),
            "total_assets": make_fact("total_assets", 2000.0, 2022),
            "total_liabilities": make_fact("total_liabilities", 800.0, 2022),
        },
        2023: {
            "revenue": make_fact("revenue", 1100.0, 2023),
            "gross_profit": make_fact("gross_profit", 460.0, 2023),
            "net_income": make_fact("net_income", 120.0, 2023),
            "operating_cash_flow": make_fact("operating_cash_flow", 170.0, 2023),
            "receivables": make_fact("receivables", 105.0, 2023),
            "inventory": make_fact("inventory", 82.0, 2023),
            "total_assets": make_fact("total_assets", 2200.0, 2023),
            "total_liabilities": make_fact("total_liabilities", 820.0, 2023),
        },
        2024: {
            "revenue": make_fact("revenue", 1250.0, 2024),
            "gross_profit": make_fact("gross_profit", 550.0, 2024),
            "net_income": make_fact("net_income", 160.0, 2024),
            "operating_cash_flow": make_fact("operating_cash_flow", 210.0, 2024),
            "receivables": make_fact("receivables", 112.0, 2024),
            "inventory": make_fact("inventory", 85.0, 2024),
            "total_assets": make_fact("total_assets", 2500.0, 2024),
            "total_liabilities": make_fact("total_liabilities", 850.0, 2024),
        },
    }
    ratios = {
        2022: {"gross_margin": make_ratio(40.0), "interest_coverage": make_ratio(12.0, unit="x")},
        2023: {"gross_margin": make_ratio(41.8), "interest_coverage": make_ratio(14.0, unit="x")},
        2024: {"gross_margin": make_ratio(44.0), "interest_coverage": make_ratio(15.0, unit="x")},
    }
    scores = {
        "altman_z2": ScoreResult(name="altman_z2", value=4.5, label="safe", components={}, status="ok"),
        "beneish_m": ScoreResult(name="beneish_m", value=-2.9, label="non_manipulator", components={}, status="ok"),
    }

    flags = detect_flags(facts, ratios, scores, fy=2024)
    assert len(flags) == 0, f"Expected 0 flags on healthy fixture, got: {[f.id for f in flags]}"


def test_safeguards_empty_or_missing_data_no_crashes():
    """Ensure detect_flags handles completely empty or missing data safely without throwing."""
    # Completely empty inputs
    empty_flags = detect_flags(facts={}, ratios={}, scores={}, fy=2024)
    assert empty_flags == []

    # Missing status in ratios and scores
    ratios = {2024: {"gross_margin": make_ratio(None, status="missing_input")}}
    scores = {"altman_z2": ScoreResult("altman_z2", None, None, {}, status="missing_input")}
    flags = detect_flags(facts={}, ratios=ratios, scores=scores, fy=2024)
    assert flags == []


# =============================================================================
# Ledger Integration & Evidence IDs Existence Test
# =============================================================================


def test_flag_evidence_ids_exist_in_ledger():
    """Requirement: All evidence IDs cited by triggered flags exist in the canonical build_ledger entries."""
    company = Company(
        ticker="FLAG",
        cik=999999,
        name="Flagged Corp",
        sic=7372,
        sic_description="Services-Prepackaged Software",
    )
    facts = {
        2022: {
            "gross_profit": make_fact("gross_profit", 500.0, 2022),
            "revenue": make_fact("revenue", 1000.0, 2022),
        },
        2023: {
            "gross_profit": make_fact("gross_profit", 450.0, 2023),
            "revenue": make_fact("revenue", 1000.0, 2023),
            "receivables": make_fact("receivables", 100.0, 2023),
            "inventory": make_fact("inventory", 100.0, 2023),
            "total_assets": make_fact("total_assets", 2000.0, 2023),
            "total_liabilities": make_fact("total_liabilities", 800.0, 2023),
        },
        2024: {
            # Margin contraction: 50% -> 45% -> 40%
            "gross_profit": make_fact("gross_profit", 440.0, 2024),
            "revenue": make_fact("revenue", 1100.0, 2024),  # rev YoY = +10%
            # Receivables: +40% (outpace revenue)
            "receivables": make_fact("receivables", 140.0, 2024),
            # Inventory: +30% (outpace revenue)
            "inventory": make_fact("inventory", 130.0, 2024),
            # NI > 0, OCF < 0
            "net_income": make_fact("net_income", 120.0, 2024),
            "operating_cash_flow": make_fact("operating_cash_flow", -50.0, 2024),
            # Liabilities outpace assets: TL +35%, TA +5%
            "total_assets": make_fact("total_assets", 2100.0, 2024),
            "total_liabilities": make_fact("total_liabilities", 1080.0, 2024),
        },
    }
    ratios = {
        2022: {"gross_margin": make_ratio(50.0)},
        2023: {"gross_margin": make_ratio(45.0)},
        2024: {
            "gross_margin": make_ratio(40.0),
            "interest_coverage": make_ratio(0.9, unit="x"),  # Deteriorating (< 1.0)
        },
    }
    scores = {
        "altman_z2": ScoreResult("altman_z2", 0.92, "distress", {}, status="ok"),
        "beneish_m": ScoreResult("beneish_m", -1.40, "possible_manipulator", {}, status="ok"),
    }

    # Detect all flags for FY2024
    flags = detect_flags(facts, ratios, scores, fy=2024)
    assert len(flags) == 8, f"Expected all 8 flags to trigger, got {len(flags)}: {[f.id for f in flags]}"

    # Build ledger with extras
    ledger = build_ledger(company, facts, ratios, fy=2024, extras={"scores": scores, "red_flags": flags})

    # Verify every evidence_id of every triggered flag exists in the ledger!
    ledger_ids = {entry.id for entry in ledger.entries}
    for flag in flags:
        for ev_id in flag.evidence_ids:
            assert ev_id in ledger_ids, (
                f"Evidence ID '{ev_id}' from flag '{flag.id}' is missing in the ledger! "
                f"Available ledger IDs: {sorted(ledger_ids)}"
            )

    # Verify red_flags section slice contains flags
    flags_slice = ledger.slice(tags={"red_flags", "flags"}, fy=2024)
    slice_ids = {e.id for e in flags_slice}
    for flag in flags:
        expected_flag_id = f"{flag.id}.FY2024"
        assert expected_flag_id in slice_ids, f"Flag entry '{expected_flag_id}' not found in flags slice"


def test_altman_not_meaningful_does_not_fire_distress():
    facts = {2024: {}}
    scores = {
        "altman_z2": ScoreResult(
            name="altman_z2", value=-0.5, label="not_meaningful", components={}, status="ok"
        ),
    }
    flags = detect_flags(facts, {}, scores, 2024)
    assert "altman_distress" not in [f.id for f in flags]


def test_beneish_flag_high_sgi_caveat_and_screen_wording():
    scores = {
        "beneish_m": ScoreResult(
            name="beneish_m", value=-1.0, label="possible_manipulator",
            components={"SGI": 1.5}, status="ok",
        ),
    }
    flag = next(f for f in detect_flags({2024: {}}, {}, scores, 2024) if f.id == "beneish_manipulation")
    assert "screen, not a verdict" in flag.description
    assert "false-positive" in flag.description

    scores["beneish_m"] = ScoreResult(
        name="beneish_m", value=-1.0, label="possible_manipulator",
        components={"SGI": 1.05}, status="ok",
    )
    flag = next(f for f in detect_flags({2024: {}}, {}, scores, 2024) if f.id == "beneish_manipulation")
    assert "screen, not a verdict" in flag.description
    assert "false-positive" not in flag.description
