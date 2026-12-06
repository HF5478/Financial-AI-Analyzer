"""Tests for the AI analyst tool loop: scripted tool calls, views, citations, guard, errors, round limit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fin_analyzer.agent.loop import MAX_ROUNDS, ROUND_LIMIT_REPLY, run_agent
from fin_analyzer.config import Settings
from tests.agent_fakes import FakeLLM, calls_turn, offline_data, text_turn, tool_result  # noqa: F401

TRI = ["AAPL", "MSFT", "NVDA"]


def _settings(tmp_path: Path) -> Settings:
    return Settings(cache_db=tmp_path / "cache.sqlite", openrouter_api_key=None, tavily_api_key=None)


def _gross_margin_reply(messages: list[dict[str, Any]]) -> Any:
    """Reply step that quotes a real number from the compare_companies result, plus a made-up one."""
    res = tool_result(messages, "compare_companies")
    row = next(r for r in res["rows"] if r["metric"] == "gross_margin")
    aapl = row["values"]["AAPL"]
    return text_turn(
        f"Apple's gross margin is {aapl:.1f}% in its latest year. "
        "The filing warns about supply concentration [1]. "
        "A competitor is at 99.9% margin."
    )


def test_three_tool_scenario_produces_views_citations_and_guard(tmp_path: Path, offline_data: None) -> None:
    llm = FakeLLM([
        calls_turn(("compare_companies", {"tickers": TRI})),
        calls_turn(("get_price_history", {"tickers": TRI, "range": "1y"})),
        calls_turn(("search_10k", {"ticker": "AAPL", "query": "supply chain concentration", "fy": 2025})),
        _gross_margin_reply,
    ])
    body = run_agent(
        [{"role": "user", "content": "Compare AAPL, MSFT and NVDA and show the supply chain risk."}],
        [],
        llm,
        settings=_settings(tmp_path),
    )

    # Response shape matches the spec exactly.
    assert set(body) == {"reply", "views", "remove_view_ids", "citations", "tool_calls", "guard", "model"}
    assert set(body["guard"]) == {"numbers_cited", "verified", "unverified"}
    assert body["model"] == "fake/agent-model"
    assert body["remove_view_ids"] == []

    # Views are typed and carry stable ids.
    by_id = {v["id"]: v for v in body["views"]}
    assert by_id["compare:AAPL-MSFT-NVDA"]["type"] == "compare_table"
    assert by_id["price:AAPL-MSFT-NVDA:1y:rebased"]["type"] == "price_chart"
    quote_views = [v for v in body["views"] if v["type"] == "filing_quotes"]
    assert len(quote_views) == 1
    for view in body["views"]:
        assert set(view) == {"id", "type", "title", "data", "source"}

    # Citations: 10-K quote with section and year, referenced by the view.
    assert body["citations"], "expected 10-K citations"
    cit = body["citations"][0]
    assert cit["kind"] == "10k" and cit["ticker"] == "AAPL" and cit["fy"] == 2025
    assert cit["section"] in ("1A", "7") and cit["url"] is None
    assert set(cit) == {"id", "kind", "title", "url", "ticker", "fy", "section", "snippet"}
    assert quote_views[0]["data"]["quotes"][0]["citation_id"] == cit["id"]

    # Tool trace with timings and status.
    names = [t["name"] for t in body["tool_calls"]]
    assert names == ["compare_companies", "get_price_history", "search_10k"]
    assert all(t["ok"] is True and isinstance(t["ms"], int) for t in body["tool_calls"])
    assert body["tool_calls"][0]["args"] == {"tickers": TRI}

    # Guard: the real gross margin verifies, the invented 99.9% does not.
    assert body["guard"]["verified"] >= 1
    assert "99.9%" in body["guard"]["unverified"]
    assert body["guard"]["numbers_cited"] == body["guard"]["verified"] + len(body["guard"]["unverified"])


def test_tools_receive_results_and_tool_schemas_are_offered(tmp_path: Path, offline_data: None) -> None:
    llm = FakeLLM([calls_turn(("get_quote", {"ticker": "AAPL"})), text_turn("Quote shown on the board.")])
    body = run_agent([{"role": "user", "content": "Quote for Apple?"}], [], llm, settings=_settings(tmp_path))
    assert "get_quote" in llm.tool_names_offered and "web_search" in llm.tool_names_offered
    assert body["views"][0]["type"] == "kpi"
    # The second model call saw the tool result as a tool message.
    tool_msgs = [m for m in llm.calls[1] if m["role"] == "tool"]
    assert tool_msgs and '"ok": true' in tool_msgs[0]["content"]


def test_workspace_is_summarised_in_system_prompt(tmp_path: Path, offline_data: None) -> None:
    llm = FakeLLM([text_turn("Nothing to add.")])
    run_agent(
        [{"role": "user", "content": "What is on my board?"}],
        [{"id": "compare:AAPL-MSFT", "type": "compare_table", "title": "Compare AAPL vs MSFT"}],
        llm,
        settings=_settings(tmp_path),
    )
    system = llm.calls[0][0]
    assert system["role"] == "system"
    assert "compare:AAPL-MSFT | compare_table | Compare AAPL vs MSFT" in system["content"]
    assert "never invent" in system["content"].lower() or "invent" in system["content"].lower()


def test_tool_exception_goes_back_to_model_and_loop_continues(tmp_path: Path, offline_data: None) -> None:
    llm = FakeLLM([
        calls_turn(("get_financials", {"ticker": "ZZZZ"})),
        calls_turn(("compare_companies", {"tickers": ["AAPL"]})),  # invalid: needs 2..8
        calls_turn(("no_such_tool", {})),
        calls_turn(("get_quote", "not json")),
        text_turn("I could not find that ticker; please try another."),
    ])
    body = run_agent([{"role": "user", "content": "Financials for ZZZZ"}], [], llm, settings=_settings(tmp_path))
    assert body["reply"].startswith("I could not find")
    assert [t["ok"] for t in body["tool_calls"]] == [False, False, False, False]
    assert body["views"] == []
    tool_msgs = [m for m in llm.calls[1] if m["role"] == "tool"]
    assert "Unknown ticker" in tool_msgs[0]["content"]
    assert '"ok": false' in tool_msgs[0]["content"]
    assert "Unknown tool" in [m for m in llm.calls[3] if m["role"] == "tool"][-1]["content"]


def test_round_limit_stops_after_eight_model_turns(tmp_path: Path, offline_data: None) -> None:
    script = [calls_turn(("get_quote", {"ticker": "AAPL"})) for _ in range(MAX_ROUNDS + 3)]
    llm = FakeLLM(script)
    body = run_agent([{"role": "user", "content": "loop forever"}], [], llm, settings=_settings(tmp_path))
    assert len(llm.calls) == MAX_ROUNDS == 8
    assert body["reply"] == ROUND_LIMIT_REPLY
    assert len(body["tool_calls"]) == MAX_ROUNDS
    assert body["guard"] == {"numbers_cited": 0, "verified": 0, "unverified": []}


def test_web_search_unavailable_is_reported_to_model(tmp_path: Path, offline_data: None) -> None:
    llm = FakeLLM([calls_turn(("web_search", {"query": "apple news"})),
                   text_turn("Web search is not configured, so I cannot report recent news.")])
    body = run_agent([{"role": "user", "content": "news?"}], [], llm, settings=_settings(tmp_path))
    assert body["tool_calls"][0]["ok"] is False
    assert body["citations"] == []
    assert "web_search_unavailable" in [m for m in llm.calls[1] if m["role"] == "tool"][0]["content"]


def test_prose_only_reply_has_no_views_and_guard_counts_zero_for_plain_text(tmp_path: Path) -> None:
    llm = FakeLLM([text_turn("Hello. I can compare companies, show prices and search filings.")])
    body = run_agent([{"role": "user", "content": "hi"}], [], llm, settings=_settings(tmp_path))
    assert body["views"] == [] and body["tool_calls"] == [] and body["citations"] == []
    assert body["guard"]["numbers_cited"] == 0


def test_numbers_in_reply_are_checked_against_tool_results(tmp_path: Path, offline_data: None) -> None:
    llm = FakeLLM([
        calls_turn(("get_quote", {"ticker": "AAPL"})),
        lambda msgs: text_turn("Last close is 100.00 dollars and the 1-year change is 42.5%."),
    ])
    body = run_agent([{"role": "user", "content": "quote"}], [], llm, settings=_settings(tmp_path))
    # 42.5% is not in the quote result (synthetic data), so it must be flagged.
    assert "42.5%" in body["guard"]["unverified"]
