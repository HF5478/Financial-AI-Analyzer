"""Tests for Loughran-McDonald sentiment analysis, tone engine, and tone gap red flags.

Task 18 specifications:
- test_tone_counts_case_insensitive
- test_liability_is_not_negative
- test_net_tone_none_when_no_sentiment_words
- test_tone_bounds_and_zero_division
- test_tone_gap_flag
- Additional tests: custom dictionary loading, to_dict serialization, ledger extras integration.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import pytest

from fin_analyzer.analytics.flags import detect_flags
from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.analytics.scores import ScoreResult
from fin_analyzer.analytics.sentiment import (
    FORBIDDEN_NEGATIVE_TERMS,
    LMDictionary,
    ToneResult,
    load_lm_dictionary,
    tone,
)
from fin_analyzer.edgar.facts import FactValue
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import build_ledger


def _make_fact(item: str, value: float, fy: int, unit: str = "USD") -> FactValue:
    return FactValue(
        item=item,
        fiscal_year=fy,
        value=value,
        unit=unit,
        concept=f"us-gaap:{item}",
        accession="0001234567-24-000001",
        period_end=date(fy, 12, 31),
    )


def _make_ratio(value: float | None, unit: str = "pct", status: str = "ok") -> RatioValue:
    return RatioValue(
        value=value,
        unit=unit,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        inputs={},
    )


def test_tone_counts_case_insensitive():
    """Verify Loughran-McDonald tone correctly counts positive, negative, and uncertainty words regardless of case."""
    d = load_lm_dictionary()
    # "achieve", "ACHIEVE", "Achieve" are positive
    # "loss", "LOSS", "Decline" are negative
    # "risk", "RISK", "uncertain" are uncertainty
    text = (
        "We achieve exceptional growth and ACHIEVE our goals despite loss, "
        "LOSS, and unexpected decline. We face significant risk and uncertain conditions."
    )
    res = tone(text, d)

    assert res.positive >= 3  # achieve, exceptional, growth, achieve
    assert res.negative >= 3  # loss, loss, decline
    assert res.uncertainty >= 2  # risk, uncertain
    assert res.words == 21
    assert res.net_tone is not None
    # Bounded between -1.0 and 1.0
    assert -1.0 <= res.net_tone <= 1.0
    assert res.uncertainty_share is not None
    assert 0.0 < res.uncertainty_share < 1.0


def test_liability_is_not_negative():
    """CRITICAL INVARIANT (§3 D13): Standard accounting terms are NEVER in negative set.

    'LIABILITY', 'LIABILITIES', 'TAX', 'TAXES', 'DEBT', 'EXPENSE', 'CAPITAL'
    must not contribute to negative tone count.
    """
    d = load_lm_dictionary()
    for term in ("LIABILITY", "LIABILITIES", "TAX", "TAXES", "DEBT", "EXPENSE", "CAPITAL"):
        assert term not in d.negative
        assert term.lower() not in d.negative

    # Text containing purely financial statement terms
    text = (
        "The company recorded total liabilities of $10 billion, income tax expense, "
        "long-term debt obligations, and capital expenditures."
    )
    res = tone(text, d)
    assert res.negative == 0, f"Expected 0 negative words, got {res.negative}"


def test_liability_forbidden_in_custom_dictionary():
    """Explicitly test that even if a custom dictionary passes liability/tax/debt in negative, they are filtered out."""
    custom_d = LMDictionary(
        positive=["gain"],
        negative=["liability", "liabilities", "tax", "taxes", "debt", "expense", "capital", "loss"],
        uncertainty=["risk"],
    )
    for term in FORBIDDEN_NEGATIVE_TERMS:
        assert term not in custom_d.negative
    assert "LOSS" in custom_d.negative
    assert "GAIN" in custom_d.positive


def test_net_tone_none_when_no_sentiment_words():
    """When pos + neg == 0, net_tone must be None (not 0.0 or ZeroDivisionError)."""
    d = load_lm_dictionary()
    text = "The quick brown fox jumps over the lazy dog."
    res = tone(text, d)

    assert res.positive == 0
    assert res.negative == 0
    assert res.uncertainty == 0
    assert res.words == 9
    assert res.net_tone is None
    assert res.uncertainty_share == 0.0


def test_tone_bounds_and_zero_division():
    """Verify robustness on empty strings, punctuation only, and boundary extremes."""
    d = load_lm_dictionary()

    # Empty string
    res_empty = tone("", d)
    assert res_empty.words == 0
    assert res_empty.positive == 0
    assert res_empty.negative == 0
    assert res_empty.uncertainty == 0
    assert res_empty.net_tone is None
    assert res_empty.uncertainty_share is None

    # Punctuation only
    res_punct = tone("... --- !!! ???", d)
    assert res_punct.words == 0
    assert res_punct.net_tone is None
    assert res_punct.uncertainty_share is None

    # 100% positive
    res_pos = tone("profit profit profit", d)
    assert res_pos.positive == 3
    assert res_pos.negative == 0
    assert res_pos.net_tone == 1.0

    # 100% negative
    res_neg = tone("loss loss loss", d)
    assert res_neg.positive == 0
    assert res_neg.negative == 3
    assert res_neg.net_tone == -1.0


def test_tone_gap_flag():
    """Verify tone_gap flag triggers when net_tone > 0.0 but revenue YoY % < 0 and gross margin YoY < 0."""
    fy = 2024
    # Facts with declining revenue (FY24 < FY23)
    facts = {
        2023: {
            "revenue": _make_fact("revenue", 100_000_000.0, 2023),
            "gross_profit": _make_fact("gross_profit", 50_000_000.0, 2023),
        },
        2024: {
            "revenue": _make_fact("revenue", 80_000_000.0, 2024),  # -20% YoY
            "gross_profit": _make_fact("gross_profit", 32_000_000.0, 2024),  # 40% GM vs 50% GM in 2023
        },
    }
    ratios = {
        2023: {"gross_margin": _make_ratio(50.0, "pct")},
        2024: {"gross_margin": _make_ratio(40.0, "pct")},  # Contracting GM
    }
    scores: dict[str, ScoreResult] = {}

    # Net positive tone result
    pos_tone = ToneResult(
        positive=10,
        negative=2,
        uncertainty=3,
        words=500,
        net_tone=0.67,
        uncertainty_share=0.006,
    )

    # With net positive tone and deteriorating revenue & GM -> tone_gap flag should trigger
    flags = detect_flags(facts, ratios, scores, fy, tone=pos_tone)
    tone_flags = [f for f in flags if f.id == "tone_gap"]
    assert len(tone_flags) == 1
    flag = tone_flags[0]
    assert flag.severity == "warning"
    assert "net_tone.FY2024" in flag.evidence_ids
    assert "revenue.yoy_pct.FY2024" in flag.evidence_ids

    # If tone is neutral/negative (net_tone <= 0.0), tone_gap should NOT trigger
    neg_tone = ToneResult(
        positive=2,
        negative=10,
        uncertainty=3,
        words=500,
        net_tone=-0.67,
        uncertainty_share=0.006,
    )
    flags_neg = detect_flags(facts, ratios, scores, fy, tone=neg_tone)
    assert not any(f.id == "tone_gap" for f in flags_neg)

    # If tone is None, tone_gap should NOT trigger
    flags_none = detect_flags(facts, ratios, scores, fy, tone=None)
    assert not any(f.id == "tone_gap" for f in flags_none)

    # If revenue is growing, tone_gap should NOT trigger even with positive tone
    healthy_facts = {
        2023: {
            "revenue": _make_fact("revenue", 100_000_000.0, 2023),
            "gross_profit": _make_fact("gross_profit", 50_000_000.0, 2023),
        },
        2024: {
            "revenue": _make_fact("revenue", 120_000_000.0, 2024),  # +20% YoY
            "gross_profit": _make_fact("gross_profit", 60_000_000.0, 2024),
        },
    }
    flags_rev_up = detect_flags(healthy_facts, ratios, scores, fy, tone=pos_tone)
    assert not any(f.id == "tone_gap" for f in flags_rev_up)


def test_custom_dictionary_loading(tmp_path: Path):
    """Verify loading custom LM dictionary from JSON file."""
    dict_file = tmp_path / "custom_lm.json"
    dict_file.write_text(
        json.dumps({
            "positive": ["outperform", "thrive"],
            "negative": ["crisis", "distress"],
            "uncertainty": ["speculative"],
        }),
        encoding="utf-8",
    )

    d = load_lm_dictionary(dict_file)
    assert "OUTPERFORM" in d.positive
    assert "CRISIS" in d.negative
    assert "SPECULATIVE" in d.uncertainty

    res = tone("The company will thrive despite crisis and speculative trends.", d)
    assert res.positive == 1
    assert res.negative == 1
    assert res.uncertainty == 1
    assert res.net_tone == 0.0


def test_tone_result_to_dict():
    """Verify ToneResult to_dict serialization conforms to expected schema."""
    tr = ToneResult(
        positive=5,
        negative=2,
        uncertainty=1,
        words=100,
        net_tone=0.42857,
        uncertainty_share=0.01,
    )
    d = tr.to_dict()
    assert d == {
        "positive": 5,
        "negative": 2,
        "uncertainty": 1,
        "words": 100,
        "net_tone": 0.42857,
        "uncertainty_share": 0.01,
    }


def test_ledger_tone_extras_incorporation():
    """Verify build_ledger incorporates net_tone.FY{fy} and uncertainty_share.FY{fy} from extras."""
    company = Company(ticker="TEST", cik=123, name="Test Corp", sic=7372, sic_description="Software")
    facts = {2024: {"revenue": _make_fact("revenue", 100.0, 2024)}}
    ratios: dict[int, dict[str, RatioValue]] = {2024: {}}
    tone_res = ToneResult(
        positive=10,
        negative=5,
        uncertainty=2,
        words=200,
        net_tone=0.3333,
        uncertainty_share=0.01,
    )

    ledger = build_ledger(company, facts, ratios, fy=2024, extras={"tone": tone_res})

    net_entry = ledger.get("net_tone.FY2024")
    assert net_entry is not None
    assert net_entry.display == "+0.33"
    assert net_entry.unit == "score"
    assert "sentiment" in net_entry.tags
    assert "tone" in net_entry.tags
    assert "overview" in net_entry.tags

    unc_entry = ledger.get("uncertainty_share.FY2024")
    assert unc_entry is not None
    assert unc_entry.unit == "pct"
    assert unc_entry.display == "1.0%"
    assert "sentiment" in unc_entry.tags
