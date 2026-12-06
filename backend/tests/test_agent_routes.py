"""HTTP contract tests for /api/agent/chat and /api/agent/status."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fin_analyzer.api import routes_agent
from fin_analyzer.api.main import app
from fin_analyzer.config import Settings, get_settings
from tests.agent_fakes import FakeLLM, calls_turn, offline_data, text_turn  # noqa: F401


@pytest.fixture
def unconfigured(tmp_path: Path) -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: Settings(
        cache_db=tmp_path / "c.sqlite", openrouter_api_key=None, tavily_api_key=None
    )
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, dict[str, Any]]]:
    settings = Settings(cache_db=tmp_path / "c.sqlite", openrouter_api_key="sk-test", tavily_api_key=None,
                        agent_model="test/model-x")
    app.dependency_overrides[get_settings] = lambda: settings
    holder: dict[str, Any] = {}

    def fake_client(cfg: Settings) -> FakeLLM | None:
        return holder["llm"]

    monkeypatch.setattr(routes_agent, "get_agent_client", fake_client)
    try:
        yield TestClient(app), holder
    finally:
        app.dependency_overrides.clear()


def test_status_unconfigured(unconfigured: TestClient) -> None:
    resp = unconfigured.get("/api/agent/status")
    assert resp.status_code == 200
    assert resp.json() == {"available": False, "model": None, "web_search": False}


def test_status_configured_reports_model_and_web_search(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        cache_db=tmp_path / "c.sqlite", openrouter_api_key="sk-test", tavily_api_key="tvly", agent_model="m/x"
    )
    try:
        resp = TestClient(app).get("/api/agent/status")
    finally:
        app.dependency_overrides.clear()
    assert resp.json() == {"available": True, "model": "m/x", "web_search": True}


def test_chat_returns_503_llm_unavailable_without_backend(unconfigured: TestClient) -> None:
    resp = unconfigured.post("/api/agent/chat", json={"messages": [{"role": "user", "content": "hi"}], "workspace": []})
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"] == "llm_unavailable"
    assert "OPENROUTER_API_KEY" in body["message"]


def test_chat_validates_request(configured: tuple[TestClient, dict[str, Any]]) -> None:
    client, _ = configured
    empty = client.post("/api/agent/chat", json={"messages": [], "workspace": []})
    assert empty.status_code == 422
    bad_role = client.post("/api/agent/chat", json={"messages": [{"role": "system", "content": "x"}]})
    assert bad_role.status_code == 422
    last_assistant = client.post("/api/agent/chat", json={"messages": [{"role": "assistant", "content": "x"}]})
    assert last_assistant.status_code == 422


def test_chat_happy_path_matches_spec_shape(configured: tuple[TestClient, dict[str, Any]], offline_data: None) -> None:
    client, holder = configured
    holder["llm"] = FakeLLM([
        calls_turn(("compare_companies", {"tickers": ["AAPL", "MSFT", "NVDA"]})),
        calls_turn(("get_price_history", {"tickers": ["AAPL", "MSFT"], "range": "6m"})),
        calls_turn(("search_10k", {"ticker": "MSFT", "query": "competition pricing pressure"})),
        text_turn("Here is the comparison on the board. Pricing pressure is noted in the filing [1]."),
    ])
    resp = client.post("/api/agent/chat", json={
        "messages": [{"role": "user", "content": "Compare AAPL MSFT NVDA, price, and risks"}],
        "workspace": [{"id": "old", "type": "kpi", "title": "Old card"}],
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"reply", "views", "remove_view_ids", "citations", "tool_calls", "guard", "model"}
    assert body["model"] == "fake/agent-model"
    types = {v["type"] for v in body["views"]}
    assert {"compare_table", "price_chart", "filing_quotes"} <= types
    assert body["citations"][0]["kind"] == "10k"
    assert all(set(t) == {"name", "args", "ok", "ms"} for t in body["tool_calls"])
    assert set(body["guard"]) == {"numbers_cited", "verified", "unverified"}


def test_chat_never_500s_on_tool_errors(configured: tuple[TestClient, dict[str, Any]], offline_data: None) -> None:
    client, holder = configured
    holder["llm"] = FakeLLM([
        calls_turn(("get_scores", {"tickers": ["ZZZZ"]})),
        text_turn("That ticker is not in the coverage list."),
    ])
    resp = client.post("/api/agent/chat", json={"messages": [{"role": "user", "content": "scores for ZZZZ"}]})
    assert resp.status_code == 200
    body = resp.json()
    assert body["tool_calls"][0]["ok"] is False
    assert body["views"] == []


def test_chat_maps_backend_failure_to_503(configured: tuple[TestClient, dict[str, Any]]) -> None:
    from fin_analyzer.insight.llm import BackendUnavailable

    client, holder = configured

    class Down(FakeLLM):
        def complete_with_tools(self, *a: Any, **k: Any) -> Any:
            raise BackendUnavailable(backend="openrouter", message="connection refused")

    holder["llm"] = Down([])
    resp = client.post("/api/agent/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert resp.status_code == 503
    assert resp.json()["error"] == "llm_unavailable"
