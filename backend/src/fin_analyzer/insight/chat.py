"""Grounded chat Q&A over the fact ledger and 10-K excerpts.

- build_company_ledger: builds the full ledger exactly like generate_section does.
- select_entries: keyword/tag relevance selection with a compact core-set fallback.
- retrieve_excerpts: top-k TF-IDF excerpts from 10-K Items 1A and 7.
- chat_messages: grounded prompt builder (system rules + facts + excerpts + history).
- answer_question: orchestrates selection, LLM completion and the numeric guard.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from fin_analyzer.analytics.flags import detect_flags
from fin_analyzer.analytics.peers import PeerTable, peer_stats
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.analytics.scores import compute_scores
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.edgar.facts import align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.filing_text import get_10k_sections
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.insight.guard import CheckedMention, verify_numbers
from fin_analyzer.insight.ledger import Ledger, LedgerEntry, build_ledger
from fin_analyzer.insight.llm import LLMClient, get_writer
from fin_analyzer.insight.retrieval import Excerpt, ExcerptIndex, chunk
from fin_analyzer.market.chs_service import compute_chs_for_company
from fin_analyzer.storage.cache import Cache

MAX_ENTRIES = 80
MIN_MATCHED_BEFORE_CORE = 12
MAX_EXCERPTS = 3
MAX_HISTORY_TURNS = 6
MAX_HISTORY_CHARS = 800

CHAT_SYSTEM_PROMPT = """You are a candid, knowledgeable financial analyst answering a user's question about one company. Give the relevant numbers and then your own assessment and practical advice, not just a recitation of figures.

