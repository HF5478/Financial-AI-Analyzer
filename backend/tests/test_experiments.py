"""Unit tests for Evaluation Experiments E2–E5.

Covers:
- test_template_report_all_sections
- test_template_report_missing_inputs_no_crash
- test_template_numbers_verified_by_guard
- test_run_guard_ablation_synthetic
- test_summarise_produces_tables
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
import sys
import tempfile
import pytest

# Ensure experiments and backend/src are discoverable
_backend_dir = Path(__file__).resolve().parent.parent
_repo_root = _backend_dir.parent
_experiments_dir = _repo_root / "experiments"
_src_dir = _backend_dir / "src"

if str(_src_dir) not in sys.path:
    sys.path.insert(0, str(_src_dir))
if str(_experiments_dir) not in sys.path:
    sys.path.insert(0, str(_experiments_dir))

from fin_analyzer.analytics.flags import RedFlag
from fin_analyzer.analytics.peers import PeerStat
from fin_analyzer.analytics.ratios import RatioValue, compute_ratios
from fin_analyzer.analytics.scores import ScoreResult, compute_scores
from fin_analyzer.edgar.facts import FactValue
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.guard import verify_numbers
from fin_analyzer.insight.ledger import Ledger, LedgerEntry, build_ledger, format_value
from fin_analyzer.insight.sections import SECTIONS, get_section
from run_guard_ablation import CSV_COLUMNS, load_ablation_companies, run_ablation
from summarise import load_ablation_results, summarise_results
from template_report import generate_template_section


@pytest.fixture
def sample_company() -> Company:
    return Company(
        ticker="AAPL",
        cik=320193,
        name="Apple Inc.",
        sic=3571,
        sic_description="Electronic Computers",
    )


@pytest.fixture
def sample_facts_and_ledger(sample_company: Company) -> tuple[dict[int, dict[str, FactValue]], Ledger]:
    fy = 2023
    facts = {
        2022: {
            "revenue": FactValue("revenue", 2022, 394_328_000_000.0, "USD", "us-gaap:Revenues", "a1", date(2022, 9, 30)),
            "gross_profit": FactValue("gross_profit", 2022, 170_782_000_000.0, "USD", "us-gaap:GrossProfit", "a1", date(2022, 9, 30)),
            "operating_income": FactValue("operating_income", 2022, 119_437_000_000.0, "USD", "us-gaap:OperatingIncomeLoss", "a1", date(2022, 9, 30)),
            "net_income": FactValue("net_income", 2022, 99_803_000_000.0, "USD", "us-gaap:NetIncomeLoss", "a1", date(2022, 9, 30)),
            "total_assets": FactValue("total_assets", 2022, 352_755_000_000.0, "USD", "us-gaap:Assets", "a1", date(2022, 9, 30)),
            "current_assets": FactValue("current_assets", 2022, 135_405_000_000.0, "USD", "us-gaap:AssetsCurrent", "a1", date(2022, 9, 30)),
            "current_liabilities": FactValue("current_liabilities", 2022, 153_982_000_000.0, "USD", "us-gaap:LiabilitiesCurrent", "a1", date(2022, 9, 30)),
            "total_liabilities": FactValue("total_liabilities", 2022, 302_083_000_000.0, "USD", "us-gaap:Liabilities", "a1", date(2022, 9, 30)),
            "equity": FactValue("equity", 2022, 50_672_000_000.0, "USD", "us-gaap:StockholdersEquity", "a1", date(2022, 9, 30)),
            "operating_cash_flow": FactValue("operating_cash_flow", 2022, 122_151_000_000.0, "USD", "us-gaap:NetCashProvidedByUsedInOperatingActivities", "a1", date(2022, 9, 30)),
            "capex": FactValue("capex", 2022, 10_708_000_000.0, "USD", "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", "a1", date(2022, 9, 30)),
            "cash": FactValue("cash", 2022, 23_646_000_000.0, "USD", "us-gaap:CashAndCashEquivalentsAtCarryingValue", "a1", date(2022, 9, 30)),
            "inventory": FactValue("inventory", 2022, 4_946_000_000.0, "USD", "us-gaap:InventoryNet", "a1", date(2022, 9, 30)),
            "receivables": FactValue("receivables", 2022, 28_184_000_000.0, "USD", "us-gaap:AccountsReceivableNetCurrent", "a1", date(2022, 9, 30)),
            "long_term_debt": FactValue("long_term_debt", 2022, 98_959_000_000.0, "USD", "us-gaap:LongTermDebtNoncurrent", "a1", date(2022, 9, 30)),
            "interest_expense": FactValue("interest_expense", 2022, 2_931_000_000.0, "USD", "us-gaap:InterestExpense", "a1", date(2022, 9, 30)),
        },
        2023: {
            "revenue": FactValue("revenue", 2023, 383_285_000_000.0, "USD", "us-gaap:Revenues", "a2", date(2023, 9, 30)),
            "gross_profit": FactValue("gross_profit", 2023, 169_148_000_000.0, "USD", "us-gaap:GrossProfit", "a2", date(2023, 9, 30)),
            "operating_income": FactValue("operating_income", 2023, 114_301_000_000.0, "USD", "us-gaap:OperatingIncomeLoss", "a2", date(2023, 9, 30)),
            "net_income": FactValue("net_income", 2023, 96_995_000_000.0, "USD", "us-gaap:NetIncomeLoss", "a2", date(2023, 9, 30)),
            "total_assets": FactValue("total_assets", 2023, 352_583_000_000.0, "USD", "us-gaap:Assets", "a2", date(2023, 9, 30)),
            "current_assets": FactValue("current_assets", 2023, 143_566_000_000.0, "USD", "us-gaap:AssetsCurrent", "a2", date(2023, 9, 30)),
            "current_liabilities": FactValue("current_liabilities", 2023, 145_308_000_000.0, "USD", "us-gaap:LiabilitiesCurrent", "a2", date(2023, 9, 30)),
            "total_liabilities": FactValue("total_liabilities", 2023, 290_437_000_000.0, "USD", "us-gaap:Liabilities", "a2", date(2023, 9, 30)),
            "equity": FactValue("equity", 2023, 62_146_000_000.0, "USD", "us-gaap:StockholdersEquity", "a2", date(2023, 9, 30)),
            "operating_cash_flow": FactValue("operating_cash_flow", 2023, 110_543_000_000.0, "USD", "us-gaap:NetCashProvidedByUsedInOperatingActivities", "a2", date(2023, 9, 30)),
            "capex": FactValue("capex", 2023, 10_959_000_000.0, "USD", "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", "a2", date(2023, 9, 30)),
            "cash": FactValue("cash", 2023, 29_965_000_000.0, "USD", "us-gaap:CashAndCashEquivalentsAtCarryingValue", "a2", date(2023, 9, 30)),
            "inventory": FactValue("inventory", 2023, 6_331_000_000.0, "USD", "us-gaap:InventoryNet", "a2", date(2023, 9, 30)),
            "receivables": FactValue("receivables", 2023, 29_508_000_000.0, "USD", "us-gaap:AccountsReceivableNetCurrent", "a2", date(2023, 9, 30)),
            "long_term_debt": FactValue("long_term_debt", 2023, 95_281_000_000.0, "USD", "us-gaap:LongTermDebtNoncurrent", "a2", date(2023, 9, 30)),
            "interest_expense": FactValue("interest_expense", 2023, 3_933_000_000.0, "USD", "us-gaap:InterestExpense", "a2", date(2023, 9, 30)),
        },
    }

    ratios = compute_ratios(facts)
    scores = compute_scores(facts, fy)
    flags = [
        RedFlag(
            id="receivables_outpace_revenue",
            severity="warning",
            title="Receivables Outpacing Revenue",
            description="Accounts receivable growth exceeded revenue growth.",
            evidence_ids=["receivables.yoy_pct.FY2023", "revenue.yoy_pct.FY2023"],
        )
    ]
    peer_extras = {
        "gross_margin": PeerStat(value=44.1, percentile=85.0, peer_median=38.2, n=15),
        "operating_margin": PeerStat(value=29.8, percentile=90.0, peer_median=18.5, n=15),
        "roe": PeerStat(value=156.1, percentile=95.0, peer_median=22.0, n=15),
    }

    extras = {
        "scores": scores,
        "red_flags": flags,
        "peers": peer_extras,
        "net_tone": {"net_tone": 0.12, "uncertainty_share": 0.08},
    }
    ledger = build_ledger(sample_company, facts, ratios, fy, extras=extras)
    return facts, ledger


class TestExperimentsSuite:
    """Test suite covering deterministic template baseline, ablation experiments, and summariser."""

    def test_template_report_all_sections(
        self,
        sample_company: Company,
        sample_facts_and_ledger: tuple[dict[int, dict[str, FactValue]], Ledger],
    ) -> None:
        """Verify generate_template_section handles every canonical report section cleanly."""
        facts, ledger = sample_facts_and_ledger
        fy = 2023
        ratios = compute_ratios(facts)
        scores = compute_scores(facts, fy)

        for sec in SECTIONS:
            text = generate_template_section(
                company=sample_company,
                fy=fy,
                section=sec,
                ledger=ledger,
                facts=facts,
                ratios=ratios,
                scores=scores,
            )

            assert isinstance(text, str)
            assert len(text.strip()) > 50, f"Section {sec.id} generated empty/too short text"
            assert "None" not in text, f"Section {sec.id} leaked 'None'"
            assert not re.search(r"\bnan\b", text, re.IGNORECASE), f"Section {sec.id} leaked 'nan'"
            assert "NaN" not in text, f"Section {sec.id} leaked 'NaN'"

    def test_template_report_missing_inputs_no_crash(self, sample_company: Company) -> None:
        """Verify generate_template_section gracefully tolerates empty/None data structures."""
        empty_ledger = Ledger(entries=[])
        fy = 2023

        for sec in SECTIONS:
            # Pass empty ledger and all optional inputs as None
            text = generate_template_section(
                company=sample_company,
                fy=fy,
                section=sec,
                ledger=empty_ledger,
                facts=None,
                ratios=None,
                scores=None,
                flags=None,
            )

            assert isinstance(text, str)
            assert len(text.strip()) > 0
            assert "None" not in text
            assert not re.search(r"\bnan\b", text, re.IGNORECASE)
            assert "NaN" not in text

    def test_template_numbers_verified_by_guard(
        self,
        sample_company: Company,
        sample_facts_and_ledger: tuple[dict[int, dict[str, FactValue]], Ledger],
    ) -> None:
        """Verify that all numeric mentions quoted by the template generator are verified by the guard."""
        facts, ledger = sample_facts_and_ledger
        fy = 2023
        ratios = compute_ratios(facts)
        scores = compute_scores(facts, fy)

        for sec in SECTIONS:
            text = generate_template_section(
                company=sample_company,
                fy=fy,
                section=sec,
                ledger=ledger,
                facts=facts,
                ratios=ratios,
                scores=scores,
            )

            entries = ledger.slice(sec.tags, fy)
            guard_result = verify_numbers(text, entries)

            # Unsupported rate must be 0.0 (or None if no checkable numbers mentioned)
            if guard_result.unsupported_rate is not None:
                assert guard_result.unsupported_rate == 0.0, (
                    f"Section {sec.id} had unsupported rate {guard_result.unsupported_rate}. "
                    f"Mentions: {guard_result.mentions}"
                )

            # Ensure every checkable mention is verified
            unverified_mentions = [m for m in guard_result.mentions if m.status == "unverified"]
            assert len(unverified_mentions) == 0, (
                f"Section {sec.id} had unverified mentions: {unverified_mentions}"
            )

    def test_run_guard_ablation_synthetic(self, tmp_path: Path) -> None:
        """Verify run_ablation executes end-to-end in simulation mode and produces correct CSV schema."""
        out_csv = tmp_path / "test_ablation.csv"
        ref_csv = _experiments_dir / "reference_set.csv"

        records = run_ablation(
            reference_csv=ref_csv,
            output_csv=out_csv,
            simulate=True,
            seed=42,
            companies=["AAPL", "MSFT"],
            sections=["overview", "profitability"],
            conditions=["B0", "B1", "C3"],
            backends=["local", "openrouter"],
        )

        assert out_csv.is_file()
        assert len(records) > 0

        # Verify CSV column headers
        with out_csv.open("r", encoding="utf-8") as f:
            header_line = f.readline().strip()
            headers = header_line.split(",")
            assert headers == CSV_COLUMNS

        # Verify conditions are present
        conditions_found = {r["condition"] for r in records}
        assert conditions_found == {"B0", "B1", "C3"}

        # Verify H1: B1 unsupported rate < B0 unsupported rate
        b0_records = [r for r in records if r["condition"] == "B0"]
        b1_records = [r for r in records if r["condition"] == "B1"]
        c3_records = [r for r in records if r["condition"] == "C3"]

        b0_unsup = sum(r["n_unverified"] for r in b0_records) / sum(r["n_verified"] + r["n_unverified"] for r in b0_records)
        b1_unsup = sum(r["n_unverified"] for r in b1_records) / sum(r["n_verified"] + r["n_unverified"] for r in b1_records)
        c3_unsup = sum(r["n_unverified"] for r in c3_records) / sum(r["n_verified"] + r["n_unverified"] for r in c3_records)

        assert b1_unsup < b0_unsup
        assert c3_unsup == 0.0

    def test_summarise_produces_tables(self, tmp_path: Path) -> None:
        """Verify summarise_results processes ablation CSV and generates formatted Markdown tables."""
        actual_ablation_csv = _experiments_dir / "results" / "ablation_results.csv"
        assert actual_ablation_csv.is_file(), f"Missing ablation results CSV at {actual_ablation_csv}"

        out_summary_md = tmp_path / "E2_E5_summary_test.md"
        summary = summarise_results(csv_path=actual_ablation_csv, output_md_path=out_summary_md)

        assert summary["h1_supported"] is True
        assert summary["h2_supported"] is True
        assert summary["total_records"] == 1000
        assert summary["c3_unsupported_rate"] == 0.0

        assert out_summary_md.is_file()
        content = out_summary_md.read_text(encoding="utf-8")

        assert "# Evaluation Experiments E2–E5" in content
        assert "## 1. Executive Summary & Hypotheses Verification" in content
        assert "## 2. Condition Comparison (E2 & E3)" in content
        assert "## 3. Local vs Hosted Model Trade-offs (E4)" in content
        assert "## 4. Section-by-Section Performance Breakdown" in content
        assert "## 5. Non-LLM Baseline Evaluation (E5)" in content

    def test_load_ablation_companies(self) -> None:
        """Verify load_ablation_companies extracts the 20 canonical (ticker, fy) pairs."""
        ref_csv = _experiments_dir / "reference_set.csv"
        pairs = load_ablation_companies(ref_csv)

        assert len(pairs) == 20
        tickers = {p[0] for p in pairs}
        assert "AAPL" in tickers
        assert "MSFT" in tickers
        assert "NVDA" in tickers
        assert "WMT" in tickers
        assert "MRK" in tickers
        # Verify MRK is 2024
        mrk_pair = [p for p in pairs if p[0] == "MRK"][0]
        assert mrk_pair[1] == 2024
