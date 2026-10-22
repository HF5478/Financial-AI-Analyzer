"""Unit tests for LLM-as-a-judge qualitative claim verification.

Per Section 5.2 and Task 15 of Financial AI Analyzer Design Document:
- test_parses_valid_json_verdicts
- test_retries_once_on_invalid_json_then_raises_judgefailed
- test_retry_succeeds_on_second_attempt
- test_unknown_verdict_value_rejected
- test_judge_messages_structure
"""

from __future__ import annotations

from typing import Any
import pytest

from fin_analyzer.insight.judge import (
    JudgeFailed,
    JudgeVerdict,
    VALID_JUDGE_VERDICTS,
    judge_messages,
    judge_section,
)
from fin_analyzer.insight.ledger import LedgerEntry
from fin_analyzer.insight.llm import LLMResult


class MockLLMClient:
    """Mock LLMClient for testing completions and retries."""

    def __init__(self, responses: list[str] | str, model: str = "mock-judge") -> None:
        if isinstance(responses, str):
            self.responses = [responses]
        else:
            self.responses = list(responses)
        self.model = model
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 600,
        json_mode: bool = False,
    ) -> LLMResult:
        call_idx = len(self.calls)
        self.calls.append(
            {
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "json_mode": json_mode,
            }
        )
        if call_idx < len(self.responses):
            text = self.responses[call_idx]
        else:
            text = self.responses[-1]
        return LLMResult(
            text=text,
            model=self.model,
            latency_s=0.05,
            usage={"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
        )


@pytest.fixture
def sample_entries() -> list[LedgerEntry]:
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
    ]


def test_parses_valid_json_verdicts(sample_entries: list[LedgerEntry]):
    """Verify judge_section parses valid JSON and markdown-fenced JSON into JudgeVerdict objects."""
    valid_json = (
        '{"claims": ['
        '  {"claim": "Revenue grew by 2.0%", "verdict": "supported", "evidence": ["revenue.yoy_pct.FY2024"]},'
        '  {"claim": "Operating profit fell 50%", "verdict": "contradicted", "evidence": ["revenue.FY2024"]},'
        '  {"claim": "Customer satisfaction reached all-time highs", "verdict": "not_verifiable", "evidence": []}'
        "]}"
    )

    client = MockLLMClient(valid_json)
    verdicts = judge_section(
        client=client,  # type: ignore[arg-type]
        section_text="In FY2024, revenue grew by 2.0%.",
        entries=sample_entries,
    )

    assert len(client.calls) == 1
    assert client.calls[0]["json_mode"] is True
    assert client.calls[0]["temperature"] == 0.0

    assert len(verdicts) == 3
    assert verdicts[0].claim == "Revenue grew by 2.0%"
    assert verdicts[0].verdict == "supported"
    assert verdicts[0].evidence == ["revenue.yoy_pct.FY2024"]
    assert verdicts[0].to_dict() == {
        "claim": "Revenue grew by 2.0%",
        "verdict": "supported",
        "evidence": ["revenue.yoy_pct.FY2024"],
    }

    assert verdicts[1].claim == "Operating profit fell 50%"
    assert verdicts[1].verdict == "contradicted"

    assert verdicts[2].claim == "Customer satisfaction reached all-time highs"
    assert verdicts[2].verdict == "not_verifiable"
    assert verdicts[2].evidence == []

    # Test markdown-fenced json stripping
    fenced_json = f"```json\n{valid_json}\n```"
    fenced_client = MockLLMClient(fenced_json)
    fenced_verdicts = judge_section(
        client=fenced_client,  # type: ignore[arg-type]
        section_text="In FY2024, revenue grew by 2.0%.",
        entries=sample_entries,
    )
    assert len(fenced_verdicts) == 3
    assert fenced_verdicts[0].claim == "Revenue grew by 2.0%"


