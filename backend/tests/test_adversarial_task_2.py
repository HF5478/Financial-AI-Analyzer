"""
Adversarial and boundary test suite for Task 2:
- Company CoverageList dataclass & SIC filtering (fin_analyzer.edgar.coverage_list)
- load_coverage_list CSV parser with financial institution exclusion
- find_company 5-tier search ranking with regex/metacharacter robustness
- build_coverage_list SEC integration script with mocked SEC endpoints

Focuses on boundary transitions, immutability guarantees, fuzzed queries,
malformed CSVs, regex injection safety, Unicode preservation, and error recovery.
"""

from __future__ import annotations

import csv
import dataclasses
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import (
    Company,
    find_company,
    is_financial,
    load_coverage_list,
)
import fin_analyzer.edgar as edgar_pkg


# ============================================================================
# 1. Module Exports & Contract Invariants
# ============================================================================


class TestCoverageListExportsContract:
    def test_coverage_list_exports_from_edgar_coverage_list(self):
        """Verify core symbols are exported from fin_analyzer.edgar.coverage_list."""
        import fin_analyzer.edgar.coverage_list as u_mod

        assert hasattr(u_mod, "Company")
        assert hasattr(u_mod, "is_financial")
        assert hasattr(u_mod, "load_coverage_list")
        assert hasattr(u_mod, "find_company")
        assert callable(u_mod.is_financial)
        assert callable(u_mod.load_coverage_list)
        assert callable(u_mod.find_company)

    def test_coverage_list_reexports_from_edgar_package(self):
        """Verify core symbols are re-exported from fin_analyzer.edgar package."""
        assert hasattr(edgar_pkg, "Company")
        assert hasattr(edgar_pkg, "is_financial")
        assert hasattr(edgar_pkg, "load_coverage_list")
        assert hasattr(edgar_pkg, "find_company")

        assert edgar_pkg.Company is Company
        assert edgar_pkg.is_financial is is_financial
        assert edgar_pkg.load_coverage_list is load_coverage_list
        assert edgar_pkg.find_company is find_company

    def test_all_list_in_edgar_package(self):
        """Verify __all__ exposes required symbols."""
        if hasattr(edgar_pkg, "__all__"):
            assert "Company" in edgar_pkg.__all__
            assert "is_financial" in edgar_pkg.__all__
            assert "load_coverage_list" in edgar_pkg.__all__
            assert "find_company" in edgar_pkg.__all__


# ============================================================================
# 2. is_financial Adversarial & Boundary Tests
# ============================================================================


class TestIsFinancialAdversarial:
    @pytest.mark.parametrize(
        ("sic", "expected"),
        [
            # Boundary values
            (5999, False),  # Immediate predecessor of financial range
            (6000, True),   # Inclusive lower bound
            (6001, True),   # Lower bound + 1
            (6798, True),   # Upper bound - 1
            (6799, True),   # Inclusive upper bound
            (6800, False),  # Immediate successor of financial range
        ],
    )
    def test_exact_boundary_transitions(self, sic: int, expected: bool):
        """Verify strict inclusive boundary [6000, 6799] transitions."""
        assert is_financial(sic) is expected

    @pytest.mark.parametrize(
        "sic",
        [
            6021,  # National Commercial Banks (JPMorgan, Bank of America)
            6022,  # State Commercial Banks
            6035,  # Savings Institutions
            6141,  # Personal Credit Institutions
            6211,  # Security Brokers & Dealers (Goldman Sachs, Morgan Stanley)
            6282,  # Investment Advice
            6311,  # Life Insurance
            6321,  # Accident & Health Insurance
            6331,  # Fire, Marine & Casualty Insurance (Berkshire, Travelers)
            6798,  # Real Estate Investment Trusts
            6799,  # Investors, NEC
        ],
    )
    def test_standard_financial_institutions(self, sic: int):
        """Verify typical financial industry SIC codes return True."""
        assert is_financial(sic) is True

    @pytest.mark.parametrize(
        "sic",
        [
            100,   # Agricultural Production Crops
            1311,  # Crude Petroleum & Natural Gas (ExxonMobil)
            2000,  # Food and Kindred Products
            2834,  # Pharmaceutical Preparations (Eli Lilly, Pfizer)
            3571,  # Electronic Computers (Apple)
            3674,  # Semiconductors (NVIDIA)
            3711,  # Motor Vehicles (Tesla)
            4512,  # Air Transportation (American Airlines)
            4813,  # Telephone Communications (AT&T)
            5311,  # Department Stores
            5331,  # Variety Stores (Walmart)
            7370,  # Computer Programming / Services
            7372,  # Prepackaged Software (Microsoft)
            8742,  # Management Consulting Services
            9999,  # Nonclassifiable Establishments
        ],
    )
    def test_standard_non_financial_industries(self, sic: int):
        """Verify non-financial commercial and tech SIC codes return False."""
        assert is_financial(sic) is False

    @pytest.mark.parametrize(
        "sic",
        [
            -999999999,
            -6000,
            -1,
            0,
            1,
            9999,
            10000,
            999999999,
        ],
    )
    def test_extreme_and_negative_sic_values(self, sic: int):
        """Verify extreme integers, zeros, and negative values return False."""
        assert is_financial(sic) is False

    @pytest.mark.parametrize(
        ("raw_input", "expected"),
        [
            ("6000", True),
            ("6799", True),
            ("6021", True),
            ("5999", False),
            ("6800", False),
            ("3571", False),
            (6000.0, True),
            (6799.0, True),
            (5999.9, False),
            (6800.1, False),
        ],
    )
    def test_numeric_coercion_support(self, raw_input: Any, expected: bool):
        """Verify strings and floats convertible to int behave consistently."""
        assert is_financial(raw_input) is expected

    @pytest.mark.parametrize(
        "invalid_val",
        [
            None,
            "financial",
            "6000_SIC",
            "",
            [],
            {},
            object(),
        ],
    )
    def test_non_coercible_types_safe_handling(self, invalid_val: Any):
        """Verify non-numeric or malformed values return False without crashing."""
        assert is_financial(invalid_val) is False


