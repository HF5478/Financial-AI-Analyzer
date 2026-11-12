"""Unit and integration tests for 10-K text extraction, chunking, and retrieval (Task 17)."""

import json
from pathlib import Path
import pytest

from fin_analyzer.edgar.filing_text import get_10k_sections
from fin_analyzer.insight.retrieval import Excerpt, ExcerptIndex, chunk
from fin_analyzer.storage.cache import Cache


def test_chunk_respects_paragraphs_and_max_words():
    """Verify chunk splits on paragraph boundaries and sub-chunks when exceeding max_words."""
    # 2 short paragraphs (< 50 words each) + 1 long paragraph (> 200 words)
    para1 = "Apple designs, manufactures, and markets smartphones, personal computers, tablets, and wearables."
    para2 = "The Company evaluates its financial condition through gross margin, operating margin, and return on equity."
    # 220 words
    words_220 = ["risk"] * 220
    para3 = " ".join(words_220)

    full_text = f"{para1}\n\n{para2}\n\n{para3}"

    excerpts = chunk(full_text, item="1A", max_words=100)

    # Paragraph 1 (11 words) <= 100 -> E1
    # Paragraph 2 (15 words) <= 100 -> E2
    # Paragraph 3 (220 words) > 100 -> Sub-chunks: 100 words (E3), 100 words (E4), 20 words (E5)
    assert len(excerpts) == 5
    assert excerpts[0].id == "E1"
    assert excerpts[0].item == "1A"
    assert excerpts[0].text == para1

    assert excerpts[1].id == "E2"
    assert excerpts[1].item == "1A"
    assert excerpts[1].text == para2

    # Check max_words strictly obeyed
    for exc in excerpts:
        word_count = len(exc.text.split())
        assert word_count <= 100, f"Excerpt {exc.id} has {word_count} words > 100"

    assert len(excerpts[2].text.split()) == 100
    assert len(excerpts[3].text.split()) == 100
    assert len(excerpts[4].text.split()) == 20


def test_search_returns_most_similar_first():
    """Verify ExcerptIndex cosine similarity ranks the most relevant excerpt first."""
    excerpts = [
        Excerpt(
            id="E1",
            item="1A",
            text="Cybersecurity vulnerabilities, ransomware attacks, and enterprise data breaches could compromise user privacy and operations.",
        ),
        Excerpt(
            id="E2",
            item="1A",
            text="Foreign exchange fluctuations and international currency volatility impact overseas revenue translation and margins.",
        ),
        Excerpt(
            id="E3",
            item="1A",
            text="Supply chain disruptions, port congestion, and shipping freight rates affect inventory levels and hardware delivery.",
        ),
        Excerpt(
            id="E4",
            item="7",
            text="Capital expenditures were directed to data center expansion, artificial intelligence hardware, and tooling.",
        ),
    ]

    index = ExcerptIndex.build(excerpts)

    # Search for cybersecurity risks
    results_cyber = index.search("cybersecurity ransomware breach", k=2)
    assert len(results_cyber) > 0
    assert results_cyber[0].id == "E1"
    assert len(results_cyber) <= 2

    # Search for foreign currency
    results_fx = index.search("foreign currency exchange volatility", k=2)
    assert len(results_fx) > 0
    assert results_fx[0].id == "E2"

    # Search for supply chain
    results_supply = index.search("supply chain shipping inventory", k=2)
    assert len(results_supply) > 0
    assert results_supply[0].id == "E3"

    # Search with completely unrelated query returns empty
    results_empty = index.search("completely unrelated alien astronomy telescope", k=2)
    assert results_empty == []

    # Empty index returns []
    empty_index = ExcerptIndex.build([])
    assert empty_index.search("anything", k=4) == []

    # Empty query returns []
    assert index.search("", k=4) == []