Rules:
1. Ground every fact in the listed facts and filing excerpts below.
2. Copy numbers exactly as displayed in the list. Never compute new numbers or do your own arithmetic, and do not introduce any figure that is not in the list, not even in your assessment.
3. If a needed fact is missing, say "not in the data", then still give your best qualitative view clearly labelled as such.
4. Be direct: state what the numbers say, give a clear judgement (strong, mixed, concerning...) with the reason, and say what to watch or do next. You may say whether the picture looks attractive or cautionary and give practical guidance. Avoid personalised orders such as "sell your shares", and avoid guarantees or price predictions.
5. At most 250 words, with the facts first and your assessment after.
6. Cite the supporting entry ids or excerpt ids in square brackets, e.g. [revenue.FY2024] or [R2]. Your own judgements need no citation."""

_STOPWORDS = frozenset(
    "the and for are was were what how why does did has have had with that this from "
    "about into over than then them their its our your you can could would should "
    "tell give show me please company year fiscal compared compare vs".split()
)

# Question words -> ledger tags / label fragments they hint at.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "profit": ("profitability",), "profitable": ("profitability",),
    "profitability": ("profitability",), "margin": ("profitability",),
    "margins": ("profitability",), "earnings": ("profitability",),
    "income": ("profitability",), "roe": ("profitability",), "roa": ("profitability",),
    "debt": ("leverage", "solvency"), "leverage": ("leverage",),
    "leveraged": ("leverage",), "borrowing": ("leverage",),
    "solvency": ("solvency",), "interest": ("leverage", "solvency"),
    "liquidity": ("liquidity",), "liquid": ("liquidity",), "current": ("liquidity",),
    "cash": ("cash_flow", "liquidity"), "capex": ("cash_flow",),
    "capital": ("cash_flow",), "flow": ("cash_flow",), "fcf": ("cash_flow",),
    "efficiency": ("efficiency",), "turnover": ("efficiency",),
    "inventory": ("efficiency", "liquidity"), "receivables": ("efficiency",),
    "revenue": ("overview",), "sales": ("overview",), "growth": ("overview",),
    "grew": ("overview",), "size": ("overview",),
    "peer": ("peers",), "peers": ("peers",), "industry": ("peers",),
    "percentile": ("peers",), "median": ("peers",),
    "risk": ("red_flags", "flags"), "risks": ("red_flags", "flags"),
    "flag": ("red_flags", "flags"), "flags": ("red_flags", "flags"),
    "warning": ("red_flags", "flags"), "health": ("scores",),
    "score": ("scores",), "scores": ("scores",), "altman": ("scores",),
    "piotroski": ("scores",), "beneish": ("scores",), "bankruptcy": ("scores",),
    "manipulation": ("scores",),
}

_CORE_IDS = (
    "revenue", "gross_profit", "operating_income", "net_income", "gross_margin",
    "net_margin", "operating_margin", "roe", "current_ratio", "free_cash_flow",
    "operating_cash_flow", "total_assets", "equity", "debt_to_equity",
)


@dataclass(frozen=True)
class ChatAnswer:
    """Result of a grounded chat answer."""

    answer: str
    mentions: list[CheckedMention]
    unsupported_rate: float | None
    model: str
    latency_s: float
    cited_ids: list[str]
    entries: list[LedgerEntry] = field(default_factory=list)
    excerpts: list[Excerpt] = field(default_factory=list)


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 3 and t not in _STOPWORDS]


def build_company_ledger(company: Company, fy: int, settings: Settings) -> Ledger:
    """Build the full ledger for a company/fy (same pipeline as generate_section)."""
    cache = Cache(settings.cache_db)
    sec_client = SecClient(user_agent=settings.sec_user_agent, cache=cache)
    facts = align_annual_facts(fetch_company_facts(sec_client, company.cik))
    ratios = compute_ratios(facts)
    scores = compute_scores(facts, fy)
    flags = detect_flags(facts, ratios, scores, fy)
    scores["chs"] = compute_chs_for_company(company, facts, fy, cache)
    extras: dict[str, Any] = {"scores": scores, "red_flags": flags}
    try:
        table = PeerTable.load(cache)
        if not table.get_ratios(company.ticker, fy) and fy in ratios:
            table.data.setdefault(company.ticker.upper(), {})[fy] = {
                k: rv.value for k, rv in ratios[fy].items()
            }
        peers = peer_stats(company.ticker, fy, table)
        if peers:
            extras["peers"] = peers
    except Exception:
        pass
    return build_ledger(company, facts, ratios, fy, extras=extras)


def _fy_entries(ledger: Ledger, fy: int) -> list[LedgerEntry]:
    all_tags: set[str] = set()
    for e in ledger.entries:
        all_tags.update(e.tags)
    # Entries without tags would be dropped by slice(); include them via a direct filter.
    sliced = {e.id for e in ledger.slice(all_tags, fy)}
    return [e for e in ledger.entries if e.id in sliced]


def select_entries(
    ledger: Ledger, question: str, fy: int, cap: int = MAX_ENTRIES
) -> list[LedgerEntry]:
    """Select ledger entries relevant to the question; fall back to a compact core set."""
    candidates = _fy_entries(ledger, fy)
    q_tokens = _tokens(question)
    hint_tags: set[str] = set()
    for t in q_tokens:
        hint_tags.update(_SYNONYMS.get(t, ()))

    scored: list[tuple[int, int, LedgerEntry]] = []
    for idx, e in enumerate(candidates):
        haystack = set(_tokens(f"{e.label} {e.id.replace('.', ' ').replace('_', ' ')}"))
        # Also match underscore-joined fragments (e.g. "debt_to_equity" -> debt, equity).
        score = 2 * sum(1 for t in q_tokens if t in haystack or any(t in h for h in haystack))
        score += sum(1 for tag in e.tags if tag in hint_tags)
        if score > 0:
            scored.append((score, idx, e))
    scored.sort(key=lambda s: (-s[0], s[1]))
    selected = [e for _, _, e in scored[:cap]]

    if len(selected) < MIN_MATCHED_BEFORE_CORE:
        seen = {e.id for e in selected}
        core = [
            e for e in candidates
            if e.id not in seen
            and (e.id.split(".")[0] in _CORE_IDS or "overview" in e.tags)
        ]
        selected.extend(core[: cap - len(selected)])
    return selected[:cap]


def retrieve_excerpts(
    company: Company, fy: int, question: str, settings: Settings, k: int = MAX_EXCERPTS
) -> list[Excerpt]:
    """Top-k TF-IDF excerpts from 10-K Items 1A and 7; [] when filing text is unavailable."""
    try:
        sections = get_10k_sections(company.ticker, fy, cache=Cache(settings.cache_db))
        chunks: list[Excerpt] = []
        chunks += chunk(sections.get("1A", "") or "", item="1A", id_prefix="R")
        chunks += chunk(sections.get("7", "") or "", item="7", id_prefix="M")
        if not chunks:
            return []
        return ExcerptIndex.build(chunks).search(question, k=k)
    except Exception:
        return []


def _clean_history(history: list[dict[str, str]] | None) -> list[dict[str, str]]:
    turns: list[dict[str, str]] = []
    for t in history or []:
        role = t.get("role") if isinstance(t, dict) else getattr(t, "role", None)
        content = t.get("content") if isinstance(t, dict) else getattr(t, "content", None)
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            turns.append({"role": role, "content": content.strip()[:MAX_HISTORY_CHARS]})
    return turns[-MAX_HISTORY_TURNS:]


def chat_messages(
    company: Company,
    fy: int,
    question: str,
    entries: list[LedgerEntry],
    excerpts: list[Excerpt] | None = None,
    history: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Build grounded chat messages: system rules, facts/excerpts context, history, question."""
    lines = [
        f"Company: {company.name} ({company.ticker})",
        f"Fiscal Year: FY{fy}",
        "",
        "Financial Facts (allowed numbers), format `id | label | display | period`:",
    ]
    lines += [f"{e.id} | {e.label} | {e.display} | {e.period}" for e in entries]
    if excerpts:
        lines += ["", "Filing Excerpts (qualitative context):"]
        lines += [f"[{x.id}] {x.text}" for x in excerpts]
    messages: list[dict[str, str]] = [
        {"role": "system", "content": CHAT_SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(lines)},
    ]
    messages += _clean_history(history)
    messages.append({"role": "user", "content": f"Question: {question.strip()}"})
    return messages


