"""Adversarial, boundary, stress, concurrency, and forensic red flag test suite for Task 18:
Loughran–McDonald financial tone analysis and tone red flags.

Specification Under Test (per Financial AI Analyzer Design Document §4.4, §5.1, §Task 18):
1. Data Model & Contracts:
   - ToneResult(positive: int, negative: int, uncertainty: int, words: int,
                net_tone: float | None, uncertainty_share: float | None)
   - LMDictionary:
     * Contains financial sentiment categories (positive, negative, uncertainty)
     * Excludes standard accounting and financial terms from negative sentiment
   - load_lm_dictionary(path: Path | None = None) -> LMDictionary
   - tone(text: str, d: LMDictionary) -> ToneResult
     * net_tone = (positive - negative) / (positive + negative) if (positive + negative) > 0 else None
     * uncertainty_share = uncertainty / words if words > 0 else None
   - detect_flags(facts, ratios, scores, fy: int, tone: ToneResult | None = None) -> list[RedFlag]
     * tone_gap rule: triggers when net_tone > 0 while revenue and margin fall.

2. Attack Vectors & Invariants Covered:
   - Dictionary Invariants:
     * Accounting words ("liability", "liabilities", "tax", "taxes", "debt", "capital", "expense")
       are NOT in d.negative.
     * Core finance positive words ("profitable", "growth", "strong", "gain") are present.
     * Core finance negative words ("loss", "decline", "impairment", "adverse", "default") are present.
     * Immutability / readonly stability of dictionary sets during tone calls.
   - Text Normalization & Punctuation Stripping:
     * Case insensitivity: "profitable", "PROFITABLE", "Profitable" all increment positive count.
     * Case insensitivity: "loss", "LOSS", "Loss" all increment negative count.
     * Punctuation stripping: "profitable,", "(loss)", "$gain!", "growth.", "[uncertain]".
     * Curly quotes and Unicode punctuation: "“beneficial”", "‘adverse’".
     * Pure numbers, currencies, and symbols do not increment sentiment counts.
   - Boundary Conditions:
     * Empty string "" -> words=0, positive=0, negative=0, uncertainty=0, net_tone=None, uncertainty_share=None.
     * Whitespace-only string -> words=0, positive=0, negative=0, uncertainty=0, net_tone=None, uncertainty_share=None.
     * Text with 0 sentiment words -> net_tone=None (strict ZeroDivisionError prevention).
     * All positive words -> net_tone=1.0.
     * All negative words -> net_tone=-1.0.
     * Balanced words (5 positive, 5 negative) -> net_tone=0.0.
     * Asymmetric positive/negative counts -> mathematically exact net_tone.
     * Single-word documents (1 positive -> 1.0, 1 negative -> -1.0, 1 neutral -> None).
   - Tone Red Flags (Forensic Detection):
     * tone_gap triggers when net_tone > 0 while revenue and margin fall.
     * tone_gap does NOT trigger when revenue is growing.
     * tone_gap does NOT trigger when margin is expanding.
     * tone_gap does NOT trigger when net_tone <= 0.
     * None/missing tone parameter does not raise exceptions.
     * Corrupted or empty tone object handled safely without crash.
   - Concurrency & Extreme Stress:
     * 20,000-word synthetic 10-K document sentiment analysis stress test (< 2.0s).
     * 10 concurrent threads running tone() simultaneously with 0 race conditions.
   - Data Model Immutability & Defensive Fuzzing:
     * ToneResult immutability (frozen dataclass / immutable).
     * Pathological inputs: 10,000-char unbroken token, emojis, raw HTML tags, null bytes.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import FrozenInstanceError, is_dataclass
from datetime import date
import importlib
import math
from pathlib import Path
import sys
from typing import Any, Callable, Sequence
import pytest

from fin_analyzer.analytics.flags import RedFlag, detect_flags
from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.analytics.scores import ScoreResult
from fin_analyzer.edgar.facts import FactValue


# ============================================================================
# Dynamic Resolution of Task 18 Symbols
# ============================================================================

def resolve_task18_symbol(symbol_name: str) -> Any:
    """Resolve a Task 18 symbol from sentiment or analytics packages."""
    candidate_modules = (
        "fin_analyzer.analytics.sentiment",
        "fin_analyzer.analytics",
        "fin_analyzer",
    )
    for mod_name in candidate_modules:
        try:
            mod = importlib.import_module(mod_name)
            if hasattr(mod, symbol_name):
                return getattr(mod, symbol_name)
        except ImportError:
            pass
    return None


def get_required_tone_result_class() -> type[Any]:
    """Retrieve ToneResult dataclass or fail test with clear diagnostic."""
    cls = resolve_task18_symbol("ToneResult")
    if cls is None or not (is_dataclass(cls) or isinstance(cls, type)):
        pytest.fail(
            "Task 18 requirement unmet: 'ToneResult' class/dataclass is not defined in "
            "fin_analyzer.analytics.sentiment (or fin_analyzer.analytics)."
        )
    return cls


def get_required_lm_dictionary_class() -> type[Any]:
    """Retrieve LMDictionary class or fail test with clear diagnostic."""
    cls = resolve_task18_symbol("LMDictionary")
    if cls is None or not isinstance(cls, type):
        pytest.fail(
            "Task 18 requirement unmet: 'LMDictionary' class is not defined in "
            "fin_analyzer.analytics.sentiment (or fin_analyzer.analytics)."
        )
    return cls


def get_required_load_lm_dictionary_fn() -> Callable:
    """Retrieve load_lm_dictionary function or fail test with clear diagnostic."""
    fn = resolve_task18_symbol("load_lm_dictionary")
    if fn is None or not callable(fn):
        pytest.fail(
            "Task 18 requirement unmet: 'load_lm_dictionary' function is not defined in "
            "fin_analyzer.analytics.sentiment (or fin_analyzer.analytics)."
        )
    return fn


def get_required_tone_fn() -> Callable:
    """Retrieve tone function or fail test with clear diagnostic."""
    fn = resolve_task18_symbol("tone")
    if fn is None or not callable(fn):
        pytest.fail(
            "Task 18 requirement unmet: 'tone' function is not defined in "
            "fin_analyzer.analytics.sentiment (or fin_analyzer.analytics)."
        )
    return fn


def get_active_dictionary() -> Any:
    """Obtain a valid LMDictionary instance using load_lm_dictionary or constructor."""
    load_fn = get_required_load_lm_dictionary_fn()
    try:
        # 1. Attempt calling without arguments (default embedded/resource dictionary)
        return load_fn()
    except (TypeError, ValueError, FileNotFoundError):
        pass

    # 2. Check for dictionary CSV/data files in resources
    resources_dir = Path(__file__).resolve().parent.parent / "resources"
    candidate_paths = [
        resources_dir / "lm_dictionary.csv",
        resources_dir / "Loughran-McDonald_MasterDictionary_1993-2024.csv",
        resources_dir / "lm_master_dictionary.csv",
    ]
    for p in candidate_paths:
        if p.is_file():
            try:
                return load_fn(p)
            except Exception:
                pass

    # 3. Fallback: Instantiate LMDictionary directly with standard finance word lists
    dict_cls = get_required_lm_dictionary_class()
    pos = {
        "profitable", "profit", "gain", "gains", "growth", "strong", "improved",
        "beneficial", "exceeded", "favorable", "optimistic", "success", "successful"
    }
    neg = {
        "loss", "losses", "decline", "declined", "impairment", "adverse", "default",
        "deteriorate", "deterioration", "failure", "restructuring", "penalties"
    }
    unc = {
        "uncertain", "uncertainty", "uncertainties", "approximate", "contingency",
        "fluctuate", "fluctuations", "risk", "risks", "variability"
    }
    try:
        return dict_cls(positive=pos, negative=neg, uncertainty=unc)
    except TypeError:
        try:
            return dict_cls(pos, neg, unc)
        except Exception as err:
            pytest.fail(f"Could not initialize LMDictionary instance: {err}")


# ============================================================================
# Helpers for Fact and Ratio Generation
# ============================================================================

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


# ============================================================================
# 1. Dictionary Invariants (Finance Specifics)
# ============================================================================

class TestLMDictionaryInvariants:
    """Adversarial validation of Loughran-McDonald finance dictionary properties."""

    def test_liability_and_accounting_terms_are_not_negative(self):
        """CRITICAL: Assert that ordinary accounting terms are NOT classified as negative.
        
        General sentiment engines (e.g. VADER, TextBlob) erroneously classify 'liability',
        'tax', and 'expense' as negative words. Loughran-McDonald explicitly removes them.
        """
        d = get_active_dictionary()
        neg_words = getattr(d, "negative", None)
        if neg_words is None and isinstance(d, dict):
            neg_words = d.get("negative")

        assert neg_words is not None, "LMDictionary must expose a 'negative' collection"
        neg_lower = {str(w).lower() for w in neg_words}

        forbidden_negative_accounting_terms = [
            "liability",
            "liabilities",
            "tax",
            "taxes",
            "debt",
            "capital",
            "expense",
            "expenses",
            "cost",
            "costs",
            "depreciation",
            "interest",
            "payable",
            "board",
        ]

        for term in forbidden_negative_accounting_terms:
            assert term not in neg_lower, (
                f"Loughran-McDonald invariant violation: '{term}' is an ordinary "
                f"accounting term and MUST NOT be in d.negative."
            )

    def test_core_financial_sentiment_words_present(self):
        """Assert core financial positive, negative, and uncertainty terms exist in dictionary."""
        d = get_active_dictionary()
        pos_words = {str(w).lower() for w in getattr(d, "positive", [])}
        neg_words = {str(w).lower() for w in getattr(d, "negative", [])}
        unc_words = {str(w).lower() for w in getattr(d, "uncertainty", [])}

        expected_positives = ["profitable", "gain", "growth", "strong"]
        for p in expected_positives:
            assert p in pos_words, f"Expected positive word '{p}' missing from d.positive"

        expected_negatives = ["loss", "losses", "decline", "impairment", "adverse"]
        for n in expected_negatives:
            assert n in neg_words, f"Expected negative word '{n}' missing from d.negative"

        expected_uncertainties = ["uncertain", "uncertainty", "approximate", "risk"]
        for u in expected_uncertainties:
            assert u in unc_words, f"Expected uncertainty word '{u}' missing from d.uncertainty"

    def test_dictionary_is_not_mutated_by_tone_function(self):
        """Ensure repeated calls to tone() do not alter underlying dictionary word sets."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        pos_before = set(getattr(d, "positive", []))
        neg_before = set(getattr(d, "negative", []))
        unc_before = set(getattr(d, "uncertainty", []))

        # Run tone analysis on diverse adversarial sentences
        tone_fn("The profitable growth was offset by unexpected decline and risk.", d)
        tone_fn("loss loss loss profitable gain tax liability debt", d)

        pos_after = set(getattr(d, "positive", []))
        neg_after = set(getattr(d, "negative", []))
        unc_after = set(getattr(d, "uncertainty", []))

        assert pos_before == pos_after, "d.positive was mutated during tone analysis"
        assert neg_before == neg_after, "d.negative was mutated during tone analysis"
        assert unc_before == unc_after, "d.uncertainty was mutated during tone analysis"


