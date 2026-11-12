"""Tests for grounded prompt builder and section writer.

Per Section 5.2 and Task 8 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path
from typing import Any
import pytest

from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.config import Settings
from fin_analyzer.edgar.facts import AnnualFacts, FactValue
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.guard import GuardResult, verify_numbers
from fin_analyzer.insight.ledger import Ledger, LedgerEntry
from fin_analyzer.insight.llm import LLMResult
from fin_analyzer.insight.prompts import (
    Excerpt,
    baseline_messages,
    judge_messages,
    writer_messages,
)
from fin_analyzer.insight.sections import Section, get_section
from fin_analyzer.insight.writer import (
    JudgeVerdict,
    SectionReport,
    generate_section,
    judge_section,
)


class MockLLMClient:
    """Mock LLMClient returning canned responses for tests."""

    def __init__(
        self,
        text: str = "In FY2024, revenue was $383.3 billion, and gross margin was 46.2%.",
        model: str = "mock-spark-4b",
        latency_s: float = 0.42,
    ) -> None:
        self.text = text
        self.model = model
        self.latency_s = latency_s
        self.calls: list[list[dict[str, Any]]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 600,
        json_mode: bool = False,
    ) -> LLMResult:
        self.calls.append(messages)
        return LLMResult(
            text=self.text,
            model=self.model,
            latency_s=self.latency_s,
            usage={"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
        )


@pytest.fixture
def sample_company() -> Company:
    return Company(
        ticker="AAPL",
        cik=320193,
        name="Apple Inc.",
        sic=3571,
        sic_description="Electronic Computers",
    )


@pytest.fixture
def sample_section() -> Section:
    return get_section("profitability")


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


def test_prompt_lists_every_slice_entry_display(
    sample_company: Company,
    sample_section: Section,
    sample_entries: list[LedgerEntry],
):
    """Verify writer_messages outputs every ledger entry's display, id, label, and period."""
    messages = writer_messages(
        company=sample_company,
        fy=2024,
        section=sample_section,
        entries=sample_entries,
    )

    assert len(messages) == 2
    system_msg = messages[0]["content"]
    user_msg = messages[1]["content"]

    # Verify user message contains company metadata and section details
    assert "Apple Inc." in user_msg
    assert "AAPL" in user_msg
    assert "FY2024" in user_msg
    assert sample_section.title in user_msg
    assert sample_section.guidance in user_msg

    # Verify every entry's display, id, label, period are present
    for entry in sample_entries:
        assert entry.id in user_msg
        assert entry.label in user_msg
        assert entry.display in user_msg
        assert entry.period in user_msg
        expected_line = f"{entry.id} | {entry.label} | {entry.display} | {entry.period}"
        assert expected_line in user_msg


def test_prompt_forbids_computation_and_advice(
    sample_company: Company,
    sample_section: Section,
    sample_entries: list[LedgerEntry],
):
    """Verify system message contains mandatory constraints: no computation, no advice, exact display, etc."""
    messages = writer_messages(
        company=sample_company,
        fy=2024,
        section=sample_section,
        entries=sample_entries,
    )

    system_msg = messages[0]["content"].lower()

    # Required role and audience
    assert "financial analyst" in system_msg
    assert "retail investors" in system_msg or "students" in system_msg

    # Explicit rules
    assert "use only numbers from the provided list" in system_msg
    assert "copy them exactly as displayed" in system_msg
    assert "never compute new numbers" in system_msg
    assert "describe direction in words" in system_msg
    assert "no investment advice" in system_msg
    assert "120–200 words" in system_msg or "120-200 words" in system_msg


def test_writer_messages_with_excerpts(
    sample_company: Company,
    sample_section: Section,
    sample_entries: list[LedgerEntry],
):
    """Verify excerpts are formatted with their id and text in the user prompt."""
    excerpts = [
        Excerpt(id="E1", item="revenue", text="International sales accounted for 58% of net sales."),
        Excerpt(id="E2", item="risk", text="Fluctuations in foreign currencies may impact revenue."),
    ]
    messages = writer_messages(
        company=sample_company,
        fy=2024,
        section=sample_section,
        entries=sample_entries,
        excerpts=excerpts,
    )

    user_msg = messages[1]["content"]
    assert "[E1] International sales accounted for 58% of net sales." in user_msg
    assert "[E2] Fluctuations in foreign currencies may impact revenue." in user_msg


