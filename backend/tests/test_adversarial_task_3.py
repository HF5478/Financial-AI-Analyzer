"""
Adversarial and boundary test suite for Task 3:
- XBRL Concept Mapping & Fiscal-Year Alignment (fin_analyzer.edgar.facts)
- FactValue frozen dataclass immutability & type contract
- SecClient companyfacts fetching with 10-digit zero-padded CIK
- Concept map loading (default YAML/JSON and custom path overrides)
- Fiscal year alignment per D5 (period_end mapping, non-calendar fiscal years)
- Edge-case calendars: January/February year-ends (Walmart), 52/53-week shifts, leap years
- Flow duration boundary enforcement: strict [350, 380] days window
- Balance sheet instant items alignment
- Restatement handling and latest-filed rule (comparatives, 10-K/A, accession tie-breakers)
- Concept fallback hierarchy and deterministic derivation without silent zeroes
- Taxonomy namespaces (us-gaap vs dei) and unit handling
- Corrupt/malformed payload resilience and custom years filtering
"""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.facts import (
    AnnualFacts,
    FactValue,
    align_annual_facts,
    fetch_company_facts,
    load_concept_map,
)
import fin_analyzer.edgar as edgar_pkg


# ============================================================================
# Synthetic Test Fixture Helpers
# ============================================================================


def make_fact_entry(
    end: str,
    val: float | int | Any,
    fy: int,
    fp: str = "FY",
    form: str = "10-K",
    filed: str = "2024-11-01",
    accn: str = "0000320193-24-000106",
    start: str | None = None,
    unit: str = "USD",
) -> dict[str, Any]:
    """Create a single XBRL fact dictionary conforming to SEC EDGAR schema."""
    entry: dict[str, Any] = {
        "end": end,
        "val": val,
        "fy": fy,
        "fp": fp,
        "form": form,
        "filed": filed,
        "accn": accn,
        "unit": unit,
    }
    if start is not None:
        entry["start"] = start
    return entry


def build_companyfacts(
    facts_spec: dict[str, dict[str, list[dict[str, Any]]]],
    cik: int = 320193,
    entity_name: str = "Test Corporation",
) -> dict[str, Any]:
    """
    Construct a full SEC companyfacts JSON structure.
    facts_spec format:
    {
        "us-gaap": {
            "Revenues": [entry1, entry2],
            "Assets": [entry3],
        },
        "dei": {
            "EntityCommonStockSharesOutstanding": [entry4],
        }
    }
    """
    facts_dict: dict[str, Any] = {}
    for taxonomy, concepts in facts_spec.items():
        facts_dict[taxonomy] = {}
        for concept_name, entries in concepts.items():
            units_map: dict[str, list[dict[str, Any]]] = {}
            for e in entries:
                # Retain the unit field for grouping, but clean it before storing in units list
                entry_copy = dict(e)
                u = entry_copy.pop("unit", None)
                if not u:
                    if "Shares" in concept_name or taxonomy == "dei":
                        u = "shares"
                    else:
                        u = "USD"
                units_map.setdefault(u, []).append(entry_copy)
            facts_dict[taxonomy][concept_name] = {
                "label": concept_name,
                "description": f"Description for {concept_name}",
                "units": units_map,
            }
    return {
        "cik": cik,
        "entityName": entity_name,
        "facts": facts_dict,
    }


# ============================================================================
# 1. Module Exports & Contract Invariants
# ============================================================================