# ============================================================================
# 2. Text Normalization, Case Insensitivity & Punctuation Stripping
# ============================================================================

class TestToneTextNormalization:
    """Adversarial tests for casing, punctuation stripping, numbers, and symbols."""

    def test_case_insensitivity(self):
        """'profitable', 'PROFITABLE', and 'Profitable' all increment positive count."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        cases = ["profitable", "PROFITABLE", "Profitable", "pRoFiTaBlE"]
        for word in cases:
            res = tone_fn(f"The company delivered {word} results.", d)
            assert res.positive == 1, f"Expected positive=1 for casing '{word}', got {res.positive}"
            assert res.negative == 0
            assert res.net_tone == 1.0

        loss_cases = ["loss", "LOSS", "Loss", "LoSs"]
        for word in loss_cases:
            res = tone_fn(f"The division suffered a {word}.", d)
            assert res.negative == 1, f"Expected negative=1 for casing '{word}', got {res.negative}"
            assert res.positive == 0
            assert res.net_tone == -1.0

    def test_punctuation_stripping(self):
        """Verify punctuation stripping for tokens like 'profitable,', '(loss)', '$gain!'."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        text = "Operating results were profitable, but the subsidiary recognized a (loss), and we project a $gain!"
        res = tone_fn(text, d)

        assert res.positive >= 2, f"Expected >= 2 positive ('profitable', 'gain'), got {res.positive}"
        assert res.negative >= 1, f"Expected >= 1 negative ('loss'), got {res.negative}"

    def test_complex_and_curly_punctuation_stripping(self):
        """Verify curly quotes, brackets, em-dashes, and ellipses do not corrupt word matching."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        text = (
            "Management observed “beneficial” trends [uncertain]—despite ‘adverse’ events... "
            "Overall growth; remained strong!"
        )
        res = tone_fn(text, d)

        # Expected positive: 'beneficial', 'growth', 'strong'
        # Expected negative: 'adverse'
        # Expected uncertainty: 'uncertain'
        assert res.positive >= 2, f"Failed to match positive tokens in quoted text: {res.positive}"
        assert res.negative >= 1, f"Failed to match 'adverse' in curly quotes: {res.negative}"
        assert res.uncertainty >= 1, f"Failed to match '[uncertain]' in square brackets: {res.uncertainty}"

    def test_pure_numbers_currencies_and_symbols_do_not_increment_sentiment(self):
        """Pure numbers, currencies, and symbols MUST NOT increment sentiment counts."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        noisy_financial_table = (
            "$100,000,000 $383,285.50 €50,000 £12,000 ¥1,500,000 15.5% +2.3% -4.1% "
            "#1 @corp &company = 100 2024 2023 10-K Item 7: 99.99 0.00"
        )
        res = tone_fn(noisy_financial_table, d)

        assert res.positive == 0, f"Numbers/currencies erroneously counted as positive: {res.positive}"
        assert res.negative == 0, f"Numbers/currencies erroneously counted as negative: {res.negative}"
        assert res.uncertainty == 0, f"Numbers/currencies erroneously counted as uncertainty: {res.uncertainty}"
        assert res.net_tone is None, "net_tone must be None when positive and negative counts are 0"


