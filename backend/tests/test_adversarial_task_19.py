"""Adversarial, boundary, stress, concurrency, and schema test suite for Task 19:
Evaluation Experiments E2–E5 (Concept C3 Template Baseline, Ablation Runner, Summariser).

Specification Under Test (per Financial AI Analyzer Design Document §Repository layout, §6 Evaluation Plan, §Task 19):
1. Data Model, Tools & Invariants Under Test:
   - Template Report Generator (experiments/template_report.py):
     * generate_template_section(company: Company | str, fy: int, section_id: str, ledger: Ledger | None = None)
     * Concept C3 rule-based / template-based baseline report generation.
     * Resilience against empty ledgers, missing ratios, missing facts, and missing scores.
     * Fallback text generation strictly free of "None", "nan", "NaN", or "undefined".
     * Safe handling of unknown or empty section identifiers.
     * Strict numeric grounding: all numeric mentions in generated text match ledger entries so
       the deterministic numeric guard produces ZERO unverified numbers.
   - Ablation Experiment Runner (experiments/run_guard_ablation.py):
     * run_guard_ablation(...) / run_ablation(...)
     * Executes conditions B0 (unconstrained baseline), B1 (ledger-grounded), C3 (rule/template baseline).
     * Resilience: writer failure or judge failure on individual cells does not crash the batch.
     * CSV Schema Invariants: exactly 12 columns:
       `company,fy,section,condition,backend,unsupported_rate,n_verified,n_unverified,n_contradicted,n_claims,latency_s,model`.
     * Valid condition values strictly in {"B0", "B1", "C3"}.
     * Valid backend values strictly in {"local", "openrouter", "template", "mock"}.
     * Latency is non-negative float (>= 0.0, non-NaN, non-infinite).
     * Metrics bounded: unsupported_rate in [0.0, 1.0] or empty; counts >= 0.
   - Summariser (experiments/summarise.py / experiments/summarize.py):
     * summarise(...) / summarise_results(...) -> dict or str
     * Empty CSV (headers only) and 1-row CSV handled cleanly without ZeroDivisionError.
     * Mismatched column headers or corrupted schemas raise informative errors (ValueError/KeyError).
     * Generated Markdown report strictly contains required comparison tables:
       1) Condition comparison (B0 vs B1 vs C3)
       2) Backend comparison (local vs openrouter vs template / mock)
       3) Section breakdown (overview, profitability, liquidity, leverage, risks)
   - Concurrency & Performance:
     * Thread-safe parallel execution of template report generator across 50 concurrent worker threads.
     * Pure in-memory template generation throughput and immutability.
"""

from __future__ import annotations

import concurrent.futures
import csv
from dataclasses import FrozenInstanceError, is_dataclass
import importlib
import importlib.util
import inspect
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any, Sequence
import pytest

from fin_analyzer.edgar.facts import AnnualFacts, FactValue, align_annual_facts
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.guard import GuardResult, verify_numbers
from fin_analyzer.insight.judge import JudgeFailed, JudgeVerdict
from fin_analyzer.insight.ledger import Ledger, LedgerEntry, build_ledger
from fin_analyzer.insight.llm import BackendUnavailable, LLMClient, LLMResult
from fin_analyzer.insight.sections import SECTIONS, get_section
from fin_analyzer.insight.writer import SectionReport

# ============================================================================
# Dynamic Module Loaders for Task 19 Experiment Modules
# ============================================================================

TESTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TESTS_DIR.parent
WORKSPACE_DIR = BACKEND_DIR.parent

# Register candidate search roots in sys.path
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


def _load_template_report_module():
    """Dynamically load experiments/template_report.py."""
    for mod_name in [
        "experiments.template_report",
        "template_report",
        "backend.experiments.template_report",
        "fin_analyzer.experiments.template_report",
    ]:
        try:
            return importlib.import_module(mod_name)
        except ImportError:
            pass

    candidate_files = [
        WORKSPACE_DIR / "experiments" / "template_report.py",
        BACKEND_DIR / "experiments" / "template_report.py",
        BACKEND_DIR / "src" / "fin_analyzer" / "experiments" / "template_report.py",
    ]
    for p in candidate_files:
        if p.is_file():
            spec = importlib.util.spec_from_file_location("template_report", str(p))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["template_report"] = mod
                spec.loader.exec_module(mod)
                return mod
    return None


def _load_ablation_module():
    """Dynamically load experiments/run_guard_ablation.py."""
    for mod_name in [
        "experiments.run_guard_ablation",
        "run_guard_ablation",
        "backend.experiments.run_guard_ablation",
        "fin_analyzer.experiments.run_guard_ablation",
    ]:
        try:
            return importlib.import_module(mod_name)
        except ImportError:
            pass

    candidate_files = [
        WORKSPACE_DIR / "experiments" / "run_guard_ablation.py",
        BACKEND_DIR / "experiments" / "run_guard_ablation.py",
        BACKEND_DIR / "src" / "fin_analyzer" / "experiments" / "run_guard_ablation.py",
    ]
    for p in candidate_files:
        if p.is_file():
            spec = importlib.util.spec_from_file_location("run_guard_ablation", str(p))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["run_guard_ablation"] = mod
                spec.loader.exec_module(mod)
                return mod
    return None


def _load_summarise_module():
    """Dynamically load experiments/summarise.py or experiments/summarize.py."""
    for mod_name in [
        "experiments.summarise",
        "experiments.summarize",
        "summarise",
        "summarize",
        "backend.experiments.summarise",
        "backend.experiments.summarize",
        "fin_analyzer.experiments.summarise",
        "fin_analyzer.experiments.summarize",
    ]:
        try:
            return importlib.import_module(mod_name)
        except ImportError:
            pass

    candidate_files = [
        WORKSPACE_DIR / "experiments" / "summarise.py",
        WORKSPACE_DIR / "experiments" / "summarize.py",
        BACKEND_DIR / "experiments" / "summarise.py",
        BACKEND_DIR / "experiments" / "summarize.py",
        BACKEND_DIR / "src" / "fin_analyzer" / "experiments" / "summarise.py",
    ]
    for p in candidate_files:
        if p.is_file():
            spec = importlib.util.spec_from_file_location("summarise", str(p))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["summarise"] = mod
                spec.loader.exec_module(mod)
                return mod
    return None