def test_writer_messages_empty_excerpts_omitted(
    sample_company: Company,
    sample_section: Section,
    sample_entries: list[LedgerEntry],
):
    """Verify no excerpts header is included when excerpts is None or empty."""
    messages_none = writer_messages(sample_company, 2024, sample_section, sample_entries, excerpts=None)
    assert "Qualitative Filing Excerpts" not in messages_none[1]["content"]

    messages_empty = writer_messages(sample_company, 2024, sample_section, sample_entries, excerpts=[])
    assert "Qualitative Filing Excerpts" not in messages_empty[1]["content"]


def test_baseline_messages(sample_company: Company, sample_section: Section):
    """Verify baseline_messages (Condition B0) produces unconstrained prompt with raw statement facts."""
    raw_facts = {
        "revenue": FactValue(
            item="revenue",
            fiscal_year=2024,
            value=383285000000.0,
            unit="USD",
            concept="us-gaap:Revenues",
            accession="0000320193-24-000106",
            period_end=date(2024, 9, 28),
        ),
        "gross_profit": FactValue(
            item="gross_profit",
            fiscal_year=2024,
            value=180683000000.0,
            unit="USD",
            concept="us-gaap:GrossProfit",
            accession="0000320193-24-000106",
            period_end=date(2024, 9, 28),
        ),
    }

    messages = baseline_messages(
        company=sample_company,
        fy=2024,
        section=sample_section,
        raw_facts=raw_facts,
    )

    assert len(messages) == 2
    system_msg = messages[0]["content"].lower()
    user_msg = messages[1]["content"]

    assert "financial analyst" in system_msg
    assert "no investment advice" in system_msg
    assert "120–200 words" in system_msg or "120-200 words" in system_msg

    assert "Apple Inc." in user_msg
    assert "FY2024" in user_msg
    assert sample_section.title in user_msg
    assert "revenue: 383285000000.0 USD" in user_msg
    assert "gross_profit: 180683000000.0 USD" in user_msg


def test_section_report_dataclass(sample_entries: list[LedgerEntry]):
    """Verify SectionReport is an immutable dataclass with property accessors."""
    text = "In FY2024, revenue reached $383.3 billion, up 2.0%."
    guard_res = verify_numbers(text, sample_entries)

    report = SectionReport(
        section_id="profitability",
        text=text,
        guard=guard_res,
        verdicts=None,
        model="spark-x2.5-4b",
        latency_s=1.25,
        judged=False,
    )

    assert report.section_id == "profitability"
    assert report.text == text
    assert report.guard is guard_res
    assert report.verdicts is None
    assert report.model == "spark-x2.5-4b"
    assert report.latency_s == 1.25
    assert report.judged is False

    # Check property shortcuts
    assert report.mentions == guard_res.mentions
    assert report.unsupported_rate == guard_res.unsupported_rate

    # Immutability
    with pytest.raises((FrozenInstanceError, AttributeError)):
        report.text = "modified"  # type: ignore[misc]


def test_judge_verdict_validation():
    """Verify JudgeVerdict validates verdict choices and is frozen."""
    v1 = JudgeVerdict(
        claim="Revenue increased YoY",
        verdict="supported",
        evidence=["revenue.yoy_pct.FY2024"],
    )
    assert v1.verdict == "supported"
    assert v1.evidence == ["revenue.yoy_pct.FY2024"]

    v2 = JudgeVerdict(claim="Unverifiable statement", verdict="not_verifiable", evidence=[])
    assert v2.verdict == "not_verifiable"

    v3 = JudgeVerdict(claim="False claim", verdict="contradicted", evidence=["gross_margin.FY2024"])
    assert v3.verdict == "contradicted"

    with pytest.raises(ValueError, match="Invalid verdict"):
        JudgeVerdict(claim="Invalid", verdict="unknown_verdict", evidence=[])  # type: ignore[arg-type]

    with pytest.raises((FrozenInstanceError, AttributeError)):
        v1.claim = "Changed"  # type: ignore[misc]