# ============================================================================
# 3. Company Dataclass Invariants
# ============================================================================


class TestCompanyInvariantsAdversarial:
    def test_company_is_dataclass_and_frozen(self):
        """Verify Company is a frozen dataclass."""
        assert dataclasses.is_dataclass(Company)
        params = getattr(Company, "__dataclass_params__", None)
        assert params is not None
        assert params.frozen is True

    def test_company_field_names_and_types(self):
        """Verify fields match the exact interface specification."""
        fields = {f.name: f.type for f in dataclasses.fields(Company)}
        assert "ticker" in fields
        assert "cik" in fields
        assert "name" in fields
        assert "sic" in fields
        assert "sic_description" in fields

    def test_company_immutability_attribute_assignment(self):
        """Verify attribute mutation is rejected with FrozenInstanceError."""
        c = Company(
            ticker="AAPL",
            cik=320193,
            name="Apple Inc.",
            sic=3571,
            sic_description="Electronic Computers",
        )

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            c.ticker = "MSFT"  # type: ignore[misc]

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            c.cik = 789019  # type: ignore[misc]

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            c.name = "Modified Name"  # type: ignore[misc]

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            c.sic = 6021  # type: ignore[misc]

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            c.sic_description = "Banking"  # type: ignore[misc]

    def test_company_immutability_dynamic_setattr_and_del(self):
        """Verify dynamic attribute creation and deletion are prohibited."""
        c = Company(
            ticker="NVDA",
            cik=1045810,
            name="NVIDIA Corporation",
            sic=3674,
            sic_description="Semiconductors",
        )

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            setattr(c, "ticker", "AMD")

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            setattr(c, "new_property", 42)

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            del c.ticker

    def test_company_equality_and_hashing(self):
        """Verify frozen Company instances have value equality and proper hashing."""
        c1 = Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers")
        c2 = Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers")
        c3 = Company("AAPL", 320193, "Apple Inc.", 3571, "Different Description")

        assert c1 == c2
        assert hash(c1) == hash(c2)
        assert c1 != c3

        # Set deduplication
        company_set = {c1, c2, c3}
        assert len(company_set) == 2
        assert c1 in company_set
        assert c3 in company_set

        # Dict key capability
        company_map = {c1: "val1"}
        company_map[c2] = "val2"
        assert len(company_map) == 1
        assert company_map[c1] == "val2"

    def test_company_inequality_on_individual_fields(self):
        """Verify inequality if any individual field differs."""
        base = Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers")

        assert base != Company("AAPL_DIFF", 320193, "Apple Inc.", 3571, "Electronic Computers")
        assert base != Company("AAPL", 999999, "Apple Inc.", 3571, "Electronic Computers")
        assert base != Company("AAPL", 320193, "Different Name", 3571, "Electronic Computers")
        assert base != Company("AAPL", 320193, "Apple Inc.", 7372, "Electronic Computers")
        assert base != Company("AAPL", 320193, "Apple Inc.", 3571, "Different Description")
        assert base != "AAPL"
        assert base is not None

    def test_company_cik_zero_padded_formatting(self):
        """Verify cik is stored as an integer and formats cleanly to standard 10-digit EDGAR CIK."""
        c = Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers")
        assert isinstance(c.cik, int)
        assert c.cik == 320193
        assert f"{c.cik:010d}" == "0000320193"

    def test_company_unicode_and_special_characters(self):
        """Verify Company handles Unicode characters, accents, and punctuation."""
        c = Company(
            ticker="OR",
            cik=999999,
            name="L'Oréal S.A.",
            sic=2844,
            sic_description="Perfumes, Cosmetics & Other Toilet Preparations",
        )
        assert c.name == "L'Oréal S.A."
        assert "L'Oréal" in repr(c)
        assert "2844" in repr(c)


