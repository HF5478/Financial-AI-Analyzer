"""Integration and unit tests for Financial AI Analyzer FastAPI REST API.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document:
- Health check reporting reachability of SEC, LM Studio, and OpenRouter configuration.
- Company search with ranked matching and empty-query handling.
- Financials endpoint returning aligned facts and computed ratios with sorted fiscal years.
- Case-insensitive ticker lookup and 404 responses for unknown tickers.
- Analysis endpoint returning placeholder analysis structure.
- Report sections catalog endpoint.
- Report section generation returning verified number mentions with spans.
- 503 error handling when writer backend is unavailable.
- CORS preflight and response headers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import pytest
from fastapi.testclient import TestClient

from fin_analyzer.api.main import app
from fin_analyzer.config import Settings
from fin_analyzer.insight.guard import CheckedMention, GuardResult, NumberMention
from fin_analyzer.insight.llm import BackendUnavailable
from fin_analyzer.insight.writer import JudgeVerdict, SectionReport


@pytest.fixture
def client() -> TestClient:
    """Create FastAPI test client."""
    return TestClient(app)


@pytest.fixture
def aapl_facts_fixture() -> dict[str, Any]:
    """Load trimmed AAPL companyfacts fixture."""
    fixture_path = Path(__file__).parent / "fixtures" / "AAPL_companyfacts.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        return json.load(f)


def test_health_reports_backends(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify GET /api/health probes SEC and LM Studio reachability and checks OpenRouter config."""
    # Scenario 1: All services available and configured
    monkeypatch.setattr("fin_analyzer.api.routes_companies.check_sec_reachable", lambda s: True)
    monkeypatch.setattr("fin_analyzer.api.routes_companies.check_lmstudio_reachable", lambda s: True)

    custom_settings = Settings(
        openrouter_api_key="sk-or-test-key-12345",
        judge_enabled=True,
    )
    from fin_analyzer.config import get_settings
    monkeypatch.setattr("fin_analyzer.api.routes_companies.get_settings", lambda: custom_settings)

    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["sec_reachable"] is True
    assert data["lmstudio_reachable"] is True
    assert data["openrouter_configured"] is True
    assert data["judge_enabled"] is True

    # Scenario 2: External backends down and OpenRouter unconfigured
    monkeypatch.setattr("fin_analyzer.api.routes_companies.check_sec_reachable", lambda s: False)
    monkeypatch.setattr("fin_analyzer.api.routes_companies.check_lmstudio_reachable", lambda s: False)

    unconfigured_settings = Settings(
        openrouter_api_key=None,
        judge_enabled=False,
    )
    monkeypatch.setattr("fin_analyzer.api.routes_companies.get_settings", lambda: unconfigured_settings)

    resp2 = client.get("/api/health")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["sec_reachable"] is False
    assert data2["lmstudio_reachable"] is False
    assert data2["openrouter_configured"] is False
    assert data2["judge_enabled"] is False


def test_search_companies(client: TestClient) -> None:
    """Verify GET /api/companies?query= finds companies with ranking tiers and empty query behavior."""
    # 1. Empty or whitespace query returns empty list
    resp_empty = client.get("/api/companies")
    assert resp_empty.status_code == 200
    assert resp_empty.json() == []

    resp_empty2 = client.get("/api/companies?query=")
    assert resp_empty2.status_code == 200
    assert resp_empty2.json() == []

    resp_ws = client.get("/api/companies?query=   ")
    assert resp_ws.status_code == 200
    assert resp_ws.json() == []

    # 2. Exact ticker match (case-insensitive)
    resp_aapl = client.get("/api/companies?query=aapl")
    assert resp_aapl.status_code == 200
    results = resp_aapl.json()
    assert len(results) >= 1
    assert results[0]["ticker"] == "AAPL"
    assert results[0]["name"] == "Apple Inc."
    assert results[0]["cik"] == 320193
    assert results[0]["sic"] == 3571
    assert "Computers" in results[0]["sic_description"]

    # 3. Name substring search
    resp_msft = client.get("/api/companies?query=Micro")
    assert resp_msft.status_code == 200
    msft_results = resp_msft.json()
    assert any(c["ticker"] == "MSFT" for c in msft_results)

    # 4. Unknown query returns empty list
    resp_unknown = client.get("/api/companies?query=ZZZZNOTEXIST")
    assert resp_unknown.status_code == 200
    assert resp_unknown.json() == []