# Regex matching forbidden unhandled fallback tokens: None, nan, NaN, undefined
FORBIDDEN_FALLBACK_PATTERNS = re.compile(r"\b(?:none|nan|undefined)\b", re.IGNORECASE)

EXPECTED_CSV_COLUMNS = [
    "company",
    "fy",
    "section",
    "condition",
    "backend",
    "unsupported_rate",
    "n_verified",
    "n_unverified",
    "n_contradicted",
    "n_claims",
    "latency_s",
    "model",
]

ALLOWED_CONDITIONS = {"B0", "B1", "C3"}
ALLOWED_BACKENDS = {"local", "openrouter", "template", "mock", "deterministic"}


# ============================================================================
# Pytest Fixtures
# ============================================================================

@pytest.fixture(scope="session")
def template_mod():
    """Return the template_report module or skip gracefully if not authored yet."""
    mod = _load_template_report_module()
    if mod is None:
        pytest.skip(
            "experiments/template_report.py has not yet been authored by Builder. "
            "Skipping until module is available."
        )
    return mod


@pytest.fixture(scope="session")
def ablation_mod():
    """Return the run_guard_ablation module or skip gracefully if not authored yet."""
    mod = _load_ablation_module()
    if mod is None:
        pytest.skip(
            "experiments/run_guard_ablation.py has not yet been authored by Builder. "
            "Skipping until module is available."
        )
    return mod


@pytest.fixture(scope="session")
def summarise_mod():
    """Return the summarise module or skip gracefully if not authored yet."""
    mod = _load_summarise_module()
    if mod is None:
        pytest.skip(
            "experiments/summarise.py has not yet been authored by Builder. "
            "Skipping until module is available."
        )
    return mod


@pytest.fixture
def sample_company() -> Company:
    """Fixture returning standard Apple Inc. company object."""
    return Company(
        ticker="AAPL",
        cik=320193,
        name="Apple Inc.",
        sic=3571,
        sic_description="Electronic Computers",
    )


@pytest.fixture
def second_company() -> Company:
    """Fixture returning Microsoft Corp. company object."""
    return Company(
        ticker="MSFT",
        cik=789019,
        name="Microsoft Corporation",
        sic=7372,
        sic_description="Services-Prepackaged Software",
    )


@pytest.fixture
def third_company() -> Company:
    """Fixture returning Walmart Inc. company object."""
    return Company(
        ticker="WMT",
        cik=104169,
        name="Walmart Inc.",
        sic=5331,
        sic_description="Retail-Variety Stores",
    )


@pytest.fixture
def empty_ledger() -> Ledger:
    """Return an empty Fact Ledger."""
    return Ledger(entries=[])


@pytest.fixture
def real_aapl_ledger(sample_company: Company) -> Ledger:
    """Return a real Fact Ledger built from AAPL_companyfacts.json fixture."""
    fixture_path = TESTS_DIR / "fixtures" / "AAPL_companyfacts.json"
    if not fixture_path.is_file():
        pytest.skip(f"Fixture file {fixture_path} not found")
    with fixture_path.open("r", encoding="utf-8") as f:
        raw_data = json.load(f)

    facts = align_annual_facts(raw_data)
    from fin_analyzer.analytics.ratios import compute_ratios

    ratios = compute_ratios(facts)
    return build_ledger(sample_company, facts, ratios, 2023)


@pytest.fixture
def synthetic_ledger() -> Ledger:
    """Return a rich synthetic ledger covering facts, ratios, and scores across canonical sections."""
    entries = [
        LedgerEntry(
            id="revenue.FY2023",
            label="Revenue",
            value=383_285_000_000.0,
            unit="USD",
            period="FY2023",
            display="$383.3 billion",
            source="xbrl:us-gaap:Revenues",
            tags={"overview", "profitability"},
        ),
        LedgerEntry(
            id="gross_profit.FY2023",
            label="Gross profit",
            value=169_148_000_000.0,
            unit="USD",
            period="FY2023",
            display="$169.1 billion",
            source="xbrl:us-gaap:GrossProfit",
            tags={"profitability"},
        ),
        LedgerEntry(
            id="gross_margin.FY2023",
            label="Gross margin",
            value=44.1,
            unit="pct",
            period="FY2023",
            display="44.1%",
            source="ratio:gross_margin",
            tags={"profitability"},
        ),
        LedgerEntry(
            id="operating_margin.FY2023",
            label="Operating margin",
            value=29.8,
            unit="pct",
            period="FY2023",
            display="29.8%",
            source="ratio:operating_margin",
            tags={"profitability"},
        ),
        LedgerEntry(
            id="net_income.FY2023",
            label="Net income",
            value=96_995_000_000.0,
            unit="USD",
            period="FY2023",
            display="$97.0 billion",
            source="xbrl:us-gaap:NetIncomeLoss",
            tags={"overview", "profitability"},
        ),
        LedgerEntry(
            id="current_ratio.FY2023",
            label="Current ratio",
            value=0.99,
            unit="x",
            period="FY2023",
            display="0.99x",
            source="ratio:current_ratio",
            tags={"liquidity"},
        ),
        LedgerEntry(
            id="quick_ratio.FY2023",
            label="Quick ratio",
            value=0.94,
            unit="x",
            period="FY2023",
            display="0.94x",
            source="ratio:quick_ratio",
            tags={"liquidity"},
        ),
        LedgerEntry(
            id="debt_to_equity.FY2023",
            label="Debt to equity",
            value=1.79,
            unit="x",
            period="FY2023",
            display="1.79x",
            source="ratio:debt_to_equity",
            tags={"leverage"},
        ),
        LedgerEntry(
            id="interest_coverage.FY2023",
            label="Interest coverage",
            value=29.1,
            unit="x",
            period="FY2023",
            display="29.1x",
            source="ratio:interest_coverage",
            tags={"leverage"},
        ),
        LedgerEntry(
            id="altman_z.FY2023",
            label="Altman Z-Score",
            value=8.4,
            unit="plain",
            period="FY2023",
            display="8.40",
            source="score:altman_z",
            tags={"leverage", "risks"},
        ),
        LedgerEntry(
            id="piotroski_f.FY2023",
            label="Piotroski F-Score",
            value=7.0,
            unit="plain",
            period="FY2023",
            display="7",
            source="score:piotroski_f",
            tags={"overview", "risks"},
        ),
    ]
    return Ledger(entries=entries)