class TestFactsExportsContract:
    """Verify export contracts, dataclass immutability, and field specifications."""

    def test_facts_exports_from_facts_module(self):
        """Verify core symbols are exported from fin_analyzer.edgar.facts."""
        import fin_analyzer.edgar.facts as f_mod

        assert hasattr(f_mod, "FactValue")
        assert hasattr(f_mod, "align_annual_facts")
        assert hasattr(f_mod, "fetch_company_facts")
        assert hasattr(f_mod, "load_concept_map")
        assert callable(f_mod.align_annual_facts)
        assert callable(f_mod.fetch_company_facts)
        assert callable(f_mod.load_concept_map)

    def test_facts_reexports_from_edgar_package(self):
        """Verify core symbols are accessible or re-exported from fin_analyzer.edgar package."""
        if hasattr(edgar_pkg, "FactValue"):
            assert edgar_pkg.FactValue is FactValue
            assert edgar_pkg.align_annual_facts is align_annual_facts
            assert edgar_pkg.fetch_company_facts is fetch_company_facts
            assert edgar_pkg.load_concept_map is load_concept_map

    def test_fact_value_dataclass_fields(self):
        """Verify FactValue has exact required fields and frozen behavior."""
        assert dataclasses.is_dataclass(FactValue)
        fields = {f.name: f for f in dataclasses.fields(FactValue)}
        expected_fields = {
            "item",
            "fiscal_year",
            "value",
            "unit",
            "concept",
            "accession",
            "period_end",
        }
        assert expected_fields.issubset(fields.keys())

    @pytest.mark.parametrize(
        ("field", "new_val"),
        [
            ("item", "net_income"),
            ("fiscal_year", 2025),
            ("value", 999.0),
            ("unit", "EUR"),
            ("concept", "us-gaap:NetIncomeLoss"),
            ("accession", "0000000000-00-000000"),
            ("period_end", date(2025, 12, 31)),
        ],
    )
    def test_fact_value_frozen_immutability(self, field: str, new_val: Any):
        """Verify mutating any attribute on FactValue raises FrozenInstanceError."""
        fv = FactValue(
            item="revenue",
            fiscal_year=2024,
            value=100.0,
            unit="USD",
            concept="Revenues",
            accession="0000320193-24-000106",
            period_end=date(2024, 9, 28),
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(fv, field, new_val)

    def test_fact_value_equality_and_hashability(self):
        """Verify FactValue supports structural equality and hashability for sets/dicts."""
        fv1 = FactValue(
            item="revenue",
            fiscal_year=2024,
            value=500.0,
            unit="USD",
            concept="Revenues",
            accession="0001",
            period_end=date(2024, 9, 30),
        )
        fv2 = FactValue(
            item="revenue",
            fiscal_year=2024,
            value=500.0,
            unit="USD",
            concept="Revenues",
            accession="0001",
            period_end=date(2024, 9, 30),
        )
        fv3 = FactValue(
            item="revenue",
            fiscal_year=2024,
            value=600.0,
            unit="USD",
            concept="Revenues",
            accession="0001",
            period_end=date(2024, 9, 30),
        )
        assert fv1 == fv2
        assert fv1 != fv3
        assert hash(fv1) == hash(fv2)
        assert len({fv1, fv2, fv3}) == 2


# ============================================================================
# 2. fetch_company_facts CIK Formatting & Network Interaction
# ============================================================================


class TestFetchCompanyFacts:
    """Verify CIK zero-padding to 10 digits and SecClient dispatch."""

    @pytest.mark.parametrize(
        ("cik_input", "expected_url"),
        [
            (320193, "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"),
            (1, "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json"),
            (789019, "https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json"),
            (1234567890, "https://data.sec.gov/api/xbrl/companyfacts/CIK1234567890.json"),
        ],
    )
    def test_cik_formatting_ten_digit_zero_padding(self, cik_input: int, expected_url: str):
        """Verify CIK integers are formatted as 10-digit zero-padded strings."""
        mock_client = MagicMock(spec=SecClient)
        mock_client.get_json.return_value = {"cik": cik_input, "facts": {}}

        result = fetch_company_facts(mock_client, cik_input)

        mock_client.get_json.assert_called_once_with(expected_url)
        assert result == {"cik": cik_input, "facts": {}}

    def test_fetch_company_facts_propagates_client_exception(self):
        """Verify errors raised by SecClient.get_json are faithfully propagated."""
        mock_client = MagicMock(spec=SecClient)
        mock_client.get_json.side_effect = RuntimeError("SEC Rate limit exceeded")

        with pytest.raises(RuntimeError, match="SEC Rate limit exceeded"):
            fetch_company_facts(mock_client, 320193)


# ============================================================================
# 3. load_concept_map Loader & Overrides
# ============================================================================


class TestLoadConceptMap:
    """Verify loading concept map from default configuration and custom paths."""

    def test_load_concept_map_default(self):
        """Verify default concept map loads successfully and defines canonical items."""
        cmap = load_concept_map()
        assert isinstance(cmap, dict)
        canonical_items = [
            "revenue",
            "cost_of_revenue",
            "gross_profit",
            "operating_income",
            "net_income",
            "total_assets",
            "total_liabilities",
            "equity",
            "shares_outstanding",
        ]
        for item in canonical_items:
            assert item in cmap, f"Canonical item '{item}' missing from default concept map"

    def test_load_concept_map_custom_yaml(self, tmp_path: Path):
        """Verify loading concept map from a custom YAML file."""
        custom_yaml = tmp_path / "custom_concept_map.yaml"
        custom_yaml.write_text(
            """
revenue:
  concepts:
    - Revenues
    - SalesRevenueNet
gross_profit:
  concepts:
    - GrossProfit
  derivation: revenue - cost_of_revenue
"""
        )
        cmap = load_concept_map(custom_yaml)
        assert isinstance(cmap, dict)
        assert "revenue" in cmap
        assert "gross_profit" in cmap

    def test_load_concept_map_str_path(self, tmp_path: Path):
        """Verify load_concept_map accepts string paths as well as Path objects."""
        custom_yaml = tmp_path / "str_map.yaml"
        custom_yaml.write_text("revenue:\n  concepts:\n    - Revenues\n")
        cmap = load_concept_map(str(custom_yaml))
        assert "revenue" in cmap

    def test_load_concept_map_nonexistent_path_raises(self, tmp_path: Path):
        """Verify FileNotFoundError is raised when custom path does not exist."""
        nonexistent = tmp_path / "missing_map.yaml"
        with pytest.raises(FileNotFoundError):
            load_concept_map(nonexistent)


# ============================================================================
# 4. Fiscal Year Alignment & Edge-case Calendars (Walmart, 52/53-week, Leap)
# ============================================================================


class TestFiscalYearAlignmentCalendars:
    """Verify D5 alignment across off-calendar fiscal years, leap years, and shifting dates."""

    def test_january_year_end_walmart_alignment(self):
        """
        Verify Walmart-style fiscal year ending in late January (e.g. FY2025 ending 2025-01-31).
        D5 rule: 10-K filing for fy=2025 has max end 2025-01-31 -> period 2025-01-31 is FY2025.
        Must not create duplicates or skip consecutive years (FY2024 ending 2024-01-31).
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    # FY2024 10-K (filed 2024-03-22)
                    make_fact_entry(
                        start="2023-02-01",
                        end="2024-01-31",
                        val=648_125_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-03-22",
                        accn="0000104169-24-000020",
                    ),
                    # FY2025 10-K (filed 2025-03-21)
                    make_fact_entry(
                        start="2024-02-01",
                        end="2025-01-31",
                        val=675_000_000_000,
                        fy=2025,
                        fp="FY",
                        form="10-K",
                        filed="2025-03-21",
                        accn="0000104169-25-000018",
                    ),
                ],
                "Assets": [
                    make_fact_entry(
                        end="2024-01-31",
                        val=252_000_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-03-22",
                        accn="0000104169-24-000020",
                    ),
                    make_fact_entry(
                        end="2025-01-31",
                        val=260_000_000_000,
                        fy=2025,
                        fp="FY",
                        form="10-K",
                        filed="2025-03-21",
                        accn="0000104169-25-000018",
                    ),
                ],
            }
        }
        payload = build_companyfacts(facts_spec, cik=104169, entity_name="Walmart Inc.")
        facts = align_annual_facts(payload, years=range(2024, 2026))

        assert 2024 in facts
        assert 2025 in facts
        assert "revenue" in facts[2024]
        assert "revenue" in facts[2025]

        # Walmart FY2024 ends 2024-01-31
        assert facts[2024]["revenue"].period_end == date(2024, 1, 31)
        assert facts[2024]["revenue"].fiscal_year == 2024
        assert facts[2024]["revenue"].value == pytest.approx(648_125_000_000)

        # Walmart FY2025 ends 2025-01-31
        assert facts[2025]["revenue"].period_end == date(2025, 1, 31)
        assert facts[2025]["revenue"].fiscal_year == 2025
        assert facts[2025]["revenue"].value == pytest.approx(675_000_000_000)

    def test_february_year_end_retailer_alignment(self):
        """Verify retailer whose fiscal year ends in early February (e.g. 2024-02-03)."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-02-04",
                        end="2024-02-03",
                        val=50_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-03-28",
                        accn="0000000001-24-000001",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))

        assert 2024 in facts
        assert facts[2024]["revenue"].period_end == date(2024, 2, 3)
        assert facts[2024]["revenue"].fiscal_year == 2024

    def test_52_53_week_fiscal_years_shifting_dates(self):
        """
        Verify companies with 52/53-week fiscal years where end dates vary across late Oct / early Nov:
        FY2021: 2021-10-30
        FY2022: 2022-10-29
        FY2023: 2023-10-28
        FY2024: 2024-11-02
        """
        dates_and_fys = [
            ("2020-11-01", "2021-10-30", 2021, "accn-2021", "2021-11-15"),
            ("2021-10-31", "2022-10-29", 2022, "accn-2022", "2022-11-15"),
            ("2022-10-30", "2023-10-28", 2023, "accn-2023", "2023-11-15"),
            ("2023-10-29", "2024-11-02", 2024, "accn-2024", "2024-11-15"),
        ]
        rev_entries = []
        for start, end, fy, accn, filed in dates_and_fys:
            rev_entries.append(
                make_fact_entry(
                    start=start,
                    end=end,
                    val=10_000_000 * fy,
                    fy=fy,
                    fp="FY",
                    form="10-K",
                    filed=filed,
                    accn=accn,
                )
            )

        payload = build_companyfacts({"us-gaap": {"Revenues": rev_entries}})
        facts = align_annual_facts(payload, years=range(2021, 2025))

        for _, end, fy, _, _ in dates_and_fys:
            assert fy in facts
            assert "revenue" in facts[fy]
            expected_date = date.fromisoformat(end)
            assert facts[fy]["revenue"].period_end == expected_date
            assert facts[fy]["revenue"].fiscal_year == fy

    def test_accruals_across_leap_year_366_days(self):
        """
        Verify flow items across leap year 2024 (2024-01-01 to 2024-12-31 = 365/366 days duration)
        are accepted and assigned to FY2024.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=120_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2025-02-15",
                        accn="accn-leap-2024",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))

        assert 2024 in facts
        assert "revenue" in facts[2024]
        assert facts[2024]["revenue"].value == pytest.approx(120_000_000)
        assert facts[2024]["revenue"].period_end == date(2024, 12, 31)

    def test_accruals_standard_year_365_days(self):
        """Verify standard 365-day flow duration is accepted."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=110_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-std-2023",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "revenue" in facts[2023]


