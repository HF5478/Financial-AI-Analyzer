"""Adversarial, boundary, fuzzing, and stress test suite for Task 9: FastAPI REST API.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document:
- REST API Endpoints Under Test:
  * GET /api/health -> HealthResponse
  * GET /api/companies?query= -> list[CompanyResponse]
  * GET /api/companies/{ticker}/financials -> CompanyFinancialsResponse
  * GET /api/companies/{ticker}/analysis?fy= -> AnalysisResponse
  * GET /api/report/sections -> list[SectionItemResponse]
  * POST /api/companies/{ticker}/report/{section_id} -> SectionReportResponse

Adversarial Verification Vectors:
1. Boundary limits & fuzzing query parameters (empty, whitespace, SQL injection, XSS, Unicode, long strings, null bytes).
2. Case insensitivity for tickers across all company endpoints ('aapl', 'AAPL', 'AaPl', 'aaPL').
3. Non-existent tickers -> 404 Not Found with descriptive error detail.
4. Non-existent section_id in POST report route -> 404 Not Found.
5. Missing or malformed JSON payloads in POST report (missing fy, negative fy, invalid backend, non-integer fy).
6. Backend unavailable handling -> exact 503 HTTP status code with backend details.
7. Strictly ascending sorted fiscal years in /financials response.
8. Ratio value format: presence of 'status', 'unit', and 'inputs' even when value is None.
9. Character spans validity of checked mentions (start <= end <= len(text), text[start:end] == mention.text).
10. Unsupported rate boundary: in [0.0, 1.0] or None when 0 checkable numbers.
11. CORS preflight OPTIONS requests (Allow-Origin, Allow-Methods, Allow-Headers, Allow-Credentials).
12. High-concurrency stress test with TestClient under multi-threaded load.
"""

from __future__ import annotations

import concurrent.futures
from datetime import date
import json
from pathlib import Path
from typing import Any
import pytest
from fastapi.testclient import TestClient

from fin_analyzer.analytics.ratios import RatioValue, compute_ratios
from fin_analyzer.api.main import app
from fin_analyzer.api.schemas import (
    AnalysisResponse,
    CompanyFinancialsResponse,
    CompanyResponse,
    HealthResponse,
    MentionResponse,
    SectionItemResponse,
    SectionReportResponse,
)
from fin_analyzer.config import Settings
from fin_analyzer.edgar.facts import FactValue, align_annual_facts
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.guard import CheckedMention, GuardResult, NumberMention
from fin_analyzer.insight.llm import BackendUnavailable
from fin_analyzer.insight.sections import SECTIONS, SECTIONS_BY_ID
from fin_analyzer.insight.writer import JudgeVerdict, SectionReport


# ============================================================================
# Fixtures and Test Helpers
# ============================================================================


@pytest.fixture
def client() -> TestClient:
    """Return FastAPI TestClient instance."""
    return TestClient(app)


@pytest.fixture
def aapl_facts_fixture() -> dict[str, Any]:
    """Load trimmed real AAPL companyfacts JSON fixture."""
    fixture_path = Path(__file__).parent / "fixtures" / "AAPL_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def wmt_facts_fixture() -> dict[str, Any]:
    """Load trimmed real WMT (retailer, Jan fiscal year end) companyfacts fixture."""
    fixture_path = Path(__file__).parent / "fixtures" / "WMT_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def msft_facts_fixture() -> dict[str, Any]:
    """Load trimmed real MSFT companyfacts JSON fixture."""
    fixture_path = Path(__file__).parent / "fixtures" / "MSFT_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _make_dummy_section_report(
    section_id: str = "profitability",
    text: str = "In FY2024, revenue reached $383.3 billion, with a gross margin of 46.2%.",
    mentions: list[CheckedMention] | None = None,
    unsupported_rate: float | None = 0.0,
    verdicts: list[JudgeVerdict] | None = None,
    model: str = "mock-spark-4b",
    latency_s: float = 0.42,
    judged: bool = False,
) -> SectionReport:
    """Construct a valid SectionReport domain model for monkeypatching."""
    if mentions is None:
        m1 = CheckedMention(
            mention=NumberMention(
                text="$383.3 billion",
                start=24,
                end=38,
                value=383.3e9,
                unit="USD",
                decimals=1,
            ),
            status="verified",
            entry_id="revenue.FY2024",
        )
        m2 = CheckedMention(
            mention=NumberMention(
                text="46.2%",
                start=65,
                end=70,
                value=46.2,
                unit="pct",
                decimals=1,
            ),
            status="verified",
            entry_id="gross_margin.FY2024",
        )
        mentions = [m1, m2]

    return SectionReport(
        section_id=section_id,
        text=text,
        guard=GuardResult(mentions=mentions, unsupported_rate=unsupported_rate),
        verdicts=verdicts,
        model=model,
        latency_s=latency_s,
        judged=judged,
    )