@pytest.fixture
def negative_loss_ledger() -> Ledger:
    """Return a ledger with significant negative values (net loss, negative cash flows)."""
    entries = [
        LedgerEntry(
            id="revenue.FY2023",
            label="Revenue",
            value=12_000_000_000.0,
            unit="USD",
            period="FY2023",
            display="$12.0 billion",
            source="xbrl:us-gaap:Revenues",
            tags={"overview", "profitability"},
        ),
        LedgerEntry(
            id="net_income.FY2023",
            label="Net income",
            value=-2_500_000_000.0,
            unit="USD",
            period="FY2023",
            display="-$2.5 billion",
            source="xbrl:us-gaap:NetIncomeLoss",
            tags={"overview", "profitability"},
        ),
        LedgerEntry(
            id="operating_margin.FY2023",
            label="Operating margin",
            value=-15.4,
            unit="pct",
            period="FY2023",
            display="-15.4%",
            source="ratio:operating_margin",
            tags={"profitability"},
        ),
        LedgerEntry(
            id="operating_cash_flow.FY2023",
            label="Operating cash flow",
            value=-800_000_000.0,
            unit="USD",
            period="FY2023",
            display="-$800.0 million",
            source="xbrl:us-gaap:OperatingCashFlow",
            tags={"liquidity"},
        ),
    ]
    return Ledger(entries=entries)


# ============================================================================
# Invocation Helpers
# ============================================================================

def call_template_section(
    mod: Any,
    company: Company | str,
    fy: int,
    section_id: str,
    ledger: Ledger | None = None,
    **kwargs: Any,
) -> Any:
    """Robustly invoke generate_template_section adapting to signature conventions."""
    target_fn = getattr(mod, "generate_template_section", None)
    if target_fn is None:
        target_fn = getattr(mod, "template_section", None)
    if target_fn is None:
        target_fn = getattr(mod, "generate_section_template", None)
    if target_fn is None:
        raise AttributeError("Module template_report does not export 'generate_template_section'")

    sig = inspect.signature(target_fn)
    params = sig.parameters
    call_kwargs: dict[str, Any] = {}

    if "company" in params:
        call_kwargs["company"] = company
    elif "ticker" in params:
        call_kwargs["ticker"] = company.ticker if hasattr(company, "ticker") else str(company)

    if "fy" in params:
        call_kwargs["fy"] = fy
    elif "fiscal_year" in params:
        call_kwargs["fiscal_year"] = fy

    if "section_id" in params:
        call_kwargs["section_id"] = section_id
    elif "section" in params:
        call_kwargs["section"] = section_id

    if "ledger" in params:
        call_kwargs["ledger"] = ledger

    for k, v in kwargs.items():
        if k in params:
            call_kwargs[k] = v

    try:
        return target_fn(**call_kwargs)
    except TypeError:
        # Fallback to positional invocation
        try:
            return target_fn(company, fy, section_id, ledger)
        except TypeError:
            ticker = company.ticker if hasattr(company, "ticker") else str(company)
            return target_fn(ticker, fy, section_id, ledger=ledger)


def extract_text_and_guard(
    result: Any, ledger: Ledger | None = None
) -> tuple[str, GuardResult]:
    """Extract report text and GuardResult from SectionReport, dict, or string."""
    if hasattr(result, "text"):
        text = str(result.text)
        guard = getattr(result, "guard", None)
        if guard is None or not isinstance(guard, GuardResult):
            guard = verify_numbers(text, ledger.entries if ledger else [])
        return text, guard
    elif isinstance(result, dict) and "text" in result:
        text = str(result["text"])
        guard = result.get("guard")
        if guard is None or not isinstance(guard, GuardResult):
            guard = verify_numbers(text, ledger.entries if ledger else [])
        return text, guard
    elif isinstance(result, str):
        text = result
        guard = verify_numbers(text, ledger.entries if ledger else [])
        return text, guard
    else:
        text = str(result)
        guard = verify_numbers(text, ledger.entries if ledger else [])
        return text, guard


def call_run_guard_ablation(mod: Any, output_path: Path | str, **kwargs: Any) -> Any:
    """Robustly invoke run_guard_ablation adapting to parameter names."""
    fn = getattr(mod, "run_guard_ablation", None)
    if fn is None:
        fn = getattr(mod, "run_ablation", None)
    if fn is None:
        raise AttributeError("Module run_guard_ablation does not export 'run_guard_ablation' or 'run_ablation'")

    sig = inspect.signature(fn)
    params = sig.parameters
    call_kwargs: dict[str, Any] = {}

    for name in ["output_path", "output_file", "output_csv", "csv_path", "output"]:
        if name in params:
            call_kwargs[name] = str(output_path)
            break

    # Resolve reference_csv if required
    if "reference_csv" in params:
        ref_cand = [
            WORKSPACE_DIR / "experiments" / "reference_set.csv",
            BACKEND_DIR / "experiments" / "reference_set.csv",
            Path("experiments/reference_set.csv"),
            Path("../experiments/reference_set.csv"),
        ]
        for rc in ref_cand:
            if rc.is_file():
                call_kwargs["reference_csv"] = str(rc)
                break

    for k, v in kwargs.items():
        if k in params:
            call_kwargs[k] = v

    return fn(**call_kwargs)


