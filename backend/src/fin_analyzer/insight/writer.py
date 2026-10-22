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
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.universe import Company, find_company, load_universe
from fin_analyzer.insight.guard import CheckedMention, GuardResult, verify_numbers
from fin_analyzer.insight.ledger import Ledger, LedgerEntry, build_ledger
from fin_analyzer.insight.llm import LLMClient, get_judge, get_writer
from fin_analyzer.insight.prompts import (
    Excerpt,
    judge_messages,
    writer_messages,
)
from fin_analyzer.insight.sections import Section, get_section
from fin_analyzer.storage.cache import Cache

JudgeVerdictType = Literal["supported", "contradicted", "not_verifiable"]
VALID_JUDGE_VERDICTS: frozenset[str] = frozenset(
    {"supported", "contradicted", "not_verifiable"}
)


@dataclass(frozen=True)
class JudgeVerdict:
    """Qualitative verdict emitted by LLM judge for a specific claim."""

    claim: str
    verdict: JudgeVerdictType
    evidence: list[str]

    def __post_init__(self) -> None:
        if self.verdict not in VALID_JUDGE_VERDICTS:
            raise ValueError(
                f"Invalid verdict {self.verdict!r}. Must be one of {sorted(VALID_JUDGE_VERDICTS)}"
            )
        if not isinstance(self.evidence, list):
            object.__setattr__(self, "evidence", list(self.evidence))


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

    @property
    def mentions(self) -> list[CheckedMention]:
        """Convenience accessor for numeric mentions verified by guard."""
        return self.guard.mentions

    @property
    def unsupported_rate(self) -> float | None:
        """Convenience accessor for unsupported number rate metric."""
        return self.guard.unsupported_rate


def _find_universe_path() -> Path:
    """Resolve path to resources/universe.csv."""
    candidates = [
        Path(__file__).resolve().parents[3] / "resources" / "universe.csv",
        Path("resources/universe.csv"),
        Path("backend/resources/universe.csv"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return candidates[0]


def judge_section(
    client: LLMClient,
    section_text: str,
    entries: list[LedgerEntry],
    excerpts: list[Excerpt] | None = None,
) -> list[JudgeVerdict]:
    """Run qualitative claim verification using LLM-as-a-judge.

    Parses JSON output matching schema:
    {"claims": [{"claim": str, "verdict": "supported"|"contradicted"|"not_verifiable", "evidence": [str]}]}
    Retries once on JSON parse error with a reminder.
    """
    messages = judge_messages(section_text, entries, excerpts)
    result = client.complete(messages, json_mode=True)

    def parse_payload(raw_text: str) -> list[JudgeVerdict]:
        data = json.loads(raw_text)
        if isinstance(data, list):
            raw_claims = data
        elif isinstance(data, dict):
            raw_claims = data.get("claims", [])
        else:
            raise ValueError("Expected JSON object or list")

        verdicts: list[JudgeVerdict] = []
        for item in raw_claims:
            if not isinstance(item, dict):
                continue
            claim = str(item.get("claim", "")).strip()
            v_str = str(item.get("verdict", "")).strip().lower()
            if v_str not in VALID_JUDGE_VERDICTS:
                v_str = "not_verifiable"
            raw_ev = item.get("evidence", [])
            if isinstance(raw_ev, list):
                ev_list = [str(e) for e in raw_ev]
            elif raw_ev:
                ev_list = [str(raw_ev)]
            else:
                ev_list = []
            verdicts.append(
                JudgeVerdict(
                    claim=claim,
                    verdict=v_str,  # type: ignore[arg-type]
                    evidence=ev_list,
                )
            )
        return verdicts

    try:
        return parse_payload(result.text)
    except Exception:
        # Retry once with formatting prompt
        retry_messages = messages + [
            {"role": "assistant", "content": result.text},
            {
                "role": "user",
                "content": (
                    "Your previous response was not valid JSON. Please respond ONLY with a valid JSON object: "
                    '{"claims": [{"claim": "...", "verdict": "supported"|"contradicted"|"not_verifiable", "evidence": ["..."]}]}'
                ),
            },
        ]
        retry_result = client.complete(retry_messages, json_mode=True)
        return parse_payload(retry_result.text)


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
        universe_path = _find_universe_path()
        universe = load_universe(universe_path)
        candidates = find_company(ticker, universe)
        if not candidates:
            raise ValueError(f"Company with ticker {ticker!r} not found in universe")
        exact = [c for c in candidates if c.ticker.upper() == ticker.upper()]
        company = exact[0] if exact else candidates[0]

    # 3. Resolve ledger (and intermediate facts/ratios if ledger not provided)
    if ledger is None:
        if facts is None:
            cache = Cache(cfg.cache_db)
            sec_client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
            raw_facts = fetch_company_facts(sec_client, company.cik)
            facts = align_annual_facts(raw_facts)

        if ratios is None:
            ratios = compute_ratios(facts)

        scores = compute_scores(facts, fy)
        flags = detect_flags(facts, ratios, scores, fy)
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
        ledger = build_ledger(company, facts, ratios, fy, extras=extras)

    # 4. Slice ledger for section tags and fiscal year
    entries = ledger.slice(section.tags, fy)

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
        if j_client is not None:
            try:
                verdicts = judge_section(
                    client=j_client,
                    section_text=llm_result.text,
                    entries=entries,
                    excerpts=excerpts,
                )
                judged = True
            except Exception:
                verdicts = None
                judged = False

    return SectionReport(
        section_id=section_id,
        text=llm_result.text,
        guard=guard_result,
        verdicts=verdicts,
        model=llm_result.model,
        latency_s=llm_result.latency_s,
        judged=judged,
    )
