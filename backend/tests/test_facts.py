"""Unit tests for XBRL concept mapping, fiscal-year alignment, and EDGAR facts ingestion.

Acceptance criteria:
- test_revenue_fallback_concept
- test_flow_item_requires_annual_duration
- test_latest_filed_value_wins
- test_fiscal_year_alignment_january_year_end
- test_gross_profit_derived_when_untagged
- test_fetch_company_facts_url_and_caching
- test_align_annual_facts_on_fixture_apple
- test_missing_concepts_omitted_not_zero
"""

from datetime import date
import json
from pathlib import Path
import pytest
import respx
import httpx

from fin_analyzer.edgar import (
    AnnualFacts,
    FactValue,
    align_annual_facts,
    fetch_company_facts,
    load_concept_map,
)
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.storage.cache import Cache


FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def mock_cache(tmp_path: Path) -> Cache:
    return Cache(tmp_path / "test_cache.sqlite")


@pytest.fixture
def sec_client(mock_cache: Cache) -> SecClient:
    return SecClient(user_agent="TestRunner test@example.com", cache=mock_cache)


def test_load_concept_map_structure() -> None:
    """Verify that load_concept_map loads the 33 canonical items with correct fields."""
    cmap = load_concept_map()
    assert isinstance(cmap, dict)
    assert len(cmap) == 33

    assert "revenue" in cmap
    assert cmap["revenue"]["type"] == "flow"
    assert cmap["revenue"]["unit"] == "USD"
    assert "Revenues" in cmap["revenue"]["concepts"]
    assert "RevenueFromContractWithCustomerExcludingAssessedTax" in cmap["revenue"]["concepts"]

    assert "gross_profit" in cmap
    assert cmap["gross_profit"]["derivation"] == "revenue - cost_of_revenue"

    assert "total_liabilities" in cmap
    assert cmap["total_liabilities"]["derivation"] == "LiabilitiesAndStockholdersEquity - equity"

    assert "shares_outstanding" in cmap
    assert cmap["shares_outstanding"]["unit"] == "shares"


def test_load_concept_map_missing_file_raises_error() -> None:
    """Verify FileNotFoundError is raised for a non-existent concept map path."""
    with pytest.raises(FileNotFoundError):
        load_concept_map("/non/existent/path/concept_map.yaml")


def test_fact_value_frozen() -> None:
    """FactValue must be an immutable frozen dataclass."""
    fv = FactValue(
        item="revenue",
        fiscal_year=2024,
        value=100.0,
        unit="USD",
        concept="us-gaap:Revenues",
        accession="0001-24-0001",
        period_end=date(2024, 9, 28),
    )
    with pytest.raises(Exception):
        fv.value = 200.0  # type: ignore[misc]


def test_fetch_company_facts_url_and_caching(tmp_path: Path) -> None:
    """test_fetch_company_facts_url_and_caching: verifies URL formatting and caching."""
    cache = Cache(tmp_path / "cache.sqlite")
    client = SecClient("TestUser test@example.com", cache)

    cik = 320193  # Apple
    expected_url = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"
    mock_payload = {"cik": cik, "entityName": "Apple Inc.", "facts": {}}

    with respx.mock(assert_all_called=False) as respx_mock:
        route = respx_mock.get(expected_url).respond(json=mock_payload)

        # First call fetches via HTTP
        data1 = fetch_company_facts(client, cik)
        assert route.call_count == 1
        assert data1["entityName"] == "Apple Inc."

        # Second call hits SQLite cache without network
        data2 = fetch_company_facts(client, cik)
        assert route.call_count == 1
        assert data2["entityName"] == "Apple Inc."


