"""Single-call full financial report generator.

Produces ONE Markdown report covering every fixed section topic (Section 4.4 ordering) in a
single LLM completion, bracketed by an Executive Summary and a Bottom Line:
  1. Cache lookup (report_full_v3 key, 7-day TTL) unless refresh is requested.
  2. Ledger build (shared with per-section generation) and 10-K excerpt retrieval.
  3. One grounded prompt over the union of section ledger tags.
  4. Deterministic numeric guard over the whole report and per ## heading.
  5. Optional LLM judge over the whole report.
  6. Cache write and JSON-serialisable payload.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import time
from typing import Any, Literal

from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.coverage_list import Company, find_company, load_coverage_list
from fin_analyzer.edgar.filing_text import get_10k_sections
from fin_analyzer.insight.guard import CheckedMention, GuardResult, verify_numbers
from fin_analyzer.insight.judge import JudgeVerdict, judge_section
from fin_analyzer.insight.ledger import Ledger
from fin_analyzer.insight.llm import BackendUnavailable, LLMClient, get_judge, get_writer
from fin_analyzer.insight.prompts import Excerpt, full_report_messages
from fin_analyzer.insight.retrieval import ExcerptIndex, chunk
from fin_analyzer.insight.sections import SECTIONS
from fin_analyzer.insight.writer import _find_coverage_list_path, build_company_ledger
from fin_analyzer.storage.cache import Cache

__all__ = [
    "CACHE_TTL_DAYS",
    "CACHE_VERSION",
    "FULL_REPORT_MAX_TOKENS",
    "generate_full_report",
    "get_cached_full_report",
]

CACHE_VERSION = "report_full_v3"
CACHE_TTL_DAYS = 7
FULL_REPORT_MAX_TOKENS = 8000

SUMMARY_ID = "summary"
BOTTOM_LINE_ID = "bottom_line"
_SPECIAL_HEADINGS: dict[str, str] = {
    "executive summary": SUMMARY_ID,
    "bottom line": BOTTOM_LINE_ID,
}
_ALL_TAGS: set[str] = set().union(*(s.tags for s in SECTIONS))
_EXPECTED_IDS: list[str] = [SUMMARY_ID] + [s.id for s in SECTIONS] + [BOTTOM_LINE_ID]
_ID_BY_TITLE: dict[str, str] = {
    **_SPECIAL_HEADINGS,
    **{s.title.lower(): s.id for s in SECTIONS},
}


def _writer_model_name(backend: str, cfg: Settings) -> str:
    return cfg.writer_model_local if backend == "local" else cfg.writer_model_api


def _cache_key(ticker: str, fy: int, model: str, judge: bool) -> str:
    key = f"{CACHE_VERSION}:{ticker.upper()}:{fy}:{model}"
    return f"{key}:judge" if judge else key


def _normalise_title(raw: str) -> str:
    return raw.strip().strip("*:").strip().lower()


def _id_for_heading(title: str) -> str:
    norm = _normalise_title(title)
    if norm in _ID_BY_TITLE:
        return _ID_BY_TITLE[norm]
    return re.sub(r"[^a-z0-9]+", "_", norm).strip("_") or "untitled"


def split_headings(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """Split Markdown on level-2 headings.

    Returns (preamble, [(heading_title, body), ...]) where body excludes the heading line.
    Level-3 and deeper headings stay inside their parent body.
    """
    preamble_lines: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    for line in markdown.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
        else:
            preamble_lines.append(line)
    return "\n".join(preamble_lines), [(title, "\n".join(body)) for title, body in sections]


def _mention_counts(checked: list[CheckedMention]) -> tuple[int, int, list[str]]:
    cited = [m for m in checked if m.status != "ignored"]
    verified = sum(1 for m in cited if m.status == "verified")
    unverified = [m.mention.text for m in cited if m.status == "unverified"]
    return len(cited), verified, unverified


_HEADING_MAX_WORDS = 12
_MIN_PASSAGE_WORDS = 25


def _merge_headings(chunks: list[Excerpt], prefix: str) -> list[Excerpt]:
    """Fold short heading-only chunks into the paragraph that follows, then drop tiny fragments.

    The chunker splits on blank lines, so section titles such as "OVERVIEW" become chunks of their
    own. Cited on their own they say nothing, so a heading is kept as the first line of the passage
    it introduces. Chunk ids are renumbered so they stay contiguous.
    """
    merged: list[str] = []
    pending: list[str] = []
    for exc in chunks:
        words = exc.text.split()
        is_heading = len(words) <= _HEADING_MAX_WORDS and not exc.text.rstrip().endswith((".", ";", ":"))
        if is_heading:
            pending.append(exc.text.strip())
            continue
        text = "\n".join([*pending, exc.text.strip()]) if pending else exc.text.strip()
        pending = []
        if len(text.split()) >= _MIN_PASSAGE_WORDS:
            merged.append(text)
    item = chunks[0].item if chunks else ""
    return [Excerpt(id=f"{prefix}{i}", item=item, text=t) for i, t in enumerate(merged, start=1)]


def _supported_by_excerpt(mention_text: str, unit: str, excerpts: list[Excerpt]) -> str | None:
    """Return the id of a cited 10-K passage that states this figure verbatim, if any.

    Figures such as segment revenue live in the filing text rather than in the structured fact
    ledger. They are accepted only when the exact digits appear in a passage the report cites,
    and never for short, ambiguous numbers.
    """
    core = re.search(r"\d[\d,]*(?:\.\d+)?", mention_text)
    if not core:
        return None
    digits = core.group(0).rstrip(",")
    significant = digits.replace(",", "").replace(".", "")
    if "." not in digits and len(significant) < 4 and unit != "pct":
        return None
    if unit == "pct":
        pattern = rf"(?<![\d.,]){re.escape(digits)}\s?(?:%|percent)"
    else:
        pattern = rf"(?<![\d.,]){re.escape(digits)}(?![\d])"
    for exc in excerpts:
        if re.search(pattern, exc.text):
            return exc.id
    return None


def _with_excerpt_support(result: GuardResult, excerpts: list[Excerpt] | None) -> GuardResult:
    """Promote unverified mentions that a cited filing passage states verbatim."""
    if not excerpts:
        return result
    updated: list[CheckedMention] = []
    for item in result.mentions:
        if item.status == "unverified":
            exc_id = _supported_by_excerpt(item.mention.text, item.mention.unit, excerpts)
            if exc_id is not None:
                updated.append(CheckedMention(mention=item.mention, status="verified", entry_id=exc_id))
                continue
        updated.append(item)
    verified = sum(1 for m in updated if m.status == "verified")
    unverified = sum(1 for m in updated if m.status == "unverified")
    checkable = verified + unverified
    return GuardResult(mentions=updated, unsupported_rate=(unverified / checkable) if checkable else None)


def _retrieve_excerpts(company: Company, fy: int, cfg: Settings) -> list[Excerpt]:
    """Retrieve top 10-K excerpts from Item 1A (risks) and Item 7 (MD&A) for citations."""
    cache = Cache(cfg.cache_db)
    queries = {
        "1A": (
            "RF",
            f"{company.name} risk factors uncertainties headwinds competition market operational regulatory",
        ),
        "7": (
            "MD",
            f"{company.name} executive overview financial condition operating results",
        ),
    }
    out: list[Excerpt] = []
    seen: set[str] = set()
    for item, (prefix, query) in queries.items():
        try:
            text = get_10k_sections(company.ticker, fy, cache=cache).get(item, "")
            chunks = _merge_headings(chunk(text, item=item, id_prefix=prefix), prefix) if text else []
            if not chunks:
                continue
            retrieved = ExcerptIndex.build(chunks).search(query, k=4) or chunks[:4]
        except Exception:
            continue
        for exc in retrieved:
            if exc.id not in seen:
                seen.add(exc.id)
                out.append(exc)
    return out


def _resolve_company(ticker: str, cfg: Settings) -> Company:
    coverage_list = load_coverage_list(_find_coverage_list_path())
    candidates = find_company(ticker, coverage_list)
    if not candidates:
        raise KeyError(f"Company with ticker {ticker!r} not found in coverage_list")
    exact = [c for c in candidates if c.ticker.upper() == ticker.upper()]
    return exact[0] if exact else candidates[0]


def get_cached_full_report(
    ticker: str,
    fy: int,
    backend: Literal["local", "openrouter", "gemini"] = "local",
    judge: bool = False,
    *,
    settings: Settings | None = None,
    cache: Cache | None = None,
) -> dict[str, Any] | None:
    """Return the saved report for this company, year, model and judge setting, or None.

    Read-only: it never calls a model, so it is safe to use when a page opens.
    """
    cfg = settings or get_settings()
    store = cache or Cache(cfg.cache_db)
    key = _cache_key(ticker, fy, _writer_model_name(backend, cfg), judge)
    try:
        raw = store.get(key)
        if raw is None:
            return None
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return None
    payload["cached"] = True
    return payload


def generate_full_report(
    ticker: str,
    fy: int,
    backend: Literal["local", "openrouter", "gemini"] = "local",
    judge: bool = False,
    refresh: bool = False,
    *,
    company: Company | None = None,
    ledger: Ledger | None = None,
    excerpts: list[Excerpt] | None = None,
    client: LLMClient | None = None,
    judge_client: LLMClient | None = None,
    settings: Settings | None = None,
    cache: Cache | None = None,
) -> dict[str, Any]:
    """Generate (or return cached) one comprehensive verified report for a company and fiscal year.

    Returns a JSON-serialisable dict; see the FullReportResponse schema for its shape.
    Raises BackendUnavailable when the writer backend cannot be used.
    """
    cfg = settings or get_settings()
    store = cache or Cache(cfg.cache_db)
    model_name = _writer_model_name(backend, cfg)
    key = _cache_key(ticker, fy, model_name, judge)

    if not refresh:
        try:
            raw = store.get(key)
            if raw is not None:
                payload = json.loads(raw)
                payload["cached"] = True
                return payload
        except (ValueError, TypeError):
            pass  # corrupt cache entry: regenerate

    if company is None:
        company = _resolve_company(ticker, cfg)

    writer_client = client or get_writer(backend, cfg)  # may raise BackendUnavailable

    if ledger is None:
        ledger = build_company_ledger(company, fy, cfg)
    entries = ledger.slice(_ALL_TAGS, fy)

    if excerpts is None:
        excerpts = _retrieve_excerpts(company, fy, cfg)

    messages = full_report_messages(
        company=company,
        fy=fy,
        sections=list(SECTIONS),
        entries=entries,
        excerpts=excerpts or None,
    )
    result = writer_client.complete(messages, max_tokens=FULL_REPORT_MAX_TOKENS)
    markdown = result.text.strip()
    if not markdown:
        # Hosted reasoning models occasionally return an empty answer; one retry usually succeeds.
        result = writer_client.complete(messages, max_tokens=FULL_REPORT_MAX_TOKENS)
        markdown = result.text.strip()
    if not markdown:
        # Never cache or show an empty report: surface it as a retryable backend error.
        raise BackendUnavailable(backend, "the model returned an empty response; please try again")

    whole = _with_excerpt_support(verify_numbers(markdown, entries), excerpts)
    cited, verified, unverified = _mention_counts(whole.mentions)

    _, heading_bodies = split_headings(markdown)
    section_stats: list[dict[str, Any]] = []
    found_ids: list[str] = []
    for title, body in heading_bodies:
        sid = _id_for_heading(title)
        found_ids.append(sid)
        guard = _with_excerpt_support(verify_numbers(body, entries), excerpts)
        h_cited, h_verified, h_unverified = _mention_counts(guard.mentions)
        section_stats.append(
            {
                "id": sid,
                "title": title,
                "numbers_cited": h_cited,
                "verified": h_verified,
                "unverified": h_unverified,
            }
        )
    missing = [sid for sid in _EXPECTED_IDS if sid not in found_ids]

    verdicts: list[JudgeVerdict] | None = None
    judged = False
    if judge:
        j_client = judge_client or get_judge(cfg)
        if j_client is not None:
            try:
                verdicts = judge_section(
                    client=j_client,
                    section_text=markdown,
                    entries=entries,
                    excerpts=excerpts or None,
                )
                judged = True
            except Exception:  # judge is optional; any failure degrades to unjudged
                verdicts = None
                judged = False

    verdict_counts: dict[str, int] | None = None
    if verdicts is not None:
        verdict_counts = {"supported": 0, "contradicted": 0, "not_verifiable": 0}
        for v in verdicts:
            verdict_counts[v.verdict] = verdict_counts.get(v.verdict, 0) + 1

    payload: dict[str, Any] = {
        "ticker": ticker.upper(),
        "fy": fy,
        "markdown": markdown,
        "sections": section_stats,
        "totals": {
            "numbers_cited": cited,
            "verified": verified,
            "unverified": len(unverified),
            "unverified_mentions": unverified,
            "verified_pct": round(100.0 * verified / cited, 1) if cited else None,
            "unsupported_rate": whole.unsupported_rate,
            "word_count": len(markdown.split()),
            "sections_expected": len(_EXPECTED_IDS),
            "sections_found": len(found_ids),
            "missing_sections": missing,
            "judged": judged,
            "verdict_counts": verdict_counts,
        },
        "model": result.model,
        "latency_ms": int(round(result.latency_s * 1000)),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cached": False,
        "mentions": [
            {
                "text": m.mention.text,
                "start": m.mention.start,
                "end": m.mention.end,
                "value": m.mention.value,
                "unit": m.mention.unit,
                "decimals": m.mention.decimals,
                "status": m.status,
                "entry_id": m.entry_id,
            }
            for m in whole.mentions
        ],
        "excerpts": [{"id": e.id, "item": e.item, "text": e.text} for e in excerpts] if excerpts else None,
        "verdicts": [
            {"claim": v.claim, "verdict": v.verdict, "evidence": list(v.evidence)} for v in verdicts
        ]
        if verdicts is not None
        else None,
    }

    store.put(key, json.dumps(payload).encode("utf-8"), ttl_days=CACHE_TTL_DAYS)
    return payload