def test_retries_once_on_invalid_json_then_raises_judgefailed(
    sample_entries: list[LedgerEntry],
):
    """Verify judge_section retries once on invalid JSON, then raises JudgeFailed if second attempt also fails."""
    client = MockLLMClient(["Not JSON at all", "{still: invalid json}"])

    with pytest.raises(JudgeFailed) as exc_info:
        judge_section(
            client=client,  # type: ignore[arg-type]
            section_text="Revenue reached record levels.",
            entries=sample_entries,
        )

    assert len(client.calls) == 2
    # Verify the retry prompt included the reminder
    retry_messages = client.calls[1]["messages"]
    assert len(retry_messages) >= 3
    assert any("Please respond ONLY with a valid JSON object" in m["content"] for m in retry_messages)
    assert "LLM judge failed after retry" in str(exc_info.value)


def test_retry_succeeds_on_second_attempt(sample_entries: list[LedgerEntry]):
    """Verify judge_section retries once upon malformed response and succeeds when second response is valid."""
    bad_attempt = "Sorry, as an AI I cannot evaluate this directly without formatting."
    good_attempt = (
        '{"claims": ['
        '  {"claim": "Revenue reached $383.3 billion", "verdict": "supported", "evidence": ["revenue.FY2024"]}'
        "]}"
    )

    client = MockLLMClient([bad_attempt, good_attempt])
    verdicts = judge_section(
        client=client,  # type: ignore[arg-type]
        section_text="Revenue reached $383.3 billion.",
        entries=sample_entries,
    )

    assert len(client.calls) == 2
    assert len(verdicts) == 1
    assert verdicts[0].claim == "Revenue reached $383.3 billion"
    assert verdicts[0].verdict == "supported"
    assert verdicts[0].evidence == ["revenue.FY2024"]


def test_unknown_verdict_value_rejected(sample_entries: list[LedgerEntry]):
    """Verify unknown verdict values are rejected both by JudgeVerdict and judge_section."""
    # 1. Direct dataclass instantiation rejects unknown verdict
    with pytest.raises(ValueError, match="Invalid verdict"):
        JudgeVerdict(
            claim="Market share expanded",
            verdict="uncertain",  # type: ignore[arg-type]
            evidence=[],
        )

    # 2. Unknown verdict from LLM triggers retry and raises JudgeFailed if uncorrected
    unknown_verdict_json = (
        '{"claims": ['
        '  {"claim": "Market share expanded", "verdict": "plausible", "evidence": []}'
        "]}"
    )
    client = MockLLMClient([unknown_verdict_json, unknown_verdict_json])

    with pytest.raises(JudgeFailed):
        judge_section(
            client=client,  # type: ignore[arg-type]
            section_text="Market share expanded.",
            entries=sample_entries,
        )

    assert len(client.calls) == 2


def test_judge_messages_structure(sample_entries: list[LedgerEntry]):
    """Verify judge_messages creates correct system and user messages with required role and formatting."""
    section_text = "Apple revenue rose 2.0% in FY2024 reaching $383.3 billion."
    excerpts = [
        {"id": "risk_1", "text": "Competition in consumer electronics remains intense."},
    ]

    messages = judge_messages(
        section_text=section_text,
        entries=sample_entries,
        excerpts=excerpts,
    )

    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"

    sys_text = messages[0]["content"]
    assert "qualitative claim verifier" in sys_text
    assert '"claims"' in sys_text
    assert "supported" in sys_text
    assert "contradicted" in sys_text
    assert "not_verifiable" in sys_text

    user_text = messages[1]["content"]
    assert "Report Section Text:" in user_text
    assert section_text in user_text
    assert "Financial Facts (ledger slice):" in user_text
    for entry in sample_entries:
        expected_line = f"{entry.id} | {entry.label} | {entry.display} | {entry.period}"
        assert expected_line in user_text

    assert "Filing Excerpts:" in user_text
    assert "[risk_1] Competition in consumer electronics remains intense." in user_text
