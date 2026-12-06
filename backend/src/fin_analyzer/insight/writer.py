"""Section insight generator and report builder.

Per Section 4.2, Section 5.2, and Task 8 of Financial AI Analyzer Design Document:
- generate_section orchestrates:
  1. Section resolution and validation.
  2. Dependency resolution (company, facts, ratios, ledger).
  3. Ledger slicing for section-specific tags and fiscal year.
  4. Grounded prompt assembly via writer_messages.
  5. LLM completion via OpenAI-compatible gateway (LM Studio or OpenRouter).
  6. Deterministic numeric grounding guard verification.
  7. Optional LLM judge qualitative evaluation.
  8. Immutable SectionReport delivery.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Literal

from fin_analyzer.analytics.flags import detect_flags
from fin_analyzer.analytics.peers import PeerTable, peer_stats
from fin_analyzer.analytics.ratios import RatioValue, compute_ratios
from fin_analyzer.analytics.scores import compute_scores
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.facts import (
    AnnualFacts,
    align_annual_facts,
    fetch_company_facts,
)
from fin_analyzer.edgar.filing_text import get_10k_sections
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import Company, find_company, load_coverage_list
from fin_analyzer.insight.guard import CheckedMention, GuardResult, verify_numbers
from fin_analyzer.insight.judge import (
    JudgeFailed,
    JudgeVerdict,
    VALID_JUDGE_VERDICTS,
    judge_messages,
    judge_section,
)
from fin_analyzer.insight.ledger import Ledger, LedgerEntry, build_ledger
from fin_analyzer.insight.llm import BackendUnavailable, LLMClient, get_judge, get_writer
from fin_analyzer.insight.prompts import (
    Excerpt,
    writer_messages,
)
from fin_analyzer.insight.retrieval import ExcerptIndex, chunk
from fin_analyzer.insight.sections import Section, get_section
from fin_analyzer.market.chs_service import compute_chs_for_company
from fin_analyzer.storage.cache import Cache

__all__ = [
    "JudgeFailed",
    "JudgeVerdict",
    "SectionReport",
    "generate_section",
    "judge_section",
]

@dataclass(frozen=True)
class SectionReport:
    """Complete verified report section artifact."""

    section_id: str
    text: str
    guard: GuardResult
    verdicts: list[JudgeVerdict] | None
    model: str
    latency_s: float
    judged: bool
    excerpts: list[Excerpt] | None = None

    @property
    def mentions(self) -> list[CheckedMention]:
        """Convenience accessor for numeric mentions verified by guard."""
        return self.guard.mentions

    @property
    def unsupported_rate(self) -> float | None:
        """Convenience accessor for unsupported number rate metric."""
        return self.guard.unsupported_rate


def _find_coverage_list_path() -> Path:
    """Resolve path to resources/coverage_list.csv."""
    candidates = [
        Path(__file__).resolve().parents[3] / "resources" / "coverage_list.csv",
        Path("resources/coverage_list.csv"),
        Path("backend/resources/coverage_list.csv"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return candidates[0]


def build_company_ledger(
    company: Company,
    fy: int,
    cfg: Settings,
    *,
    facts: AnnualFacts | None = None,
    ratios: dict[int, dict[str, RatioValue]] | None = None,
) -> Ledger:
    """Build the fact ledger for a company and fiscal year (shared by section and full reports)."""
    if facts is None:
        cache = Cache(cfg.cache_db)
        sec_client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
        raw_facts = fetch_company_facts(sec_client, company.cik)
        facts = align_annual_facts(raw_facts)

    if ratios is None:
        ratios = compute_ratios(facts)

    scores = compute_scores(facts, fy)
    flags = detect_flags(facts, ratios, scores, fy)
    try:
        scores["chs"] = compute_chs_for_company(company, facts, fy, Cache(cfg.cache_db))
    except Exception:
        pass  # CHS is optional market-based context
    peers_extras: dict[str, Any] = {}
    try:
        cache = Cache(cfg.cache_db)
        table = PeerTable.load(cache)
        if not table.get_ratios(company.ticker, fy) and fy in ratios:
            if company.ticker.upper() not in table.data:
                table.data[company.ticker.upper()] = {}
            table.data[company.ticker.upper()][fy] = {
                k: rv.value for k, rv in ratios[fy].items()
            }
        peers_extras = peer_stats(company.ticker, fy, table)
    except Exception:
        peers_extras = {}

    extras: dict[str, Any] = {"scores": scores, "red_flags": flags}
    if peers_extras:
        extras["peers"] = peers_extras
    return build_ledger(company, facts, ratios, fy, extras=extras)


def generate_section(
    ticker: str,
    fy: int,
    section_id: str,
    backend: str = "local",
    judge: bool = False,
    *,
    company: Company | None = None,
    facts: AnnualFacts | None = None,
    ratios: dict[int, dict[str, RatioValue]] | None = None,
    ledger: Ledger | None = None,
    client: LLMClient | None = None,
    judge_client: LLMClient | None = None,
    settings: Settings | None = None,
    excerpts: list[Excerpt] | None = None,
) -> SectionReport:
    """Generate a verified, grounded report section for a company and fiscal year."""
    # 1. Validate section_id
    section = get_section(section_id)

    cfg = settings or get_settings()

    # 2. Resolve company
    if company is None:
        coverage_list_path = _find_coverage_list_path()
        coverage_list = load_coverage_list(coverage_list_path)
        candidates = find_company(ticker, coverage_list)
        if not candidates:
            raise ValueError(f"Company with ticker {ticker!r} not found in coverage_list")
        exact = [c for c in candidates if c.ticker.upper() == ticker.upper()]
        company = exact[0] if exact else candidates[0]

    # 3. Resolve ledger (and intermediate facts/ratios if ledger not provided)
    if ledger is None:
        ledger = build_company_ledger(company, fy, cfg, facts=facts, ratios=ratios)

    # 4. Slice ledger for section tags and fiscal year
    entries = ledger.slice(section.tags, fy)

    # 4.5. Retrieve 10-K qualitative excerpts if not explicitly provided
    if excerpts is None:
        if section_id == "risks":
            try:
                cache = Cache(cfg.cache_db)
                filing_sections = get_10k_sections(company.ticker, fy, cache=cache)
                item_1a = filing_sections.get("1A", "")
                if item_1a:
                    chunks = chunk(item_1a, item="1A")
                    if chunks:
                        index = ExcerptIndex.build(chunks)
                        query = f"{company.name} risk factors uncertainties headwinds competition market operational regulatory"
                        retrieved = index.search(query, k=4)
                        excerpts = retrieved if retrieved else chunks[:4]
            except Exception:
                excerpts = None
        elif section_id == "overview":
            try:
                cache = Cache(cfg.cache_db)
                filing_sections = get_10k_sections(company.ticker, fy, cache=cache)
                item_7 = filing_sections.get("7", "")
                if item_7:
                    chunks = chunk(item_7, item="7")
                    if chunks:
                        index = ExcerptIndex.build(chunks)
                        query = f"{company.name} executive overview financial condition operating results"
                        retrieved = index.search(query, k=4)
                        excerpts = retrieved if retrieved else chunks[:4]
            except Exception:
                excerpts = None

    # 5. Build prompt messages
    messages = writer_messages(
        company=company,
        fy=fy,
        section=section,
        entries=entries,
        excerpts=excerpts,
    )

    # 6. Execute LLM completion
    writer_client = client or get_writer(backend, cfg)  # type: ignore[arg-type]
    llm_result = writer_client.complete(messages)

    # 7. Run numeric grounding guard
    guard_result = verify_numbers(llm_result.text, entries)

    # 8. Run LLM judge if requested
    verdicts: list[JudgeVerdict] | None = None
    judged: bool = False
    if judge:
        j_client = judge_client or get_judge(cfg)
        if j_client is None:
            judged = False
            verdicts = None
        else:
            try:
                verdicts = judge_section(
                    client=j_client,
                    section_text=llm_result.text,
                    entries=entries,
                    excerpts=excerpts,
                )
                judged = True
            except (JudgeFailed, BackendUnavailable, Exception):
                judged = False
                verdicts = None

    return SectionReport(
        section_id=section_id,
        text=llm_result.text,
        guard=guard_result,
        verdicts=verdicts,
        model=llm_result.model,
        latency_s=llm_result.latency_s,
        judged=judged,
        excerpts=excerpts,
    )