_CITE_RE = re.compile(r"\[([^\[\]]+)\]")


def _mask_citations(text: str) -> str:
    """Blank out bracketed citations (same length) so ids aren't parsed as numbers."""
    return _CITE_RE.sub(lambda m: " " * len(m.group(0)), text)


def extract_cited_ids(text: str, known_ids: set[str]) -> list[str]:
    """Return known entry/excerpt ids cited in brackets, in order of first appearance."""
    cited: list[str] = []
    for m in _CITE_RE.finditer(text):
        for part in re.split(r"[,;]", m.group(1)):
            cid = part.strip()
            if cid in known_ids and cid not in cited:
                cited.append(cid)
    return cited


def answer_question(
    company: Company,
    fy: int,
    question: str,
    backend: str = "local",
    history: list[dict[str, str]] | None = None,
    *,
    ledger: Ledger | None = None,
    excerpts: list[Excerpt] | None = None,
    client: LLMClient | None = None,
    settings: Settings | None = None,
) -> ChatAnswer:
    """Answer a question grounded in the ledger/excerpts and verify numbers with the guard.

    Raises BackendUnavailable if the LLM backend cannot be reached.
    """
    cfg = settings or get_settings()
    if ledger is None:
        ledger = build_company_ledger(company, fy, cfg)
    entries = select_entries(ledger, question, fy)
    if excerpts is None:
        excerpts = retrieve_excerpts(company, fy, question, cfg)

    messages = chat_messages(company, fy, question, entries, excerpts, history)
    writer = client or get_writer(backend, cfg)  # type: ignore[arg-type]
    result = writer.complete(messages, max_tokens=900)

    guard = verify_numbers(_mask_citations(result.text), entries)
    known = {e.id for e in entries} | {x.id for x in excerpts}
    return ChatAnswer(
        answer=result.text,
        mentions=guard.mentions,
        unsupported_rate=guard.unsupported_rate,
        model=result.model,
        latency_s=result.latency_s,
        cited_ids=extract_cited_ids(result.text, known),
        entries=entries,
        excerpts=excerpts,
    )
