"""Shared fakes for the AI analyst tests: a scripted tool-calling LLM and offline data sources.

No test in this package touches the network: facts come from the committed companyfacts
fixtures, prices are synthetic, and 10-K text is canned.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from fin_analyzer.edgar.facts import align_annual_facts
from fin_analyzer.insight.llm import ToolCall, ToolTurn
from fin_analyzer.market.prices import PriceSeries

FIXTURES = Path(__file__).parent / "fixtures"

Step = ToolTurn | Callable[[list[dict[str, Any]]], ToolTurn]


class FakeLLM:
    """Replays scripted ToolTurns. A step may be a callable that inspects the conversation."""

    model = "fake/agent-model"

    def __init__(self, script: list[Step]) -> None:
        self.script = list(script)
        self.calls: list[list[dict[str, Any]]] = []
        self.tool_names_offered: list[str] = []

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> ToolTurn:
        self.calls.append([dict(m) for m in messages])
        self.tool_names_offered = [t["function"]["name"] for t in tools]
        if not self.script:
            raise AssertionError("FakeLLM script exhausted")
        step = self.script.pop(0)
        return step(messages) if callable(step) else step

    def close(self) -> None:
        return None


def calls_turn(*calls: tuple[str, dict[str, Any] | str], text: str = "") -> ToolTurn:
    tool_calls = []
    for i, (name, args) in enumerate(calls):
        raw = args if isinstance(args, str) else json.dumps(args)
        tool_calls.append(ToolCall(id=f"call_{name}_{i}", name=name, arguments=raw))
    return ToolTurn(text=text, tool_calls=tool_calls, model="fake/agent-model", latency_s=0.0)


def text_turn(text: str) -> ToolTurn:
    return ToolTurn(text=text, tool_calls=[], model="fake/agent-model", latency_s=0.0)


def tool_result(messages: list[dict[str, Any]], tool_call_id_contains: str) -> dict[str, Any]:
    """Parsed JSON result of the most recent tool message whose call id contains the given name."""
    for m in reversed(messages):
        if m.get("role") == "tool" and tool_call_id_contains in m.get("tool_call_id", ""):
            return json.loads(m["content"])
    raise AssertionError(f"no tool result for {tool_call_id_contains}")


@lru_cache
def _facts_for_fixture(name: str) -> dict:
    raw = json.loads((FIXTURES / f"{name}_companyfacts.json").read_text(encoding="utf-8"))
    return align_annual_facts(raw)


FIXTURE_BY_TICKER = {"AAPL": "AAPL", "MSFT": "MSFT", "WMT": "WMT", "NVDA": "AAPL"}


def synthetic_series(symbol: str, days: int = 420, start: float = 100.0, step: float = 0.1) -> PriceSeries:
    end = date(2026, 11, 30)
    dates = tuple(end - timedelta(days=days - 1 - i) for i in range(days))
    close = tuple(round(start + step * i, 4) for i in range(days))
    return PriceSeries(dates=dates, close=close, adj_close=close)


@pytest.fixture
def offline_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace every network-capable agent data source with offline fixtures."""
    from fin_analyzer.agent import data, tools

    def fake_load_facts(company, settings, cache):  # noqa: ANN001
        return _facts_for_fixture(FIXTURE_BY_TICKER.get(company.ticker, "AAPL"))

    def fake_prices(ctx, tickers):  # noqa: ANN001
        return {t: synthetic_series(t, start=100.0 + 10 * i) for i, t in enumerate(tickers)}

    def fake_sections(ticker, fy, cache=None, client=None):  # noqa: ANN001
        return {
            "1A": "Supply chain concentration in Asia could disrupt component availability.\n\n"
                  "Competition in consumer electronics is intense and pricing pressure may rise.",
            "7": "Services revenue grew while hardware margins were stable in the year.",
        }

    monkeypatch.setattr(data, "load_facts", fake_load_facts)
    monkeypatch.setattr(tools, "_load_prices", fake_prices)
    monkeypatch.setattr(tools, "get_10k_sections", fake_sections)
