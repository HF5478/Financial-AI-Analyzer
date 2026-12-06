"""Tests for GET /api/sectors and the SIC major-group sector grouping behind the heat map.

Covers:
- Response shape: sector, sic_group, count, companies[] (CompanyResponse fields), sorted by count desc.
- Every coverage ticker appears in exactly one group; count equals len(companies).
- Groups below SECTOR_MIN_COMPANIES are merged into a single "Other" group.
- Friendly labels from SIC_MAJOR_GROUP_LABELS, with fallback to the most common sic_description.
"""

from __future__ import annotations

from collections import Counter

import pytest
from fastapi.testclient import TestClient

from fin_analyzer.api.main import app
from fin_analyzer.api.routes_companies import (
    OTHER_SECTOR_LABEL,
    OTHER_SIC_GROUP,
    SECTOR_MIN_COMPANIES,
    build_sector_groups,
    get_coverage_list,
)
from fin_analyzer.edgar.coverage_list import Company


@pytest.fixture
def client() -> TestClient:
    """Return FastAPI TestClient instance."""
    return TestClient(app)


@pytest.fixture
def sectors(client: TestClient) -> list[dict]:
    """Fetch GET /api/sectors once per test and assert the call succeeded."""
    resp = client.get("/api/sectors")
    assert resp.status_code == 200
    return resp.json()


def _company(ticker: str, sic: int, desc: str = "Some Industry") -> Company:
    return Company(ticker=ticker, cik=1000 + len(ticker), name=f"{ticker} Inc.", sic=sic, sic_description=desc)


# ============================================================================
# Endpoint contract against the bundled coverage list
# ============================================================================


def test_sectors_response_shape(sectors: list[dict]) -> None:
    """Each group carries sector, sic_group, count and CompanyResponse-shaped companies."""
    assert isinstance(sectors, list)
    assert len(sectors) > 0
    for group in sectors:
        assert set(group.keys()) == {"sector", "sic_group", "count", "companies"}
        assert isinstance(group["sector"], str) and group["sector"]
        assert isinstance(group["sic_group"], str)
        assert isinstance(group["count"], int)
        assert group["count"] == len(group["companies"])
        for company in group["companies"]:
            assert set(company.keys()) == {"ticker", "name", "cik", "sic", "sic_description"}


def test_sectors_sorted_by_count_desc(sectors: list[dict]) -> None:
    """Groups are ordered largest first."""
    counts = [g["count"] for g in sectors]
    assert counts == sorted(counts, reverse=True)


def test_every_coverage_ticker_in_exactly_one_group(sectors: list[dict]) -> None:
    """Grouping is a partition of the coverage list: no ticker lost or duplicated."""
    coverage = get_coverage_list()
    grouped = [c["ticker"] for g in sectors for c in g["companies"]]
    assert len(grouped) == len(coverage)
    assert Counter(grouped) == Counter(c.ticker for c in coverage)
    assert sum(g["count"] for g in sectors) == len(coverage)


def test_sic_group_matches_company_sic_major_group(sectors: list[dict]) -> None:
    """Non-'other' groups hold only companies whose SIC major group equals sic_group."""
    for group in sectors:
        if group["sic_group"] == OTHER_SIC_GROUP:
            continue
        assert len(group["sic_group"]) == 2 and group["sic_group"].isdigit()
        for company in group["companies"]:
            assert f"{company['sic'] // 100:02d}" == group["sic_group"]


def test_small_groups_are_merged_into_other(sectors: list[dict]) -> None:
    """Only the 'Other' group may have fewer than SECTOR_MIN_COMPANIES members."""
    others = [g for g in sectors if g["sic_group"] == OTHER_SIC_GROUP]
    assert len(others) == 1
    assert others[0]["sector"] == OTHER_SECTOR_LABEL
    for group in sectors:
        if group["sic_group"] != OTHER_SIC_GROUP:
            assert group["count"] >= SECTOR_MIN_COMPANIES


def test_known_major_groups_use_friendly_labels(sectors: list[dict]) -> None:
    """Common SIC major groups are labelled from the hand-written dict, not raw SIC text."""
    by_group = {g["sic_group"]: g["sector"] for g in sectors}
    assert by_group["73"] == "Business Services & Software"
    assert by_group["28"] == "Chemicals & Pharma"
    assert by_group["36"] == "Electronics & Semiconductors"


def test_companies_sorted_by_ticker_within_group(sectors: list[dict]) -> None:
    """Companies inside a tile are listed alphabetically by ticker."""
    for group in sectors:
        tickers = [c["ticker"] for c in group["companies"]]
        assert tickers == sorted(tickers)


# ============================================================================
# Pure grouping logic (synthetic companies, no file I/O)
# ============================================================================


def test_build_sector_groups_empty_input() -> None:
    assert build_sector_groups([]) == []


def test_groups_use_major_group_and_friendly_label() -> None:
    companies = [
        _company("AAA", 3571, "Electronic Computers"),
        _company("BBB", 3572, "Computer Storage Devices"),
        _company("CCC", 3577, "Computer Peripheral Equipment"),
    ]
    groups = build_sector_groups(companies)
    assert len(groups) == 1
    assert groups[0].sic_group == "35"
    assert groups[0].sector == "Industrial Machinery & Computers"
    assert groups[0].count == 3
    assert [c.ticker for c in groups[0].companies] == ["AAA", "BBB", "CCC"]


def test_unlisted_major_group_falls_back_to_most_common_description() -> None:
    # SIC major group 97 is not in the friendly-label dict.
    companies = [
        _company("A1", 9711, "National Security"),
        _company("A2", 9721, "National Security"),
        _company("A3", 9721, "Space Research"),
    ]
    groups = build_sector_groups(companies)
    assert groups[0].sic_group == "97"
    assert groups[0].sector == "National Security"


def test_small_groups_merge_into_other_and_sort_by_count() -> None:
    companies = [
        _company("X1", 2834, "Pharmaceutical Preparations"),
        _company("X2", 2834, "Pharmaceutical Preparations"),
        _company("X3", 2834, "Pharmaceutical Preparations"),
        _company("Y1", 1311, "Crude Petroleum"),  # group 13, only 1 company
        _company("Y2", 4911, "Electric Services"),  # group 49, only 1 company
    ]
    groups = build_sector_groups(companies)
    assert [g.sic_group for g in groups] == ["28", OTHER_SIC_GROUP]
    other = groups[-1]
    assert other.sector == OTHER_SECTOR_LABEL
    assert other.count == 2
    assert {c.ticker for c in other.companies} == {"Y1", "Y2"}


def test_all_small_groups_yield_single_other_group() -> None:
    companies = [_company("P1", 2834), _company("Q1", 3571), _company("R1", 4911)]
    groups = build_sector_groups(companies)
    assert len(groups) == 1
    assert groups[0].sic_group == OTHER_SIC_GROUP
    assert groups[0].count == 3


def test_group_at_threshold_is_not_merged() -> None:
    companies = [_company(f"T{i}", 7372) for i in range(SECTOR_MIN_COMPANIES)]
    groups = build_sector_groups(companies)
    assert len(groups) == 1
    assert groups[0].sic_group == "73"
    assert groups[0].count == SECTOR_MIN_COMPANIES