# ============================================================================
# 5. Strict Flow Duration Boundary Enforcement [350, 380] Days
# ============================================================================


class TestFlowDurationBoundaries:
    """
    Test strict annual duration boundary checking for flow items.
    Specification: Flow items require duration of 350-380 days.
    - 349 days -> Rejected (non-annual)
    - 350 days -> Accepted (lower bound)
    - 380 days -> Accepted (upper bound)
    - 381 days -> Rejected (exceeds annual)
    - Quarterly facts (~90 days) -> Rejected
    - Multi-year facts (~720 days) -> Rejected
    """

    def _run_duration_test(self, start_date: date, end_date: date) -> bool:
        """Helper to run a flow fact with exact start and end dates and check if accepted."""
        end_str = end_date.isoformat()
        start_str = start_date.isoformat()
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start=start_str,
                        end=end_str,
                        val=100_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2025-02-10",
                        accn="accn-boundary-test",
                    )
                ],
                # Anchor instant item to ensure period_end mapping succeeds regardless
                "Assets": [
                    make_fact_entry(
                        end=end_str,
                        val=500_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2025-02-10",
                        accn="accn-boundary-test",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))
        return 2024 in facts and "revenue" in facts[2024]

    def test_flow_duration_349_days_rejected(self):
        """Duration of exactly 349 days must be rejected as non-annual."""
        end_d = date(2024, 12, 31)
        start_d = end_d - timedelta(days=349)
        assert not self._run_duration_test(start_d, end_d), "349 days duration must be rejected"

    def test_flow_duration_350_days_accepted(self):
        """Duration of exactly 350 days must be accepted (inclusive lower bound)."""
        end_d = date(2024, 12, 31)
        start_d = end_d - timedelta(days=350)
        assert self._run_duration_test(start_d, end_d), "350 days duration must be accepted"

    def test_flow_duration_380_days_accepted(self):
        """Duration of exactly 380 days must be accepted (inclusive upper bound)."""
        end_d = date(2024, 12, 31)
        start_d = end_d - timedelta(days=380)
        assert self._run_duration_test(start_d, end_d), "380 days duration must be accepted"

    def test_flow_duration_381_days_rejected(self):
        """Duration of exactly 381 days must be rejected (exceeds annual duration limit)."""
        end_d = date(2024, 12, 31)
        start_d = end_d - timedelta(days=381)
        assert not self._run_duration_test(start_d, end_d), "381 days duration must be rejected"

    def test_quarterly_flow_facts_ignored(self):
        """Quarterly facts (duration ~90 days) must be ignored for annual flow items."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    # Q1 90 days
                    make_fact_entry(
                        start="2024-01-01",
                        end="2024-03-31",
                        val=25_000_000,
                        fy=2024,
                        fp="Q1",
                        form="10-Q",
                        filed="2024-05-01",
                        accn="accn-q1",
                    ),
                    # Full year 365 days
                    make_fact_entry(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=100_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2025-02-15",
                        accn="accn-fy",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))
        assert facts[2024]["revenue"].value == pytest.approx(100_000_000)

    def test_semi_annual_flow_facts_ignored(self):
        """Semi-annual facts (duration ~180 days) must be ignored."""
        end_d = date(2024, 12, 31)
        start_d = end_d - timedelta(days=182)
        assert not self._run_duration_test(start_d, end_d)

    def test_multi_year_cumulative_flow_facts_ignored(self):
        """Multi-year cumulative facts (duration ~730 days) must be rejected."""
        end_d = date(2024, 12, 31)
        start_d = end_d - timedelta(days=730)
        assert not self._run_duration_test(start_d, end_d)


# ============================================================================
# 6. Instant Items Alignment (Stock / Balance Sheet)
# ============================================================================


class TestInstantItemsAlignment:
    """Verify instant (stock) items without start date align strictly to period end."""

    def test_instant_items_accept_no_start_date(self):
        """Balance sheet items (e.g. Assets, StockholdersEquity) have no start date and must align."""
        facts_spec = {
            "us-gaap": {
                "Assets": [
                    make_fact_entry(
                        end="2024-09-30",
                        val=350_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-11-15",
                        accn="accn-instant-1",
                    )
                ],
                "StockholdersEquity": [
                    make_fact_entry(
                        end="2024-09-30",
                        val=150_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-11-15",
                        accn="accn-instant-1",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))

        assert 2024 in facts
        assert "total_assets" in facts[2024]
        assert "equity" in facts[2024]
        assert facts[2024]["total_assets"].value == pytest.approx(350_000_000)
        assert facts[2024]["equity"].value == pytest.approx(150_000_000)
        assert facts[2024]["total_assets"].period_end == date(2024, 9, 30)

    def test_interim_instant_items_do_not_override_fiscal_year_end(self):
        """Interim instant items (e.g. Q1, Q2 end dates) must not replace fiscal year-end balance."""
        facts_spec = {
            "us-gaap": {
                "Assets": [
                    # Interim Q2 instant
                    make_fact_entry(
                        end="2024-03-31",
                        val=300_000_000,
                        fy=2024,
                        fp="Q2",
                        form="10-Q",
                        filed="2024-05-10",
                        accn="accn-q2",
                    ),
                    # Annual instant at FY period end
                    make_fact_entry(
                        end="2024-09-30",
                        val=350_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-11-15",
                        accn="accn-10k",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))

        assert facts[2024]["total_assets"].value == pytest.approx(350_000_000)
        assert facts[2024]["total_assets"].period_end == date(2024, 9, 30)


# ============================================================================
# 7. Restatements & Latest-Filed Rule
# ============================================================================


class TestRestatementsAndLatestFiled:
    """Verify latest-filed rule for comparative 10-Ks, amended 10-K/A, and tie-breakers."""

    def test_restated_comparative_in_later_10k_wins(self):
        """
        Original FY2022 10-K reports Revenue = 100M for period 2022-09-30.
        Subsequent FY2023 10-K restates FY2022 comparative Revenue = 105M.
        The later filed comparative MUST replace the original.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    # Original FY2022 filing
                    make_fact_entry(
                        start="2021-10-01",
                        end="2022-09-30",
                        val=100_000_000,
                        fy=2022,
                        fp="FY",
                        form="10-K",
                        filed="2022-11-01",
                        accn="accn-2022-orig",
                    ),
                    # Comparative restatement in FY2023 10-K
                    make_fact_entry(
                        start="2021-10-01",
                        end="2022-09-30",
                        val=105_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2023-11-01",
                        accn="accn-2023-comparative",
                    ),
                    # FY2023 current year
                    make_fact_entry(
                        start="2022-10-01",
                        end="2023-09-30",
                        val=120_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2023-11-01",
                        accn="accn-2023-comparative",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2022, 2024))

        assert 2022 in facts
        # Must pick up the restated 105M, not the original 100M
        assert facts[2022]["revenue"].value == pytest.approx(105_000_000)
        assert facts[2022]["revenue"].accession == "accn-2023-comparative"
        assert facts[2022]["revenue"].period_end == date(2022, 9, 30)

    def test_amended_10k_a_wins_over_original_10k(self):
        """
        Original 10-K filed 2024-02-15 with net_income = 50M.
        Form 10-K/A filed 2024-04-20 with net_income = 48M.
        Form 10-K/A filed later must win.
        """
        facts_spec = {
            "us-gaap": {
                "NetIncomeLoss": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=50_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-10k-orig",
                    ),
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=48_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K/A",
                        filed="2024-04-20",
                        accn="accn-10k-amended",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert facts[2023]["net_income"].value == pytest.approx(48_000_000)
        assert facts[2023]["net_income"].accession == "accn-10k-amended"

    def test_facts_ordered_in_reverse_chronological_order(self):
        """
        Verify that even if facts are listed with the later-filed entry FIRST in the JSON array,
        the latest filed date still deterministically wins.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    # Later filed entry first in list
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=999_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K/A",
                        filed="2024-06-01",
                        accn="accn-later",
                    ),
                    # Older filed entry second in list
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=111_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-01",
                        accn="accn-older",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["revenue"].value == pytest.approx(999_000_000)

    def test_equal_filed_dates_accession_tiebreaker(self):
        """
        Verify stable, non-crashing behavior when two facts have identical filed dates.
        The pipeline must deterministically select one without raising errors.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=100_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="0000000001-24-000001",
                    ),
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=102_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K/A",
                        filed="2024-02-15",
                        accn="0000000001-24-000002",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "revenue" in facts[2023]
        assert facts[2023]["revenue"].value in (100_000_000, 102_000_000)

    def test_three_generation_restatement_chain(self):
        """
        Test 3-generation restatement:
        Gen 1: 10-K (filed 2022-11-01) -> 100M
        Gen 2: 10-K comparative (filed 2023-11-01) -> 105M
        Gen 3: 10-K/A amendment (filed 2024-05-01) -> 108M
        Gen 3 must win over both Gen 1 and Gen 2.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2021-10-01",
                        end="2022-09-30",
                        val=100_000_000,
                        fy=2022,
                        fp="FY",
                        form="10-K",
                        filed="2022-11-01",
                        accn="accn-gen1",
                    ),
                    make_fact_entry(
                        start="2021-10-01",
                        end="2022-09-30",
                        val=105_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2023-11-01",
                        accn="accn-gen2",
                    ),
                    make_fact_entry(
                        start="2021-10-01",
                        end="2022-09-30",
                        val=108_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K/A",
                        filed="2024-05-01",
                        accn="accn-gen3",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2022, 2023))
        assert facts[2022]["revenue"].value == pytest.approx(108_000_000)
        assert facts[2022]["revenue"].accession == "accn-gen3"

    def test_restated_fact_preserves_concept_and_period_end(self):
        """Verify that restated winning fact preserves original period_end and correct metadata."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2022-01-01",
                        end="2022-12-31",
                        val=200_000_000,
                        fy=2022,
                        fp="FY",
                        form="10-K",
                        filed="2023-02-15",
                        accn="accn-orig",
                    ),
                    make_fact_entry(
                        start="2022-01-01",
                        end="2022-12-31",
                        val=205_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-restated",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2022, 2023))

        fv = facts[2022]["revenue"]
        assert fv.period_end == date(2022, 12, 31)
        assert fv.fiscal_year == 2022
        assert "Revenues" in fv.concept
        assert fv.accession == "accn-restated"


# ============================================================================
# 8. Concept Fallback Hierarchy
# ============================================================================


class TestConceptFallbacks:
    """Verify fallback hierarchy: first available concept wins, concept records actual tag used."""

    def test_revenue_fallback_primary_missing_second_chosen(self):
        """
        When 'Revenues' is absent but 'RevenueFromContractWithCustomerExcludingAssessedTax' is present,
        revenue is successfully extracted and concept records that tag.
        """
        facts_spec = {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": [
                    make_fact_entry(
                        start="2023-10-01",
                        end="2024-09-30",
                        val=391_035_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-11-01",
                        accn="accn-apple-rev",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))

        assert 2024 in facts
        assert "revenue" in facts[2024]
        assert facts[2024]["revenue"].value == pytest.approx(391_035_000_000)
        assert "RevenueFromContractWithCustomerExcludingAssessedTax" in facts[2024]["revenue"].concept

    def test_revenue_fallback_third_concept_chosen(self):
        """
        When first two concepts are missing, 'RevenueFromContractWithCustomerIncludingAssessedTax'
        is selected.
        """
        facts_spec = {
            "us-gaap": {
                "RevenueFromContractWithCustomerIncludingAssessedTax": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=85_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-inc-tax",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "revenue" in facts[2023]
        assert "RevenueFromContractWithCustomerIncludingAssessedTax" in facts[2023]["revenue"].concept

    def test_revenue_fallback_fourth_concept_sales_revenue_net(self):
        """When first three concepts are missing, 'SalesRevenueNet' is chosen."""
        facts_spec = {
            "us-gaap": {
                "SalesRevenueNet": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=42_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-sales-rev",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "revenue" in facts[2023]
        assert "SalesRevenueNet" in facts[2023]["revenue"].concept

    def test_higher_priority_concept_preempts_lower_priority(self):
        """When both 'Revenues' and 'SalesRevenueNet' are present, 'Revenues' wins."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=100_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-pref-1",
                    )
                ],
                "SalesRevenueNet": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=95_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-pref-1",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["revenue"].value == pytest.approx(100_000_000)
        assert "Revenues" in facts[2023]["revenue"].concept

    def test_net_income_fallback_profit_loss(self):
        """When 'NetIncomeLoss' is missing, fallback concept 'ProfitLoss' is selected."""
        facts_spec = {
            "us-gaap": {
                "ProfitLoss": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=35_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-pl",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "net_income" in facts[2023]
        assert facts[2023]["net_income"].value == pytest.approx(35_000_000)
        assert "ProfitLoss" in facts[2023]["net_income"].concept

    def test_equity_fallback_including_portion_attributable_to_noncontrolling_interest(self):
        """When 'StockholdersEquity' is missing, fallback concept is chosen."""
        facts_spec = {
            "us-gaap": {
                "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=75_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-eq-fallback",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "equity" in facts[2023]
        assert facts[2023]["equity"].value == pytest.approx(75_000_000)


# ============================================================================
# 9. Derivations and Missing Inputs (No Silent Zeroes)
# ============================================================================


class TestDerivationsAndMissingInputs:
    """Verify derivation formulas and invariant that missing inputs omit key rather than zero."""

    def test_gross_profit_derived_when_untagged(self):
        """
        When 'GrossProfit' tag is absent, gross_profit = revenue - cost_of_revenue.
        Revenue = 500,000, CostOfRevenue = 300,000 -> gross_profit = 200,000.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=500_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-deriv",
                    )
                ],
                "CostOfRevenue": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=300_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-deriv",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert "gross_profit" in facts[2023]
        assert facts[2023]["gross_profit"].value == pytest.approx(200_000)
        assert facts[2023]["gross_profit"].item == "gross_profit"
        assert facts[2023]["gross_profit"].fiscal_year == 2023
        assert facts[2023]["gross_profit"].period_end == date(2023, 12, 31)
        assert "derived" in facts[2023]["gross_profit"].concept.lower()

    def test_gross_profit_tagged_concept_preempts_derivation(self):
        """When 'GrossProfit' is tagged explicitly, tagged value wins over revenue - cost_of_rev."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=500_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-tagged",
                    )
                ],
                "CostOfRevenue": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=300_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-tagged",
                    )
                ],
                "GrossProfit": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=210_000,  # Explicitly different from 500k - 300k = 200k
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-tagged",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert facts[2023]["gross_profit"].value == pytest.approx(210_000)
        assert "GrossProfit" in facts[2023]["gross_profit"].concept

    def test_gross_profit_missing_cost_of_revenue_produces_no_silent_zero(self):
        """
        When 'GrossProfit' is untagged, and 'CostOfRevenue' is missing,
        'gross_profit' MUST NOT be derived (no silent zero, key omitted from dict).
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=500_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-no-cogs",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert "revenue" in facts[2023]
        assert "gross_profit" not in facts[2023], "gross_profit must be omitted when COGS is missing"

    def test_gross_profit_missing_revenue_produces_no_silent_zero(self):
        """When 'GrossProfit' is untagged, and 'revenue' is missing, gross_profit is omitted."""
        facts_spec = {
            "us-gaap": {
                "CostOfRevenue": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=300_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-gp-no-rev",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "gross_profit" not in facts[2023]

    def test_total_liabilities_derived_when_untagged(self):
        """
        When 'Liabilities' tag is absent:
        total_liabilities = LiabilitiesAndStockholdersEquity - equity.
        1,000,000 - 400,000 = 600,000.
        """
        facts_spec = {
            "us-gaap": {
                "LiabilitiesAndStockholdersEquity": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=1_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-deriv",
                    )
                ],
                "StockholdersEquity": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=400_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-deriv",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert "total_liabilities" in facts[2023]
        assert facts[2023]["total_liabilities"].value == pytest.approx(600_000)
        assert "derived" in facts[2023]["total_liabilities"].concept.lower()

    def test_total_liabilities_tagged_preempts_derivation(self):
        """When 'Liabilities' is tagged explicitly, tagged value wins over derived formula."""
        facts_spec = {
            "us-gaap": {
                "LiabilitiesAndStockholdersEquity": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=1_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-tag",
                    )
                ],
                "StockholdersEquity": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=400_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-tag",
                    )
                ],
                "Liabilities": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=595_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-tag",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["total_liabilities"].value == pytest.approx(595_000)
        assert "Liabilities" in facts[2023]["total_liabilities"].concept

    def test_total_liabilities_missing_equity_produces_no_silent_zero(self):
        """When 'Liabilities' untagged and 'equity' is missing, total_liabilities is omitted."""
        facts_spec = {
            "us-gaap": {
                "LiabilitiesAndStockholdersEquity": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=1_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-no-eq",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "total_liabilities" not in facts[2023]

    def test_total_liabilities_missing_assets_equity_produces_no_silent_zero(self):
        """When 'Liabilities' untagged and LiabilitiesAndStockholdersEquity missing, key omitted."""
        facts_spec = {
            "us-gaap": {
                "StockholdersEquity": [
                    make_fact_entry(
                        end="2023-12-31",
                        val=400_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-liab-no-ase",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert "total_liabilities" not in facts[2023]

    def test_missing_unsupported_canonical_item_omitted_completely(self):
        """If a canonical item is neither reported nor derivable, its key must not exist in dict."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=100_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-sparse",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        sparse_items = [
            "capex",
            "inventory",
            "interest_expense",
            "sga",
            "d_and_a",
            "receivables",
            "long_term_debt",
        ]
        for item in sparse_items:
            assert item not in facts[2023], f"Item '{item}' should not be present in sparse facts"


# ============================================================================
# 10. Data Integrity & Edge Cases (Namespaces, Units, Fuzzing)
# ============================================================================


class TestDataIntegrityAndEdgeCases:
    """Verify DEI namespace, unit conversions, corrupt payload handling, and custom years."""

    def test_dei_namespace_shares_outstanding(self):
        """
        Verify 'EntityCommonStockSharesOutstanding' is extracted from the 'dei' namespace
        rather than 'us-gaap', with unit 'shares'.
        """
        facts_spec = {
            "dei": {
                "EntityCommonStockSharesOutstanding": [
                    make_fact_entry(
                        end="2024-10-18",
                        val=15_115_818_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-11-01",
                        accn="accn-dei-shares",
                        unit="shares",
                    )
                ]
            },
            "us-gaap": {
                "Assets": [
                    make_fact_entry(
                        end="2024-09-28",
                        val=300_000_000,
                        fy=2024,
                        fp="FY",
                        form="10-K",
                        filed="2024-11-01",
                        accn="accn-dei-shares",
                    )
                ]
            },
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2024, 2025))

        assert 2024 in facts
        assert "shares_outstanding" in facts[2024]
        assert facts[2024]["shares_outstanding"].value == pytest.approx(15_115_818_000)
        assert facts[2024]["shares_outstanding"].unit == "shares"
        assert "EntityCommonStockSharesOutstanding" in facts[2024]["shares_outstanding"].concept

    def test_explicit_zero_value_preserved(self):
        """
        Verify that an explicit 0.0 value reported in XBRL is preserved as 0.0,
        and not treated as missing.
        """
        facts_spec = {
            "us-gaap": {
                "InterestExpense": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=0.0,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-zero-int",
                    )
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert "interest_expense" in facts[2023]
        assert facts[2023]["interest_expense"].value == 0.0

    def test_negative_values_preserved(self):
        """Verify operating losses and negative cash flows retain negative float values."""
        facts_spec = {
            "us-gaap": {
                "OperatingIncomeLoss": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=-45_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-loss",
                    )
                ],
                "NetCashProvidedByUsedInOperatingActivities": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=-12_500_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-loss",
                    )
                ],
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))

        assert facts[2023]["operating_income"].value == pytest.approx(-45_000_000)
        assert facts[2023]["operating_cash_flow"].value == pytest.approx(-12_500_000)

    def test_incompatible_units_ignored(self):
        """Currency concepts reported under non-USD units (e.g. shares or EUR) are ignored."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=999_999,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-bad-unit",
                        unit="EUR",
                    ),
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=100_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-bad-unit",
                        unit="USD",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["revenue"].value == pytest.approx(100_000_000)
        assert facts[2023]["revenue"].unit == "USD"

    @pytest.mark.parametrize(
        "empty_payload",
        [
            {},
            {"facts": {}},
            {"facts": {"us-gaap": {}}},
            {"cik": 12345, "facts": {"us-gaap": {}, "dei": {}}},
        ],
    )
    def test_empty_or_sparse_payloads_handled_gracefully(self, empty_payload: dict):
        """Verify empty dictionaries and missing taxonomy blocks do not crash the aligner."""
        facts = align_annual_facts(empty_payload, years=range(2020, 2022))
        assert isinstance(facts, dict)
        for y in range(2020, 2022):
            if y in facts:
                assert facts[y] == {}

    def test_corrupt_fact_entries_skipped_safely(self):
        """
        Verify malformed entries (missing 'end', invalid dates, null 'val', non-numeric 'val')
        are safely bypassed without unhandled exceptions.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    {"end": "invalid-date", "val": 100, "fy": 2023, "fp": "FY", "form": "10-K"},
                    {"val": 100, "fy": 2023, "fp": "FY", "form": "10-K"},
                    {"end": "2023-12-31", "val": None, "fy": 2023, "fp": "FY", "form": "10-K"},
                    {"end": "2023-12-31", "val": "not-a-number", "fy": 2023, "fp": "FY", "form": "10-K"},
                    # Valid entry
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=50_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-valid",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["revenue"].value == pytest.approx(50_000_000)

    def test_non_10k_forms_ignored(self):
        """Forms such as 10-Q, 8-K, 6-K, S-1 must not establish annual fiscal periods."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=999_999,
                        fy=2023,
                        fp="FY",
                        form="8-K",
                        filed="2024-01-01",
                        accn="accn-8k",
                    ),
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=50_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-10k",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["revenue"].value == pytest.approx(50_000_000)

    def test_non_fy_period_facts_ignored(self):
        """Facts with fp != 'FY' (e.g. Q1, Q2, Q3, CY) are ignored for annual flow items."""
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=777_777,
                        fy=2023,
                        fp="CY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-cy",
                    ),
                    make_fact_entry(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=50_000_000,
                        fy=2023,
                        fp="FY",
                        form="10-K",
                        filed="2024-02-15",
                        accn="accn-fy",
                    ),
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2023, 2024))
        assert facts[2023]["revenue"].value == pytest.approx(50_000_000)

    def test_years_range_filtering_custom_bounds(self):
        """
        Verify that align_annual_facts strictly respects the requested years range.
        If years=range(2021, 2024), only 2021, 2022, 2023 should be present.
        """
        facts_spec = {
            "us-gaap": {
                "Revenues": [
                    make_fact_entry(
                        start=f"{y}-01-01",
                        end=f"{y}-12-31",
                        val=10_000_000 * y,
                        fy=y,
                        fp="FY",
                        form="10-K",
                        filed=f"{y+1}-02-15",
                        accn=f"accn-{y}",
                    )
                    for y in range(2018, 2026)
                ]
            }
        }
        payload = build_companyfacts(facts_spec)
        facts = align_annual_facts(payload, years=range(2021, 2024))

        expected_years = {2021, 2022, 2023}
        assert set(facts.keys()) == expected_years
        assert 2018 not in facts
        assert 2019 not in facts
        assert 2020 not in facts
        assert 2024 not in facts
        assert 2025 not in facts


# ============================================================================
# 11. Comprehensive Multi-Year Realistic Corporation Scenario
# ============================================================================


class TestComprehensiveIntegrationScenario:
    """Verify an end-to-end multi-year scenario with diverse statements, restatements, and derivations."""

    def test_multi_year_comprehensive_synthetic_corporation(self):
        """
        Test a full 5-year corporate reporting history (FY2020-FY2024):
        - Flow items: Revenues, CostOfRevenue (derives GrossProfit in 2023), OperatingIncomeLoss, NetIncomeLoss, OCF, Capex
        - Stock items: Assets, LiabilitiesCurrent, StockholdersEquity, RetainedEarnings, Cash
        - Restatement in 2022 comparative filed in 2023
        - DEI shares outstanding
        """
        years = [2020, 2021, 2022, 2023, 2024]
        rev_entries = []
        cogs_entries = []
        gp_entries = []
        opinc_entries = []
        ni_entries = []
        assets_entries = []
        eq_entries = []
        cash_entries = []
        ocf_entries = []
        capex_entries = []
        shares_entries = []

        for y in years:
            period_end = f"{y}-09-30"
            period_start = f"{y-1}-10-01"
            filed = f"{y}-11-15"
            accn = f"0000999999-{str(y)[2:]}-000100"

            rev_entries.append(
                make_fact_entry(
                    start=period_start,
                    end=period_end,
                    val=100_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            cogs_entries.append(
                make_fact_entry(
                    start=period_start,
                    end=period_end,
                    val=60_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            # In 2023, GrossProfit is NOT tagged (tests derivation under multi-year setting)
            if y != 2023:
                gp_entries.append(
                    make_fact_entry(
                        start=period_start,
                        end=period_end,
                        val=40_000_000 * (y - 2019),
                        fy=y,
                        filed=filed,
                        accn=accn,
                    )
                )

            opinc_entries.append(
                make_fact_entry(
                    start=period_start,
                    end=period_end,
                    val=20_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            ni_entries.append(
                make_fact_entry(
                    start=period_start,
                    end=period_end,
                    val=15_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            assets_entries.append(
                make_fact_entry(
                    end=period_end,
                    val=200_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            eq_entries.append(
                make_fact_entry(
                    end=period_end,
                    val=80_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            cash_entries.append(
                make_fact_entry(
                    end=period_end,
                    val=30_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            ocf_entries.append(
                make_fact_entry(
                    start=period_start,
                    end=period_end,
                    val=25_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            capex_entries.append(
                make_fact_entry(
                    start=period_start,
                    end=period_end,
                    val=10_000_000 * (y - 2019),
                    fy=y,
                    filed=filed,
                    accn=accn,
                )
            )
            shares_entries.append(
                make_fact_entry(
                    end=period_end,
                    val=1_000_000_000,
                    fy=y,
                    filed=filed,
                    accn=accn,
                    unit="shares",
                )
            )

        # Add restated comparative for FY2022 filed in 2023 10-K
        rev_entries.append(
            make_fact_entry(
                start="2021-10-01",
                end="2022-09-30",
                val=315_000_000,  # Restated from 300_000_000
                fy=2023,
                filed="2023-11-15",
                accn="0000999999-23-000100",
            )
        )

        facts_spec = {
            "us-gaap": {
                "Revenues": rev_entries,
                "CostOfRevenue": cogs_entries,
                "GrossProfit": gp_entries,
                "OperatingIncomeLoss": opinc_entries,
                "NetIncomeLoss": ni_entries,
                "Assets": assets_entries,
                "StockholdersEquity": eq_entries,
                "CashAndCashEquivalentsAtCarryingValue": cash_entries,
                "NetCashProvidedByUsedInOperatingActivities": ocf_entries,
                "PaymentsToAcquirePropertyPlantAndEquipment": capex_entries,
            },
            "dei": {
                "EntityCommonStockSharesOutstanding": shares_entries,
            },
        }

        payload = build_companyfacts(facts_spec, cik=999999, entity_name="MegaCorp Inc.")
        aligned = align_annual_facts(payload, years=range(2020, 2025))

        for y in years:
            assert y in aligned
            assert "revenue" in aligned[y]
            assert "total_assets" in aligned[y]
            assert "equity" in aligned[y]
            assert "operating_cash_flow" in aligned[y]
            assert "capex" in aligned[y]
            assert "shares_outstanding" in aligned[y]

        # Verify FY2022 restated comparative revenue wins
        assert aligned[2022]["revenue"].value == pytest.approx(315_000_000)

        # Verify FY2023 derived gross profit: 400M rev - 240M cogs = 160M
        assert "gross_profit" in aligned[2023]
        assert aligned[2023]["gross_profit"].value == pytest.approx(160_000_000)
        assert "derived" in aligned[2023]["gross_profit"].concept.lower()

        # Verify FY2024 tagged gross profit: 200M
        assert aligned[2024]["gross_profit"].value == pytest.approx(200_000_000)

    def test_default_years_range_2019_to_2025(self):
        """Verify calling align_annual_facts with default arguments targets FY2019-FY2025."""
        rev_entries = [
            make_fact_entry(
                start=f"{y}-01-01",
                end=f"{y}-12-31",
                val=10_000_000,
                fy=y,
                filed=f"{y+1}-02-15",
                accn=f"accn-{y}",
            )
            for y in range(2018, 2027)
        ]
        payload = build_companyfacts({"us-gaap": {"Revenues": rev_entries}})
        facts = align_annual_facts(payload)

        # Default range is range(2019, 2026) -> 2019 through 2025
        assert 2019 in facts
        assert 2025 in facts
        assert 2018 not in facts
        assert 2026 not in facts
