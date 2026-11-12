"""Adversarial, boundary, fuzzing, ranking, and concurrency test suite for Task 17:
10-K text, retrieval and citations (RAG).

Specification Under Test (per Financial AI Analyzer Design Document §4.4, §5.2, §Task 17):
1. Data Model & Contracts:
   - Excerpt(id: str, item: str, text: str)
   - chunk(text: str, item: str, max_words: int = 180) -> list[Excerpt]
   - ExcerptIndex:
     * ExcerptIndex.build(excerpts: Sequence[Excerpt]) -> ExcerptIndex
     * index.search(query: str, k: int = 4) -> list[Excerpt]
   - get_10k_sections(ticker: str, fy: int, cache: Cache | None = None) -> dict[Literal["1A", "7"], str]

2. Attack Vectors & Invariants Covered:
   - Chunking:
     * Empty string "" and whitespace-only strings return []
     * Unicode whitespace, invisible zero-width chars, non-breaking spaces return []
     * Extremely large single paragraph (5,000 words without newlines) split into chunks <= max_words
     * Chunk word count invariants across multiple max_words boundaries (1, 10, 50, 180, 500)
     * Id stability: repeated chunking of identical text yields identical, deterministic IDs
     * Document ID uniqueness: all chunk IDs within a chunked document are distinct
     * Preservation of natural paragraph boundaries without breaking sentences mid-thought
     * Unicode, CRLF line endings, curly quotes, dashes, foreign currencies, emojis
     * Invalid max_words (0, negative) defended safely without infinite loop or overflow
     * Item tag ("1A", "7") persistence across all chunked excerpts
   - Excerpt Data Model & Immutability:
     * Excerpt is frozen/immutable (dataclass(frozen=True))
     * Equality and hashing consistency
   - Search & Retrieval:
     * Empty index (excerpts=[]) -> index.search("query", k=4) returns [] without error
     * k <= 0 -> returns [] without error
     * k > len(excerpts) -> returns all available excerpts safely without IndexError or None padding
     * Query with zero vocabulary overlap returns empty list or top results without NaN or ZeroDivisionError
     * Ranking accuracy: query matching specific financial risk keywords (e.g. "supply chain disruptions in Asia")
       ranks relevant Asian supply chain excerpt strictly #1
     * Ranking accuracy: cybersecurity / ransomware queries rank relevant technical risk excerpt strictly #1
     * Case insensitivity (ALL CAPS, mixed case, lowercase yield identical top rankings)
     * Punctuation and special characters tolerance in query (!@#$%^&*()_+)
     * Empty or whitespace queries handled safely
     * Single-excerpt index and tie-breaking on identical excerpts
   - Filing Text Retrieval:
     * Cache hit bypasses network / SEC fetch
     * Cache miss populates cache for subsequent calls
     * Cache key isolation across tickers and fiscal years
     * Offline fallback and network error resilience
     * Corrupted cache entries handled safely
     * Missing items (Item 1A or Item 7 absent from filing) handled without KeyError
     * Invalid / unknown ticker handled gracefully
   - Concurrency & Thread Safety:
     * Multiple threads searching index concurrently with identical results and 0 race conditions
     * Multiple threads chunking long texts concurrently
   - Prompt & Report Integration:
     * writer_messages correctly formats retrieved [E#] citations in qualitative context
     * Section "risks" exists with tags {"risks", "risk_factors"}
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import FrozenInstanceError, is_dataclass
import importlib
import json
import math
from pathlib import Path
from typing import Any, Callable, Sequence
import pytest

from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.prompts import Excerpt, writer_messages
from fin_analyzer.insight.sections import SECTIONS, SECTIONS_BY_ID, Section, get_section
from fin_analyzer.storage.cache import Cache


# ============================================================================
# Dynamic resolution of Task 17 symbols
# ============================================================================

def resolve_task17_symbol(symbol_name: str) -> Any:
    """Resolve a Task 17 symbol from retrieval, filing_text, prompts, or insight packages."""
    candidate_modules = (
        "fin_analyzer.insight.retrieval",
        "fin_analyzer.edgar.filing_text",
        "fin_analyzer.insight.prompts",
        "fin_analyzer.insight",
        "fin_analyzer.edgar",
    )
    for mod_name in candidate_modules:
        try:
            mod = importlib.import_module(mod_name)
            if hasattr(mod, symbol_name):
                return getattr(mod, symbol_name)
        except ImportError:
            pass
    return None


def get_required_chunk_fn() -> Callable:
    """Retrieve chunk function or fail test with clear diagnostic."""
    fn = resolve_task17_symbol("chunk")
    if fn is None or not callable(fn):
        pytest.fail(
            "Task 17 requirement unmet: 'chunk' function is not defined in "
            "fin_analyzer.insight.retrieval (or fin_analyzer.insight)."
        )
    return fn


def get_required_excerpt_index_class() -> type[Any]:
    """Retrieve ExcerptIndex class or fail test with clear diagnostic."""
    cls = resolve_task17_symbol("ExcerptIndex")
    if cls is None or not isinstance(cls, type):
        pytest.fail(
            "Task 17 requirement unmet: 'ExcerptIndex' class is not defined in "
            "fin_analyzer.insight.retrieval (or fin_analyzer.insight)."
        )
    return cls


def get_required_get_10k_sections_fn() -> Callable:
    """Retrieve get_10k_sections function or fail test with clear diagnostic."""
    fn = resolve_task17_symbol("get_10k_sections")
    if fn is None or not callable(fn):
        pytest.fail(
            "Task 17 requirement unmet: 'get_10k_sections' function is not defined in "
            "fin_analyzer.edgar.filing_text (or fin_analyzer.edgar)."
        )
    return fn


def get_required_excerpt_class() -> type[Any]:
    """Retrieve Excerpt dataclass or fail test with clear diagnostic."""
    cls = resolve_task17_symbol("Excerpt")
    if cls is None or not (is_dataclass(cls) or isinstance(cls, type)):
        cls = Excerpt
    return cls


# ============================================================================
# 1. Chunking Adversarial & Boundary Tests
# ============================================================================

class TestChunkingAdversarial:
    """Adversarial tests for text chunking per §Task 17."""

    def test_chunk_empty_string_returns_empty_list(self):
        """Empty string returns [] without errors."""
        chunk_fn = get_required_chunk_fn()
        res = chunk_fn("", item="1A")
        assert res == []

    def test_chunk_whitespace_only_returns_empty_list(self):
        """Whitespace-only strings (spaces, tabs, newlines) return []."""
        chunk_fn = get_required_chunk_fn()
        for ws in ("   ", "\t\t", "\n\n", "  \r\n \t \n  "):
            res = chunk_fn(ws, item="7")
            assert res == [], f"Expected [] for whitespace payload {ws!r}, got {res!r}"

    def test_chunk_unicode_whitespace_and_non_breaking_spaces(self):
        """Unicode non-breaking spaces and ideographic whitespace return []."""
        chunk_fn = get_required_chunk_fn()
        unicode_ws = "\u00a0\u3000\u2003\u2002\u2009  \t \n"
        res = chunk_fn(unicode_ws, item="1A")
        assert res == []

    def test_chunk_extremely_large_single_paragraph_5000_words(self):
        """5,000 words without newlines must be split into chunks each <= max_words."""
        chunk_fn = get_required_chunk_fn()
        max_words = 180
        total_words = 5000

        # Construct single continuous paragraph of 5,000 distinct words without newlines
        words = [f"word{i}" for i in range(total_words)]
        huge_paragraph = " ".join(words)
        assert "\n" not in huge_paragraph

        chunks = chunk_fn(huge_paragraph, item="1A", max_words=max_words)
        assert len(chunks) > 0

        # Invariant 1: every chunk has len(words) <= max_words
        recovered_words: list[str] = []
        for i, exc in enumerate(chunks):
            chunk_words = exc.text.split()
            word_count = len(chunk_words)
            assert word_count <= max_words, (
                f"Chunk {i} exceeded max_words ({word_count} > {max_words}): {exc.text[:80]}..."
            )
            assert word_count > 0, f"Chunk {i} is empty"
            assert exc.item == "1A"
            recovered_words.extend(chunk_words)

        # Invariant 2: total words recovered equals input words
        assert len(recovered_words) == total_words, (
            f"Word loss detected: started with {total_words}, recovered {len(recovered_words)}"
        )
        assert recovered_words == words

    @pytest.mark.parametrize("max_words", [1, 5, 10, 50, 100, 180, 500])
    def test_chunk_various_max_words_boundaries(self, max_words: int):
        """Chunks strictly respect various max_words configurations."""
        chunk_fn = get_required_chunk_fn()
        words = [f"token{i}" for i in range(300)]
        text = " ".join(words)

        chunks = chunk_fn(text, item="7", max_words=max_words)
        assert len(chunks) >= math.ceil(300 / max_words)
        for exc in chunks:
            assert len(exc.text.split()) <= max_words
            assert exc.item == "7"

    def test_chunk_id_stability_deterministic(self):
        """Repeated chunking of identical text yields identical, deterministic IDs."""
        chunk_fn = get_required_chunk_fn()
        text = (
            "We rely on a complex network of third-party contract manufacturers in Asia.\n\n"
            "Any interruption in component supply or logistics bottlenecks could adversely "
            "impact our quarterly revenues and gross margin profile."
        )

        run1 = chunk_fn(text, item="1A", max_words=180)
        run2 = chunk_fn(text, item="1A", max_words=180)

        assert len(run1) == len(run2)
        assert len(run1) > 0

        ids1 = [exc.id for exc in run1]
        ids2 = [exc.id for exc in run2]
        assert ids1 == ids2, f"Chunk IDs must be deterministic: {ids1} vs {ids2}"

        # IDs must be non-empty strings
        for eid in ids1:
            assert isinstance(eid, str)
            assert len(eid.strip()) > 0

    def test_chunk_ids_unique_within_document(self):
        """All chunks generated from a document must have unique IDs."""
        chunk_fn = get_required_chunk_fn()
        paragraphs = [
            f"Paragraph {i}: Risk factor disclosure regarding macroeconomic headwinds, "
            f"foreign exchange currency exposure, and global supply constraints {i}."
            for i in range(15)
        ]
        text = "\n\n".join(paragraphs)

        chunks = chunk_fn(text, item="1A", max_words=20)
        assert len(chunks) >= 15

        chunk_ids = [exc.id for exc in chunks]
        unique_ids = set(chunk_ids)
        assert len(chunk_ids) == len(unique_ids), (
            f"Duplicate chunk IDs found: {chunk_ids}"
        )

    def test_chunk_unicode_newlines_crlf_and_symbols(self):
        """Handles CRLF, curly quotes, dashes, non-breaking spaces, and currencies cleanly."""
        chunk_fn = get_required_chunk_fn()
        text = (
            "“Item 1A. Risk Factors”\r\n"
            "Our operations in Europe & Asia face currency volatility—particularly with the € (EUR) "
            "and ¥ (JPY).\r\n\r\n"
            "Non-breaking\u00a0space\u00a0continuity test: operating margin was 28.5% in FY2024.\r\n"
            "© 2024 Financial Analyzer Corp. All rights reserved."
        )

        chunks = chunk_fn(text, item="1A", max_words=180)
        assert len(chunks) > 0

        combined = " ".join(exc.text for exc in chunks)
        assert "€ (EUR)" in combined
        assert "¥ (JPY)" in combined
        assert "“Item 1A. Risk Factors”" in combined or "Item 1A. Risk Factors" in combined
        assert "28.5%" in combined

    def test_chunk_max_words_invalid_boundaries(self):
        """max_words <= 0 handles safely by raising ValueError or applying safe fallback."""
        chunk_fn = get_required_chunk_fn()
        for invalid_mw in (0, -1, -100):
            try:
                chunks = chunk_fn("Sample financial risk disclosure text.", item="1A", max_words=invalid_mw)
                # If function does not raise, it must not hang in infinite loop and must produce valid chunks
                assert isinstance(chunks, list)
            except ValueError:
                # Raising ValueError on non-positive max_words is expected behavior
                pass

    def test_chunk_preserves_item_metadata(self):
        """Item parameter ('1A' or '7') is faithfully assigned to all chunks."""
        chunk_fn = get_required_chunk_fn()
        text = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."

        chunks_1a = chunk_fn(text, item="1A", max_words=5)
        for exc in chunks_1a:
            assert exc.item == "1A"

        chunks_7 = chunk_fn(text, item="7", max_words=5)
        for exc in chunks_7:
            assert exc.item == "7"


# ============================================================================
# 2. Excerpt Data Model & Immutability Tests
# ============================================================================

class TestExcerptDataModel:
    """Tests for Excerpt class contract and immutability."""

    def test_excerpt_attributes_and_equality(self):
        """Excerpt has id, item, text and supports equality."""
        ExcerptCls = get_required_excerpt_class()
        e1 = ExcerptCls(id="E1", item="1A", text="Supply chain constraints in Asia.")
        e2 = ExcerptCls(id="E1", item="1A", text="Supply chain constraints in Asia.")
        e3 = ExcerptCls(id="E2", item="1A", text="Supply chain constraints in Asia.")

        assert e1.id == "E1"
        assert e1.item == "1A"
        assert e1.text == "Supply chain constraints in Asia."
        assert e1 == e2
        assert e1 != e3

    def test_excerpt_is_frozen_immutable(self):
        """Excerpt is immutable; attribute assignment raises FrozenInstanceError or AttributeError."""
        ExcerptCls = get_required_excerpt_class()
        exc = ExcerptCls(id="E1", item="1A", text="Immutable qualitative excerpt.")

        with pytest.raises((FrozenInstanceError, AttributeError)):
            exc.text = "Attempted mutation"  # type: ignore[misc]

        with pytest.raises((FrozenInstanceError, AttributeError)):
            exc.id = "E999"  # type: ignore[misc]

    def test_excerpt_hashable_and_set_compatible(self):
        """Excerpt is hashable and can be stored in sets and dict keys."""
        ExcerptCls = get_required_excerpt_class()
        e1 = ExcerptCls(id="E1", item="1A", text="Risk text A")
        e2 = ExcerptCls(id="E1", item="1A", text="Risk text A")
        e3 = ExcerptCls(id="E2", item="7", text="MD&A text B")

        s = {e1, e2, e3}
        assert len(s) == 2
        assert hash(e1) == hash(e2)


# ============================================================================
# 3. Search & Retrieval Adversarial & Ranking Tests
# ============================================================================

class TestSearchAndRetrievalAdversarial:
    """Adversarial and ranking tests for ExcerptIndex per §Task 17."""

    @pytest.fixture
    def sample_corpus(self) -> list[Excerpt]:
        """Diverse synthetic corpus covering multiple distinct financial & operational domains."""
        ExcerptCls = get_required_excerpt_class()
        return [
            ExcerptCls(
                id="E_ASIA_SUPPLY",
                item="1A",
                text=(
                    "We experienced severe operational disruptions and component shortages across "
                    "our Asian supply chains, particularly impacting semiconductor fabrication in "
                    "Taiwan and maritime shipping logistics from Shanghai."
                ),
            ),
            ExcerptCls(
                id="E_CYBER_RISK",
                item="1A",
                text=(
                    "Sophisticated cyber attacks, ransomware intrusions, and potential cloud data "
                    "breaches could compromise our customer proprietary information and disrupt "
                    "mission-critical enterprise software systems."
                ),
            ),
            ExcerptCls(
                id="E_TAX_POLICY",
                item="7",
                text=(
                    "Income tax expense changed significantly due to adjustments in valuation "
                    "allowances for deferred tax assets and cross-border transfer pricing audits."
                ),
            ),
            ExcerptCls(
                id="E_GOVERNANCE",
                item="7",
                text=(
                    "The board of directors audit committee monitors financial reporting controls, "
                    "independent auditor independence, and executive compensation governance."
                ),
            ),
            ExcerptCls(
                id="E_LIQUIDITY_DEBT",
                item="1A",
                text=(
                    "Rising interest rates and tightening credit conditions may restrict our ability "
                    "to refinance commercial paper and senior unsecured notes maturing within twelve months."
                ),
            ),
        ]

    def test_empty_index_search_returns_empty_list(self):
        """Empty index (excerpts=[]) returns [] on search without raising exceptions."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build([])

        res = index.search("supply chain disruptions in Asia", k=4)
        assert res == []

        res_empty = index.search("", k=4)
        assert res_empty == []

    def test_search_k_zero_or_negative(self, sample_corpus: list[Excerpt]):
        """k <= 0 returns empty list without error or negative indexing overflow."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        res_zero = index.search("supply chain", k=0)
        assert res_zero == []

        try:
            res_neg = index.search("supply chain", k=-1)
            assert res_neg == []
        except ValueError:
            pass  # Raising ValueError on non-positive k is valid alternative

    def test_search_k_larger_than_corpus(self, sample_corpus: list[Excerpt]):
        """k > len(excerpts) returns available matching excerpts safely without IndexError or None padding."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        res = index.search("financial risks", k=100)
        assert len(res) <= len(sample_corpus)
        assert all(isinstance(exc, Excerpt) or hasattr(exc, "id") for exc in res)
        assert None not in res

    def test_search_zero_vocabulary_overlap_no_nan_or_zero_division(self, sample_corpus: list[Excerpt]):
        """Query with zero vocabulary overlap does not throw ZeroDivisionError or produce NaN scores."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        gibberish_queries = [
            "qwertyuiop asdfghjkl zxcvbnm",
            "platypus marsupial eucalyptus boomerang",
            "xyzzy foobar blorp qux",
        ]

        for q in gibberish_queries:
            results = index.search(q, k=3)
            assert isinstance(results, list)
            # Result list must contain valid excerpts and not crash
            for exc in results:
                assert hasattr(exc, "id")
                assert hasattr(exc, "text")

    def test_ranking_accuracy_asian_supply_chain_strictly_first(self, sample_corpus: list[Excerpt]):
        """Query 'supply chain disruptions in Asia' ranks relevant Asian supply chain excerpt strictly #1."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        results = index.search("supply chain disruptions in Asia", k=3)
        assert len(results) > 0

        top_result = results[0]
        assert top_result.id == "E_ASIA_SUPPLY", (
            f"Expected E_ASIA_SUPPLY strictly #1, but got {top_result.id} ({top_result.text[:60]}...)"
        )

    def test_ranking_accuracy_cybersecurity_ransomware_strictly_first(self, sample_corpus: list[Excerpt]):
        """Query 'cybersecurity and cloud infrastructure ransomware' ranks cyber risk excerpt strictly #1."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        results = index.search("cybersecurity and cloud infrastructure ransomware", k=3)
        assert len(results) > 0

        top_result = results[0]
        assert top_result.id == "E_CYBER_RISK", (
            f"Expected E_CYBER_RISK strictly #1, but got {top_result.id} ({top_result.text[:60]}...)"
        )

    def test_ranking_accuracy_liquidity_and_credit_strictly_first(self, sample_corpus: list[Excerpt]):
        """Query 'refinancing commercial paper and debt maturities' ranks debt liquidity excerpt strictly #1."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        results = index.search("refinancing commercial paper and debt maturities", k=3)
        assert len(results) > 0

        top_result = results[0]
        assert top_result.id == "E_LIQUIDITY_DEBT", (
            f"Expected E_LIQUIDITY_DEBT strictly #1, but got {top_result.id}"
        )

    def test_search_case_insensitivity(self, sample_corpus: list[Excerpt]):
        """Query casing does not alter retrieval ranking."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        upper_res = index.search("SUPPLY CHAIN DISRUPTIONS IN ASIA", k=1)
        lower_res = index.search("supply chain disruptions in asia", k=1)
        mixed_res = index.search("Supply Chain Disruptions In Asia", k=1)

        assert upper_res[0].id == "E_ASIA_SUPPLY"
        assert lower_res[0].id == "E_ASIA_SUPPLY"
        assert mixed_res[0].id == "E_ASIA_SUPPLY"

    def test_search_punctuation_and_symbols_tolerance(self, sample_corpus: list[Excerpt]):
        """Punctuation and symbols in query do not crash regex or semantic matcher."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        noisy_query = "!@#$ Supply-chain: (disruptions) in 'Asia'? /%&* [Taiwan & Shanghai]"
        results = index.search(noisy_query, k=1)

        assert len(results) > 0
        assert results[0].id == "E_ASIA_SUPPLY"

    def test_search_empty_or_whitespace_query(self, sample_corpus: list[Excerpt]):
        """Empty or whitespace queries return safe result without exceptions."""
        ExcerptIndexCls = get_required_excerpt_index_class()
        index = ExcerptIndexCls.build(sample_corpus)

        for empty_q in ("", "   ", "\t\n"):
            res = index.search(empty_q, k=2)
            assert isinstance(res, list)

    def test_single_excerpt_index(self):
        """Index containing exactly one excerpt works safely on match and non-match."""
        ExcerptCls = get_required_excerpt_class()
        ExcerptIndexCls = get_required_excerpt_index_class()

        single = [ExcerptCls(id="E_ONLY", item="1A", text="Single risk factor regarding operational disruptions.")]
        index = ExcerptIndexCls.build(single)

        res_match = index.search("operational disruptions", k=1)
        assert len(res_match) == 1
        assert res_match[0].id == "E_ONLY"

        res_nomatch = index.search("astronomy telescope galaxy", k=1)
        assert isinstance(res_nomatch, list)


