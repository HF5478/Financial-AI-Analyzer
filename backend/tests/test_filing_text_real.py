"""Offline tests for real 10-K text extraction (respx-mocked SEC endpoints)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import respx

from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.edgar.filing_text import (
    _fiscal_year,
    extract_sections,
    get_10k_sections,
    get_10k_text,
    html_to_text,
)
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.storage.cache import Cache

FIXTURE = Path(__file__).parent / "fixtures" / "sample_10k.html"
CO = Company(ticker="AAPL", cik=320193, name="Apple Inc.", sic=3571, sic_description="")
SUBS_URL = "https://data.sec.gov/submissions/CIK0000320193.json"
DOC_URL = "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm"


def _subs() -> dict:
    return {
        "filings": {
            "recent": {
                "form": ["10-Q", "10-K", "10-K", "8-K"],
                "reportDate": ["2024-06-29", "2024-09-28", "2023-09-30", ""],
                "accessionNumber": ["0000320193-24-000100", "0000320193-24-000123", "0000320193-23-000106", "x"],
                "primaryDocument": ["q.htm", "aapl-20240928.htm", "aapl-20230930.htm", "y.htm"],
            },
            "files": [],
        }
    }


def _client(cache: Cache) -> SecClient:
    return SecClient(user_agent="test-agent", cache=cache, max_rps=0)


def test_html_to_text_skips_hidden_and_normalises():
    text = html_to_text(FIXTURE.read_text())
    assert "HIDDEN_XBRL_JUNK" not in text
    assert "Second risk paragraph." in text
    assert "\xa0" not in text
    assert "MD&A sentence" in text


def test_extract_sections_skips_toc_and_stops_at_next_item():
    s = extract_sections(FIXTURE.read_text())
    assert s["1A"].startswith("Item 1A.")
    assert "Risk sentence number 14" in s["1A"]
    assert "Unresolved Staff Comments" not in s["1A"]
    assert "\n\n" in s["1A"]
    assert "MD&A sentence 14" in s["7"]
    assert "Final MD&A paragraph." in s["7"]
    assert "Quantitative and Qualitative" not in s["7"]
    assert "FX." not in s["7"]


def test_extract_sections_missing_headings_empty():
    assert extract_sections("<html><body><p>nothing here</p></body></html>") == {"1A": "", "7": ""}


def test_fiscal_year_convention():
    assert _fiscal_year("2024-09-28") == 2024
    assert _fiscal_year("2025-01-31") == 2024
    assert _fiscal_year("2025-02-01") == 2024
    assert _fiscal_year("2024-12-31") == 2024
    assert _fiscal_year("bad") is None


@respx.mock
def test_get_10k_text_end_to_end_and_cached(tmp_path: Path):
    cache = Cache(tmp_path / "c.db")
    subs = respx.get(SUBS_URL).mock(return_value=httpx.Response(200, json=_subs()))
    doc = respx.get(DOC_URL).mock(return_value=httpx.Response(200, text=FIXTURE.read_text()))

    res = get_10k_text("AAPL", 2024, cache=cache, client=_client(cache), company=CO)
    assert res.available and res.sections["1A"] and res.sections["7"]
    assert doc.call_count == 1
    assert json.loads(cache.get("filing_text_AAPL_2024"))["7"] == res.sections["7"]

    # second call is served from cache, no network
    again = get_10k_sections("AAPL", 2024, cache=cache, client=_client(cache))
    assert again == res.sections
    assert doc.call_count == 1 and subs.call_count == 1


@respx.mock
def test_picks_matching_fiscal_year(tmp_path: Path):
    cache = Cache(tmp_path / "c.db")
    respx.get(SUBS_URL).mock(return_value=httpx.Response(200, json=_subs()))
    old = respx.get(DOC_URL.replace("000032019324000123", "000032019323000106").replace("20240928", "20230930"))
    old.mock(return_value=httpx.Response(200, text=FIXTURE.read_text()))
    res = get_10k_text("AAPL", 2023, cache=cache, client=_client(cache), company=CO)
    assert res.available and old.call_count == 1


@respx.mock
def test_no_matching_year_returns_empty_and_not_cached(tmp_path: Path):
    cache = Cache(tmp_path / "c.db")
    respx.get(SUBS_URL).mock(return_value=httpx.Response(200, json=_subs()))
    res = get_10k_text("AAPL", 2019, cache=cache, client=_client(cache), company=CO)
    assert not res.available and "2019" in res.reason
    assert res.sections == {"1A": "", "7": ""}
    assert cache.get("filing_text_AAPL_2019") is None


@respx.mock
def test_http_error_returns_empty_flagged(tmp_path: Path):
    cache = Cache(tmp_path / "c.db")
    respx.get(SUBS_URL).mock(return_value=httpx.Response(404))
    res = get_10k_text("AAPL", 2024, cache=cache, client=_client(cache), company=CO)
    assert not res.available and res.reason
    assert res.sections == {"1A": "", "7": ""}
    assert cache.get("filing_text_AAPL_2024") is None


def test_unknown_ticker_unavailable(tmp_path: Path):
    res = get_10k_text("ZZZZNOTREAL", 2024, cache=Cache(tmp_path / "c.db"))
    assert not res.available and "coverage list" in res.reason