# ============================================================================
# 3. Boundary Conditions & Mathematical Invariants
# ============================================================================

class TestToneBoundaryConditions:
    """Strict validation of boundary inputs, zero counts, and net tone mathematical rules."""

    def test_empty_string(self):
        """Empty string '' -> words=0, positive=0, negative=0, net_tone=None, uncertainty_share=None."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        res = tone_fn("", d)
        assert res.words == 0, f"Expected words=0, got {res.words}"
        assert res.positive == 0, f"Expected positive=0, got {res.positive}"
        assert res.negative == 0, f"Expected negative=0, got {res.negative}"
        assert res.uncertainty == 0, f"Expected uncertainty=0, got {res.uncertainty}"
        assert res.net_tone is None, f"Expected net_tone=None for empty text, got {res.net_tone}"
        assert res.uncertainty_share is None, (
            f"Expected uncertainty_share=None for empty text, got {res.uncertainty_share}"
        )

    def test_whitespace_only_string(self):
        """Whitespace only -> words=0, positive=0, negative=0, net_tone=None, uncertainty_share=None."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        res = tone_fn("   \n\t\r\n   ", d)
        assert res.words == 0
        assert res.positive == 0
        assert res.negative == 0
        assert res.net_tone is None
        assert res.uncertainty_share is None

    def test_zero_sentiment_words_no_zero_division_error(self):
        """Text with 0 sentiment words -> net_tone=None without ZeroDivisionError."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        neutral_text = (
            "The annual meeting of shareholders was convened at 9:00 AM on Tuesday "
            "in the corporate auditorium with standard proxy procedures."
        )
        res = tone_fn(neutral_text, d)

        assert res.words > 0, "Word count should reflect total non-empty tokens"
        assert res.positive == 0
        assert res.negative == 0
        assert res.net_tone is None, "net_tone must be None when (pos + neg) == 0 to prevent div/0"

    def test_all_positive_net_tone_is_one(self):
        """All positive sentiment words -> net_tone=1.0."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        all_pos_text = "profitable gain growth strong beneficial"
        res = tone_fn(all_pos_text, d)

        assert res.positive >= 4
        assert res.negative == 0
        assert res.net_tone == pytest.approx(1.0, abs=1e-6)

    def test_all_negative_net_tone_is_negative_one(self):
        """All negative sentiment words -> net_tone=-1.0."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        all_neg_text = "loss decline impairment adverse default"
        res = tone_fn(all_neg_text, d)

        assert res.positive == 0
        assert res.negative >= 4
        assert res.net_tone == pytest.approx(-1.0, abs=1e-6)

    def test_balanced_positive_and_negative_net_tone_is_zero(self):
        """Balanced words (5 positive, 5 negative) -> net_tone=0.0."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        # Exactly 5 positive, 5 negative
        balanced_text = (
            "profitable gain growth strong beneficial "
            "loss decline impairment adverse default"
        )
        res = tone_fn(balanced_text, d)

        assert res.positive == 5
        assert res.negative == 5
        assert res.net_tone == pytest.approx(0.0, abs=1e-6)

    def test_asymmetric_sentiment_calculation(self):
        """Verify mathematical formula net_tone = (pos - neg) / (pos + neg)."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        # 3 positive ('growth', 'profitable', 'strong') and 1 negative ('loss')
        # net_tone = (3 - 1) / (3 + 1) = 2 / 4 = 0.5
        text_pos_dominant = "We delivered growth and profitable performance with strong execution despite one loss."
        res_pos = tone_fn(text_pos_dominant, d)
        assert res_pos.positive == 3
        assert res_pos.negative == 1
        assert res_pos.net_tone == pytest.approx(0.5, abs=1e-6)

        # 1 positive ('growth') and 3 negative ('loss', 'decline', 'impairment')
        # net_tone = (1 - 3) / (1 + 3) = -2 / 4 = -0.5
        text_neg_dominant = "Modest growth was overtaken by severe loss, decline, and impairment."
        res_neg = tone_fn(text_neg_dominant, d)
        assert res_neg.positive == 1
        assert res_neg.negative == 3
        assert res_neg.net_tone == pytest.approx(-0.5, abs=1e-6)

    def test_uncertainty_share_calculation(self):
        """Verify uncertainty_share = uncertainty / words."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        # 10 words total, 2 uncertainty words ('uncertain', 'risk')
        text = "This uncertain outlook carries significant risk for the entire company."
        res = tone_fn(text, d)
        assert res.uncertainty == 2
        assert res.words == 10
        assert res.uncertainty_share == pytest.approx(2 / 10, abs=1e-4)