def call_summarise(mod: Any, csv_path: Path | str, output_md: Path | str | None = None, **kwargs: Any) -> str:
    """Robustly invoke summarise adapting to function names and signatures."""
    fn = getattr(mod, "summarise", None)
    if fn is None:
        fn = getattr(mod, "summarize", None)
    if fn is None:
        fn = getattr(mod, "summarise_results", None)
    if fn is None:
        fn = getattr(mod, "summarize_results", None)
    if fn is None:
        fn = getattr(mod, "generate_summary", None)
    if fn is None:
        fn = getattr(mod, "summarise_csv", None)
    if fn is None:
        fn = getattr(mod, "summarize_csv", None)
    if fn is None:
        raise AttributeError("Module summarise does not export 'summarise' or 'summarise_results'")

    tmp_md: Path | None = None
    if output_md is not None:
        tmp_md = Path(output_md)
    else:
        tmp_file = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        tmp_file.close()
        tmp_md = Path(tmp_file.name)

    sig = inspect.signature(fn)
    params = sig.parameters
    call_kwargs: dict[str, Any] = {}

    for p in ["csv_path", "path", "input_file", "input_path", "csv_file", "input"]:
        if p in params:
            call_kwargs[p] = str(csv_path)
            break

    for p in ["output_md_path", "output_path", "output_file", "output_md", "output"]:
        if p in params:
            call_kwargs[p] = str(tmp_md)
            break

    for k, v in kwargs.items():
        if k in params:
            call_kwargs[k] = v

    res = fn(**call_kwargs) if call_kwargs else fn(str(csv_path), **kwargs)

    if isinstance(res, str):
        return res
    if tmp_md is not None and tmp_md.is_file() and tmp_md.stat().st_size > 0:
        return tmp_md.read_text(encoding="utf-8")
    return str(res)


# ============================================================================
# Test Suite 1: Template Report Generator (Concept C3 Baseline)
# ============================================================================