def test_financials_shape(
    client: TestClient,
    aapl_facts_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify GET /api/companies/{ticker}/financials returns sorted fiscal years, facts, and ratios."""
    # Mock SEC fetch to return local AAPL fixture
    monkeypatch.setattr(
        "fin_analyzer.api.routes_companies.fetch_company_facts",
        lambda sec_client, cik: aapl_facts_fixture,
    )

    resp = client.get("/api/companies/AAPL/financials")
    assert resp.status_code == 200
    data = resp.json()

    assert data["ticker"] == "AAPL"
    fiscal_years = data["fiscal_years"]
    assert isinstance(fiscal_years, list)
    assert len(fiscal_years) > 0
    # Fiscal years must be strictly sorted ascending
    assert fiscal_years == sorted(fiscal_years)

    # Check facts structure
    facts = data["facts"]
    assert str(fiscal_years[-1]) in facts or fiscal_years[-1] in facts
    latest_fy_str = str(fiscal_years[-1])
    latest_facts = facts[latest_fy_str]
    assert "revenue" in latest_facts
    rev_fact = latest_facts["revenue"]
    assert rev_fact["item"] == "revenue"
    assert rev_fact["fiscal_year"] == fiscal_years[-1]
    assert rev_fact["value"] > 0
    assert rev_fact["unit"] == "USD"
    assert "period_end" in rev_fact
    assert "concept" in rev_fact
    assert "accession" in rev_fact

    # Check ratios structure and explicit status
    ratios = data["ratios"]
    assert latest_fy_str in ratios
    latest_ratios = ratios[latest_fy_str]
    assert "gross_margin" in latest_ratios
    gm_ratio = latest_ratios["gross_margin"]
    assert gm_ratio["unit"] == "pct"
    assert gm_ratio["status"] in ("ok", "missing_input", "undefined")
    assert gm_ratio["status"] == "ok"
    assert gm_ratio["value"] is not None
    assert "inputs" in gm_ratio
    assert "gross_profit" in gm_ratio["inputs"]
    assert "revenue" in gm_ratio["inputs"]

    # Verify case-insensitivity: lowercase 'aapl' returns identical data
    resp_lower = client.get("/api/companies/aapl/financials")
    assert resp_lower.status_code == 200
    assert resp_lower.json()["ticker"] == "AAPL"


def test_unknown_ticker_404(client: TestClient) -> None:
    """Verify 404 response for unknown company tickers across endpoints."""
    # Financials endpoint
    resp_fin = client.get("/api/companies/NONEXISTENT999/financials")
    assert resp_fin.status_code == 404
    assert "NONEXISTENT999" in resp_fin.json()["detail"]

    # Analysis endpoint
    resp_analysis = client.get("/api/companies/NONEXISTENT999/analysis?fy=2024")
    assert resp_analysis.status_code == 404
    assert "NONEXISTENT999" in resp_analysis.json()["detail"]

    # Report generation endpoint
    resp_rep = client.post(
        "/api/companies/NONEXISTENT999/report/profitability",
        json={"fy": 2024, "backend": "local"},
    )
    assert resp_rep.status_code == 404
    assert "NONEXISTENT999" in resp_rep.json()["detail"]


def test_report_sections_list(client: TestClient) -> None:
    """Verify GET /api/report/sections returns all defined sections with available=True."""
    resp = client.get("/api/report/sections")
    assert resp.status_code == 200
    sections = resp.json()
    assert isinstance(sections, list)
    assert len(sections) == 10

    section_ids = [s["id"] for s in sections]
    assert "overview" in section_ids
    assert "profitability" in section_ids
    assert "liquidity" in section_ids
    assert "leverage" in section_ids
    assert "efficiency" in section_ids
    assert "cash_flow" in section_ids
    assert "health_scores" in section_ids
    assert "peers" in section_ids
    assert "red_flags" in section_ids
    assert "risks" in section_ids

    for s in sections:
        assert isinstance(s["title"], str)
        assert len(s["title"]) > 0
        assert s["available"] is True


def test_report_section_returns_mentions_with_spans(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify POST /api/companies/{ticker}/report/{section_id} generates verified mentions with character spans."""
    sample_text = "In FY2024, revenue was $383.3 billion, and gross margin reached 46.2%."

    # Construct mock SectionReport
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
            start=63,
            end=68,
            value=46.2,
            unit="pct",
            decimals=1,
        ),
        status="verified",
        entry_id="gross_margin.FY2024",
    )
    mock_report = SectionReport(
        section_id="profitability",
        text=sample_text,
        guard=GuardResult(mentions=[m1, m2], unsupported_rate=0.0),
        verdicts=[
            JudgeVerdict(
                claim="Gross margin reached 46.2%",
                verdict="supported",
                evidence=["gross_margin.FY2024"],
            )
        ],
        model="mock-spark-4b",
        latency_s=0.52,
        judged=True,
    )

    monkeypatch.setattr(
        "fin_analyzer.api.routes_report.generate_section",
        lambda **kwargs: mock_report,
    )

    payload = {
        "fy": 2024,
        "backend": "local",
        "judge": True,
    }
    resp = client.post("/api/companies/AAPL/report/profitability", json=payload)
    assert resp.status_code == 200
    data = resp.json()

    assert data["section_id"] == "profitability"
    assert data["text"] == sample_text
    assert data["model"] == "mock-spark-4b"
    assert data["latency_s"] == 0.52
    assert data["judged"] is True
    assert data["unsupported_rate"] == 0.0

    # Verify mentions with exact spans
    mentions = data["mentions"]
    assert len(mentions) == 2
    assert mentions[0]["text"] == "$383.3 billion"
    assert mentions[0]["start"] == 24
    assert mentions[0]["end"] == 38
    assert mentions[0]["value"] == 383.3e9
    assert mentions[0]["unit"] == "USD"
    assert mentions[0]["status"] == "verified"
    assert mentions[0]["entry_id"] == "revenue.FY2024"

    assert mentions[1]["text"] == "46.2%"
    assert mentions[1]["start"] == 63
    assert mentions[1]["end"] == 68
    assert mentions[1]["value"] == 46.2
    assert mentions[1]["unit"] == "pct"
    assert mentions[1]["status"] == "verified"
    assert mentions[1]["entry_id"] == "gross_margin.FY2024"

    # Verify verdicts
    verdicts = data["verdicts"]
    assert isinstance(verdicts, list)
    assert len(verdicts) == 1
    assert verdicts[0]["claim"] == "Gross margin reached 46.2%"
    assert verdicts[0]["verdict"] == "supported"
    assert verdicts[0]["evidence"] == ["gross_margin.FY2024"]