def test_generate_section_unknown_section_raises_keyerror(sample_company: Company):
    """Verify generate_section raises KeyError when given an unknown section_id."""
    with pytest.raises(KeyError, match="Unknown report section id"):
        generate_section(
            ticker="AAPL",
            fy=2024,
            section_id="non_existent_section",
            company=sample_company,
        )


def test_generate_section_attaches_guard_result(
    sample_company: Company,
    sample_entries: list[LedgerEntry],
):
    """Verify generate_section invokes LLM, runs numeric guard, and attaches GuardResult."""
    ledger = Ledger(entries=sample_entries)
    mock_client = MockLLMClient(
        text="In FY2024, revenue was $383.3 billion, representing growth of 2.0%. Gross margin was 46.2%."
    )

    report = generate_section(
        ticker="AAPL",
        fy=2024,
        section_id="profitability",
        company=sample_company,
        ledger=ledger,
        client=mock_client,
    )

    assert isinstance(report, SectionReport)
    assert report.section_id == "profitability"
    assert report.text == mock_client.text
    assert report.model == "mock-spark-4b"
    assert report.latency_s == 0.42
    assert report.judged is False
    assert report.verdicts is None

    # GuardResult assertions
    assert isinstance(report.guard, GuardResult)
    # Check that numbers were verified against the ledger entries
    verified_entries = [m.entry_id for m in report.guard.mentions if m.status == "verified"]
    assert "revenue.FY2024" in verified_entries
    assert "gross_margin.FY2024" in verified_entries
    assert "revenue.yoy_pct.FY2024" in verified_entries
    assert report.guard.unsupported_rate == 0.0


def test_generate_section_with_judge_true_success(
    sample_company: Company,
    sample_entries: list[LedgerEntry],
):
    """Verify generate_section runs judge when judge=True and judge_client is provided."""
    ledger = Ledger(entries=sample_entries)
    mock_writer = MockLLMClient(
        text="Revenue expanded to $383.3 billion while gross margin improved to 46.2%."
    )
    judge_json = (
        '{"claims": ['
        '{"claim": "Revenue expanded", "verdict": "supported", "evidence": ["revenue.yoy_pct.FY2024"]}, '
        '{"claim": "Gross margin improved", "verdict": "supported", "evidence": ["gross_margin.FY2024"]}'
        ']}'
    )
    mock_judge = MockLLMClient(text=judge_json, model="mock-judge-model")

    report = generate_section(
        ticker="AAPL",
        fy=2024,
        section_id="profitability",
        judge=True,
        company=sample_company,
        ledger=ledger,
        client=mock_writer,
        judge_client=mock_judge,
    )

    assert report.judged is True
    assert report.verdicts is not None
    assert len(report.verdicts) == 2
    assert report.verdicts[0].claim == "Revenue expanded"
    assert report.verdicts[0].verdict == "supported"
    assert report.verdicts[0].evidence == ["revenue.yoy_pct.FY2024"]
    assert report.verdicts[1].claim == "Gross margin improved"
    assert report.verdicts[1].verdict == "supported"


def test_generate_section_with_judge_true_graceful_failure(
    sample_company: Company,
    sample_entries: list[LedgerEntry],
):
    """Verify that when judge evaluation fails, generate_section does not crash and marks judged=False."""
    ledger = Ledger(entries=sample_entries)
    mock_writer = MockLLMClient(text="Revenue was $383.3 billion.")
    # Judge outputs unparseable non-JSON text twice
    mock_broken_judge = MockLLMClient(text="Sorry, I cannot format this as JSON.")

    report = generate_section(
        ticker="AAPL",
        fy=2024,
        section_id="profitability",
        judge=True,
        company=sample_company,
        ledger=ledger,
        client=mock_writer,
        judge_client=mock_broken_judge,
    )

    # Per design doc D11, judge failure is non-blocking
    assert report.judged is False
    assert report.verdicts is None
    assert report.text == "Revenue was $383.3 billion."
    assert report.guard is not None


