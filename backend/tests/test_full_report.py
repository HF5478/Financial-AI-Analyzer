"""Tests for the single-call consolidated report (generate_full_report and POST /api/companies/{ticker}/report)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from fin_analyzer.api import routes_report
from fin_analyzer.api.main import app
from fin_analyzer.config import Settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.full_report import (
    CACHE_TTL_DAYS,
    FULL_REPORT_MAX_TOKENS,
    generate_full_report,
    get_cached_full_report,
    split_headings,
)
from fin_analyzer.insight.guard import verify_numbers
from fin_analyzer.insight.ledger import Ledger, LedgerEntry
from fin_analyzer.insight.llm import BackendUnavailable, LLMResult
from fin_analyzer.insight.prompts import Excerpt
from fin_analyzer.storage.cache import Cache

REPORT_MD = """## Executive Summary
Revenue reached $383.3 billion in FY2024 with steady momentum.

## Executive Overview
Revenue reached $383.3 billion, a modest gain. [RF1] supports the supply outlook.

## Profitability & Margins
Gross margin was 46.2%, and revenue grew 2.0% year over year.

## Liquidity & Working Capital
Cash reserves reached $999.9 billion, a very large buffer.

## Bottom Line
Balanced outlook with solid profitability and room for improvement.
"""


class FakeLLM:
    """Records every completion call and returns canned text (or raises)."""

    def __init__(self, text: str = REPORT_MD, model: str = "fake-writer", error: Exception | None = None) -> None:
        self.text = text
        self.model = model
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 600,
        json_mode: bool = False,
    ) -> LLMResult:
        self.calls.append({"messages": messages, "max_tokens": max_tokens, "json_mode": json_mode})
        if self.error is not None:
            raise self.error
        return LLMResult(text=self.text, model=self.model, latency_s=1.25, usage={})


@pytest.fixture
def company() -> Company:
    return Company(ticker="AAPL", cik=320193, name="Apple Inc.", sic=3571, sic_description="Electronic Computers")


@pytest.fixture
def entries() -> list[LedgerEntry]:
    return [
        LedgerEntry(
            id="revenue.FY2024",
            label="Revenue",
            value=383_285_000_000.0,
            unit="USD",
            period="FY2024",
            display="$383.3 billion",
            source="xbrl:us-gaap:Revenues",
            tags=("overview", "profitability"),
        ),
        LedgerEntry(
            id="revenue.yoy_pct.FY2024",
            label="Revenue YoY %",
            value=2.0,
            unit="pct",
            period="FY2024",
            display="2.0%",
            source="derived:delta",
            tags=("overview", "profitability"),
        ),
        LedgerEntry(
            id="gross_margin.FY2024",
            label="Gross margin",
            value=46.2,
            unit="pct",
            period="FY2024",
            display="46.2%",
            source="xbrl:ratio",
            tags=("profitability",),
        ),
    ]


@pytest.fixture
def excerpts() -> list[Excerpt]:
    return [Excerpt(id="RF1", item="1A", text="Supply chain concentration remains a material risk.")]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(cache_db=tmp_path / "cache.sqlite", openrouter_api_key="")


def _run(company: Company, entries: list[LedgerEntry], excerpts: list[Excerpt], settings: Settings, client: FakeLLM, **kw: Any) -> dict[str, Any]:
    return generate_full_report(
        "AAPL",
        2024,
        company=company,
        ledger=Ledger(entries=entries),
        excerpts=excerpts,
        client=client,  # type: ignore[arg-type]
        settings=settings,
        **kw,
    )


def test_split_headings_keeps_order_and_bodies() -> None:
    preamble, sections = split_headings(REPORT_MD)
    assert preamble == ""
    assert [t for t, _ in sections] == [
        "Executive Summary",
        "Executive Overview",
        "Profitability & Margins",
        "Liquidity & Working Capital",
        "Bottom Line",
    ]
    assert "46.2%" in dict(sections)["Profitability & Margins"]


def test_single_call_covers_all_headings(company, entries, excerpts, settings) -> None:
    client = FakeLLM()
    payload = _run(company, entries, excerpts, settings, client)

    assert len(client.calls) == 1
    assert client.calls[0]["max_tokens"] == FULL_REPORT_MAX_TOKENS
    assert payload["markdown"] == REPORT_MD.strip()
    assert payload["model"] == "fake-writer"
    assert payload["latency_ms"] == 1250
    assert payload["cached"] is False

    ids = [s["id"] for s in payload["sections"]]
    assert ids == ["summary", "overview", "profitability", "liquidity", "bottom_line"]

    totals = payload["totals"]
    assert totals["sections_found"] == 5
    assert totals["sections_expected"] == 12
    assert "health_scores" in totals["missing_sections"]
    assert "summary" not in totals["missing_sections"]


def test_prompt_contains_topics_ledger_and_excerpts(company, entries, excerpts, settings) -> None:
    client = FakeLLM()
    _run(company, entries, excerpts, settings, client)
    user_msg = client.calls[0]["messages"][1]["content"]

    assert "Financial Facts (allowed numbers):" in user_msg
    assert "revenue.FY2024 | Revenue | $383.3 billion | FY2024" in user_msg
    assert "- Liquidity & Working Capital ::" in user_msg
    assert "[RF1] Supply chain concentration" in user_msg


def test_per_heading_and_total_verification(company, entries, excerpts, settings) -> None:
    payload = _run(company, entries, excerpts, settings, FakeLLM())
    by_id = {s["id"]: s for s in payload["sections"]}

    assert by_id["profitability"]["numbers_cited"] == 2
    assert by_id["profitability"]["verified"] == 2
    assert by_id["profitability"]["unverified"] == []
    assert by_id["liquidity"]["unverified"] == ["$999.9 billion"]

    totals = payload["totals"]
    assert totals["unverified"] >= 1
    assert "$999.9 billion" in totals["unverified_mentions"]
    expected_cited = sum(1 for m in verify_numbers(REPORT_MD, entries).mentions if m.status != "ignored")
    assert totals["numbers_cited"] == expected_cited
    assert totals["verified_pct"] is not None and 0 < totals["verified_pct"] < 100
    assert totals["judged"] is False
    assert totals["verdict_counts"] is None
    assert payload["excerpts"] == [{"id": "RF1", "item": "1A", "text": excerpts[0].text}]


def test_cache_hit_skips_llm_and_refresh_regenerates(company, entries, excerpts, settings) -> None:
    client = FakeLLM()
    first = _run(company, entries, excerpts, settings, client)
    assert first["cached"] is False
    assert len(client.calls) == 1

    second = _run(company, entries, excerpts, settings, client)
    assert second["cached"] is True
    assert second["markdown"] == first["markdown"]
    assert len(client.calls) == 1

    third = _run(company, entries, excerpts, settings, client, refresh=True)
    assert third["cached"] is False
    assert len(client.calls) == 2


def test_cache_entry_uses_seven_day_ttl(company, entries, excerpts, settings, monkeypatch) -> None:
    seen: list[tuple[str, int]] = []
    original_put = Cache.put

    def spy_put(self: Cache, key: str, data: bytes, ttl_days: int) -> None:
        seen.append((key, ttl_days))
        original_put(self, key, data, ttl_days)

    monkeypatch.setattr(Cache, "put", spy_put)
    _run(company, entries, excerpts, settings, FakeLLM())
    assert seen == [("report_full_v3:AAPL:2024:spark-x2.5-4b", CACHE_TTL_DAYS)]
    assert CACHE_TTL_DAYS == 7


def test_judge_success_adds_verdicts(company, entries, excerpts, settings) -> None:
    judge = FakeLLM(
        text='{"claims": [{"claim": "Revenue reached $383.3 billion.", "verdict": "supported", "evidence": ["revenue.FY2024"]}]}',
        model="fake-judge",
    )
    payload = _run(company, entries, excerpts, settings, FakeLLM(), judge=True, judge_client=judge)  # type: ignore[arg-type]
    assert payload["totals"]["judged"] is True
    assert payload["totals"]["verdict_counts"]["supported"] == 1
    assert payload["verdicts"][0]["verdict"] == "supported"


def test_judge_failure_degrades_gracefully(company, entries, excerpts, settings) -> None:
    broken = FakeLLM(text="not json at all")
    payload = _run(company, entries, excerpts, settings, FakeLLM(), judge=True, judge_client=broken)  # type: ignore[arg-type]
    assert payload["totals"]["judged"] is False
    assert payload["verdicts"] is None
    assert payload["markdown"]


def test_missing_openrouter_key_raises_backend_unavailable(company, entries, excerpts, settings) -> None:
    with pytest.raises(BackendUnavailable):
        generate_full_report(
            "AAPL",
            2024,
            backend="openrouter",
            company=company,
            ledger=Ledger(entries=entries),
            excerpts=excerpts,
            settings=settings,
        )


# --- HTTP route -----------------------------------------------------------------------------


@pytest.fixture
def route_env(monkeypatch: pytest.MonkeyPatch, entries, excerpts, settings) -> dict[str, Any]:
    """Route the endpoint through the real generator with a fake LLM and temp cache (no SEC access)."""
    fake = FakeLLM()
    captured: dict[str, Any] = {}

    def fake_generate(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return generate_full_report(
            kwargs["ticker"],
            kwargs["fy"],
            backend=kwargs["backend"],
            judge=kwargs["judge"],
            refresh=kwargs["refresh"],
            company=kwargs["company"],
            ledger=Ledger(entries=entries),
            excerpts=excerpts,
            client=fake,  # type: ignore[arg-type]
            settings=settings,
        )

    monkeypatch.setattr(routes_report, "generate_full_report", fake_generate)
    return {"fake": fake, "captured": captured}


def test_route_returns_consolidated_report(route_env) -> None:
    client = TestClient(app)
    resp = client.post("/api/companies/aapl/report", json={"fy": 2024})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ticker"] == "AAPL"
    assert body["fy"] == 2024
    assert body["markdown"].startswith("## Executive Summary")
    assert [s["id"] for s in body["sections"]][0] == "summary"
    assert body["totals"]["sections_found"] == 5
    assert body["excerpts"][0]["id"] == "RF1"
    assert body["verdicts"] is None
    assert body["cached"] is False
    assert "generated_at" in body
    assert len(route_env["fake"].calls) == 1


def test_route_defaults_fy_and_passes_flags(route_env) -> None:
    client = TestClient(app)
    resp = client.post("/api/companies/AAPL/report", json={"refresh": True, "judge": False})
    assert resp.status_code == 200, resp.text
    captured = route_env["captured"]
    assert captured["refresh"] is True
    assert isinstance(captured["fy"], int) and captured["fy"] >= 2000


def test_route_backend_unavailable_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_unavailable(**_: Any) -> None:
        raise BackendUnavailable("openrouter", "OpenRouter API key not configured")

    monkeypatch.setattr(routes_report, "generate_full_report", raise_unavailable)
    client = TestClient(app)
    resp = client.post("/api/companies/AAPL/report", json={"fy": 2024, "backend": "openrouter"})
    assert resp.status_code == 503
    assert "openrouter" in resp.json()["detail"]


def test_route_unknown_ticker_404() -> None:
    client = TestClient(app)
    resp = client.post("/api/companies/NONEXISTENT999/report", json={"fy": 2024})
    assert resp.status_code == 404


def test_route_invalid_backend_422() -> None:
    client = TestClient(app)
    resp = client.post("/api/companies/AAPL/report", json={"fy": 2024, "backend": "bogus"})
    assert resp.status_code == 422


def test_per_section_endpoint_still_registered() -> None:
    client = TestClient(app)
    resp = client.get("/api/report/sections")
    assert resp.status_code == 200
    assert len(resp.json()) == 10


def test_get_cached_full_report_is_read_only(company, entries, excerpts, settings) -> None:
    # Nothing saved yet: no model call, no result.
    assert get_cached_full_report("AAPL", 2024, settings=settings) is None

    llm = FakeLLM()
    _run(company, entries, excerpts, settings, llm)
    assert len(llm.calls) == 1

    saved = get_cached_full_report("AAPL", 2024, settings=settings)
    assert saved is not None
    assert saved["cached"] is True
    assert saved["markdown"].startswith("## Executive Summary")
    assert len(llm.calls) == 1  # reading never generates

    # Different year or judge setting means a different cache key.
    assert get_cached_full_report("AAPL", 2023, settings=settings) is None
    assert get_cached_full_report("AAPL", 2024, judge=True, settings=settings) is None


def test_get_saved_report_route(company, entries, excerpts, settings, monkeypatch) -> None:
    monkeypatch.setattr(routes_report, "get_settings", lambda: settings)
    monkeypatch.setattr(routes_report, "get_coverage_list", lambda: [company])
    app.dependency_overrides[routes_report.get_settings] = lambda: settings
    try:
        client = TestClient(app)
        assert client.get("/api/companies/aapl/report?fy=2024").status_code == 404

        _run(company, entries, excerpts, settings, FakeLLM())
        resp = client.get("/api/companies/aapl/report?fy=2024")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["cached"] is True
        assert body["ticker"] == "AAPL"

        assert client.get("/api/companies/zzzz/report?fy=2024").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_empty_model_response_is_not_cached(company, entries, excerpts, settings) -> None:
    empty = FakeLLM(text="   ")
    with pytest.raises(BackendUnavailable, match="empty response"):
        _run(company, entries, excerpts, settings, empty)
    assert get_cached_full_report("AAPL", 2024, settings=settings) is None