# ============================================================================
# 4. load_coverage_list Adversarial & Edge Cases
# ============================================================================


class TestLoadCoverageListAdversarial:
    def test_path_type_interchangeability(self, tmp_path: Path):
        """Verify load_coverage_list accepts both pathlib.Path and string path."""
        csv_content = (
            "ticker,cik,name,sic,sic_description\n"
            "AAPL,320193,Apple Inc.,3571,Electronic Computers\n"
            "MSFT,789019,Microsoft Corporation,7372,Services-Prepackaged Software\n"
        )
        csv_file = tmp_path / "coverage_list.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        res_path = load_coverage_list(csv_file)
        res_str = load_coverage_list(str(csv_file))

        assert res_path == res_str
        assert len(res_path) == 2

    def test_nonexistent_file_raises_filenotfound(self, tmp_path: Path):
        """Verify FileNotFoundError is raised for missing file or directory."""
        missing = tmp_path / "does_not_exist.csv"
        with pytest.raises(FileNotFoundError):
            load_coverage_list(missing)

        with pytest.raises(FileNotFoundError):
            load_coverage_list(tmp_path)  # Directory, not file

    def test_sic_filtering_positions(self, tmp_path: Path):
        """Verify banks/financials are filtered out regardless of position in file."""
        csv_content = (
            "ticker,cik,name,sic,sic_description\n"
            "JPM,19617,JPMorgan Chase & Co.,6021,National Commercial Banks\n"  # Start (bank) -> excluded
            "AAPL,320193,Apple Inc.,3571,Electronic Computers\n"                # Middle -> kept
            "GS,886982,Goldman Sachs Group Inc.,6211,Security Brokers\n"        # Middle (broker) -> excluded
            "WMT,104169,Walmart Inc.,5331,Retail Stores\n"                      # Middle -> kept
            "TRV,86144,The Travelers Companies Inc.,6331,Insurance\n"           # Middle (insurance) -> excluded
            "MSFT,789019,Microsoft Corp,7372,Prepackaged Software\n"            # Middle -> kept
            "SPG,1063761,Simon Property Group Inc.,6798,REITs\n"                # End (REIT) -> excluded
        )
        p = tmp_path / "filter_positions.csv"
        p.write_text(csv_content, encoding="utf-8")

        coverage_list = load_coverage_list(p)
        tickers = [c.ticker for c in coverage_list]
        assert tickers == ["AAPL", "WMT", "MSFT"]
        assert "JPM" not in tickers
        assert "GS" not in tickers
        assert "TRV" not in tickers
        assert "SPG" not in tickers

    def test_boundary_sics_5999_6000_6799_6800(self, tmp_path: Path):
        """Verify companies at boundary SIC codes 5999, 6000, 6799, 6800."""
        csv_content = (
            "ticker,cik,name,sic,sic_description\n"
            "KEEP_LOW,111111,Retail Predecessor,5999,Misc Retail\n"          # 5999 -> Kept
            "DROP_LOW,222222,Commercial Bank Lower,6000,Commercial Banks\n"  # 6000 -> Excluded
            "DROP_HIGH,333333,Investors Upper,6799,Investors NEC\n"          # 6799 -> Excluded
            "KEEP_HIGH,444444,Post Financial Co,6800,Post Financial\n"       # 6800 -> Kept
        )
        p = tmp_path / "boundary.csv"
        p.write_text(csv_content, encoding="utf-8")

        coverage_list = load_coverage_list(p)
        tickers = [c.ticker for c in coverage_list]
        assert tickers == ["KEEP_LOW", "KEEP_HIGH"]

    def test_all_financial_csv_returns_empty_list(self, tmp_path: Path):
        """Verify an input containing only financial companies returns an empty list."""
        csv_content = (
            "ticker,cik,name,sic,sic_description\n"
            "JPM,19617,JPMorgan Chase & Co.,6021,National Commercial Banks\n"
            "BAC,70858,Bank of America Corp,6021,National Commercial Banks\n"
            "MS,895421,Morgan Stanley,6211,Security Brokers\n"
            "CB,896157,Chubb Limited,6331,Fire Marine Insurance\n"
        )
        p = tmp_path / "all_financial.csv"
        p.write_text(csv_content, encoding="utf-8")

        assert load_coverage_list(p) == []

    def test_all_non_financial_csv_returns_all(self, tmp_path: Path):
        """Verify an input containing only non-financials retains every record in order."""
        csv_content = (
            "ticker,cik,name,sic,sic_description\n"
            "AAPL,320193,Apple Inc.,3571,Electronic Computers\n"
            "MSFT,789019,Microsoft Corp,7372,Software\n"
            "GOOGL,1652044,Alphabet Inc.,7370,Services\n"
            "TSLA,1318605,Tesla Inc.,3711,Automotive\n"
        )
        p = tmp_path / "all_non_fin.csv"
        p.write_text(csv_content, encoding="utf-8")

        coverage_list = load_coverage_list(p)
        assert len(coverage_list) == 4
        assert [c.ticker for c in coverage_list] == ["AAPL", "MSFT", "GOOGL", "TSLA"]

    def test_empty_csv_and_header_only(self, tmp_path: Path):
        """Verify 0-byte file and header-only CSV return empty lists gracefully."""
        empty_file = tmp_path / "empty.csv"
        empty_file.write_text("", encoding="utf-8")
        assert load_coverage_list(empty_file) == []

        header_only = tmp_path / "header_only.csv"
        header_only.write_text("ticker,cik,name,sic,sic_description\n", encoding="utf-8")
        assert load_coverage_list(header_only) == []

        header_with_newlines = tmp_path / "header_newlines.csv"
        header_with_newlines.write_text("ticker,cik,name,sic,sic_description\n\n\n", encoding="utf-8")
        assert load_coverage_list(header_with_newlines) == []

    def test_missing_required_columns_raises_error(self, tmp_path: Path):
        """Verify missing cik or sic columns raises ValueError."""
        missing_cik = tmp_path / "missing_cik.csv"
        missing_cik.write_text("ticker,name,sic,sic_description\nAAPL,Apple,3571,Computers\n")
        with pytest.raises(ValueError):
            load_coverage_list(missing_cik)

        missing_sic = tmp_path / "missing_sic.csv"
        missing_sic.write_text("ticker,cik,name,sic_description\nAAPL,320193,Apple,Computers\n")
        with pytest.raises(ValueError):
            load_coverage_list(missing_sic)

    def test_extra_columns_tolerated(self, tmp_path: Path):
        """Verify extraneous columns in CSV do not break parsing."""
        csv_content = (
            "ticker,cik,name,sic,sic_description,sector,market_cap,country\n"
            "AAPL,320193,Apple Inc.,3571,Electronic Computers,Information Tech,3.5T,USA\n"
        )
        p = tmp_path / "extra_cols.csv"
        p.write_text(csv_content, encoding="utf-8")

        coverage_list = load_coverage_list(p)
        assert len(coverage_list) == 1
        assert coverage_list[0].ticker == "AAPL"
        assert coverage_list[0].cik == 320193
        assert coverage_list[0].sic == 3571

    def test_messy_whitespace_and_empty_rows(self, tmp_path: Path):
        """Verify whitespace trimming around headers and values and blank row skipping."""
        csv_content = (
            "  ticker  ,  CIK  ,  Name  ,  SIC  ,  SIC_Description  \n"
            "\n"
            "   NVDA   ,   0001045810   ,   NVIDIA Corporation   ,   3674   ,   Semiconductors   \n"
            "\n"
            "   ,   ,   ,   ,   \n"  # Row with empty ticker -> skipped
            "   WMT   ,   104169   ,   Walmart Inc.   ,   5331   ,   Variety Stores   \n"
        )
        p = tmp_path / "messy.csv"
        p.write_text(csv_content, encoding="utf-8")

        coverage_list = load_coverage_list(p)
        assert len(coverage_list) == 2

        nvda = coverage_list[0]
        assert nvda.ticker == "NVDA"
        assert nvda.cik == 1045810
        assert nvda.name == "NVIDIA Corporation"
        assert nvda.sic == 3674
        assert nvda.sic_description == "Semiconductors"

        wmt = coverage_list[1]
        assert wmt.ticker == "WMT"
        assert wmt.cik == 104169

    def test_unicode_accents_and_quoted_names(self, tmp_path: Path):
        """Verify UTF-8 encoding handles accented characters and commas inside quotes."""
        csv_content = (
            'ticker,cik,name,sic,sic_description\n'
            'OR,999001,"L\'Oréal S.A.",2844,"Perfumes, Cosmetics & Toiletries"\n'
            'NESN,999002,"Nestlé S.A.",2000,Food & Beverage\n'
            'T,732717,"AT&T Inc.",4813,Telephone Communications\n'
            'JNJ,200406,"Johnson & Johnson",2834,Pharmaceuticals\n'
        )
        p = tmp_path / "unicode.csv"
        p.write_text(csv_content, encoding="utf-8")

        coverage_list = load_coverage_list(p)
        assert len(coverage_list) == 4
        names = [c.name for c in coverage_list]
        assert "L'Oréal S.A." in names
        assert "Nestlé S.A." in names
        assert "AT&T Inc." in names
        assert "Johnson & Johnson" in names
        assert coverage_list[0].sic_description == "Perfumes, Cosmetics & Toiletries"