def test_report_backend_unavailable_returns_503(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify 503 response with backend detail when LLM backend is unreachable."""
    def _mock_raise(**kwargs: Any) -> SectionReport:
        raise BackendUnavailable("local", "Connection refused on port 1234")

    monkeypatch.setattr("fin_analyzer.api.routes_report.generate_section", _mock_raise)

    resp = client.post(
        "/api/companies/AAPL/report/profitability",
        json={"fy": 2024, "backend": "local"},
    )
    assert resp.status_code == 503
    detail = resp.json()["detail"]
    assert "Backend 'local' unavailable" in detail
    assert "Connection refused" in detail


def test_report_unknown_section_404(client: TestClient) -> None:
    """Verify 404 response when section_id does not exist."""
    resp = client.post(
        "/api/companies/AAPL/report/non_existent_section_id",
        json={"fy": 2024, "backend": "local"},
    )
    assert resp.status_code == 404
    assert "non_existent_section_id" in resp.json()["detail"]


def test_cors_headers(client: TestClient) -> None:
    """Verify CORS middleware handles preflight and allows Vite dev server origin."""
    origin = "http://localhost:5173"

    # 1. Simple request with Origin header
    resp = client.get("/api/report/sections", headers={"Origin": origin})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == origin
    assert resp.headers.get("access-control-allow-credentials") == "true"

    # 2. Preflight OPTIONS request
    preflight_resp = client.options(
        "/api/report/sections",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert preflight_resp.status_code == 200
    assert preflight_resp.headers.get("access-control-allow-origin") == origin
    assert "GET" in preflight_resp.headers.get("access-control-allow-methods", "")


def test_analysis_placeholder_shape(client: TestClient) -> None:
    """Verify GET /api/companies/{ticker}/analysis?fy= returns valid analysis contract with scores."""
    resp = client.get("/api/companies/AAPL/analysis?fy=2024")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ticker"] == "AAPL"
    assert data["fy"] == 2024
    assert isinstance(data["scores"], dict)
    assert "altman_z2" in data["scores"]
    assert "piotroski_f" in data["scores"]
    assert "beneish_m" in data["scores"]
    assert isinstance(data["flags"], list)
    if data["flags"]:
        for flag in data["flags"]:
            assert "id" in flag
            assert "severity" in flag
            assert "title" in flag
            assert "description" in flag
            assert "evidence_ids" in flag
    assert isinstance(data["peers"], dict)
    assert data["tone"] is None or isinstance(data["tone"], dict)
    if isinstance(data["tone"], dict):
        assert "net_tone" in data["tone"]
        assert "words" in data["tone"]

    # Missing fy query parameter returns 422 Unprocessable Entity
    resp_missing_fy = client.get("/api/companies/AAPL/analysis")
    assert resp_missing_fy.status_code == 422


def test_report_invalid_backend_422(client: TestClient) -> None:
    """Verify 422 Unprocessable Entity when backend is not 'local' or 'openrouter'."""
    resp = client.post(
        "/api/companies/AAPL/report/profitability",
        json={"fy": 2024, "backend": "unsupported_backend"},
    )
    assert resp.status_code == 422


def test_report_without_verdicts(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify report response when judge=False produces None for verdicts."""
    mock_report = SectionReport(
        section_id="profitability",
        text="A brief overview with no judged claims.",
        guard=GuardResult(mentions=[], unsupported_rate=None),
        verdicts=None,
        model="spark-x2.5-4b",
        latency_s=0.35,
        judged=False,
    )

    monkeypatch.setattr(
        "fin_analyzer.api.routes_report.generate_section",
        lambda **kwargs: mock_report,
    )

    resp = client.post(
        "/api/companies/AAPL/report/profitability",
        json={"fy": 2024, "backend": "local", "judge": False},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["judged"] is False
    assert data["verdicts"] is None
    assert data["unsupported_rate"] is None
    assert data["mentions"] == []


def test_financials_empty_facts(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify financials endpoint handles empty facts dictionary cleanly."""
    monkeypatch.setattr(
        "fin_analyzer.api.routes_companies.fetch_company_facts",
        lambda sec_client, cik: {"facts": {}},
    )

    resp = client.get("/api/companies/AAPL/financials")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ticker"] == "AAPL"
    assert data["fiscal_years"] == []
    assert data["facts"] == {}
    assert data["ratios"] == {}


def test_health_probes_handle_network_exceptions(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify health endpoint never crashes when SEC or LM Studio raise transport errors."""
    def _raise_conn_err(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionResetError("Connection dropped by peer")

    monkeypatch.setattr("httpx.Client.get", _raise_conn_err)
    monkeypatch.setattr("fin_analyzer.api.routes_companies.get_writer", _raise_conn_err)

    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["sec_reachable"] is False
    assert data["lmstudio_reachable"] is False


def test_app_exported_in_package() -> None:
    """Verify app is exposed in fin_analyzer.api and fin_analyzer.api.main."""
    import fin_analyzer.api as api_pkg
    from fin_analyzer.api.main import app as main_app

    assert hasattr(api_pkg, "app")
    assert api_pkg.app is main_app
    assert main_app.title == "Financial AI Analyzer API"