# ============================================================================
# 4. Tone Red Flags (Forensic Detection & Divergence)
# ============================================================================

class TestToneRedFlags:
    """Forensic red flag tests for management tone vs fundamental performance divergence."""

    def _build_base_environment(self, fy: int = 2024):
        """Construct base AnnualFacts and ratios."""
        facts: dict[int, dict[str, FactValue]] = {
            fy - 1: {
                "revenue": make_fact("revenue", 100_000_000, fy - 1),
                "gross_profit": make_fact("gross_profit", 40_000_000, fy - 1),
                "total_assets": make_fact("total_assets", 200_000_000, fy - 1),
                "total_liabilities": make_fact("total_liabilities", 100_000_000, fy - 1),
                "operating_income": make_fact("operating_income", 15_000_000, fy - 1),
                "interest_expense": make_fact("interest_expense", 2_000_000, fy - 1),
                "net_income": make_fact("net_income", 10_000_000, fy - 1),
                "operating_cash_flow": make_fact("operating_cash_flow", 12_000_000, fy - 1),
            },
            fy: {
                "revenue": make_fact("revenue", 90_000_000, fy),  # Revenue fell 10% YoY
                "gross_profit": make_fact("gross_profit", 31_500_000, fy),  # GM contracted from 40% to 35%
                "total_assets": make_fact("total_assets", 210_000_000, fy),
                "total_liabilities": make_fact("total_liabilities", 105_000_000, fy),
                "operating_income": make_fact("operating_income", 10_000_000, fy),
                "interest_expense": make_fact("interest_expense", 2_000_000, fy),
                "net_income": make_fact("net_income", 7_000_000, fy),
                "operating_cash_flow": make_fact("operating_cash_flow", 8_000_000, fy),
            },
        }
        ratios: dict[int, dict[str, RatioValue]] = {
            fy - 1: {
                "gross_margin": make_ratio(40.0, unit="pct"),
                "interest_coverage": make_ratio(7.5, unit="x"),
            },
            fy: {
                "gross_margin": make_ratio(35.0, unit="pct"),  # Falling margin
                "interest_coverage": make_ratio(5.0, unit="x"),
            },
        }
        scores: dict[str, ScoreResult] = {
            "altman_z2": ScoreResult(name="altman_z2", value=3.5, label="safe", components={}, status="ok"),
            "beneish_m": ScoreResult(name="beneish_m", value=-2.5, label="unlikely_manipulator", components={}, status="ok"),
        }
        return facts, ratios, scores

    def test_tone_gap_triggers_when_net_tone_positive_and_fundamentals_fall(self):
        """Assert tone_gap flag triggers when net_tone > 0 while revenue and margin fall."""
        fy = 2024
        facts, ratios, scores = self._build_base_environment(fy)
        ToneResultClass = get_required_tone_result_class()

        # Management reports cheerful optimistic tone (+0.45) despite contracting business
        optimistic_tone = ToneResultClass(
            positive=60,
            negative=20,
            uncertainty=10,
            words=3000,
            net_tone=0.50,
            uncertainty_share=0.0033,
        )

        flags = detect_flags(facts, ratios, scores, fy, tone=optimistic_tone)
        tone_gap_flags = [f for f in flags if f.id == "tone_gap"]

        assert len(tone_gap_flags) >= 1, (
            "Forensic expectation: 'tone_gap' red flag MUST trigger when net_tone > 0 "
            "while both revenue and gross margin fall YoY."
        )
        flag = tone_gap_flags[0]
        assert flag.severity in ("warning", "high")
        assert any("tone" in ev.lower() or "revenue" in ev.lower() for ev in flag.evidence_ids), (
            f"Evidence IDs should reference tone or revenue metrics: {flag.evidence_ids}"
        )

    def test_tone_gap_does_not_trigger_when_revenue_is_growing(self):
        """tone_gap must NOT trigger when revenue is growing (positive performance aligns with tone)."""
        fy = 2024
        facts, ratios, scores = self._build_base_environment(fy)
        ToneResultClass = get_required_tone_result_class()

        # Make revenue grow in year fy (110M vs 100M)
        facts[fy]["revenue"] = make_fact("revenue", 110_000_000, fy)

        optimistic_tone = ToneResultClass(
            positive=60,
            negative=20,
            uncertainty=10,
            words=3000,
            net_tone=0.50,
            uncertainty_share=0.0033,
        )

        flags = detect_flags(facts, ratios, scores, fy, tone=optimistic_tone)
        tone_gap_flags = [f for f in flags if f.id == "tone_gap"]
        assert len(tone_gap_flags) == 0, (
            "False positive: 'tone_gap' must NOT trigger when revenue is growing."
        )

    def test_tone_gap_does_not_trigger_when_margin_is_expanding(self):
        """tone_gap must NOT trigger when gross margin is expanding."""
        fy = 2024
        facts, ratios, scores = self._build_base_environment(fy)
        ToneResultClass = get_required_tone_result_class()

        # Margin expanded from 40% to 45%
        ratios[fy]["gross_margin"] = make_ratio(45.0, unit="pct")
        facts[fy]["gross_profit"] = make_fact("gross_profit", 40_500_000, fy)

        optimistic_tone = ToneResultClass(
            positive=60,
            negative=20,
            uncertainty=10,
            words=3000,
            net_tone=0.50,
            uncertainty_share=0.0033,
        )

        flags = detect_flags(facts, ratios, scores, fy, tone=optimistic_tone)
        tone_gap_flags = [f for f in flags if f.id == "tone_gap"]
        assert len(tone_gap_flags) == 0, (
            "False positive: 'tone_gap' must NOT trigger when gross margin is expanding."
        )

    def test_tone_gap_does_not_trigger_when_net_tone_is_negative_or_zero(self):
        """tone_gap must NOT trigger when tone is negative or zero (management acknowledged difficulties)."""
        fy = 2024
        facts, ratios, scores = self._build_base_environment(fy)
        ToneResultClass = get_required_tone_result_class()

        # Management used candid negative tone (-0.33)
        candid_tone = ToneResultClass(
            positive=20,
            negative=40,
            uncertainty=15,
            words=3000,
            net_tone=-0.333,
            uncertainty_share=0.005,
        )

        flags = detect_flags(facts, ratios, scores, fy, tone=candid_tone)
        tone_gap_flags = [f for f in flags if f.id == "tone_gap"]
        assert len(tone_gap_flags) == 0, (
            "'tone_gap' should not trigger when net_tone <= 0."
        )

    def test_none_or_missing_tone_parameter_does_not_raise_exceptions(self):
        """Assert passing tone=None or omitting tone parameter evaluates cleanly without exception."""
        fy = 2024
        facts, ratios, scores = self._build_base_environment(fy)

        # 1. Explicit None
        flags_none = detect_flags(facts, ratios, scores, fy, tone=None)
        assert isinstance(flags_none, list)

        # 2. Omitted parameter (default None)
        flags_omitted = detect_flags(facts, ratios, scores, fy)
        assert isinstance(flags_omitted, list)
        assert len(flags_none) == len(flags_omitted)

    def test_corrupted_tone_object_handled_gracefully(self):
        """Assert tone with net_tone=None or unexpected fields is handled without crash."""
        fy = 2024
        facts, ratios, scores = self._build_base_environment(fy)
        ToneResultClass = get_required_tone_result_class()

        empty_tone = ToneResultClass(
            positive=0,
            negative=0,
            uncertainty=0,
            words=500,
            net_tone=None,
            uncertainty_share=None,
        )

        flags = detect_flags(facts, ratios, scores, fy, tone=empty_tone)
        assert isinstance(flags, list)
        assert not any(f.id == "tone_gap" for f in flags)


