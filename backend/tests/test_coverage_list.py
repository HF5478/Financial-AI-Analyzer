from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest
import respx
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import Company, find_company, is_financial, load_coverage_list
from fin_analyzer.storage.cache import Cache
from scripts.build_coverage_list import build_coverage_list, fetch_ticker_to_cik, load_snapshot_companies, main


def test_is_financial_bounds():
    # Inside 6000-6799 range -> True
    assert is_financial(6000) is True
    assert is_financial(6799) is True
    assert is_financial(6021) is True
    assert is_financial(6211) is True
    assert is_financial(6331) is True

    # Outside bounds -> False
    assert is_financial(5999) is False
    assert is_financial(6800) is False
    assert is_financial(3571) is False
    assert is_financial(7372) is False
    assert is_financial(0) is False
    assert is_financial(-1) is False


def test_company_frozen():
    company = Company(
        ticker="AAPL",
        cik=320193,
        name="Apple Inc.",
        sic=3571,
        sic_description="Electronic Computers",
    )
    assert company.ticker == "AAPL"
    assert company.cik == 320193
    assert company.name == "Apple Inc."
    assert company.sic == 3571
    assert company.sic_description == "Electronic Computers"

    with pytest.raises((FrozenInstanceError, AttributeError)):
        company.ticker = "MSFT"  # type: ignore[misc]

    with pytest.raises((FrozenInstanceError, AttributeError)):
        company.sic = 6021  # type: ignore[misc]


def test_load_coverage_list_excludes_financials(tmp_path: Path):
    csv_content = """ticker,cik,name,sic,sic_description
AAPL,320193,Apple Inc.,3571,Electronic Computers
JPM,19617,JPMorgan Chase & Co.,6021,National Commercial Banks
MSFT,789019,Microsoft Corp,7372,Services-Prepackaged Software
GS,886982,Goldman Sachs Group Inc,6211,Security Brokers & Dealers
WMT,104169,Walmart Inc.,5331,Retail-Variety Stores
"""
    csv_file = tmp_path / "test_coverage_list.csv"
    csv_file.write_text(csv_content, encoding="utf-8")

    coverage_list = load_coverage_list(csv_file)

    tickers = [c.ticker for c in coverage_list]
    assert tickers == ["AAPL", "MSFT", "WMT"]
    assert "JPM" not in tickers
    assert "GS" not in tickers

    # Verify Company attributes parsed cleanly
    aapl = coverage_list[0]
    assert aapl.ticker == "AAPL"
    assert aapl.cik == 320193
    assert aapl.name == "Apple Inc."
    assert aapl.sic == 3571
    assert aapl.sic_description == "Electronic Computers"


def test_load_coverage_list_robustness(tmp_path: Path):
    # Test path as str, whitespace around fields, UTF-8 BOM
    csv_content = "\ufeffticker, cik , name , sic , sic_description \n" "  NVDA , 1045810 , NVIDIA Corp , 3674 , Semiconductors \n"
    csv_file = tmp_path / "robust.csv"
    csv_file.write_text(csv_content, encoding="utf-8")

    coverage_list = load_coverage_list(str(csv_file))
    assert len(coverage_list) == 1
    nvda = coverage_list[0]
    assert nvda.ticker == "NVDA"
    assert nvda.cik == 1045810
    assert nvda.name == "NVIDIA Corp"
    assert nvda.sic == 3674
    assert nvda.sic_description == "Semiconductors"


def test_load_coverage_list_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_coverage_list("non_existent_file.csv")


def test_find_company_by_ticker_and_name():
    coverage_list = [
        Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers"),
        Company("MSFT", 789019, "Microsoft Corporation", 7372, "Services-Prepackaged Software"),
        Company("AMD", 2488, "Advanced Micro Devices Inc.", 3674, "Semiconductors"),
        Company("AMAT", 6951, "Applied Materials Inc.", 3674, "Semiconductors"),
        Company("A", 1090872, "Agilent Technologies Inc.", 3826, "Laboratory Apparatus"),
    ]

    # "aap" -> AAPL is ticker prefix
    results = find_company("aap", coverage_list)
    assert len(results) >= 1
    assert results[0].ticker == "AAPL"

    # "micro" -> MSFT (prefix on name) comes before AMD (substring in name)
    results_micro = find_company("micro", coverage_list)
    tickers_micro = [c.ticker for c in results_micro]
    assert tickers_micro == ["MSFT", "AMD"]

    # Case insensitivity
    assert find_company("MsFt", coverage_list)[0].ticker == "MSFT"
    assert find_company("aApL", coverage_list)[0].ticker == "AAPL"

    # Exact ticker match beats prefix
    results_a = find_company("a", coverage_list)
    assert results_a[0].ticker == "A"  # Exact ticker match first
    # Followed by prefix tickers AAPL, AMD, AMAT
    prefix_tickers = [c.ticker for c in results_a[1:4]]
    assert set(prefix_tickers) == {"AAPL", "AMD", "AMAT"}