def test_generate_section_with_judge_false_ignores_judge_client(
    sample_company: Company,
    sample_entries: list[LedgerEntry],
):
    """Verify that when judge=False, judge is not executed even if judge_client is provided."""
    ledger = Ledger(entries=sample_entries)
    mock_writer = MockLLMClient(text="Revenue was $383.3 billion.")
    mock_judge = MockLLMClient(text='{"claims": []}')

    report = generate_section(
        ticker="AAPL",
        fy=2024,
        section_id="profitability",
        judge=False,
        company=sample_company,
        ledger=ledger,
        client=mock_writer,
        judge_client=mock_judge,
    )

    assert report.judged is False
    assert report.verdicts is None
    assert len(mock_judge.calls) == 0


def test_generate_section_dependency_resolution(tmp_path: Path):
    """Verify generate_section resolves company, facts, ratios, and ledger when not injected."""
    # Write a temporary coverage_list CSV
    coverage_list_csv = tmp_path / "coverage_list.csv"
    coverage_list_csv.write_text(
        "ticker,cik,name,sic,sic_description\n"
        "AAPL,320193,Apple Inc.,3571,Electronic Computers\n",
        encoding="utf-8",
    )

    # Prepare mock facts
    company_obj = Company(
        ticker="AAPL",
        cik=320193,
        name="Apple Inc.",
        sic=3571,
        sic_description="Electronic Computers",
    )
    facts: AnnualFacts = {
        2024: {
            "revenue": FactValue(
                item="revenue",
                fiscal_year=2024,
                value=383285000000.0,
                unit="USD",
                concept="us-gaap:Revenues",
                accession="0000320193-24-000106",
                period_end=date(2024, 9, 28),
            ),
            "gross_profit": FactValue(
                item="gross_profit",
                fiscal_year=2024,
                value=180683000000.0,
                unit="USD",
                concept="us-gaap:GrossProfit",
                accession="0000320193-24-000106",
                period_end=date(2024, 9, 28),
            ),
        },
        2023: {
            "revenue": FactValue(
                item="revenue",
                fiscal_year=2023,
                value=383285000000.0,
                unit="USD",
                concept="us-gaap:Revenues",
                accession="0000320193-23-000106",
                period_end=date(2023, 9, 30),
            ),
        },
    }

    mock_client = MockLLMClient(
        text="In FY2024, revenue was $383.3 billion, and gross profit was $180.7 billion."
    )

    # Pass company and facts directly, letting ratios and ledger be computed automatically
    report = generate_section(
        ticker="AAPL",
        fy=2024,
        section_id="profitability",
        company=company_obj,
        facts=facts,
        client=mock_client,
    )

    assert isinstance(report, SectionReport)
    assert report.section_id == "profitability"
    assert len(mock_client.calls) == 1
    # Check that facts were computed into ledger and passed to client
    user_prompt = mock_client.calls[0][1]["content"]
    assert "revenue.FY2024" in user_prompt
    assert "$383.3 billion" in user_prompt


def test_judge_section_retries_once_on_bad_json():
    """Verify judge_section retries once when receiving invalid JSON before succeeding."""
    calls_count = 0

    class RetryMockLLMClient:
        def complete(self, messages: list[dict[str, Any]], **kwargs) -> LLMResult:
            nonlocal calls_count
            calls_count += 1
            if calls_count == 1:
                return LLMResult(text="Not JSON", model="judge", latency_s=0.1)
            return LLMResult(
                text='{"claims": [{"claim": "Test claim", "verdict": "supported", "evidence": ["e1"]}]}',
                model="judge",
                latency_s=0.1,
            )

    client = RetryMockLLMClient()  # type: ignore[assignment]
    verdicts = judge_section(client, "Some section text", [])
    assert calls_count == 2
    assert len(verdicts) == 1
    assert verdicts[0].claim == "Test claim"
    assert verdicts[0].verdict == "supported"
