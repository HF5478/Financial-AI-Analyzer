"""10-K text extraction and section retrieval.

Per Section 4.2 and Task 17 of Financial AI Analyzer Design Document:
- Locate the 10-K for (ticker, fiscal year) through the SEC submissions JSON.
- Download the primary document HTML, convert it to plain text (stdlib only) and
  cut Item 1A (Risk Factors) and Item 7 (MD&A) by their headings.
- Cache extracted sections in the SQLite Cache under key `filing_text_{ticker}_{fy}`.
- On any failure the sections are empty strings and ``FilingText.available`` is False;
  there is no synthetic fallback text. Callers should present "filing text unavailable".
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal

import httpx

from fin_analyzer.edgar.coverage_list import Company, load_coverage_list
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

DEFAULT_FILING_TEXT_TTL_DAYS = 30
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SUBMISSIONS_FILE_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
MIN_SECTION_CHARS = 500


@dataclass(frozen=True)
class FilingText:
    """Extracted 10-K sections plus availability flag."""

    sections: dict[Literal["1A", "7"], str]
    available: bool
    reason: str = ""


def _empty() -> dict[Literal["1A", "7"], str]:
    return {"1A": "", "7": ""}


# ---------------------------------------------------------------------------
# HTML -> text
# ---------------------------------------------------------------------------

_BLOCK_TAGS = {
    "p", "div", "br", "tr", "li", "ul", "ol", "table", "h1", "h2", "h3", "h4",
    "h5", "h6", "section", "article", "header", "footer", "hr", "pre",
}
_SKIP_TAGS = {"script", "style", "head", "title", "ix:header"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """Convert filing HTML into plain text with normalised whitespace and paragraph breaks."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ").replace("​", "")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{2,}", "\n\n", text).strip()


# ---------------------------------------------------------------------------
# Section cutting
# ---------------------------------------------------------------------------

_APOS = r"['’`]?"
_SEP = r"[\s.:\-–—]{0,8}"
_LINE = r"(?im)^[ \t]*"

_START = {
    "1A": re.compile(_LINE + r"item\s*1a" + _SEP + r"risk\s+factors"),
    "7": re.compile(_LINE + r"item\s*7" + _SEP + r"management" + _APOS + r"s\s+discussion"),
}
_END = {
    "1A": re.compile(_LINE + r"item\s*(?:1b|2)\b"),
    "7": re.compile(_LINE + r"item\s*(?:7a|8)\b"),
}


def _cut_item(text: str, item: Literal["1A", "7"]) -> str:
    """Return the body of the heading occurrence followed by the longest section."""
    best = ""
    for m in _START[item].finditer(text):
        end = _END[item].search(text, m.end())
        body = text[m.start() : end.start() if end else len(text)].strip()
        if len(body) > len(best):
            best = body
    return best if len(best) >= MIN_SECTION_CHARS else ""


def extract_sections(html: str) -> dict[Literal["1A", "7"], str]:
    """Extract Item 1A and Item 7 plain text from 10-K HTML (empty string if not found)."""
    text = html_to_text(html)
    return {"1A": _cut_item(text, "1A"), "7": _cut_item(text, "7")}


# ---------------------------------------------------------------------------
# Locating the filing
# ---------------------------------------------------------------------------


def _fiscal_year(report_date: str) -> int | None:
    """Fiscal year label for a period end date.

    Period ends in January / first week of February (52-53 week retailers) belong
    to the prior fiscal year, matching the SEC DEI convention.
    """
    try:
        d = date.fromisoformat(report_date)
    except ValueError:
        return None
    if d.month == 1 or (d.month == 2 and d.day <= 7):
        return d.year - 1
    return d.year


def _match_in_block(block: dict[str, Any], fy: int) -> tuple[str, str] | None:
    forms = block.get("form", [])
    for i, form in enumerate(forms):
        if form != "10-K":
            continue
        if _fiscal_year(block["reportDate"][i]) == fy:
            return block["accessionNumber"][i], block["primaryDocument"][i]
    return None