def test_find_company_all_ranking_tiers():
    """Verify all 5 tiers of ranking in find_company:

    1. Exact ticker match
    2. Ticker prefix match
    3. Ticker substring match
    4. Name prefix match
    5. Name substring match
    """
    coverage_list = [
        # In coverage_list in reverse/scrambled order to test ranking precedence
        Company("YYY", 105, "Bobcat Holdings Inc.", 1000, "Diversified"),  # Name substring: "cat"
        Company("ZZZ", 104, "Cat Tracking Corp.", 1000, "Logistics"),  # Name prefix: "Cat"
        Company("ACAT", 103, "Arctic Power Corp.", 1000, "Motors"),  # Ticker substring: "CAT"
        Company("CATH", 102, "Cathay Logistics Inc.", 1000, "Air"),  # Ticker prefix: "CAT"
        Company("CAT", 101, "Caterpillar Inc.", 3531, "Machinery"),  # Exact ticker: "CAT"
    ]

    results = find_company("cat", coverage_list)
    tickers = [c.ticker for c in results]
    assert tickers == ["CAT", "CATH", "ACAT", "ZZZ", "YYY"]


def test_find_company_empty_or_whitespace():
    coverage_list = [Company("AAPL", 320193, "Apple Inc.", 3571, "Electronic Computers")]
    assert find_company("", coverage_list) == []
    assert find_company("   ", coverage_list) == []
    assert find_company("\t\n", coverage_list) == []


def test_find_company_regex_special_characters():
    coverage_list = [
        Company("AAPL", 320193, "Apple (Inc.) [US]", 3571, "Electronic Computers"),
        Company("TEST", 999999, "Special *+?^$ Company", 1000, "Mining"),
    ]
    # Regex characters should not crash and should search literal substrings
    assert find_company("(", coverage_list)[0].ticker == "AAPL"
    assert find_company("[US]", coverage_list)[0].ticker == "AAPL"
    assert find_company("*+?", coverage_list)[0].ticker == "TEST"
    assert find_company("^$", coverage_list)[0].ticker == "TEST"


def test_load_real_resources_coverage_list():
    resources_dir = Path(__file__).resolve().parent.parent / "resources"
    coverage_list_path = resources_dir / "coverage_list.csv"
    assert coverage_list_path.exists(), "coverage_list.csv should exist in resources"

    coverage_list = load_coverage_list(coverage_list_path)
    assert len(coverage_list) >= 50
    # Confirm no financial companies exist in the coverage_list
    for company in coverage_list:
        assert not is_financial(company.sic), f"{company.ticker} has financial SIC {company.sic}"

    tickers = {c.ticker for c in coverage_list}
    assert "AAPL" in tickers
    assert "MSFT" in tickers
    assert "NVDA" in tickers
    assert "JPM" not in tickers
    assert "BAC" not in tickers


@respx.mock
def test_build_coverage_list_script(tmp_path: Path):
    snapshot_csv = tmp_path / "test_snapshot.csv"
    snapshot_csv.write_text(
        "ticker,name\nAAPL,Apple Inc.\nMSFT,Microsoft Corp.\nJPM,JPMorgan Chase & Co.\n",
        encoding="utf-8",
    )
    output_csv = tmp_path / "output_coverage_list.csv"
    cache = Cache(tmp_path / "cache.sqlite")

    sec_tickers_data = {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "1": {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"},
        "2": {"cik_str": 19617, "ticker": "JPM", "title": "JPMORGAN CHASE & CO"},
    }
    respx.get("https://www.sec.gov/files/company_tickers.json").respond(200, json=sec_tickers_data)

    respx.get("https://data.sec.gov/submissions/CIK0000320193.json").respond(
        200,
        json={"name": "Apple Inc.", "sic": 3571, "sicDescription": "Electronic Computers"},
    )
    # Test SIC as string in MSFT
    respx.get("https://data.sec.gov/submissions/CIK0000789019.json").respond(
        200,
        json={"name": "Microsoft Corporation", "sic": "7372", "sicDescription": "Prepackaged Software"},
    )
    # Test financial SIC in JPM
    respx.get("https://data.sec.gov/submissions/CIK0000019617.json").respond(
        200,
        json={"name": "JPMorgan Chase & Co.", "sic": 6021, "sicDescription": "National Commercial Banks"},
    )

    with SecClient(user_agent="TestAgent test@test.com", cache=cache) as client:
        # Test dry-run
        records = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=client,
            dry_run=True,
        )
        assert len(records) == 2
        assert not output_csv.exists()

        # Test limit
        records_limit = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=client,
            limit=1,
            dry_run=True,
        )
        assert len(records_limit) == 1
        assert records_limit[0]["ticker"] == "AAPL"

        # Test full run with writing output
        records_full = build_coverage_list(
            snapshot_path=snapshot_csv,
            output_path=output_csv,
            client=client,
        )
        assert len(records_full) == 2
        assert output_csv.exists()

        loaded = load_coverage_list(output_csv)
        assert len(loaded) == 2
        assert [c.ticker for c in loaded] == ["AAPL", "MSFT"]
        assert loaded[1].sic == 7372


@respx.mock
def test_build_coverage_list_cli_main(tmp_path: Path):
    snapshot_csv = tmp_path / "cli_snapshot.csv"
    snapshot_csv.write_text("ticker,name\nAAPL,Apple Inc.\n", encoding="utf-8")
    output_csv = tmp_path / "cli_output.csv"

    respx.get("https://www.sec.gov/files/company_tickers.json").respond(
        200, json={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}
    )
    respx.get("https://data.sec.gov/submissions/CIK0000320193.json").respond(
        200, json={"name": "Apple Inc.", "sic": 3571, "sicDescription": "Electronic Computers"}
    )

    # Invoke main with CLI args
    exit_code = main(["--input", str(snapshot_csv), "--output", str(output_csv), "--limit", "1"])
    assert exit_code == 0
    assert output_csv.exists()
    loaded = load_coverage_list(output_csv)
    assert len(loaded) == 1
    assert loaded[0].ticker == "AAPL"