class TestTemplateReportAdversarial:
    """Adversarial and boundary tests for generate_template_section."""

    def test_completely_empty_ledger_clean_fallback(
        self, template_mod: Any, sample_company: Company, empty_ledger: Ledger
    ) -> None:
        """An empty ledger must return clean fallback text without raising or outputting

        'None', 'nan', or 'undefined'.
        """
        for sec in ["overview", "profitability", "liquidity", "leverage", "risks"]:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=empty_ledger,
            )
            text, guard = extract_text_and_guard(result, empty_ledger)

            # Invariant 1: Valid non-empty fallback text
            assert isinstance(text, str)
            assert len(text.strip()) > 0, f"Section {sec} returned empty fallback text"

            # Invariant 2: No 'None', 'nan', 'NaN', 'undefined'
            forbidden_matches = FORBIDDEN_FALLBACK_PATTERNS.findall(text)
            assert not forbidden_matches, (
                f"Forbidden fallback token found in section '{sec}': {forbidden_matches}. Text:\n{text}"
            )

            # Invariant 3: Zero unverified numbers against the empty ledger
            unverified = [m for m in guard.mentions if m.status == "unverified"]
            assert len(unverified) == 0, (
                f"Numeric mentions in fallback text must be 0 or verified. Found unverified: {unverified}"
            )

    def test_missing_ratios_fallback(
        self, template_mod: Any, sample_company: Company
    ) -> None:
        """Ledger containing only raw facts but missing all ratios produces clean text."""
        facts_only_ledger = Ledger(
            entries=[
                LedgerEntry(
                    id="revenue.FY2023",
                    label="Revenue",
                    value=383_285_000_000.0,
                    unit="USD",
                    period="FY2023",
                    display="$383.3 billion",
                    source="xbrl:us-gaap:Revenues",
                    tags={"overview", "profitability"},
                ),
                LedgerEntry(
                    id="net_income.FY2023",
                    label="Net income",
                    value=96_995_000_000.0,
                    unit="USD",
                    period="FY2023",
                    display="$97.0 billion",
                    source="xbrl:us-gaap:NetIncomeLoss",
                    tags={"overview", "profitability"},
                ),
            ]
        )

        for sec in ["profitability", "liquidity", "leverage"]:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=facts_only_ledger,
            )
            text, guard = extract_text_and_guard(result, facts_only_ledger)

            assert isinstance(text, str) and len(text.strip()) > 0
            assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)
            unverified = [m for m in guard.mentions if m.status == "unverified"]
            assert len(unverified) == 0, f"Unverified numbers in missing-ratio section {sec}: {unverified}"

    def test_missing_facts_fallback(
        self, template_mod: Any, sample_company: Company
    ) -> None:
        """Ledger containing only computed ratios but missing raw statements facts produces clean text."""
        ratios_only_ledger = Ledger(
            entries=[
                LedgerEntry(
                    id="gross_margin.FY2023",
                    label="Gross margin",
                    value=44.1,
                    unit="pct",
                    period="FY2023",
                    display="44.1%",
                    source="ratio:gross_margin",
                    tags={"profitability"},
                ),
                LedgerEntry(
                    id="current_ratio.FY2023",
                    label="Current ratio",
                    value=0.99,
                    unit="x",
                    period="FY2023",
                    display="0.99x",
                    source="ratio:current_ratio",
                    tags={"liquidity"},
                ),
            ]
        )

        for sec in ["overview", "leverage"]:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=ratios_only_ledger,
            )
            text, guard = extract_text_and_guard(result, ratios_only_ledger)

            assert isinstance(text, str) and len(text.strip()) > 0
            assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)
            unverified = [m for m in guard.mentions if m.status == "unverified"]
            assert len(unverified) == 0

    def test_missing_scores_fallback(
        self, template_mod: Any, sample_company: Company, synthetic_ledger: Ledger
    ) -> None:
        """Ledger missing Altman Z and Piotroski F scores handles risks and solvency sections gracefully."""
        no_scores_ledger = Ledger(
            entries=[e for e in synthetic_ledger.entries if "score" not in e.source]
        )

        result = call_template_section(
            template_mod,
            company=sample_company,
            fy=2023,
            section_id="risks",
            ledger=no_scores_ledger,
        )
        text, guard = extract_text_and_guard(result, no_scores_ledger)

        assert isinstance(text, str) and len(text.strip()) > 0
        assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)
        unverified = [m for m in guard.mentions if m.status == "unverified"]
        assert len(unverified) == 0

    def test_none_ledger_parameter_handled_safely(
        self, template_mod: Any, sample_company: Company
    ) -> None:
        """Passing ledger=None must either return clean fallback text or raise an expected type/value error."""
        try:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id="overview",
                ledger=None,
            )
            text, _ = extract_text_and_guard(result, None)
            assert isinstance(text, str) and len(text.strip()) > 0
            assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)
        except Exception as exc:
            # If ledger parameter is non-nullable, it may raise TypeError/ValueError/AttributeError
            assert isinstance(exc, (ValueError, KeyError, FileNotFoundError, TypeError, AttributeError)), (
                f"Unexpected exception when ledger=None: {type(exc)}: {exc}"
            )

    @pytest.mark.parametrize(
        "bogus_section_id",
        [
            "nonexistent_section_id",
            "",
            "   ",
            "crypto_derivatives",
            "UNKNOWN_SEC_999",
            "12345",
        ],
    )
    def test_unknown_section_id_safe_handling(
        self,
        template_mod: Any,
        sample_company: Company,
        synthetic_ledger: Ledger,
        bogus_section_id: str,
    ) -> None:
        """Unknown section IDs must be handled safely: either returning clean generic fallback text

        or raising a clean documented ValueError/KeyError, never crashing with unhandled IndexError.
        """
        try:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=bogus_section_id,
                ledger=synthetic_ledger,
            )
            text, _ = extract_text_and_guard(result, synthetic_ledger)
            assert isinstance(text, str)
            assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)
        except Exception as exc:
            assert isinstance(exc, (ValueError, KeyError)), (
                f"Unknown section id raised unexpected exception: {type(exc)}: {exc}"
            )

    def test_numbers_in_template_match_ledger_zero_unverified(
        self, template_mod: Any, sample_company: Company, synthetic_ledger: Ledger
    ) -> None:
        """Core Invariant: Numbers in generated text strictly match ledger entries

        so that the deterministic numeric guard produces ZERO unverified numbers.
        """
        for sec in ["overview", "profitability", "liquidity", "leverage", "risks"]:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=synthetic_ledger,
            )
            text, guard = extract_text_and_guard(result, synthetic_ledger)

            # Filter unverified mentions
            unverified = [m for m in guard.mentions if m.status == "unverified"]
            assert len(unverified) == 0, (
                f"Numeric guard failed for section '{sec}'! Found unverified numbers: "
                f"{[(m.mention.text, m.mention.value, m.mention.unit) for m in unverified]}.\n"
                f"Full Text:\n{text}"
            )

            # Unsupported rate must be 0.0 or None (if no mentions)
            assert guard.unsupported_rate in (0.0, None), (
                f"Unsupported rate is {guard.unsupported_rate} in section '{sec}'"
            )

    def test_template_with_real_aapl_ledger_zero_unverified(
        self, template_mod: Any, sample_company: Company, real_aapl_ledger: Ledger
    ) -> None:
        """Verify template report against real full 370+ item AAPL ledger: 0 unverified mentions."""
        for sec in ["overview", "profitability", "liquidity", "leverage", "risks"]:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=real_aapl_ledger,
            )
            text, guard = extract_text_and_guard(result, real_aapl_ledger)

            unverified = [m for m in guard.mentions if m.status == "unverified"]
            assert len(unverified) == 0, (
                f"Real AAPL ledger produced unverified numbers in section '{sec}': {unverified}"
            )
            assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)

    def test_negative_financials_clean_formatting(
        self, template_mod: Any, sample_company: Company, negative_loss_ledger: Ledger
    ) -> None:
        """Negative financial values (net loss, negative margins) must be cleanly formatted

        without syntax errors (e.g. avoiding '$-2.5 billion' or '--15%') and strictly verified by guard.
        """
        result = call_template_section(
            template_mod,
            company=sample_company,
            fy=2023,
            section_id="profitability",
            ledger=negative_loss_ledger,
        )
        text, guard = extract_text_and_guard(result, negative_loss_ledger)

        # Invariant: No malformed signs like '$-' or '+-' or '--'
        assert "$-" not in text, f"Malformed currency sign '$-' found in: {text}"
        assert "--" not in text, f"Double minus '--' found in: {text}"
        assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)

        unverified = [m for m in guard.mentions if m.status == "unverified"]
        assert len(unverified) == 0, f"Unverified numbers with negative values: {unverified}"

    def test_template_report_section_report_contract(
        self, template_mod: Any, sample_company: Company, synthetic_ledger: Ledger
    ) -> None:
        """If generate_template_section returns a SectionReport, verify all fields."""
        result = call_template_section(
            template_mod,
            company=sample_company,
            fy=2023,
            section_id="profitability",
            ledger=synthetic_ledger,
        )
        if isinstance(result, SectionReport):
            assert result.section_id == "profitability"
            assert isinstance(result.text, str) and len(result.text) > 0
            assert isinstance(result.guard, GuardResult)
            assert result.latency_s >= 0.0
            assert isinstance(result.model, str)
            assert len(result.model) > 0
            # Immutability check
            with pytest.raises((FrozenInstanceError, TypeError, AttributeError)):
                result.text = "mutated text"  # type: ignore[misc]

    def test_template_does_not_contain_investment_advice(
        self, template_mod: Any, sample_company: Company, synthetic_ledger: Ledger
    ) -> None:
        """Concept C3 baseline must adhere to no-advice rule (no buy/sell/recommendation)."""
        forbidden_advice = [
            r"\bbuy\s+recommendation\b",
            r"\bsell\s+recommendation\b",
            r"\bprice\s+target\b",
            r"\bwe\s+recommend\s+buying\b",
            r"\bwe\s+recommend\s+selling\b",
            r"\binvest\s+now\b",
        ]
        for sec in ["overview", "profitability", "leverage"]:
            result = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=synthetic_ledger,
            )
            text, _ = extract_text_and_guard(result, synthetic_ledger)
            for pat in forbidden_advice:
                assert not re.search(pat, text, re.IGNORECASE), (
                    f"Template generator emitted investment advice matching '{pat}' in section '{sec}':\n{text}"
                )