def test_excerpt_ids_stable():
    """Verify that chunk produces stable, sequential identifiers across calls."""
    text = (
        "First operational risk paragraph concerning regulatory headwinds.\n\n"
        "Second operational risk paragraph concerning competitive pressure.\n\n"
        "Third operational risk paragraph concerning intellectual property."
    )

    run_1 = chunk(text, item="1A", max_words=180)
    run_2 = chunk(text, item="1A", max_words=180)

    assert len(run_1) == 3
    assert len(run_2) == 3

    assert [e.id for e in run_1] == ["E1", "E2", "E3"]
    assert [e.id for e in run_2] == ["E1", "E2", "E3"]

    for e1, e2 in zip(run_1, run_2):
        assert e1.id == e2.id
        assert e1.item == e2.item
        assert e1.text == e2.text
        assert e1.to_dict() == e2.to_dict()


def test_get_10k_sections_cache(tmp_path: Path, monkeypatch):
    """Verify get_10k_sections caches sections in SQLite Cache under filing_text_{ticker}_{fy}."""
    db_path = tmp_path / "test_filing_cache.db"
    cache = Cache(db_path)

    ticker = "MSFT"
    fy = 2024
    expected_key = f"filing_text_{ticker}_{fy}"

    # Cache should be empty initially
    assert cache.get(expected_key) is None

    # First call: fetches (mocked) and caches
    from fin_analyzer.edgar import filing_text as ft

    fake = ft.FilingText({"1A": "R " * 100, "7": "M " * 100}, True)
    monkeypatch.setattr(ft, "_fetch_sections", lambda *a, **k: fake)
    sections = get_10k_sections(ticker, fy, cache=cache)
    assert "1A" in sections
    assert "7" in sections
    assert len(sections["1A"]) > 50
    assert len(sections["7"]) > 50

    # Cache should now be populated
    cached_bytes = cache.get(expected_key)
    assert cached_bytes is not None
    cached_dict = json.loads(cached_bytes.decode("utf-8"))
    assert cached_dict["1A"] == sections["1A"]
    assert cached_dict["7"] == sections["7"]

    # Pre-populate cache with mock custom data
    custom_sections = {
        "1A": "Custom cached risk factors for testing cache hit.",
        "7": "Custom cached MD&A for testing cache hit.",
    }
    cache.put(f"filing_text_CUSTOM_2023", json.dumps(custom_sections).encode("utf-8"), ttl_days=10)

    retrieved = get_10k_sections("CUSTOM", 2023, cache=cache)
    assert retrieved == custom_sections
    assert retrieved["1A"] == custom_sections["1A"]


def test_chunk_empty_and_whitespace():
    """Verify chunk handles empty or whitespace-only text gracefully."""
    assert chunk("", item="1A") == []
    assert chunk("   \n\n   \n\t  ", item="7") == []


def test_generate_section_auto_retrieves_risks_excerpts(tmp_path: Path, monkeypatch):
    """Verify generate_section auto-retrieves 10-K excerpts for risks section."""
    from fin_analyzer.config import Settings
    from fin_analyzer.insight.llm import LLMResult
    from fin_analyzer.insight import writer as writer_mod
    from fin_analyzer.insight.writer import generate_section

    risk_text = "\n\n".join(
        f"Supply chain dependencies and macroeconomic volatility risk factor paragraph {i} for the company." for i in range(6)
    )
    monkeypatch.setattr(writer_mod, "get_10k_sections", lambda *a, **k: {"1A": risk_text, "7": ""})

    class MockWriterClient:
        def complete(self, messages: list[dict[str, str]], **kwargs) -> LLMResult:
            # Check that filing excerpts were passed in user prompt
            user_msg = messages[-1]["content"]
            assert "Filing Excerpts" in user_msg
            assert "[E1]" in user_msg
            return LLMResult(
                text="Qualitative operational risk factors include global macroeconomic volatility and supply chain dependencies.",
                model="mock-writer",
                latency_s=0.05,
            )

    settings = Settings(cache_db=str(tmp_path / "writer_cache.db"))
    report = generate_section(
        ticker="AAPL",
        fy=2024,
        section_id="risks",
        client=MockWriterClient(),  # type: ignore[arg-type]
        settings=settings,
    )

    assert report.section_id == "risks"
    assert report.excerpts is not None
    assert len(report.excerpts) > 0
    assert report.excerpts[0].item == "1A"
    assert report.excerpts[0].id.startswith("E")