def find_10k(client: SecClient, cik: int, fy: int) -> tuple[str, str] | None:
    """Return (accession_number, primary_document) of the 10-K for fiscal year ``fy``."""
    subs = client.get_json(SUBMISSIONS_URL.format(cik=cik))
    filings = subs.get("filings", {})
    found = _match_in_block(filings.get("recent", {}), fy)
    if found:
        return found
    for extra in filings.get("files", []):
        try:
            block = client.get_json(SUBMISSIONS_FILE_URL.format(name=extra["name"]))
        except httpx.HTTPError:
            continue
        found = _match_in_block(block, fy)
        if found:
            return found
    return None


def _download_html(client: SecClient, url: str) -> str:
    """GET a filing document using the SecClient's rate limit, User-Agent and retry policy."""
    response: httpx.Response | None = None
    for attempt in range(4):
        client._enforce_rate_limit()
        response = client._client.get(url, headers={"User-Agent": client.user_agent})
        if response.status_code in (429, 503) and attempt < 3:
            time.sleep(0.1 * (2**attempt))
            continue
        break
    assert response is not None
    response.raise_for_status()
    return response.text


def _find_cik(ticker: str) -> int | None:
    here = Path(__file__).resolve()
    for p in (
        here.parents[3] / "resources" / "coverage_list.csv",
        Path("resources/coverage_list.csv"),
        Path("backend/resources/coverage_list.csv"),
    ):
        if p.is_file():
            for c in load_coverage_list(p):
                if c.ticker.upper() == ticker.upper():
                    return c.cik
            return None
    return None


def _fetch_sections(
    ticker: str, fy: int, cache: Cache, client: SecClient | None, company: Company | None
) -> FilingText:
    cik = company.cik if company is not None else _find_cik(ticker)
    if cik is None:
        return FilingText(_empty(), False, f"{ticker} not in coverage list")
    if client is None:
        from fin_analyzer.config import get_settings

        client = SecClient(user_agent=get_settings().sec_user_agent, cache=cache)
    found = find_10k(client, cik, fy)
    if found is None:
        return FilingText(_empty(), False, f"no 10-K found for fiscal year {fy}")
    accession, document = found
    url = ARCHIVE_URL.format(cik=cik, accession=accession.replace("-", ""), document=document)
    sections = extract_sections(_download_html(client, url))
    if not any(sections.values()):
        return FilingText(_empty(), False, "Item 1A / Item 7 headings not found in filing")
    return FilingText(sections, True)


def get_10k_text(
    ticker: str,
    fy: int,
    cache: Cache | None = None,
    client: SecClient | None = None,
    company: Company | None = None,
) -> FilingText:
    """Retrieve 10-K Item 1A / Item 7 with an availability flag. Never raises."""
    cache_key = f"filing_text_{ticker}_{fy}"

    if cache is not None:
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            try:
                parsed = json.loads(cached_data.decode("utf-8"))
                if isinstance(parsed, dict) and "1A" in parsed and "7" in parsed:
                    sections: dict[Literal["1A", "7"], str] = {
                        "1A": str(parsed["1A"]),
                        "7": str(parsed["7"]),
                    }
                    return FilingText(sections, any(sections.values()))
            except Exception as exc:
                logger.warning("Failed to decode cached filing text for %s: %s", cache_key, exc)

    try:
        result = _fetch_sections(ticker, fy, cache or Cache(":memory:"), client, company)
    except Exception as exc:
        result = FilingText(_empty(), False, f"{type(exc).__name__}: {exc}")

    if not result.available:
        logger.warning("Filing text unavailable for %s FY%d: %s", ticker, fy, result.reason)
        return result

    if cache is not None:
        try:
            cache.put(
                cache_key,
                json.dumps(result.sections).encode("utf-8"),
                ttl_days=DEFAULT_FILING_TEXT_TTL_DAYS,
            )
        except Exception as exc:
            logger.warning("Failed to write filing text to cache %s: %s", cache_key, exc)
    return result


def get_10k_sections(
    ticker: str,
    fy: int,
    cache: Cache | None = None,
    client: SecClient | None = None,
) -> dict[Literal["1A", "7"], str]:
    """Return {"1A": ..., "7": ...}; both empty strings when the filing text is unavailable.

    Failures are not cached (they may be transient). Use :func:`get_10k_text` for the flag.
    """
    return get_10k_text(ticker, fy, cache=cache, client=client).sections