# ============================================================================
# Test Suite 2: Ablation Experiment Runner (run_guard_ablation)
# ============================================================================

class MockFailingWriterClient:
    """Mock LLM client that fails either deterministically or intermittently."""

    def __init__(self, fail_frequency: int = 1) -> None:
        self.call_count = 0
        self.fail_frequency = fail_frequency

    def complete(self, messages: Any, **kwargs: Any) -> LLMResult:
        self.call_count += 1
        if self.call_count % self.fail_frequency == 0:
            raise BackendUnavailable("Simulated Writer Backend Timeout / Network Error")
        return LLMResult(
            text="Revenue was $383.3 billion with gross margin of 44.1%.",
            model="mock-writer",
            latency_s=0.15,
        )


class MockFailingJudgeClient:
    """Mock Judge client that raises JudgeFailed."""

    def __init__(self) -> None:
        self.call_count = 0

    def complete(self, messages: Any, **kwargs: Any) -> LLMResult:
        self.call_count += 1
        raise JudgeFailed("Simulated Judge JSON Parse Error")


class TestGuardAblationRunnerAdversarial:
    """Adversarial and schema verification tests for run_guard_ablation."""

    def test_ablation_csv_schema_strict_columns(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """CSV output schema must strictly contain exactly the 12 expected columns:

        `company,fy,section,condition,backend,unsupported_rate,n_verified,n_unverified,n_contradicted,n_claims,latency_s,model`.
        """
        output_csv = tmp_path / "ablation_schema_test.csv"

        call_run_guard_ablation(
            ablation_mod,
            output_path=output_csv,
            companies=["AAPL"],
            sections=["overview"],
            conditions=["C3"],
            backends=["template"],
        )

        assert output_csv.is_file(), f"Expected ablation output CSV not created at {output_csv}"

        with output_csv.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            headers = [h.strip().lower() for h in (reader.fieldnames or [])]

            assert headers == EXPECTED_CSV_COLUMNS, (
                f"CSV header mismatch!\nExpected: {EXPECTED_CSV_COLUMNS}\nActual:   {headers}"
            )

            rows = list(reader)
            assert len(rows) > 0, "Ablation runner produced 0 rows"
            for row in rows:
                assert set(row.keys()) == set(EXPECTED_CSV_COLUMNS)

    def test_ablation_valid_condition_values(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """All rows generated in the ablation CSV must have condition strictly in {'B0', 'B1', 'C3'}."""
        output_csv = tmp_path / "conditions_test.csv"

        call_run_guard_ablation(
            ablation_mod,
            output_path=output_csv,
            companies=["AAPL"],
            sections=["profitability"],
            conditions=["B0", "B1", "C3"],
            backends=["template"],
        )

        if output_csv.is_file():
            with output_csv.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    cond = row["condition"].strip()
                    assert cond in ALLOWED_CONDITIONS, (
                        f"Row {i} has invalid condition: '{cond}'. Allowed: {ALLOWED_CONDITIONS}"
                    )

    def test_ablation_valid_backend_values(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """All rows generated in the ablation CSV must have backend strictly in

        {'local', 'openrouter', 'template', 'mock', 'deterministic'}.
        """
        output_csv = tmp_path / "backends_test.csv"

        call_run_guard_ablation(
            ablation_mod,
            output_path=output_csv,
            companies=["AAPL"],
            sections=["liquidity"],
            conditions=["C3"],
            backends=["template"],
        )

        if output_csv.is_file():
            with output_csv.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    b = row["backend"].strip().lower()
                    assert b in ALLOWED_BACKENDS, (
                        f"Row {i} has invalid backend: '{b}'. Allowed: {ALLOWED_BACKENDS}"
                    )

    def test_ablation_latency_is_non_negative_float(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """Latency in all rows must be non-negative float (>= 0.0, not NaN or inf)."""
        output_csv = tmp_path / "latency_test.csv"

        call_run_guard_ablation(
            ablation_mod,
            output_path=output_csv,
            companies=["AAPL"],
            sections=["leverage"],
            conditions=["C3"],
            backends=["template"],
        )

        if output_csv.is_file():
            with output_csv.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    lat_str = row["latency_s"].strip()
                    assert lat_str != "", f"Row {i} latency_s is empty"
                    lat = float(lat_str)
                    assert not math.isnan(lat), f"Row {i} latency is NaN"
                    assert not math.isinf(lat), f"Row {i} latency is infinite"
                    assert lat >= 0.0, f"Row {i} latency is negative: {lat}"

    def test_ablation_tolerates_writer_failure_without_aborting_batch(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """Resilience Invariant: Ablation runner tolerates writer failure on individual cells

        without terminating or failing the overall batch execution.
        """
        output_csv = tmp_path / "writer_failure_resilience.csv"
        mock_failing_writer = MockFailingWriterClient(fail_frequency=2)

        try:
            call_run_guard_ablation(
                ablation_mod,
                output_path=output_csv,
                companies=["AAPL", "MSFT"],
                sections=["overview", "profitability"],
                conditions=["B1"],
                backends=["mock"],
                client=mock_failing_writer,
                writer_client=mock_failing_writer,
            )
        except Exception as exc:
            pytest.fail(
                f"run_guard_ablation failed completely due to writer error! It must tolerate "
                f"cell failures. Error: {exc}"
            )

        assert output_csv.is_file()

    def test_ablation_tolerates_judge_failure_without_aborting_batch(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """Resilience Invariant: Ablation runner tolerates judge failure on individual cells

        without terminating or failing the overall batch execution.
        """
        output_csv = tmp_path / "judge_failure_resilience.csv"
        mock_failing_judge = MockFailingJudgeClient()

        try:
            call_run_guard_ablation(
                ablation_mod,
                output_path=output_csv,
                companies=["AAPL"],
                sections=["profitability", "risks"],
                conditions=["B1"],
                backends=["mock"],
                judge=True,
                judge_client=mock_failing_judge,
            )
        except Exception as exc:
            pytest.fail(
                f"run_guard_ablation failed completely due to judge error! It must tolerate "
                f"judge failures. Error: {exc}"
            )

        assert output_csv.is_file()

    def test_ablation_metrics_ranges(
        self, ablation_mod: Any, tmp_path: Path
    ) -> None:
        """Numeric metrics in ablation rows must adhere to boundary ranges:

        - unsupported_rate in [0.0, 1.0] or empty string
        - n_verified >= 0
        - n_unverified >= 0
        - n_contradicted >= 0
        - n_claims >= 0
        """
        output_csv = tmp_path / "metrics_range_test.csv"

        call_run_guard_ablation(
            ablation_mod,
            output_path=output_csv,
            companies=["AAPL"],
            sections=["overview", "leverage"],
            conditions=["C3"],
            backends=["template"],
        )

        if output_csv.is_file():
            with output_csv.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    rate_str = row["unsupported_rate"].strip()
                    if rate_str:
                        rate = float(rate_str)
                        assert 0.0 <= rate <= 1.0, f"Row {i} unsupported_rate {rate} not in [0.0, 1.0]"

                    n_v = int(row["n_verified"])
                    n_u = int(row["n_unverified"])
                    n_c = int(row["n_contradicted"])
                    n_cl = int(row["n_claims"])

                    assert n_v >= 0, f"Row {i} n_verified is negative: {n_v}"
                    assert n_u >= 0, f"Row {i} n_unverified is negative: {n_u}"
                    assert n_c >= 0, f"Row {i} n_contradicted is negative: {n_c}"
                    assert n_cl >= 0, f"Row {i} n_claims is negative: {n_cl}"


# ============================================================================
# Test Suite 3: Summariser (experiments/summarise.py)
# ============================================================================

class TestSummariserAdversarial:
    """Adversarial and boundary tests for the experiment summariser."""

    def test_summarise_empty_csv_no_zerodivision(
        self, summarise_mod: Any, tmp_path: Path
    ) -> None:
        """An empty CSV (header only, 0 data rows) must NOT raise ZeroDivisionError."""
        empty_csv = tmp_path / "empty_ablation.csv"
        with empty_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(EXPECTED_CSV_COLUMNS)

        try:
            summary = call_summarise(summarise_mod, empty_csv)
            assert isinstance(summary, str)
        except ZeroDivisionError:
            pytest.fail("summarise raised ZeroDivisionError on 0-row CSV!")
        except (ValueError, KeyError):
            pass  # Expected clean rejection of 0-record dataset

    def test_summarise_single_row_csv_no_zerodivision(
        self, summarise_mod: Any, tmp_path: Path
    ) -> None:
        """A 1-row CSV must NOT raise ZeroDivisionError (e.g. from sample variance or N-1)."""
        single_row_csv = tmp_path / "single_row_ablation.csv"
        with single_row_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(EXPECTED_CSV_COLUMNS)
            writer.writerow([
                "AAPL", "2023", "profitability", "B1", "local",
                "0.0", "6", "0", "0", "4", "1.23", "spark-4b"
            ])

        try:
            summary = call_summarise(summarise_mod, single_row_csv)
            assert isinstance(summary, str)
            assert len(summary.strip()) > 0
        except ZeroDivisionError:
            pytest.fail("summarise raised ZeroDivisionError on 1-row CSV!")

    def test_summarise_zero_claims_and_zero_numbers_no_zerodivision(
        self, summarise_mod: Any, tmp_path: Path
    ) -> None:
        """CSV where all rows have 0 claims and 0 numbers must NOT raise ZeroDivisionError."""
        zero_claims_csv = tmp_path / "zero_claims_ablation.csv"
        with zero_claims_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(EXPECTED_CSV_COLUMNS)
            writer.writerow([
                "AAPL", "2023", "risks", "C3", "template",
                "", "0", "0", "0", "0", "0.01", "template"
            ])
            writer.writerow([
                "MSFT", "2023", "risks", "C3", "template",
                "", "0", "0", "0", "0", "0.02", "template"
            ])

        try:
            summary = call_summarise(summarise_mod, zero_claims_csv)
            assert isinstance(summary, str)
        except ZeroDivisionError:
            pytest.fail("summarise raised ZeroDivisionError when claims count is 0!")

    def test_summarise_mismatched_column_headers_raises_informative_error(
        self, summarise_mod: Any, tmp_path: Path
    ) -> None:
        """A CSV with missing or mismatched headers must raise an informative ValueError or KeyError."""
        bad_csv = tmp_path / "mismatched_headers.csv"
        with bad_csv.open("w", encoding="utf-8", newline="") as f:
            f.write("ticker,year,revenue,margin\nAAPL,2023,100,20\n")

        with pytest.raises((ValueError, KeyError)) as exc_info:
            call_summarise(summarise_mod, bad_csv)

        err_msg = str(exc_info.value).lower()
        assert any(
            col in err_msg for col in ["header", "column", "condition", "backend", "unsupported_rate", "schema", "found", "missing"]
        ), f"Error message should mention missing headers/columns: {err_msg}"

    def test_summarise_filenotfound_error(
        self, summarise_mod: Any, tmp_path: Path
    ) -> None:
        """Nonexistent CSV file raises FileNotFoundError."""
        nonexistent = tmp_path / "ghost_file_12345.csv"
        with pytest.raises(FileNotFoundError):
            call_summarise(summarise_mod, nonexistent)

    def test_summarise_output_contains_required_tables(
        self, summarise_mod: Any, tmp_path: Path
    ) -> None:
        """Core Specification Requirement:

        Generated Markdown summary strictly contains:
        1) Condition comparison table (B0 vs B1 vs C3)
        2) Backend comparison table (local vs openrouter vs template)
        3) Section breakdown table (overview, profitability, liquidity, leverage, risks)
        """
        rich_csv = tmp_path / "rich_ablation.csv"
        with rich_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(EXPECTED_CSV_COLUMNS)
            # Add synthetic data across conditions, backends, and sections
            writer.writerow(["AAPL", "2023", "overview", "B0", "local", "0.25", "3", "1", "1", "4", "1.10", "local-4b"])
            writer.writerow(["AAPL", "2023", "overview", "B1", "local", "0.00", "4", "0", "0", "4", "1.20", "local-4b"])
            writer.writerow(["AAPL", "2023", "overview", "C3", "template", "0.00", "4", "0", "0", "4", "0.01", "template"])

            writer.writerow(["AAPL", "2023", "profitability", "B0", "openrouter", "0.15", "5", "1", "0", "5", "2.10", "hosted-70b"])
            writer.writerow(["AAPL", "2023", "profitability", "B1", "openrouter", "0.00", "6", "0", "0", "5", "2.30", "hosted-70b"])
            writer.writerow(["AAPL", "2023", "profitability", "C3", "template", "0.00", "6", "0", "0", "5", "0.01", "template"])

            writer.writerow(["MSFT", "2023", "liquidity", "B1", "local", "0.00", "3", "0", "0", "3", "1.05", "local-4b"])
            writer.writerow(["MSFT", "2023", "leverage", "B1", "local", "0.00", "4", "0", "0", "4", "1.15", "local-4b"])
            writer.writerow(["MSFT", "2023", "risks", "B1", "local", "0.00", "2", "0", "0", "2", "1.40", "local-4b"])

        summary = call_summarise(summarise_mod, rich_csv)
        assert isinstance(summary, str) and len(summary) > 0

        summary_lower = summary.lower()

        # Invariant 1: Condition comparison table exists
        assert (
            "condition" in summary_lower
            and ("b0" in summary_lower and "b1" in summary_lower and "c3" in summary_lower)
        ), f"Summary missing Condition comparison table. Text:\n{summary}"

        # Invariant 2: Backend comparison table exists
        assert (
            "backend" in summary_lower
            or "trade-off" in summary_lower
        ), f"Summary missing Backend comparison table. Text:\n{summary}"

        # Invariant 3: Section breakdown table exists
        assert (
            "section" in summary_lower
            and any(s in summary_lower for s in ["overview", "profitability", "liquidity", "leverage", "risks"])
        ), f"Summary missing Section breakdown table. Text:\n{summary}"

        # Invariant 4: Contains Markdown table syntax (| ... | and |---|)
        table_lines = [line for line in summary.splitlines() if line.strip().startswith("|") and line.strip().endswith("|")]
        assert len(table_lines) >= 6, (
            f"Summary does not contain sufficient Markdown table rows (found {len(table_lines)}):\n{summary}"
        )


# ============================================================================
# Test Suite 4: Concurrency & Scale (Template Generator)
# ============================================================================

class TestConcurrencyAndScale:
    """Concurrency, stress, and throughput tests for template generator."""

    def test_parallel_template_generation_across_threads(
        self,
        template_mod: Any,
        sample_company: Company,
        second_company: Company,
        third_company: Company,
        synthetic_ledger: Ledger,
    ) -> None:
        """Run 50 parallel invocations across multiple threads simultaneously.

        Verifies thread-safety, determinism, and absence of race conditions.
        """
        companies = [sample_company, second_company, third_company]
        sections = ["overview", "profitability", "liquidity", "leverage", "risks"]

        def _worker(idx: int) -> tuple[int, str, GuardResult]:
            comp = companies[idx % len(companies)]
            sec = sections[idx % len(sections)]
            res = call_template_section(
                template_mod,
                company=comp,
                fy=2023,
                section_id=sec,
                ledger=synthetic_ledger,
            )
            text, guard = extract_text_and_guard(res, synthetic_ledger)
            return idx, text, guard

        num_tasks = 50
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
            futures = [executor.submit(_worker, i) for i in range(num_tasks)]
            results = [f.result(timeout=10.0) for f in concurrent.futures.as_completed(futures)]

        assert len(results) == num_tasks

        # Verify all thread executions satisfied zero unverified numbers and no forbidden tokens
        for idx, text, guard in results:
            assert isinstance(text, str) and len(text) > 0
            assert not FORBIDDEN_FALLBACK_PATTERNS.findall(text)
            unverified = [m for m in guard.mentions if m.status == "unverified"]
            assert len(unverified) == 0, f"Thread {idx} produced unverified numbers: {unverified}"

    def test_template_generation_throughput(
        self,
        template_mod: Any,
        sample_company: Company,
        synthetic_ledger: Ledger,
    ) -> None:
        """Template generation is purely deterministic in-memory rule assembly and must be ultra-fast

        (100 evaluations < 2.0 seconds).
        """
        start_time = time.perf_counter()
        count = 100
        for i in range(count):
            sec = "profitability" if i % 2 == 0 else "overview"
            res = call_template_section(
                template_mod,
                company=sample_company,
                fy=2023,
                section_id=sec,
                ledger=synthetic_ledger,
            )
            text, _ = extract_text_and_guard(res, synthetic_ledger)
            assert len(text) > 0

        elapsed = time.perf_counter() - start_time
        assert elapsed < 2.0, f"100 template section evaluations took too long: {elapsed:.3f}s"
