"""Tests for grounded chat Q&A (insight/chat.py and POST /api/companies/{ticker}/chat)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
import pytest

from fin_analyzer.api.main import app
from fin_analyzer.config import Settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight import chat as chat_mod
from fin_analyzer.insight.chat import (
    CHAT_SYSTEM_PROMPT,
    MAX_ENTRIES,
    answer_question,
    chat_messages,
    extract_cited_ids,
    select_entries,
)
from fin_analyzer.insight.ledger import Ledger, LedgerEntry
from fin_analyzer.insight.llm import BackendUnavailable, LLMResult
from fin_analyzer.insight.retrieval import Excerpt


class MockLLMClient:
    def __init__(self, text: str = "", model: str = "mock-4b", raises: Exception | None = None) -> None:
        self.text, self.model, self.raises = text, model, raises
        self.calls: list[list[dict[str, Any]]] = []

    def complete(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResult:
        self.calls.append(messages)
        if self.raises:
            raise self.raises
        return LLMResult(text=self.text, model=self.model, latency_s=0.3)


def _e(id_: str, label: str, display: str, value: float, unit: str, tags: tuple[str, ...]) -> LedgerEntry:
    return LedgerEntry(id=id_, label=label, value=value, unit=unit, period=id_.rsplit(".", 1)[-1],
                       display=display, source="test", tags=tags)


@pytest.fixture
def company() -> Company:
    return Company(ticker="AAPL", cik=320193, name="Apple Inc.", sic=3571, sic_description="Computers")


@pytest.fixture
def ledger() -> Ledger:
    return Ledger(entries=[
        _e("revenue.FY2024", "Revenue", "$383.3 billion", 383.3e9, "USD", ("overview", "profitability")),
        _e("gross_margin.FY2024", "Gross margin", "46.2%", 46.2, "pct", ("profitability",)),
        _e("debt_to_equity.FY2024", "Debt to equity", "1.5x", 1.5, "x", ("leverage", "solvency")),
        _e("current_ratio.FY2024", "Current ratio", "0.99x", 0.99, "x", ("liquidity", "overview")),
        _e("revenue.FY2023", "Revenue", "$380.0 billion", 380e9, "USD", ("overview",)),
    ])


def test_select_entries_keyword_and_fy_filter(ledger: Ledger) -> None:
    sel = select_entries(ledger, "How much debt does it carry?", 2024)
    assert sel[0].id == "debt_to_equity.FY2024"
    assert all("FY2023" not in e.id for e in sel)


def test_select_entries_fallback_core_set(ledger: Ledger) -> None:
    sel = select_entries(ledger, "zzzz qqqq", 2024)
    ids = {e.id for e in sel}
    assert "revenue.FY2024" in ids and "current_ratio.FY2024" in ids


def test_select_entries_cap() -> None:
    big = Ledger(entries=[
        _e(f"m{i}.FY2024", "Margin metric", f"{i}%", float(i), "pct", ("profitability",)) for i in range(200)
    ])
    assert len(select_entries(big, "margin", 2024)) == MAX_ENTRIES


def test_chat_messages_structure(company: Company, ledger: Ledger) -> None:
    hist = [{"role": "user", "content": "hi"}, {"role": "system", "content": "evil"},
            {"role": "assistant", "content": "hello"}]
    msgs = chat_messages(company, 2024, "What is revenue?", list(ledger.entries)[:1],
                         [Excerpt(id="R1", item="1A", text="Supply risk.")], hist)
    assert msgs[0] == {"role": "system", "content": CHAT_SYSTEM_PROMPT}
    assert "revenue.FY2024 | Revenue | $383.3 billion | FY2024" in msgs[1]["content"]
    assert "[R1] Supply risk." in msgs[1]["content"]
    assert [m["role"] for m in msgs[2:]] == ["user", "assistant", "user"]
    assert msgs[-1]["content"] == "Question: What is revenue?"
    for phrase in ("not in the data", "150 words", "brackets"):
        assert phrase in CHAT_SYSTEM_PROMPT


def test_extract_cited_ids() -> None:
    text = "Revenue [revenue.FY2024, R1] and again [R1][bogus]."
    assert extract_cited_ids(text, {"revenue.FY2024", "R1"}) == ["revenue.FY2024", "R1"]


def test_answer_question_guard_and_citations(company: Company, ledger: Ledger) -> None:
    client = MockLLMClient("Revenue was $383.3 billion [revenue.FY2024] with a 99.9% margin [R1].")
    res = answer_question(company, 2024, "revenue?", ledger=ledger, client=client,
                          excerpts=[Excerpt(id="R1", item="1A", text="x")], settings=Settings())
    by_text = {m.mention.text: m.status for m in res.mentions}
    assert by_text["$383.3 billion"] == "verified"
    assert by_text["99.9%"] == "unverified"
    assert res.unsupported_rate == 0.5
    assert res.cited_ids == ["revenue.FY2024", "R1"]
    assert res.model == "mock-4b"
    # citation brackets are not parsed as numbers
    assert all(m.mention.text not in ("2024", "1") for m in res.mentions)
    for m in res.mentions:
        assert res.answer[m.mention.start:m.mention.end] == m.mention.text


def test_answer_question_backend_unavailable(company: Company, ledger: Ledger) -> None:
    client = MockLLMClient(raises=BackendUnavailable("local", "refused"))
    with pytest.raises(BackendUnavailable):
        answer_question(company, 2024, "q", ledger=ledger, client=client, excerpts=[], settings=Settings())


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, company: Company, ledger: Ledger):
    monkeypatch.setattr("fin_analyzer.api.routes_chat.get_coverage_list", lambda: [company])
    monkeypatch.setattr(chat_mod, "build_company_ledger", lambda c, fy, s: ledger)
    monkeypatch.setattr(chat_mod, "retrieve_excerpts", lambda *a, **k: [])
    return TestClient(app)


def test_route_success(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    client = MockLLMClient("Gross margin was 46.2% [gross_margin.FY2024].")
    monkeypatch.setattr(chat_mod, "get_writer", lambda backend, cfg: client)
    r = api.post("/api/companies/aapl/chat", json={
        "question": "margin?", "fy": 2024, "backend": "local",
        "history": [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["cited_ids"] == ["gross_margin.FY2024"]
    assert body["mentions"][0]["status"] == "verified"
    assert body["unsupported_rate"] == 0.0
    assert {"answer", "model", "latency_s"} <= body.keys()
    assert len(client.calls[0]) == 5  # system, context, 2 history turns, question


def test_route_backend_unavailable_503(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(backend: str, cfg: Any) -> Any:
        raise BackendUnavailable(backend, "connection refused")
    monkeypatch.setattr(chat_mod, "get_writer", boom)
    r = api.post("/api/companies/AAPL/chat", json={"question": "q", "fy": 2024})
    assert r.status_code == 503
    assert "unavailable" in r.json()["detail"]


def test_route_validation(api: TestClient) -> None:
    assert api.post("/api/companies/ZZZZ/chat", json={"question": "q", "fy": 2024}).status_code == 404
    assert api.post("/api/companies/AAPL/chat", json={"question": "", "fy": 2024}).status_code == 422
    assert api.post("/api/companies/AAPL/chat", json={"question": "   ", "fy": 2024}).status_code == 422
    assert api.post("/api/companies/AAPL/chat", json={"question": "q", "fy": 2024, "backend": "x"}).status_code == 422