# ============================================================================
# 5. find_company Search & 5-Tier Ranking Adversarial Tests
# ============================================================================


class TestFindCompanyAdversarial:
    @pytest.fixture
    def test_coverage_list(self) -> list[Company]:
        return [
            Company("AA", 1001, "Alcoa Corporation", 3334, "Primary Production of Aluminum"),
            Company("AAL", 1002, "American Airlines Group Inc.", 4512, "Air Transportation"),
            Company("BAA", 1003, "Banner Corporation", 3000, "Industrial Products"),
            Company("XYZ", 1004, "AA Industrial Solutions Inc.", 7370, "Computer Services"),
            Company("ZZZ", 1005, "Global Tech AA Systems Corp", 7372, "Prepackaged Software"),
            Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers"),
            Company("MSFT", 789019, "Microsoft Corporation", 7372, "Prepackaged Software"),
            Company("AMD", 2488, "Advanced Micro Devices Inc.", 3674, "Semiconductors"),
            Company("AMAT", 6951, "Applied Materials Inc.", 3674, "Semiconductors"),
            Company("A", 1090872, "Agilent Technologies Inc.", 3826, "Laboratory Apparatus"),
            Company("T", 732717, "AT&T Inc.", 4813, "Telephone Communications"),
            Company("MMM", 66740, "3M Company", 3841, "Surgical & Medical"),
            Company("BRK.B", 1067983, "Berkshire Hathaway Inc.", 6798, "Holding"),
        ]

    def test_empty_and_whitespace_queries(self, test_coverage_list: list[Company]):
        """Verify empty, whitespace-only, or newline-only queries return an empty list."""
        assert find_company("", test_coverage_list) == []
        assert find_company("   ", test_coverage_list) == []
        assert find_company("\t\n\r", test_coverage_list) == []
        assert find_company(" \u00a0 ", test_coverage_list) == []

    def test_empty_coverage_list(self):
        """Verify querying an empty coverage_list returns an empty list without error."""
        assert find_company("AAPL", []) == []

    def test_no_matches_found(self, test_coverage_list: list[Company]):
        """Verify non-existent ticker or name query returns an empty list."""
        assert find_company("NONEXISTENT_QUERY_12345", test_coverage_list) == []
        assert find_company("ZZZZZZZ", test_coverage_list) == []

    @pytest.mark.parametrize(
        "query",
        ["aapl", "AAPL", "AaPl", "aApL", "  AAPL  ", "\tAAPL\n"],
    )
    def test_case_insensitivity_and_whitespace_trimming(self, query: str, test_coverage_list: list[Company]):
        """Verify search is case-insensitive and trims surrounding whitespace."""
        results = find_company(query, test_coverage_list)
        assert len(results) >= 1
        assert results[0].ticker == "AAPL"

    def test_ranking_order_priority(self):
        """Verify exact ranking priority across all 5 tiers:

        1. Exact ticker match (AA)
        2. Ticker prefix match (AAL)
        3. Ticker substring match (BAA)
        4. Name prefix match (XYZ: 'AA Industrial...')
        5. Name substring match (ZZZ: 'Global Tech AA Systems...')
        """
        isolated_coverage_list = [
            # Put them in scrambled order in input
            Company("ZZZ", 1005, "Global Tech AA Systems Corp", 7372, "Software"),        # Tier 5: name substring
            Company("BAA", 1003, "Banner Corporation", 3000, "Industrial Products"),     # Tier 3: ticker substring
            Company("XYZ", 1004, "AA Industrial Solutions Inc.", 7370, "Services"),       # Tier 4: name prefix
            Company("AAL", 1002, "American Airlines Group Inc.", 4512, "Air Transport"),  # Tier 2: ticker prefix
            Company("AA", 1001, "Alcoa Corporation", 3334, "Aluminum"),                  # Tier 1: exact ticker
        ]

        results = find_company("AA", isolated_coverage_list)
        tickers = [c.ticker for c in results]

        # Verify all 5 matching categories are present
        assert tickers == ["AA", "AAL", "BAA", "XYZ", "ZZZ"]
        assert tickers[0] == "AA", "Exact ticker match must rank 1st"
        assert tickers[1] == "AAL", "Ticker prefix match must rank 2nd"
        assert tickers[2] == "BAA", "Ticker substring match must rank 3rd"
        assert tickers[3] == "XYZ", "Name prefix match must rank 4th"
        assert tickers[4] == "ZZZ", "Name substring match must rank 5th"

    def test_ticker_exact_beats_name_exact_or_prefix(self):
        """Verify ticker exact match strictly takes priority over name matches."""
        c1 = Company("ORCL", 1, "Oracle Corporation", 7372, "Software")
        c2 = Company("PART", 2, "ORCL Partner Systems Inc.", 7370, "Services")
        coverage_list = [c2, c1]  # Put name match first in coverage_list

        results = find_company("ORCL", coverage_list)
        assert len(results) == 2
        assert results[0].ticker == "ORCL"
        assert results[1].ticker == "PART"

    def test_ticker_prefix_beats_name_prefix(self):
        """Verify ticker prefix takes priority over name prefix."""
        c1 = Company("AMZN", 1, "Amazon.com Inc.", 5961, "Retail")
        c2 = Company("XYZ", 2, "AMZ Logistics Corp", 4210, "Trucking")
        coverage_list = [c2, c1]

        results = find_company("AMZ", coverage_list)
        assert len(results) == 2
        assert results[0].ticker == "AMZN"
        assert results[1].ticker == "XYZ"

    @pytest.mark.parametrize(
        "fuzz_query",
        [
            ".*",
            "[A-Z]+",
            "^AAPL$",
            "AAPL|MSFT",
            "(AAPL)",
            "\\d+",
            "{1,3}",
            "$^",
            "(?i)",
            "[a-z]",
            "[",
            "]",
            "*",
            "+",
            "?",
            "\\",
            "\\\\",
            "(?:foo|bar)",
            "(?=.*)",
        ],
    )
    def test_regex_metacharacters_do_not_crash(self, fuzz_query: str, test_coverage_list: list[Company]):
        """Verify regex metacharacters and invalid regex patterns do not raise exceptions."""
        # Should execute safely without raising re.error
        results = find_company(fuzz_query, test_coverage_list)
        assert isinstance(results, list)

    def test_punctuation_and_symbol_queries(self, test_coverage_list: list[Company]):
        """Verify companies with punctuation in ticker or name can be retrieved."""
        # AT&T Inc. (Ticker: T)
        res_att = find_company("AT&T", test_coverage_list)
        assert len(res_att) >= 1
        assert res_att[0].ticker == "T"

        # 3M Company (Ticker: MMM)
        res_3m = find_company("3M", test_coverage_list)
        assert len(res_3m) >= 1
        assert res_3m[0].ticker == "MMM"

        # BRK.B
        res_brk = find_company("BRK.B", test_coverage_list)
        assert len(res_brk) >= 1
        assert res_brk[0].ticker == "BRK.B"

    def test_find_company_does_not_mutate_coverage_list(self, test_coverage_list: list[Company]):
        """Verify find_company does not mutate the order or elements of the input coverage_list."""
        original_order = list(test_coverage_list)
        _ = find_company("AA", test_coverage_list)
        assert test_coverage_list == original_order