def test_revenue_fallback_concept() -> None:
    """Company tagging only RevenueFromContractWithCustomerExcludingAssessedTax resolves to revenue."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                # Notice Revenues is completely absent
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 500_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                }
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 in aligned
    assert "revenue" in aligned[2024]

    rev = aligned[2024]["revenue"]
    assert rev.value == 500_000_000.0
    assert "RevenueFromContractWithCustomerExcludingAssessedTax" in rev.concept
    assert rev.concept == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert rev.concept == "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
    assert rev.fiscal_year == 2024
    assert rev.period_end == date(2024, 9, 30)


def test_flow_item_requires_annual_duration() -> None:
    """Flow items require duration between 350 and 380 days; quarterly facts are ignored."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            # Quarterly fact: 91 days
                            {
                                "start": "2024-07-01",
                                "end": "2024-09-30",
                                "val": 100_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            },
                            # Annual fact: 365 days
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 400_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            },
                        ]
                    }
                }
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 in aligned
    assert "revenue" in aligned[2024]
    # Must pick the annual fact (400M), not the quarterly fact (100M)
    assert aligned[2024]["revenue"].value == 400_000_000.0


def test_quarterly_only_flow_item_is_omitted() -> None:
    """If only a quarterly fact is present for a flow item, it must be excluded."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2024-07-01",
                                "end": "2024-09-30",
                                "val": 100_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                }
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    # Since only quarterly revenue was present, revenue must NOT be in aligned[2024]
    if 2024 in aligned:
        assert "revenue" not in aligned[2024]


def test_latest_filed_value_wins() -> None:
    """Restated comparative or amended 10-K/A replaces earlier reported value."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            # Original 10-K filing
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 100_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            },
                            # Restated comparative reported in subsequent 2025 10-K filing
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 105_000_000,
                                "accn": "0000012345-25-000002",
                                "fy": 2025,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2025-10-31",
                            },
                        ]
                    }
                }
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 in aligned
    rev = aligned[2024]["revenue"]
    assert rev.value == 105_000_000.0
    assert rev.accession == "0000012345-25-000002"


def test_fiscal_year_alignment_january_year_end() -> None:
    """WMT period ending 2025-01-31 is labelled FY2025, consecutive years without gaps."""
    wmt_fixture_path = FIXTURES_DIR / "WMT_companyfacts.json"
    with open(wmt_fixture_path, "r", encoding="utf-8") as f:
        wmt_facts = json.load(f)

    aligned = align_annual_facts(wmt_facts, years=range(2019, 2026))

    # All years from 2019 to 2025 must be present without gaps
    expected_years = [2019, 2020, 2021, 2022, 2023, 2024, 2025]
    assert sorted(list(aligned.keys())) == expected_years

    # Verify period end for FY2025 is 2025-01-31
    assert aligned[2025]["revenue"].period_end == date(2025, 1, 31)
    assert aligned[2025]["revenue"].fiscal_year == 2025

    # Verify period end for FY2024 is 2024-01-31
    assert aligned[2024]["revenue"].period_end == date(2024, 1, 31)
    assert aligned[2024]["revenue"].fiscal_year == 2024


