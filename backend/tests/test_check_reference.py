"""Unit tests for Evaluation E1 reference set comparison and accuracy checking.

Covers:
- test_compare_flags_mismatch_and_missing
- test_compare_matching_within_tolerance
- test_relative_error_computation
- test_load_reference_csv
"""

from datetime import date
from pathlib import Path
import sys
import tempfile
import pytest

# Ensure experiments and backend/src are discoverable regardless of execution cwd
_repo_root = Path(__file__).resolve().parents[2]
_experiments_dir = _repo_root / "experiments"
if str(_experiments_dir) not in sys.path:
    sys.path.insert(0, str(_experiments_dir))

from check_reference import (
    RefResult,
    RefRow,
    compare,
    load_reference_set,
    run_accuracy_check,
)
from fin_analyzer.edgar.facts import FactValue


class TestCheckReference:
    """Test suite for reference set parsing and verification logic."""

    def test_compare_flags_mismatch_and_missing(self) -> None:
        """Verify compare correctly flags missing companies, missing fiscal years,

        missing financial items, and value deviations beyond tolerance.
        """
        ref_rows = [
            RefRow(ticker="AAPL", fy=2023, item="revenue", value_usd=383_285_000_000.0, source_page_note="p.48"),
            RefRow(ticker="AAPL", fy=2023, item="gross_profit", value_usd=169_148_000_000.0, source_page_note="p.48"),
            RefRow(ticker="AAPL", fy=2022, item="revenue", value_usd=394_328_000_000.0, source_page_note="p.48"),
            RefRow(ticker="UNKNOWN", fy=2023, item="revenue", value_usd=100.0, source_page_note="nonexistent"),
            RefRow(ticker="AAPL", fy=2023, item="net_income", value_usd=100_000_000_000.0, source_page_note="mismatch test"),
            RefRow(ticker="AAPL", fy=2023, item="equity", value_usd=50_000_000_000.0, source_page_note="sign test"),
        ]

        # Pipeline facts:
        # - AAPL 2023 has revenue (exact match)
        # - AAPL 2023 is missing gross_profit
        # - AAPL has no 2022 data
        # - UNKNOWN company is missing entirely
        # - AAPL 2023 net_income deviates significantly (pipeline has 80_000_000_000 vs ref 100_000_000_000)
        # - AAPL 2023 equity has opposing sign (pipeline has -50_000_000_000 vs ref +50_000_000_000)
        facts_by_ticker = {
            "AAPL": {
                2023: {
                    "revenue": FactValue(
                        item="revenue",
                        fiscal_year=2023,
                        value=383_285_000_000.0,
                        unit="USD",
                        concept="us-gaap:Revenues",
                        accession="accn-1",
                        period_end=date(2023, 9, 30),
                    ),
                    "net_income": FactValue(
                        item="net_income",
                        fiscal_year=2023,
                        value=80_000_000_000.0,
                        unit="USD",
                        concept="us-gaap:NetIncomeLoss",
                        accession="accn-1",
                        period_end=date(2023, 9, 30),
                    ),
                    "equity": FactValue(
                        item="equity",
                        fiscal_year=2023,
                        value=-50_000_000_000.0,
                        unit="USD",
                        concept="us-gaap:StockholdersEquity",
                        accession="accn-1",
                        period_end=date(2023, 9, 30),
                    ),
                }
            }
        }

        results = compare(ref_rows, facts_by_ticker, tolerance=0.005)
        assert len(results) == 6

        # 1. AAPL revenue -> Match
        assert results[0].match is True
        assert results[0].pipeline_value == 383_285_000_000.0
        assert results[0].rel_error == 0.0

        # 2. AAPL gross_profit -> Missing item
        assert results[1].match is False
        assert results[1].pipeline_value is None
        assert results[1].rel_error is None

        # 3. AAPL FY2022 -> Missing fiscal year
        assert results[2].match is False
        assert results[2].pipeline_value is None
        assert results[2].rel_error is None

        # 4. UNKNOWN ticker -> Missing company
        assert results[3].match is False
        assert results[3].pipeline_value is None
        assert results[3].rel_error is None

        # 5. AAPL net_income -> Mismatch beyond tolerance (20% rel error)
        assert results[4].match is False
        assert results[4].pipeline_value == 80_000_000_000.0
        assert results[4].rel_error == pytest.approx(0.20)

        # 6. AAPL equity -> Opposite sign mismatch
        assert results[5].match is False
        assert results[5].pipeline_value == -50_000_000_000.0
        assert results[5].rel_error == pytest.approx(2.0)

    def test_compare_matching_within_tolerance(self) -> None:
        """Verify compare identifies values matching exactly or within tolerance threshold."""
        ref_rows = [
            RefRow(ticker="MSFT", fy=2023, item="revenue", value_usd=1000.0, source_page_note="exact"),
            RefRow(ticker="MSFT", fy=2023, item="gross_profit", value_usd=1000.0, source_page_note="+0.4% diff"),
            RefRow(ticker="MSFT", fy=2023, item="operating_income", value_usd=1000.0, source_page_note="-0.4% diff"),
            RefRow(ticker="MSFT", fy=2023, item="net_income", value_usd=1000.0, source_page_note="+0.6% diff (fails 0.5%)"),
            RefRow(ticker="MCD", fy=2023, item="equity", value_usd=-4707.0, source_page_note="negative deficit match"),
            RefRow(ticker="ZERO", fy=2023, item="capex", value_usd=0.0, source_page_note="zero match"),
        ]

        facts_by_ticker = {
            "MSFT": {
                2023: {
                    "revenue": 1000.0,
                    "gross_profit": 1004.0,  # 0.4% error <= 0.5% tolerance -> match
                    "operating_income": 996.0,  # 0.4% error <= 0.5% tolerance -> match
                    "net_income": 1006.0,  # 0.6% error > 0.5% tolerance -> mismatch
                }
            },
            "MCD": {
                2023: {
                    "equity": -4707.0,  # Exact negative match
                }
            },
            "ZERO": {
                2023: {
                    "capex": 0.0,  # Exact zero match
                }
            },
        }

        # Default tolerance = 0.005 (0.5%)
        results = compare(ref_rows, facts_by_ticker, tolerance=0.005)

        assert results[0].match is True
        assert results[0].rel_error == 0.0

        assert results[1].match is True
        assert results[1].rel_error == pytest.approx(0.004)

        assert results[2].match is True
        assert results[2].rel_error == pytest.approx(0.004)

        assert results[3].match is False
        assert results[3].rel_error == pytest.approx(0.006)

        assert results[4].match is True
        assert results[4].rel_error == 0.0

        assert results[5].match is True
        assert results[5].rel_error == 0.0

        # Custom tolerance = 0.01 (1.0%)
        results_relaxed = compare([ref_rows[3]], facts_by_ticker, tolerance=0.01)
        assert results_relaxed[0].match is True

    def test_relative_error_computation(self) -> None:
        """Verify relative error math handles positive, negative, zero values and casing."""
        ref_rows = [
            RefRow(ticker="tst", fy=2023, item="REV", value_usd=500.0, source_page_note="case test"),
            RefRow(ticker="TST", fy=2023, item="zero_ref", value_usd=0.0, source_page_note="zero ref non-zero pipe"),
            RefRow(ticker="TST", fy=2023, item="neg_match", value_usd=-200.0, source_page_note="negative rel error"),
        ]

        facts_by_ticker = {
            "TST": {
                2023: {
                    "rev": 502.5,  # 2.5 / 500 = 0.005
                    "zero_ref": 12.0,  # ref=0, pipe=12 -> rel_error=12.0
                    "neg_match": -199.0,  # 1.0 / 200 = 0.005
                }
            }
        }

        results = compare(ref_rows, facts_by_ticker, tolerance=0.005)

        # Case normalization and exact tolerance boundary
        assert results[0].match is True
        assert results[0].rel_error == pytest.approx(0.005)

        # Zero reference with non-zero pipeline
        assert results[1].match is False
        assert results[1].rel_error == 12.0

        # Negative values relative error
        assert results[2].match is True
        assert results[2].rel_error == pytest.approx(0.005)

    def test_load_reference_csv(self) -> None:
        """Verify load_reference_set cleans strings, strips whitespace, and parses numeric fields."""
        # 1. Test parsing from temporary CSV with extra whitespace
        csv_content = """ticker,fy,item,value_usd,source_page_note
  AAPL  ,  2023  ,  revenue  ,  383285000000.0  ,  Consolidated Operations p.48  
# Comment line to ignore
MSFT, 2023 , Gross_Profit , 146052000000.0 , p. 64 Gross Margin 
MCD , 2023 , equity , -4707000000.0 , p. 43 Deficit 
"""
        with tempfile.NamedTemporaryFile("w+", suffix=".csv", delete=False) as tf:
            tf.write(csv_content)
            temp_path = Path(tf.name)

        try:
            parsed = load_reference_set(temp_path)
            assert len(parsed) == 3

            assert parsed[0].ticker == "AAPL"
            assert parsed[0].fy == 2023
            assert parsed[0].item == "revenue"
            assert parsed[0].value_usd == 383_285_000_000.0
            assert parsed[0].source_page_note == "Consolidated Operations p.48"

            assert parsed[1].ticker == "MSFT"
            assert parsed[1].fy == 2023
            assert parsed[1].item == "gross_profit"
            assert parsed[1].value_usd == 146_052_000_000.0

            assert parsed[2].ticker == "MCD"
            assert parsed[2].value_usd == -4_707_000_000.0
        finally:
            temp_path.unlink(missing_ok=True)

        # 2. Test loading project reference_set.csv
        actual_csv = _repo_root / "experiments" / "reference_set.csv"
        assert actual_csv.is_file(), f"Missing {actual_csv}"

        real_rows = load_reference_set(actual_csv)
        assert len(real_rows) == 160

        unique_tickers = {r.ticker for r in real_rows}
        assert len(unique_tickers) == 20
        assert "AAPL" in unique_tickers
        assert "MSFT" in unique_tickers
        assert "NVDA" in unique_tickers
        assert "WMT" in unique_tickers
        assert "MCD" in unique_tickers

        # Verify all 8 canonical items are represented
        items_set = {r.item for r in real_rows}
        expected_items = {
            "revenue",
            "gross_profit",
            "operating_income",
            "net_income",
            "total_assets",
            "total_liabilities",
            "equity",
            "operating_cash_flow",
        }
        assert items_set == expected_items

        # 3. Test invalid rows raise appropriate errors
        bad_csv = "ticker,fy,item,value_usd,source_page_note\nAAPL,not_an_int,revenue,100,p.1\n"
        with tempfile.NamedTemporaryFile("w+", suffix=".csv", delete=False) as tf_bad:
            tf_bad.write(bad_csv)
            bad_path = Path(tf_bad.name)
        try:
            with pytest.raises(ValueError, match="Invalid fiscal year"):
                load_reference_set(bad_path)
        finally:
            bad_path.unlink(missing_ok=True)

    def test_ref_result_to_dict(self) -> None:
        """Verify RefResult.to_dict serialization contains expected keys."""
        row = RefRow(ticker="AAPL", fy=2023, item="revenue", value_usd=383_285_000_000.0, source_page_note="p.48")
        res = RefResult(row=row, pipeline_value=383_285_000_000.0, rel_error=0.0, match=True)
        d = res.to_dict()

        assert d["ticker"] == "AAPL"
        assert d["fy"] == 2023
        assert d["item"] == "revenue"
        assert d["ref_value"] == 383_285_000_000.0
        assert d["pipeline_value"] == 383_285_000_000.0
        assert d["rel_error"] == 0.0
        assert d["match"] is True
        assert d["source_page_note"] == "p.48"

    def test_run_accuracy_check_end_to_end(self, tmp_path: Path) -> None:
        """Verify run_accuracy_check executes end-to-end and writes formatted report."""
        ref_csv = _repo_root / "experiments" / "reference_set.csv"
        out_md = tmp_path / "E1_test.md"

        summary = run_accuracy_check(
            csv_path=ref_csv,
            output_md_path=out_md,
            tolerance=0.005,
        )

        # In offline testing, only companies with local fixtures (AAPL, MSFT, WMT = 24 rows)
        # are populated, while un-cached companies are reported as missing.
        assert summary["total"] == 160
        assert summary["matches"] >= 24
        assert summary["agreement_rate"] >= 24 / 160
        assert out_md.is_file()

        content = out_md.read_text(encoding="utf-8")
        assert "# Evaluation E1: Reference Set and Data-Accuracy Check" in content
        assert "Overall Agreement Rate" in content
        assert "Discrepancies and Missing Concepts Analysis" in content

        # Verify 100% agreement on a subset reference CSV where local fixtures exist (AAPL, MSFT, WMT)
        subset_csv = tmp_path / "subset_reference.csv"
        raw_lines = ref_csv.read_text(encoding="utf-8").splitlines()
        header = raw_lines[0]
        fixture_rows = [
            line for line in raw_lines[1:]
            if line.strip() and line.split(",")[0].strip() in {"AAPL", "MSFT", "WMT"}
        ]
        subset_csv.write_text("\n".join([header] + fixture_rows) + "\n", encoding="utf-8")
        subset_out_md = tmp_path / "E1_subset.md"

        subset_summary = run_accuracy_check(
            csv_path=subset_csv,
            output_md_path=subset_out_md,
            tolerance=0.005,
        )

        assert subset_summary["total"] == 24
        assert subset_summary["matches"] == 24
        assert subset_summary["mismatches"] == 0
        assert subset_summary["missing"] == 0
        assert subset_summary["agreement_rate"] == 1.0
        assert subset_out_md.is_file()