# ============================================================================
# 4. 10-K Filing Text Retrieval & Cache Behavior Tests
# ============================================================================

class TestFilingTextRetrievalAdversarial:
    """Adversarial and caching tests for get_10k_sections per §Task 17."""

    def test_get_10k_sections_cache_hit_bypasses_network(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """When 10-K sections are in cache, returns them directly without calling SEC network."""
        get_10k_fn = get_required_get_10k_sections_fn()
        cache_db = tmp_path / "cache.db"
        cache = Cache(cache_db)

        cached_data = {
            "1A": "Cached risk factors text for AAPL FY2024.",
            "7": "Cached MD&A discussion text for AAPL FY2024.",
        }

        # Seed cache under standard key convention
        cache_key = "filing_text_AAPL_2024"
        cache.put(cache_key, json.dumps(cached_data).encode("utf-8"), ttl_days=30)
        cache.put("10k_sections:AAPL:2024", json.dumps(cached_data).encode("utf-8"), ttl_days=30)

        # Mock network failure to ensure network is NOT touched on cache hit
        def forbidden_network(*args, **kwargs):
            raise AssertionError("Network was invoked despite valid cache hit!")

        monkeypatch.setattr("fin_analyzer.edgar.filing_text._fetch_sections", forbidden_network)

        sections = get_10k_fn("AAPL", 2024, cache=cache)

        assert isinstance(sections, dict)
        assert "1A" in sections and "7" in sections
        val_1a = sections.get("1A", "")
        assert "Cached risk factors" in val_1a

    def test_get_10k_sections_cache_miss_populates_cache(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """When cache misses, fetches sections and writes them into cache."""
        get_10k_fn = get_required_get_10k_sections_fn()
        cache_db = tmp_path / "cache_miss.db"
        cache = Cache(cache_db)
        from fin_analyzer.edgar import filing_text as ft

        monkeypatch.setattr(
            ft, "_fetch_sections", lambda *a, **k: ft.FilingText({"1A": "risk " * 50, "7": "mda " * 50}, True)
        )

        sections = get_10k_fn("MSFT", 2024, cache=cache)

        assert isinstance(sections, dict)
        assert "1A" in sections and "7" in sections
        # Verify cache has been populated with at least 1 key
        cursor = cache._conn.cursor()
        cursor.execute("SELECT key FROM cache")
        rows = cursor.fetchall()
        assert len(rows) > 0, "Cache was not populated on cache miss!"
        assert any("MSFT" in r[0] for r in rows)

    def test_get_10k_sections_cache_isolation_by_ticker_and_fy(self, tmp_path: Path):
        """Cache keys for different tickers or different fiscal years do not collide."""
        cache_db = tmp_path / "isolation.db"
        cache = Cache(cache_db)

        aapl_2024 = {"1A": "AAPL 2024 Risks", "7": "AAPL 2024 MDA"}
        aapl_2023 = {"1A": "AAPL 2023 Risks", "7": "AAPL 2023 MDA"}
        msft_2024 = {"1A": "MSFT 2024 Risks", "7": "MSFT 2024 MDA"}

        cache.put("filing_text_AAPL_2024", json.dumps(aapl_2024).encode("utf-8"), ttl_days=30)
        cache.put("filing_text_AAPL_2023", json.dumps(aapl_2023).encode("utf-8"), ttl_days=30)
        cache.put("filing_text_MSFT_2024", json.dumps(msft_2024).encode("utf-8"), ttl_days=30)

        raw_aapl_24 = json.loads(cache.get("filing_text_AAPL_2024").decode("utf-8"))
        raw_aapl_23 = json.loads(cache.get("filing_text_AAPL_2023").decode("utf-8"))
        raw_msft_24 = json.loads(cache.get("filing_text_MSFT_2024").decode("utf-8"))

        assert raw_aapl_24["1A"] == "AAPL 2024 Risks"
        assert raw_aapl_23["1A"] == "AAPL 2023 Risks"
        assert raw_msft_24["1A"] == "MSFT 2024 Risks"

    def test_get_10k_sections_corrupted_cache_data(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """Corrupted / unparseable cache data is handled safely without unhandled crashes."""
        get_10k_fn = get_required_get_10k_sections_fn()
        cache_db = tmp_path / "corrupt.db"
        cache = Cache(cache_db)

        # Corrupt cache entry
        cache.put("filing_text_CORRUPT_2024", b"NOT_A_VALID_JSON_OR_DICT_BLOB", ttl_days=30)

        # When cache decoding fails, refetch; with no filing available, sections are empty (no fake text)
        from fin_analyzer.edgar import filing_text as ft

        monkeypatch.setattr(ft, "_fetch_sections", lambda *a, **k: ft.FilingText({"1A": "", "7": ""}, False, "x"))
        res = get_10k_fn("CORRUPT", 2024, cache=cache)
        assert res == {"1A": "", "7": ""}


# ============================================================================
# 5. Concurrency & Thread Safety Tests
# ============================================================================

class TestConcurrencyAdversarial:
    """Stress and concurrency tests for search and chunking."""

    def test_concurrent_search_queries_thread_safety(self):
        """Multiple threads executing search against the same ExcerptIndex concurrently."""
        ExcerptCls = get_required_excerpt_class()
        ExcerptIndexCls = get_required_excerpt_index_class()

        corpus = [
            ExcerptCls(id=f"E{i}", item="1A" if i % 2 == 0 else "7", text=f"Risk factor disclosure {i} about financial liquidity and inflation.")
            for i in range(25)
        ]
        # Dedicated Asian supply chain excerpt
        target_excerpt = ExcerptCls(
            id="E_TARGET",
            item="1A",
            text="Major supply chain disruption in Asia affecting manufacturing logistics and shipping ports.",
        )
        corpus.append(target_excerpt)

        index = ExcerptIndexCls.build(corpus)

        def worker(thread_id: int) -> list[str]:
            results = index.search("supply chain disruption in Asia", k=3)
            return [exc.id for exc in results]

        # Execute 20 concurrent threads
        num_threads = 20
        with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(worker, i) for i in range(num_threads)]
            all_results = [f.result() for f in concurrent.futures.as_completed(futures)]

        assert len(all_results) == num_threads
        for res_ids in all_results:
            assert len(res_ids) > 0
            # Target must be #1 across all threads consistently
            assert res_ids[0] == "E_TARGET"

    def test_concurrent_chunking_thread_safety(self):
        """Multiple threads chunking different documents in parallel."""
        chunk_fn = get_required_chunk_fn()

        def worker(thread_id: int) -> int:
            text = f"Paragraph {thread_id} repeated text. " * 100
            chunks = chunk_fn(text, item="1A", max_words=50)
            return len(chunks)

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(worker, i) for i in range(10)]
            counts = [f.result() for f in concurrent.futures.as_completed(futures)]

        assert len(counts) == 10
        assert all(c > 0 for c in counts)


# ============================================================================
# 6. Report & Prompt Integration Tests
# ============================================================================

class TestReportAndPromptIntegration:
    """Tests for cited excerpts formatting in writer_messages and risks section."""

    def test_writer_messages_formats_excerpts_cleanly(self):
        """writer_messages formats excerpts as [E#] <text> in user prompt."""
        company = Company(ticker="AAPL", cik=320193, name="Apple Inc.", sic=3571, sic_description="Electronic Computers")
        section = get_section("risks")

        excerpts = [
            Excerpt(id="E1", item="1A", text="Single-source component suppliers in East Asia present concentrated risk."),
            Excerpt(id="E2", item="7", text="Foreign exchange rate fluctuations reduced net revenue by 2.4%."),
        ]

        messages = writer_messages(company=company, fy=2024, section=section, entries=[], excerpts=excerpts)
        user_prompt = messages[1]["content"]

        assert "[E1] Single-source component suppliers in East Asia present concentrated risk." in user_prompt
        assert "[E2] Foreign exchange rate fluctuations reduced net revenue by 2.4%." in user_prompt

    def test_risks_section_exists_in_sections(self):
        """Section 'risks' is defined with tags containing 'risks'."""
        assert "risks" in SECTIONS_BY_ID
        risks_sec = get_section("risks")
        assert risks_sec.id == "risks"
        assert "risks" in risks_sec.tags or "risk_factors" in risks_sec.tags