def test_gross_profit_derived_when_untagged() -> None:
    """Gross profit is derived as revenue - cost_of_revenue when GrossProfit tag is absent."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 1_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                },
                "CostOfGoodsAndServicesSold": {
                    "units": {
                        "USD": [
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 600_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                },
                # GrossProfit is untagged!
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 in aligned
    assert "gross_profit" in aligned[2024]
    gp = aligned[2024]["gross_profit"]
    assert gp.value == 400_000.0
    assert "derived" in gp.concept
    assert gp.concept == "derived"
    assert gp.period_end == date(2024, 9, 30)


def test_total_liabilities_derived_when_untagged() -> None:
    """Total liabilities is derived as LiabilitiesAndStockholdersEquity - equity when Liabilities is absent."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "LiabilitiesAndStockholdersEquity": {
                    "units": {
                        "USD": [
                            {
                                "end": "2024-09-30",
                                "val": 1_000_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                },
                "StockholdersEquity": {
                    "units": {
                        "USD": [
                            {
                                "end": "2024-09-30",
                                "val": 400_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                },
                # Liabilities is untagged!
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 in aligned
    assert "total_liabilities" in aligned[2024]
    tl = aligned[2024]["total_liabilities"]
    assert tl.value == 600_000.0
    assert "derived" in tl.concept
    assert tl.period_end == date(2024, 9, 30)


def test_missing_concepts_omitted_not_zero() -> None:
    """Untagged and underivable concepts are omitted from the dict, never set to 0.0."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 100_000,
                                "accn": "0000012345-24-000001",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-K",
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                }
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 in aligned
    fy24 = aligned[2024]

    # Revenue is present
    assert "revenue" in fy24

    # Capex, inventory, receivables, long_term_debt, etc. were not reported
    for missing_item in ("capex", "inventory", "receivables", "long_term_debt", "gross_profit"):
        assert missing_item not in fy24
        # Verify no item has value 0.0 inserted silently
        for item, fact in fy24.items():
            if item == missing_item:
                pytest.fail(f"Item {missing_item} was injected as {fact}!")


def test_align_annual_facts_on_fixture_apple() -> None:
    """Verify alignment on real trimmed Apple fixture for FY2019-FY2025."""
    aapl_fixture_path = FIXTURES_DIR / "AAPL_companyfacts.json"
    with open(aapl_fixture_path, "r", encoding="utf-8") as f:
        aapl_facts = json.load(f)

    aligned = align_annual_facts(aapl_facts, years=range(2019, 2026))

    expected_years = [2019, 2020, 2021, 2022, 2023, 2024, 2025]
    for y in expected_years:
        assert y in aligned

    fy24 = aligned[2024]

    # Apple FY2024 ground truth numbers from 10-K
    # Revenue: $391,035,000,000
    assert fy24["revenue"].value == 391_035_000_000.0
    assert fy24["revenue"].period_end == date(2024, 9, 28)
    assert fy24["revenue"].unit == "USD"

    # Net income: $93,736,000,000
    assert fy24["net_income"].value == 93_736_000_000.0

    # Operating income: $123,216,000,000
    assert fy24["operating_income"].value == 123_216_000_000.0

    # Gross profit: $180,683,000,000
    assert fy24["gross_profit"].value == 180_683_000_000.0

    # Total assets: $364,980,000,000
    assert fy24["total_assets"].value == 364_980_000_000.0

    # Total liabilities: $308,030,000,000
    assert fy24["total_liabilities"].value == 308_030_000_000.0

    # Stockholders' equity: $56,950,000,000
    assert fy24["equity"].value == 56_950_000_000.0

    # Operating cash flow: $118,254,000,000
    assert fy24["operating_cash_flow"].value == 118_254_000_000.0

    # Capex: $9,447,000,000
    assert fy24["capex"].value == 9_447_000_000.0

    # Shares outstanding: 15,115,823,000
    assert fy24["shares_outstanding"].value == 15_115_823_000.0
    assert fy24["shares_outstanding"].unit == "shares"


def test_align_annual_facts_on_fixture_microsoft() -> None:
    """Verify alignment on real trimmed Microsoft fixture for FY2019-FY2025."""
    msft_fixture_path = FIXTURES_DIR / "MSFT_companyfacts.json"
    with open(msft_fixture_path, "r", encoding="utf-8") as f:
        msft_facts = json.load(f)

    aligned = align_annual_facts(msft_facts, years=range(2019, 2026))

    expected_years = [2019, 2020, 2021, 2022, 2023, 2024, 2025]
    for y in expected_years:
        assert y in aligned

    fy24 = aligned[2024]

    # Microsoft FY2024 period end is June 30
    assert fy24["revenue"].period_end == date(2024, 6, 30)

    # MSFT FY2024 revenue: $245,122,000,000
    assert fy24["revenue"].value == 245_122_000_000.0

    # MSFT FY2024 net income: $88,136,000,000
    assert fy24["net_income"].value == 88_136_000_000.0


def test_non_10k_filings_are_ignored() -> None:
    """Forms other than 10-K and 10-K/A (e.g. 10-Q, 8-K) must be filtered out."""
    facts_json = {
        "cik": 12345,
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2023-10-01",
                                "end": "2024-09-30",
                                "val": 999_000_000,
                                "accn": "0000012345-24-000099",
                                "fy": 2024,
                                "fp": "FY",
                                "form": "10-Q",  # NOT 10-K!
                                "filed": "2024-11-01",
                            }
                        ]
                    }
                }
            }
        },
    }

    aligned = align_annual_facts(facts_json, years=range(2024, 2025))
    assert 2024 not in aligned or "revenue" not in aligned.get(2024, {})