# ============================================================================
# 1. GET /api/health Adversarial Tests
# ============================================================================


class TestHealthAdversarial:
    """Adversarial and boundary tests for GET /api/health."""

    def test_health_reports_backends_schema_contract(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify GET /api/health returns exact HealthResponse schema contract."""
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_sec_reachable", lambda s: True)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_lmstudio_reachable", lambda s: True)

        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()

        # Validate with Pydantic model
        validated = HealthResponse(**data)
        assert isinstance(validated.sec_reachable, bool)
        assert isinstance(validated.lmstudio_reachable, bool)
        assert isinstance(validated.openrouter_configured, bool)
        assert isinstance(validated.judge_enabled, bool)

    def test_health_sec_down_still_returns_200(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify endpoint does not 500 when SEC EDGAR probe reports down."""
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_sec_reachable", lambda s: False)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_lmstudio_reachable", lambda s: True)

        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["sec_reachable"] is False

    def test_health_check_sec_reachable_handles_network_exceptions(self) -> None:
        """Verify check_sec_reachable helper cleanly catches httpx errors and returns False."""
        from fin_analyzer.api.routes_companies import check_sec_reachable
        import httpx

        def _raising_get(*args: Any, **kwargs: Any) -> Any:
            raise httpx.ConnectError("Network is unreachable")

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(httpx.Client, "get", _raising_get)
            res = check_sec_reachable(Settings())
            assert res is False

    def test_health_lmstudio_down_still_returns_200(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify endpoint does not 500 when LM Studio is down."""
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_sec_reachable", lambda s: True)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_lmstudio_reachable", lambda s: False)

        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["lmstudio_reachable"] is False

    def test_health_openrouter_configuration_matrix(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify openrouter_configured and judge_enabled truth table."""
        # 1. API key present, judge enabled
        s1 = Settings(openrouter_api_key="sk-or-valid-key", judge_enabled=True)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.get_settings", lambda: s1)
        data1 = client.get("/api/health").json()
        assert data1["openrouter_configured"] is True
        assert data1["judge_enabled"] is True

        # 2. API key present, judge disabled
        s2 = Settings(openrouter_api_key="sk-or-valid-key", judge_enabled=False)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.get_settings", lambda: s2)
        data2 = client.get("/api/health").json()
        assert data2["openrouter_configured"] is True
        assert data2["judge_enabled"] is False

        # 3. API key absent, judge enabled in config
        s3 = Settings(openrouter_api_key=None, judge_enabled=True)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.get_settings", lambda: s3)
        data3 = client.get("/api/health").json()
        assert data3["openrouter_configured"] is False
        assert data3["judge_enabled"] is False

    def test_health_all_backends_down_resilience(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify system health reports all False without 500 crash."""
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_sec_reachable", lambda s: False)
        monkeypatch.setattr("fin_analyzer.api.routes_companies.check_lmstudio_reachable", lambda s: False)
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.get_settings",
            lambda: Settings(openrouter_api_key=None, judge_enabled=False),
        )

        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data == {
            "sec_reachable": False,
            "lmstudio_reachable": False,
            "openrouter_configured": False,
            "judge_enabled": False,
            "gemini_configured": False,
        }

    def test_health_unsupported_http_methods(self, client: TestClient) -> None:
        """Verify POST, PUT, DELETE to /api/health return 405 Method Not Allowed."""
        assert client.post("/api/health").status_code == 405
        assert client.put("/api/health").status_code == 405
        assert client.delete("/api/health").status_code == 405


# ============================================================================
# 2. GET /api/companies?query= Adversarial Fuzzing Tests
# ============================================================================


class TestCompaniesSearchAdversarial:
    """Adversarial and fuzzing tests for company coverage_list search endpoint."""

    @pytest.mark.parametrize(
        "empty_query",
        [
            "",
            "   ",
            "\t",
            "\n",
            "\r\n",
            "   \t  \n  ",
            "%20%20",
        ],
    )
    def test_search_empty_and_whitespace_queries_return_empty_list(
        self, client: TestClient, empty_query: str
    ) -> None:
        """Verify empty and all-whitespace queries return an empty list without error."""
        resp = client.get("/api/companies", params={"query": empty_query})
        assert resp.status_code == 200
        assert resp.json() == []

    def test_search_omitted_query_parameter(self, client: TestClient) -> None:
        """Verify GET /api/companies without query parameter defaults to empty list."""
        resp = client.get("/api/companies")
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.parametrize(
        "special_char",
        [
            "!", "@", "#", "$", "%", "^", "&", "*", "(", ")",
            "-", "_", "=", "+", "[", "]", "{", "}", "\\", "|",
            ";", ":", "'", '"', ",", "<", ".", ">", "/", "?",
            "`", "~", "!@#$%^&*()_+-=[]{}|;':\",./<>?",
        ],
    )
    def test_search_special_characters_fuzzing_no_500(
        self, client: TestClient, special_char: str
    ) -> None:
        """Verify special character strings do not crash the search regex or engine."""
        resp = client.get("/api/companies", params={"query": special_char})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.parametrize(
        "sql_payload",
        [
            "' OR '1'='1",
            "'; DROP TABLE companies; --",
            "' UNION SELECT ticker, name, cik, sic, sic_description FROM companies --",
            "1' ORDER BY 1--+",
            "admin' --",
            "1 OR 1=1",
            "\" OR \"1\"=\"1",
            "' OR ''='",
            "x' AND email IS NULL; --",
        ],
    )
    def test_search_sql_injection_payloads_harmless(
        self, client: TestClient, sql_payload: str
    ) -> None:
        """Verify SQL injection payloads are treated as plain string queries without error."""
        resp = client.get("/api/companies", params={"query": sql_payload})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.parametrize(
        "xss_payload",
        [
            "<script>alert('xss')</script>",
            "<img src=x onerror=alert(1)>",
            "<svg/onload=alert('XSS')>",
            "javascript:alert(1)",
            "<iframe src='javascript:alert(1)'>",
            "'\"><script>alert(1)</script>",
        ],
    )
    def test_search_xss_and_html_injection_harmless(
        self, client: TestClient, xss_payload: str
    ) -> None:
        """Verify HTML/XSS payloads do not cause exceptions and return clean JSON."""
        resp = client.get("/api/companies", params={"query": xss_payload})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.parametrize(
        "traversal_payload",
        [
            "../../../../etc/passwd",
            "..\\..\\..\\windows\\system32\\cmd.exe",
            "%2e%2e%2f%2e%2e%2f",
            "/dev/null",
            "$(whoami)",
            "`id`",
            "; ls -la;",
            "| ping -c 1 127.0.0.1",
        ],
    )
    def test_search_command_injection_and_path_traversal(
        self, client: TestClient, traversal_payload: str
    ) -> None:
        """Verify OS command injection and traversal strings are handled safely."""
        resp = client.get("/api/companies", params={"query": traversal_payload})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.parametrize(
        "unicode_str",
        [
            "日本語",
            "苹果",
            "Яндекс",
            "شركة",
            "شركة ابل",
            "אלפבית",
            "τεχνολογία",
            "🍎🍏💻🚀",
            "café",
            "naïve",
            "Zürich",
            "\u200b\u200c\u200d\uFEFF",  # Zero-width spaces
            "A\u0300A\u0301A\u0302",      # Combining diacritics
            "𝕬𝕻𝕻𝕷𝕰",                     # Mathematical alphanumeric symbols
            "﷽",                          # Long Arabic ligature
        ],
    )
    def test_search_unicode_multilingual_and_emojis(
        self, client: TestClient, unicode_str: str
    ) -> None:
        """Verify search handles diverse Unicode, emojis, and combining marks safely."""
        resp = client.get("/api/companies", params={"query": unicode_str})
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.parametrize("length", [500, 2000, 10000])
    def test_search_extreme_query_length_boundary(
        self, client: TestClient, length: int
    ) -> None:
        """Verify very long search strings do not cause ReDoS, memory blowups, or crashes."""
        long_query = "A" * length
        resp = client.get("/api/companies", params={"query": long_query})
        assert resp.status_code == 200
        assert resp.json() == []

    def test_search_null_byte_and_control_chars(self, client: TestClient) -> None:
        """Verify query strings with null bytes and control characters do not crash."""
        control_payload = "AAPL\x00\x01\x1f\x7f"
        resp = client.get("/api/companies", params={"query": control_payload})
        assert resp.status_code in (200, 400, 422)

    @pytest.mark.parametrize("ticker_variant", ["aapl", "AAPL", "AaPl", "aApL", "  aapl  "])
    def test_search_case_insensitivity_exact_ticker(
        self, client: TestClient, ticker_variant: str
    ) -> None:
        """Verify exact ticker search matches case-insensitively and puts exact match first."""
        resp = client.get("/api/companies", params={"query": ticker_variant})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert data[0]["ticker"] == "AAPL"

    def test_search_ranking_tiers_order(self, client: TestClient) -> None:
        """Verify 5-tier ranking: exact ticker match precedes prefix and name matches."""
        resp = client.get("/api/companies", params={"query": "AAPL"})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        # Tier 1 exact match must be first
        assert data[0]["ticker"] == "AAPL"

    def test_search_company_response_schema_contract(self, client: TestClient) -> None:
        """Verify every returned company object validates against CompanyResponse."""
        resp = client.get("/api/companies", params={"query": "Apple"})
        assert resp.status_code == 200
        results = resp.json()
        assert len(results) >= 1
        for item in results:
            validated = CompanyResponse(**item)
            assert isinstance(validated.ticker, str)
            assert isinstance(validated.name, str)
            assert isinstance(validated.cik, int)
            assert isinstance(validated.sic, int)
            assert isinstance(validated.sic_description, str)


# ============================================================================
# 3. GET /api/companies/{ticker}/financials Adversarial Tests
# ============================================================================


class TestFinancialsAdversarial:
    """Adversarial and boundary tests for financials route."""

    @pytest.mark.parametrize("ticker_case", ["aapl", "AAPL", "AaPl", "aApL"])
    def test_financials_case_insensitivity_returns_identical_data(
        self,
        client: TestClient,
        aapl_facts_fixture: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
        ticker_case: str,
    ) -> None:
        """Verify route is completely case-insensitive ('aapl', 'AAPL', 'AaPl')."""
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.fetch_company_facts",
            lambda sec_client, cik: aapl_facts_fixture,
        )

        resp = client.get(f"/api/companies/{ticker_case}/financials")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ticker"] == "AAPL"
        assert len(data["fiscal_years"]) > 0

    @pytest.mark.parametrize(
        "bad_ticker",
        [
            "NONEXISTENT999",
            "XYZ123456",
            "ZZZZ",
            "12345",
            "---",
            "AAPL_FAKE",
        ],
    )
    def test_financials_nonexistent_ticker_404(
        self, client: TestClient, bad_ticker: str
    ) -> None:
        """Verify 404 response for tickers not in the coverage_list."""
        resp = client.get(f"/api/companies/{bad_ticker}/financials")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_financials_fiscal_years_strictly_ascending_order(
        self,
        client: TestClient,
        aapl_facts_fixture: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify fiscal_years in response are strictly sorted in ascending order."""
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.fetch_company_facts",
            lambda sec_client, cik: aapl_facts_fixture,
        )

        resp = client.get("/api/companies/AAPL/financials")
        assert resp.status_code == 200
        data = resp.json()
        fys = data["fiscal_years"]

        assert isinstance(fys, list)
        assert len(fys) >= 2
        # Strictly ascending: no duplicates, sorted order
        assert fys == sorted(fys)
        assert len(fys) == len(set(fys))
        for i in range(len(fys) - 1):
            assert fys[i] < fys[i + 1]

    def test_financials_ratio_value_presence_when_value_is_none(
        self,
        client: TestClient,
        aapl_facts_fixture: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify RatioValueResponse keeps status, unit, and inputs even when value is None."""
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.fetch_company_facts",
            lambda sec_client, cik: aapl_facts_fixture,
        )

        resp = client.get("/api/companies/AAPL/financials")
        assert resp.status_code == 200
        data = resp.json()

        # Check all ratios across all fiscal years
        ratios_by_year = data["ratios"]
        assert len(ratios_by_year) > 0

        found_missing_or_none = False
        for fy_str, ratios in ratios_by_year.items():
            for ratio_name, r_obj in ratios.items():
                # Contract invariants: keys must always be present
                assert "unit" in r_obj, f"Missing 'unit' in ratio {ratio_name} for FY {fy_str}"
                assert "status" in r_obj, f"Missing 'status' in ratio {ratio_name} for FY {fy_str}"
                assert "inputs" in r_obj, f"Missing 'inputs' in ratio {ratio_name} for FY {fy_str}"
                assert "value" in r_obj, f"Missing 'value' in ratio {ratio_name} for FY {fy_str}"

                assert isinstance(r_obj["unit"], str)
                assert r_obj["status"] in ("ok", "missing_input", "undefined")
                assert isinstance(r_obj["inputs"], dict)

                if r_obj["value"] is None:
                    found_missing_or_none = True
                    assert r_obj["status"] in ("missing_input", "undefined")

        # Also artificially test a synthetic company with missing revenue
        synthetic_facts: dict[int, dict[str, FactValue]] = {
            2024: {
                "total_assets": FactValue(
                    item="total_assets",
                    fiscal_year=2024,
                    value=100000.0,
                    unit="USD",
                    concept="Assets",
                    accession="0001",
                    period_end=date(2024, 12, 31),
                )
            }
        }
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.align_annual_facts",
            lambda raw: synthetic_facts,
        )
        resp_synth = client.get("/api/companies/AAPL/financials")
        assert resp_synth.status_code == 200
        synth_ratios = resp_synth.json()["ratios"]["2024"]
        assert "gross_margin" in synth_ratios
        gm = synth_ratios["gross_margin"]
        assert gm["value"] is None
        assert gm["status"] == "missing_input"
        assert gm["unit"] == "pct"
        assert isinstance(gm["inputs"], dict)

    def test_financials_retailer_january_year_end_alignment(
        self,
        client: TestClient,
        wmt_facts_fixture: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify retailer (WMT, fiscal year ending in January) returns cleanly aligned years."""
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.fetch_company_facts",
            lambda sec_client, cik: wmt_facts_fixture,
        )

        resp = client.get("/api/companies/WMT/financials")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ticker"] == "WMT"
        fys = data["fiscal_years"]
        assert fys == sorted(fys)
        assert len(fys) == len(set(fys))

    def test_financials_pydantic_schema_validation(
        self,
        client: TestClient,
        aapl_facts_fixture: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify raw response conforms to CompanyFinancialsResponse Pydantic model."""
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.fetch_company_facts",
            lambda sec_client, cik: aapl_facts_fixture,
        )

        resp = client.get("/api/companies/AAPL/financials")
        assert resp.status_code == 200
        validated = CompanyFinancialsResponse(**resp.json())
        assert validated.ticker == "AAPL"
        assert len(validated.fiscal_years) > 0


# ============================================================================
# 4. GET /api/companies/{ticker}/analysis Adversarial Tests
# ============================================================================


class TestAnalysisAdversarial:
    """Adversarial and boundary tests for analysis overview endpoint."""

    @pytest.mark.parametrize("ticker_case", ["aapl", "AAPL", "AaPl", "aApL"])
    def test_analysis_case_insensitivity(
        self, client: TestClient, ticker_case: str
    ) -> None:
        """Verify analysis route handles ticker case insensitively."""
        resp = client.get(f"/api/companies/{ticker_case}/analysis?fy=2024")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ticker"] == "AAPL"
        assert data["fy"] == 2024

    def test_analysis_unknown_ticker_returns_404(self, client: TestClient) -> None:
        """Verify 404 response for unknown company ticker in analysis endpoint."""
        resp = client.get("/api/companies/UNKNOWN999/analysis?fy=2024")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_analysis_missing_fy_parameter_returns_422(self, client: TestClient) -> None:
        """Verify missing 'fy' query parameter returns 422 Unprocessable Entity."""
        resp = client.get("/api/companies/AAPL/analysis")
        assert resp.status_code == 422

    @pytest.mark.parametrize("bad_fy", ["abc", "twenty_twenty_four", "2024.5", "null", ""])
    def test_analysis_malformed_fy_returns_422(
        self, client: TestClient, bad_fy: str
    ) -> None:
        """Verify non-integer 'fy' query parameter returns 422 Unprocessable Entity."""
        resp = client.get(f"/api/companies/AAPL/analysis?fy={bad_fy}")
        assert resp.status_code == 422

    def test_analysis_response_schema_contract(self, client: TestClient) -> None:
        """Verify response conforms to AnalysisResponse pydantic model."""
        resp = client.get("/api/companies/AAPL/analysis?fy=2024")
        assert resp.status_code == 200
        validated = AnalysisResponse(**resp.json())
        assert validated.ticker == "AAPL"
        assert validated.fy == 2024
        assert isinstance(validated.scores, dict)
        assert isinstance(validated.flags, list)
        assert isinstance(validated.peers, dict)


# ============================================================================
# 5. GET /api/report/sections Adversarial Tests
# ============================================================================


class TestReportSectionsAdversarial:
    """Adversarial and boundary tests for report sections endpoint."""

    def test_report_sections_catalog_integrity(self, client: TestClient) -> None:
        """Verify all 10 canonical report sections are present and available."""
        resp = client.get("/api/report/sections")
        assert resp.status_code == 200
        sections = resp.json()
        assert isinstance(sections, list)
        assert len(sections) == 10

        expected_ids = {
            "overview",
            "profitability",
            "liquidity",
            "leverage",
            "efficiency",
            "cash_flow",
            "health_scores",
            "peers",
            "red_flags",
            "risks",
        }
        actual_ids = {s["id"] for s in sections}
        assert actual_ids == expected_ids
        assert len(actual_ids) == 10  # Strictly unique IDs

        for s in sections:
            validated = SectionItemResponse(**s)
            assert validated.id in expected_ids
            assert len(validated.title) > 0
            assert validated.available is True

    def test_report_sections_unsupported_http_methods(self, client: TestClient) -> None:
        """Verify non-GET methods to /api/report/sections return 405."""
        assert client.post("/api/report/sections").status_code == 405
        assert client.delete("/api/report/sections").status_code == 405


# ============================================================================
# 6. POST /api/companies/{ticker}/report/{section_id} Adversarial Tests
# ============================================================================


class TestReportGenerationAdversarial:
    """Adversarial and boundary tests for section report generation endpoint."""

    @pytest.mark.parametrize("ticker_case", ["aapl", "AAPL", "AaPl", "aApL"])
    def test_post_report_case_insensitivity_for_ticker(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        ticker_case: str,
    ) -> None:
        """Verify ticker in report generation route is case-insensitive."""
        mock_report = _make_dummy_section_report()
        monkeypatch.setattr(
            "fin_analyzer.api.routes_report.generate_section",
            lambda **kwargs: mock_report,
        )

        resp = client.post(
            f"/api/companies/{ticker_case}/report/profitability",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 200
        assert resp.json()["section_id"] == "profitability"

    def test_post_report_unknown_ticker_returns_404(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify 404 when ticker is not in company coverage_list."""
        resp = client.post(
            "/api/companies/UNKNOWN_TICKER_999/report/profitability",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    @pytest.mark.parametrize(
        "invalid_section",
        [
            "unknown_section_xyz",
            "PROFITABILITY",  # Canonical section ids are lowercase
            "overview123",
            "../overview",
            "profitability;drop",
            "12345",
            "   ",
            "null",
        ],
    )
    def test_post_report_unknown_section_id_returns_404(
        self, client: TestClient, invalid_section: str
    ) -> None:
        """Verify 404 when section_id does not match any of the 10 canonical sections."""
        resp = client.post(
            f"/api/companies/AAPL/report/{invalid_section}",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 404
        detail_lower = resp.json().get("detail", "").lower()
        assert "unknown report section" in detail_lower or "not found" in detail_lower

    def test_post_report_missing_request_body_returns_422(
        self, client: TestClient
    ) -> None:
        """Verify missing body returns 422 Unprocessable Entity."""
        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 422

    def test_post_report_empty_json_body_returns_422(
        self, client: TestClient
    ) -> None:
        """Verify empty JSON object {} missing required 'fy' returns 422."""
        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={},
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "invalid_backend",
        [
            "gpt4",
            "gpt-4o",
            "claude-3-opus",
            "deepseek",
            "LOCAL",
            "OpenRouter",
            "",
            "invalid_backend",
        ],
    )
    def test_post_report_invalid_backend_literal_returns_422(
        self, client: TestClient, invalid_backend: str
    ) -> None:
        """Verify backend field strictly allows only 'local' or 'openrouter' literals."""
        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "backend": invalid_backend},
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "malformed_fy",
        [
            "twenty_twenty_four",
            "FY2024",
            [2024],
            {"year": 2024},
            None,
        ],
    )
    def test_post_report_non_integer_fy_returns_422(
        self, client: TestClient, malformed_fy: Any
    ) -> None:
        """Verify non-integer 'fy' field returns 422 Unprocessable Entity."""
        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": malformed_fy, "backend": "local"},
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "invalid_judge",
        ["definitely_not_a_boolean", [123], {"bad": "type"}],
    )
    def test_post_report_invalid_judge_type_returns_422(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        invalid_judge: Any,
    ) -> None:
        """Verify non-boolean 'judge' field returns 422 Unprocessable Entity."""
        mock_report = _make_dummy_section_report()
        monkeypatch.setattr(
            "fin_analyzer.api.routes_report.generate_section",
            lambda **kwargs: mock_report,
        )
        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "judge": invalid_judge},
        )
        assert resp.status_code == 422

    def test_post_report_malformed_json_syntax_returns_422_or_400(
        self, client: TestClient
    ) -> None:
        """Verify broken raw JSON syntax returns 422 or 400 without crashing."""
        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            content=b'{"fy": 2024, "backend": "local"',
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code in (400, 422)

    def test_post_report_negative_or_zero_fy_boundary(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify boundary behavior for negative or zero fiscal year.

        A fiscal year must be a positive calendar year (e.g. FY2024).
        If the schema or generator receives a negative or zero year, it should either
        be rejected with 422, or handled without internal server crash.
        """
        mock_report = _make_dummy_section_report()
        monkeypatch.setattr(
            "fin_analyzer.api.routes_report.generate_section",
            lambda **kwargs: mock_report,
        )

        for bad_fy in [-2024, -1, 0]:
            resp = client.post(
                "/api/companies/AAPL/report/profitability",
                json={"fy": bad_fy, "backend": "local"},
            )
            # Must not crash with 500
            assert resp.status_code != 500

    def test_post_report_backend_unavailable_local_returns_exact_503(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify exact HTTP status 503 with backend details when LM Studio is down."""
        def _raise_lms(**kwargs: Any) -> SectionReport:
            raise BackendUnavailable("local", "Connection refused on port 1234")

        monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", _raise_lms)

        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert "Backend 'local' unavailable" in detail
        assert "Connection refused" in detail

    def test_post_report_backend_unavailable_openrouter_returns_exact_503(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify exact HTTP status 503 with backend details when OpenRouter fails."""
        def _raise_openrouter(**kwargs: Any) -> SectionReport:
            raise BackendUnavailable("openrouter", "OpenRouter 401 Unauthorized: Invalid API key")

        monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", _raise_openrouter)

        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "backend": "openrouter"},
        )
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert "Backend 'openrouter' unavailable" in detail
        assert "Invalid API key" in detail

    def test_post_report_mentions_character_spans_strict_validity(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify character spans in mentions are strictly valid: start <= end <= len(text) and text[start:end] == mention.text."""
        sample_text = (
            "During FY2024, net revenue was $383.3 billion while operating expenses "
            "rose by 12.5%. The company maintained a healthy current ratio of 1.45x."
        )
        # Create spans matching sample_text exactly
        rev_span = "$383.3 billion"
        pct_span = "12.5%"
        ratio_span = "1.45x"

        s1 = sample_text.index(rev_span)
        e1 = s1 + len(rev_span)

        s2 = sample_text.index(pct_span)
        e2 = s2 + len(pct_span)

        s3 = sample_text.index(ratio_span)
        e3 = s3 + len(ratio_span)

        m1 = CheckedMention(
            mention=NumberMention(text=rev_span, start=s1, end=e1, value=383.3e9, unit="USD", decimals=1),
            status="verified",
            entry_id="revenue.FY2024",
        )
        m2 = CheckedMention(
            mention=NumberMention(text=pct_span, start=s2, end=e2, value=12.5, unit="pct", decimals=1),
            status="verified",
            entry_id="operating_expense.yoy_pct.FY2024",
        )
        m3 = CheckedMention(
            mention=NumberMention(text=ratio_span, start=s3, end=e3, value=1.45, unit="x", decimals=2),
            status="verified",
            entry_id="current_ratio.FY2024",
        )

        mock_report = _make_dummy_section_report(
            text=sample_text,
            mentions=[m1, m2, m3],
            unsupported_rate=0.0,
        )
        monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", lambda **kwargs: mock_report)

        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["text"] == sample_text

        returned_mentions = data["mentions"]
        assert len(returned_mentions) == 3

        for mention_data in returned_mentions:
            m_resp = MentionResponse(**mention_data)
            assert 0 <= m_resp.start <= m_resp.end <= len(sample_text)
            # Character span slice must equal the mention text
            extracted_substring = sample_text[m_resp.start:m_resp.end]
            assert extracted_substring == m_resp.text
            assert m_resp.status in ("verified", "unverified", "ignored")
            assert isinstance(m_resp.value, float)
            assert m_resp.decimals >= 0

    @pytest.mark.parametrize(
        "verified_count, unverified_count, expected_rate",
        [
            (2, 0, 0.0),    # 0 unverified / 2 checkable = 0.0
            (1, 1, 0.5),    # 1 unverified / 2 checkable = 0.5
            (0, 2, 1.0),    # 2 unverified / 2 checkable = 1.0
            (3, 1, 0.25),   # 1 unverified / 4 checkable = 0.25
        ],
    )
    def test_post_report_unsupported_rate_boundary_conditions(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        verified_count: int,
        unverified_count: int,
        expected_rate: float,
    ) -> None:
        """Verify unsupported_rate is bounded in [0.0, 1.0] and computed accurately."""
        mentions: list[CheckedMention] = []
        for i in range(verified_count):
            mentions.append(
                CheckedMention(
                    mention=NumberMention(text=f"${i+1}B", start=0, end=3, value=float(i+1), unit="USD", decimals=0),
                    status="verified",
                    entry_id=f"entry_{i}",
                )
            )
        for j in range(unverified_count):
            mentions.append(
                CheckedMention(
                    mention=NumberMention(text=f"${j+10}B", start=0, end=4, value=float(j+10), unit="USD", decimals=0),
                    status="unverified",
                    entry_id=None,
                )
            )

        mock_report = _make_dummy_section_report(
            mentions=mentions,
            unsupported_rate=expected_rate,
        )
        monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", lambda **kwargs: mock_report)

        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["unsupported_rate"] == pytest.approx(expected_rate)
        assert 0.0 <= data["unsupported_rate"] <= 1.0

    def test_post_report_unsupported_rate_none_when_no_checkable_numbers(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify unsupported_rate is None (JSON null) when there are 0 checkable numbers."""
        ignored_mention = CheckedMention(
            mention=NumberMention(text="2024", start=0, end=4, value=2024.0, unit="plain", decimals=0),
            status="ignored",
            entry_id=None,
        )
        mock_report = _make_dummy_section_report(
            mentions=[ignored_mention],
            unsupported_rate=None,
        )
        monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", lambda **kwargs: mock_report)

        resp = client.post(
            "/api/companies/AAPL/report/overview",
            json={"fy": 2024, "backend": "local"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["unsupported_rate"] is None

    def test_post_report_judge_verdicts_response_shape(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify qualitative judge verdicts response conforms to schema."""
        verdicts = [
            JudgeVerdict(claim="Gross margin expanded", verdict="supported", evidence=["gross_margin.FY2024"]),
            JudgeVerdict(claim="R&D expenses decreased", verdict="contradicted", evidence=["rnd.FY2024"]),
            JudgeVerdict(claim="Management cited headwinds", verdict="not_verifiable", evidence=[]),
        ]
        mock_report = _make_dummy_section_report(
            verdicts=verdicts,
            judged=True,
        )
        monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", lambda **kwargs: mock_report)

        resp = client.post(
            "/api/companies/AAPL/report/profitability",
            json={"fy": 2024, "judge": True},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["judged"] is True
        assert len(data["verdicts"]) == 3

        v0 = data["verdicts"][0]
        assert v0["claim"] == "Gross margin expanded"
        assert v0["verdict"] == "supported"
        assert v0["evidence"] == ["gross_margin.FY2024"]

        v1 = data["verdicts"][1]
        assert v1["verdict"] == "contradicted"

        v2 = data["verdicts"][2]
        assert v2["verdict"] == "not_verifiable"


# ============================================================================
# 7. CORS Preflight and Header Adversarial Tests
# ============================================================================


class TestCORSAdversarial:
    """Adversarial and boundary tests for CORS middleware and headers."""

    @pytest.mark.parametrize(
        "origin",
        [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://example.com",
        ],
    )
    def test_cors_preflight_options_for_get_routes(
        self, client: TestClient, origin: str
    ) -> None:
        """Verify preflight OPTIONS requests allow Vite dev server and common origins."""
        resp = client.options(
            "/api/report/sections",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Content-Type, Authorization",
            },
        )
        assert resp.status_code == 200
        allow_origin = resp.headers.get("access-control-allow-origin")
        assert allow_origin in (origin, "*")
        assert "GET" in resp.headers.get("access-control-allow-methods", "")

    def test_cors_preflight_options_for_post_routes(self, client: TestClient) -> None:
        """Verify preflight OPTIONS request for POST report endpoint."""
        origin = "http://localhost:5173"
        resp = client.options(
            "/api/companies/AAPL/report/profitability",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert resp.status_code == 200
        allow_origin = resp.headers.get("access-control-allow-origin")
        assert allow_origin in (origin, "*")
        assert "POST" in resp.headers.get("access-control-allow-methods", "")

    def test_cors_headers_present_on_simple_get(self, client: TestClient) -> None:
        """Verify normal GET request includes CORS headers."""
        origin = "http://localhost:5173"
        resp = client.get("/api/health", headers={"Origin": origin})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin
        assert resp.headers.get("access-control-allow-credentials") == "true"


# ============================================================================
# 8. High-Concurrency & Multi-Threaded Stress Tests
# ============================================================================


class TestConcurrencyAndStress:
    """Stress tests verifying absence of race conditions and thread safety."""

    def test_concurrent_multi_endpoint_requests(
        self,
        client: TestClient,
        aapl_facts_fixture: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify concurrent requests across diverse endpoints complete without deadlocks."""
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.fetch_company_facts",
            lambda sec_client, cik: aapl_facts_fixture,
        )
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.check_sec_reachable",
            lambda s: True,
        )
        monkeypatch.setattr(
            "fin_analyzer.api.routes_companies.check_lmstudio_reachable",
            lambda s: False,
        )
        mock_report = _make_dummy_section_report()
        monkeypatch.setattr(
            "fin_analyzer.api.routes_report.generate_section",
            lambda **kwargs: mock_report,
        )

        endpoints = [
            ("GET", "/api/health", None),
            ("GET", "/api/companies?query=aapl", None),
            ("GET", "/api/companies?query=msft", None),
            ("GET", "/api/report/sections", None),
            ("GET", "/api/companies/AAPL/analysis?fy=2024", None),
            ("POST", "/api/companies/AAPL/report/profitability", {"fy": 2024, "backend": "local"}),
        ]

        def _execute_req(ep: tuple[str, str, Any]) -> int:
            method, path, body = ep
            if method == "GET":
                r = client.get(path)
            else:
                r = client.post(path, json=body)
            return r.status_code

        # Fire 60 requests in parallel across 10 workers
        task_list = endpoints * 10
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            status_codes = list(executor.map(_execute_req, task_list))

        assert len(status_codes) == len(task_list)
        assert all(code == 200 for code in status_codes)

    def test_rapid_consecutive_requests_stability(self, client: TestClient) -> None:
        """Verify rapid repeated calls return deterministic responses without leaking state."""
        for _ in range(50):
            resp = client.get("/api/report/sections")
            assert resp.status_code == 200
            assert len(resp.json()) == 10