# ============================================================================
# 6. build_coverage_list Script Mocked SEC Integration Adversarial Tests
# ============================================================================


class TestBuildCoverageListMockedAdversarial:
    @pytest.fixture
    def mock_sec_tickers(self) -> dict[str, dict[str, Any]]:
        return {
            "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
            "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corp"},
            "2": {"cik_str": 19617, "ticker": "JPM", "title": "JPMorgan Chase & Co"},
            "3": {"cik_str": 104169, "ticker": "WMT", "title": "Walmart Inc."},
            "4": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire Hathaway Inc."},
            "5": {"cik_str": 789019, "ticker": "BF.B", "title": "Brown-Forman Corp"},
        }

    @pytest.fixture
    def mock_submissions(self) -> dict[int, dict[str, Any]]:
        return {
            # AAPL: Integer SIC (3571: Electronic Computers)
            320193: {
                "cik": "0000320193",
                "sic": 3571,
                "sicDescription": "Electronic Computers",
                "name": "Apple Inc.",
            },
            # MSFT: String SIC ("7372": Prepackaged Software)
            789019: {
                "cik": "0000789019",
                "sic": "7372",
                "sicDescription": "Services-Prepackaged Software",
                "name": "Microsoft Corp",
            },
            # JPM: Financial SIC ("6021": National Commercial Banks) -> Must be excluded!
            19617: {
                "cik": "0000019617",
                "sic": "6021",
                "sicDescription": "National Commercial Banks",
                "name": "JPMorgan Chase & Co",
            },
            # WMT: Standard retail (5331: Variety Stores)
            104169: {
                "cik": "0000104169",
                "sic": 5331,
                "sicDescription": "Retail-Variety Stores",
                "name": "Walmart Inc.",
            },
            # BRK-B: Financial holding (SIC 6798)
            1067983: {
                "cik": "0001067983",
                "sic": "6798",
                "sicDescription": "Real Estate Investment Trusts",
                "name": "Berkshire Hathaway Inc.",
            },
        }

    def test_fetch_ticker_to_cik_dot_and_dash_aliases(self, mock_sec_tickers: dict[str, dict[str, Any]]):
        """Verify fetch_ticker_to_cik correctly indexes both '.' and '-' aliases."""
        from scripts.build_coverage_list import fetch_ticker_to_cik

        mock_client = MagicMock(spec=SecClient)
        mock_client.get_json.return_value = mock_sec_tickers

        mapping = fetch_ticker_to_cik(mock_client)

        # Basic tickers
        assert mapping["AAPL"] == 320193
        assert mapping["MSFT"] == 789019

        # Dot / dash bidirectional alias mapping
        assert mapping["BRK-B"] == 1067983
        assert mapping["BRK.B"] == 1067983
        assert mapping["BF.B"] == 789019
        assert mapping["BF-B"] == 789019

    def test_build_coverage_list_filters_financials_end_to_end(
        self,
        tmp_path: Path,
        mock_sec_tickers: dict[str, dict[str, Any]],
        mock_submissions: dict[int, dict[str, Any]],
    ):
        """Verify build_coverage_list fetches SEC data, filters financials, and writes coverage_list CSV."""
        from scripts.build_coverage_list import build_coverage_list

        # 1. Prepare snapshot CSV
        snapshot_csv = tmp_path / "sp500_snapshot.csv"
        snapshot_csv.write_text(
            "ticker,name\n"
            "AAPL,Apple Inc.\n"
            "JPM,JPMorgan Chase & Co.\n"
            "MSFT,Microsoft Corporation\n"
            "WMT,Walmart Inc.\n"
            "BRK.B,Berkshire Hathaway Inc.\n",
            encoding="utf-8",
        )
        output_csv = tmp_path / "coverage_list.csv"

        # 2. Mock SecClient responses
        mock_client = MagicMock(spec=SecClient)

        def mock_get_json(url: str):
            if "company_tickers.json" in url:
                return mock_sec_tickers
            # Extract CIK from CIK##########.json
            for cik, sub_json in mock_submissions.items():
                if f"CIK{cik:010d}.json" in url:
                    return sub_json
            raise ValueError(f"Unexpected URL: {url}")

        mock_client.get_json.side_effect = mock_get_json

        # 3. Execute build_coverage_list
        records = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=mock_client,
        )

        # 4. Verify in-memory records
        recorded_tickers = [r["ticker"] for r in records]
        assert "AAPL" in recorded_tickers
        assert "MSFT" in recorded_tickers
        assert "WMT" in recorded_tickers
        assert "JPM" not in recorded_tickers, "JPMorgan (SIC 6021) must be filtered out!"
        assert "BRK.B" not in recorded_tickers, "Berkshire (SIC 6798) must be filtered out!"

        # 5. Verify generated CSV file on disk
        assert output_csv.exists()
        with output_csv.open("r", encoding="utf-8") as f:
            reader = list(csv.DictReader(f))
            csv_tickers = [row["ticker"] for row in reader]
            assert csv_tickers == ["AAPL", "MSFT", "WMT"]

        # 6. Verify load_coverage_list can parse the produced coverage_list.csv
        loaded_companies = load_coverage_list(output_csv)
        assert len(loaded_companies) == 3
        assert [c.ticker for c in loaded_companies] == ["AAPL", "MSFT", "WMT"]

    def test_build_coverage_list_handles_ticker_not_found(
        self,
        tmp_path: Path,
        mock_sec_tickers: dict[str, dict[str, Any]],
        mock_submissions: dict[int, dict[str, Any]],
    ):
        """Verify snapshot tickers absent from SEC tickers are skipped without crashing."""
        from scripts.build_coverage_list import build_coverage_list

        snapshot_csv = tmp_path / "snapshot_missing.csv"
        snapshot_csv.write_text(
            "ticker,name\n"
            "AAPL,Apple Inc.\n"
            "UNKNOWN_GHOST,Ghost Company Inc.\n"
            "MSFT,Microsoft Corporation\n",
            encoding="utf-8",
        )
        output_csv = tmp_path / "coverage_list.csv"

        mock_client = MagicMock(spec=SecClient)

        def mock_get_json(url: str):
            if "company_tickers.json" in url:
                return mock_sec_tickers
            if "CIK0000320193.json" in url:
                return mock_submissions[320193]
            if "CIK0000789019.json" in url:
                return mock_submissions[789019]
            raise ValueError(f"Unexpected URL: {url}")

        mock_client.get_json.side_effect = mock_get_json

        records = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=mock_client,
        )

        assert len(records) == 2
        assert [r["ticker"] for r in records] == ["AAPL", "MSFT"]

    def test_build_coverage_list_handles_missing_sic_in_submissions(
        self,
        tmp_path: Path,
        mock_sec_tickers: dict[str, dict[str, Any]],
    ):
        """Verify submissions with missing or None SIC are handled safely."""
        from scripts.build_coverage_list import build_coverage_list

        snapshot_csv = tmp_path / "snapshot_no_sic.csv"
        snapshot_csv.write_text("ticker,name\nAAPL,Apple Inc.\n", encoding="utf-8")
        output_csv = tmp_path / "coverage_list.csv"

        mock_client = MagicMock(spec=SecClient)
        mock_client.get_json.side_effect = [
            mock_sec_tickers,  # company_tickers
            {"cik": "0000320193", "name": "Apple Inc."},  # missing sic & sicDescription
        ]

        records = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=mock_client,
        )

        assert len(records) == 1
        assert records[0]["ticker"] == "AAPL"
        assert records[0]["sic"] == 0
        assert records[0]["sic_description"] == "Unknown"

    def test_build_coverage_list_dry_run_flag(
        self,
        tmp_path: Path,
        mock_sec_tickers: dict[str, dict[str, Any]],
        mock_submissions: dict[int, dict[str, Any]],
    ):
        """Verify dry_run returns records without writing output file to disk."""
        from scripts.build_coverage_list import build_coverage_list

        snapshot_csv = tmp_path / "snapshot.csv"
        snapshot_csv.write_text("ticker,name\nAAPL,Apple Inc.\n", encoding="utf-8")
        output_csv = tmp_path / "should_not_exist.csv"

        mock_client = MagicMock(spec=SecClient)
        mock_client.get_json.side_effect = [
            mock_sec_tickers,
            mock_submissions[320193],
        ]

        records = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=mock_client,
            dry_run=True,
        )

        assert len(records) == 1
        assert not output_csv.exists(), "Dry-run must not create or write the output file"

    def test_build_coverage_list_limit_parameter(
        self,
        tmp_path: Path,
        mock_sec_tickers: dict[str, dict[str, Any]],
        mock_submissions: dict[int, dict[str, Any]],
    ):
        """Verify limit parameter caps the number of processed companies."""
        from scripts.build_coverage_list import build_coverage_list

        snapshot_csv = tmp_path / "snapshot_limit.csv"
        snapshot_csv.write_text(
            "ticker,name\n"
            "AAPL,Apple Inc.\n"
            "MSFT,Microsoft Corporation\n"
            "WMT,Walmart Inc.\n",
            encoding="utf-8",
        )
        output_csv = tmp_path / "coverage_list_limit.csv"

        mock_client = MagicMock(spec=SecClient)
        mock_client.get_json.side_effect = [
            mock_sec_tickers,
            mock_submissions[320193],
        ]

        # Limit to 1
        records = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=mock_client,
            limit=1,
        )

        assert len(records) == 1
        assert records[0]["ticker"] == "AAPL"

    def test_build_coverage_list_cli_main(self, tmp_path: Path):
        """Verify main() CLI parser executes with arguments."""
        from scripts.build_coverage_list import main

        snapshot_csv = tmp_path / "cli_snapshot.csv"
        snapshot_csv.write_text("ticker,name\nAAPL,Apple Inc.\n", encoding="utf-8")
        output_csv = tmp_path / "cli_coverage_list.csv"

        with patch("scripts.build_coverage_list.build_coverage_list") as mock_build:
            mock_build.return_value = []
            code = main(["--input", str(snapshot_csv), "--output", str(output_csv), "--dry-run", "--limit", "5"])
            assert code == 0
            mock_build.assert_called_once_with(
                snapshot_path=snapshot_csv,
                output_path=output_csv,
                limit=5,
                dry_run=True,
            )