# ============================================================================
# 5. Concurrency, Performance & Extreme Stress
# ============================================================================

class TestToneStressAndConcurrency:
    """Stress testing on large filings and multi-threaded sentiment analysis."""

    def test_20000_word_document_stress_test(self):
        """Stress test: 20,000-word document analyzed in under 2.0s with exact sentiment accuracy."""
        import time

        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        # Build a synthetic 20,000-word 10-K section text
        # Inject known quantities of positive, negative, and uncertainty words
        # 100 positive words ('profitable'), 50 negative words ('decline'), 30 uncertainty words ('uncertain')
        # and fill the remaining ~19,820 words with neutral accounting text.
        pos_words = ["profitable"] * 100
        neg_words = ["decline"] * 50
        unc_words = ["uncertain"] * 30
        filler_sentence = (
            "The company reports its operating activities and accounts in accordance "
            "with accepted standards and regular regulatory requirements. "
        )
        filler_tokens = filler_sentence.split()

        # Replicate filler until we exceed 20,000 tokens
        total_filler_needed = 20_000 - len(pos_words) - len(neg_words) - len(unc_words)
        reps = (total_filler_needed // len(filler_tokens)) + 1
        body_tokens = (filler_tokens * reps)[:total_filler_needed]

        # Combine all tokens
        all_tokens = body_tokens + pos_words + neg_words + unc_words
        document_text = " ".join(all_tokens)

        assert len(document_text.split()) >= 20_000

        t0 = time.perf_counter()
        res = tone_fn(document_text, d)
        elapsed = time.perf_counter() - t0

        assert elapsed < 2.0, f"20,000-word analysis took {elapsed:.3f}s (budget: < 2.0s)"
        assert res.words >= 20_000
        assert res.positive == 100, f"Expected 100 positive words, got {res.positive}"
        assert res.negative == 50, f"Expected 50 negative words, got {res.negative}"
        assert res.uncertainty == 30, f"Expected 30 uncertainty words, got {res.uncertainty}"

        # net_tone = (100 - 50) / (100 + 50) = 50 / 150 = 1/3 ~ 0.333333
        assert res.net_tone == pytest.approx(1 / 3, abs=1e-4)
        assert res.uncertainty_share == pytest.approx(30 / res.words, abs=1e-4)

    def test_10_concurrent_threads_simultaneous_execution(self):
        """Assert 10 concurrent threads running tone() simultaneously execute with 0 race conditions."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        test_payloads = [
            ("profitable growth gain strong", 4, 0, 1.0),
            ("loss decline impairment adverse", 0, 4, -1.0),
            ("profitable growth loss decline", 2, 2, 0.0),
            ("uncertain risk outlook approximate", 0, 0, None),
            ("", 0, 0, None),
            ("The meeting convened at headquarters on Monday.", 0, 0, None),
            ("Strong profitable performance offset by unexpected loss.", 2, 1, 1 / 3),
        ]

        def worker(idx: int):
            payload, exp_pos, exp_neg, exp_net = test_payloads[idx % len(test_payloads)]
            result = tone_fn(payload, d)
            return result, exp_pos, exp_neg, exp_net

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(worker, i) for i in range(100)]
            for fut in concurrent.futures.as_completed(futures):
                res, exp_pos, exp_neg, exp_net = fut.result()
                assert res.positive == exp_pos
                assert res.negative == exp_neg
                if exp_net is None:
                    assert res.net_tone is None
                else:
                    assert res.net_tone == pytest.approx(exp_net, abs=1e-4)


# ============================================================================
# 6. Data Model Immutability & Defensive Fuzzing
# ============================================================================

class TestToneDataModelAndFuzzing:
    """Validate ToneResult immutability and resilience to pathological text."""

    def test_tone_result_is_immutable(self):
        """ToneResult instances should be immutable / frozen dataclass."""
        ToneResultClass = get_required_tone_result_class()
        res = ToneResultClass(
            positive=10,
            negative=5,
            uncertainty=2,
            words=100,
            net_tone=0.333,
            uncertainty_share=0.02,
        )

        with pytest.raises((FrozenInstanceError, AttributeError, TypeError)):
            res.positive = 999  # type: ignore[misc]

    def test_pathological_long_token_does_not_overflow(self):
        """Unbroken 10,000-character token handled safely without hanging regex."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        long_token = "A" * 10_000
        res = tone_fn(long_token, d)
        assert res.words == 1
        assert res.positive == 0
        assert res.negative == 0
        assert res.net_tone is None

    def test_control_chars_null_bytes_and_emojis_handled_safely(self):
        """Embedded null bytes, escape codes, and emoji floods handled cleanly."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        fuzzed_text = (
            "profitable\x00gain\x01\x1b[31m growth\t\r\n🚀📈💰 "
            "loss💥📉 decline\x08 impairment"
        )
        res = tone_fn(fuzzed_text, d)
        assert res.positive >= 2
        assert res.negative >= 2
        assert isinstance(res.net_tone, float)

    def test_html_and_sec_filing_tags(self):
        """Raw HTML / XBRL tags stripped cleanly without affecting sentiment detection."""
        d = get_active_dictionary()
        tone_fn = get_required_tone_fn()

        html_text = (
            "<div><p class='bold'>The company remained <b>profitable</b></p></div>"
            "<span>despite a temporary <i>decline</i> in revenues.</span>"
        )
        res = tone_fn(html_text, d)
        assert res.positive >= 1
        assert res.negative >= 1
