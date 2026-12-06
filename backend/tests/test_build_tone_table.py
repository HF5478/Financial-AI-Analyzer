"""Tests for scripts/build_tone_table.py (mocked 10-K text, tmp_path cache)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any
from unittest.mock import MagicMock

import pytest

from fin_analyzer.analytics.sentiment import load_lm_dictionary, tone
from fin_analyzer.edgar.filing_text import FilingText
from fin_analyzer.storage.cache import Cache
from scripts import build_tone_table as btt

POSITIVE_TEXT = "Revenue growth was strong and profit improved with gains across segments."
NEGATIVE_TEXT = "Net loss widened as costs increased and impairment charges declined sharply."

HEADER = "ticker,cik,name,sic,sic_description\n"


def _write_coverage(path: Path, rows: list[tuple[str, int]]) -> Path:
    lines = [HEADER]
    for idx, (ticker, sic) in enumerate(rows, start=1):
        lines.append(f"{ticker},{1000 + idx},{ticker} Inc,{sic},Desc {ticker}\n")
    path.write_text("".join(lines), encoding="utf-8")
    return path


def _filing(item7: str | None, available: bool = True) -> FilingText:
    sections: dict[Any, str] = {"1A": "risk text", "7": item7 or ""}
    return FilingText(sections, available)  # type: ignore[arg-type]


def _read_cached_table(db: Path) -> dict[str, Any]:
    cache = Cache(db)
    try:
        raw = cache.get(btt.TONE_TABLE_CACHE_KEY)
    finally:
        cache.close()
    assert raw is not None
    return json.loads(raw.decode("utf-8"))


@pytest.fixture
def coverage_csv(tmp_path: Path) -> Path:
    return _write_coverage(tmp_path / "coverage.csv", [("AAPL", 3571), ("MSFT", 7372)])


@pytest.fixture
def cache_db(tmp_path: Path) -> Path:
    return tmp_path / "cache" / "tone.db"


@pytest.fixture
def fake_client() -> MagicMock:
    return MagicMock()


def _install_fake_filings(monkeypatch: pytest.MonkeyPatch, mapping: dict[tuple[str, int], FilingText]) -> list[tuple[str, int]]:
    """Replace get_10k_text with a lookup over (ticker, fy); returns the call log."""
    calls: list[tuple[str, int]] = []

    def fake_get_10k_text(ticker: str, fy: int, cache: Any = None, client: Any = None, company: Any = None) -> FilingText:
        calls.append((ticker, fy))
        return mapping.get((ticker, fy), _filing(None, available=False))

    monkeypatch.setattr(btt, "get_10k_text", fake_get_10k_text)
    return calls


def test_net_tone_uses_item7_and_nulls_for_missing(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    mapping = {
        ("AAPL", 2024): _filing(POSITIVE_TEXT),
        ("AAPL", 2025): _filing(NEGATIVE_TEXT),
        ("MSFT", 2024): _filing("   "),  # empty Item 7 -> null
        ("MSFT", 2025): _filing(None, available=False),  # unavailable -> null
    }
    _install_fake_filings(monkeypatch, mapping)

    table = btt.build_tone_table(
        coverage_list_path=coverage_csv,
        cache_db=cache_db,
        fy_from=2024,
        fy_to=2025,
        client=fake_client,
    )

    d = load_lm_dictionary()
    assert table["2024"]["AAPL"] == pytest.approx(tone(POSITIVE_TEXT, d).net_tone)
    assert table["2025"]["AAPL"] == pytest.approx(tone(NEGATIVE_TEXT, d).net_tone)
    assert table["2024"]["MSFT"] is None
    assert table["2025"]["MSFT"] is None


def test_item7_only_is_scored_not_item1a(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    """Only the Item 7 section feeds the net tone; Item 1A text must not leak in."""
    d = load_lm_dictionary()
    filing = FilingText({"1A": NEGATIVE_TEXT, "7": POSITIVE_TEXT}, True)  # type: ignore[arg-type]
    _install_fake_filings(monkeypatch, {("AAPL", 2024): filing, ("MSFT", 2024): filing})

    table = btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2024, fy_to=2024, client=fake_client
    )

    assert table["2024"]["AAPL"] == pytest.approx(tone(POSITIVE_TEXT, d).net_tone)


def test_calls_get_10k_text_for_every_company_and_year(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    calls = _install_fake_filings(monkeypatch, {})

    btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2023, fy_to=2025, client=fake_client
    )

    assert sorted(calls) == sorted(
        [(t, fy) for t in ("AAPL", "MSFT") for fy in (2023, 2024, 2025)]
    )


def test_default_fy_range_is_2022_to_2025(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    calls = _install_fake_filings(monkeypatch, {})

    table = btt.build_tone_table(coverage_list_path=coverage_csv, cache_db=cache_db, client=fake_client)

    assert sorted(table.keys()) == ["2022", "2023", "2024", "2025"]
    assert {fy for _, fy in calls} == {2022, 2023, 2024, 2025}


def test_limit_restricts_companies(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    calls = _install_fake_filings(monkeypatch, {})

    table = btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, limit=1, fy_from=2024, fy_to=2024, client=fake_client
    )

    assert set(table["2024"].keys()) == {"AAPL"}
    assert calls == [("AAPL", 2024)]


def test_get_10k_text_exception_yields_null(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    def boom(ticker: str, fy: int, **_: Any) -> FilingText:
        raise RuntimeError("network down")

    monkeypatch.setattr(btt, "get_10k_text", boom)

    table = btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2024, fy_to=2024, client=fake_client
    )

    assert table["2024"] == {"AAPL": None, "MSFT": None}


def test_cache_written_under_key_with_365_day_ttl(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    _install_fake_filings(monkeypatch, {("AAPL", 2024): _filing(POSITIVE_TEXT)})
    before = time.time()

    btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2024, fy_to=2024, client=fake_client
    )

    conn = sqlite3.connect(str(cache_db))
    try:
        row = conn.execute("SELECT expires_at FROM cache WHERE key = ?", (btt.TONE_TABLE_CACHE_KEY,)).fetchone()
    finally:
        conn.close()
    assert row is not None
    expected = before + 365 * 86400.0
    assert expected - 5 <= row[0] <= expected + 60

    stored = _read_cached_table(cache_db)
    assert stored == {"2024": {"AAPL": pytest.approx(tone(POSITIVE_TEXT, load_lm_dictionary()).net_tone), "MSFT": None}}


def test_existing_entries_outside_range_are_kept(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    seed = Cache(cache_db)
    seed.put(
        btt.TONE_TABLE_CACHE_KEY,
        json.dumps({"2021": {"AAPL": 0.5}, "2024": {"AAPL": 0.9}}).encode("utf-8"),
        ttl_days=365,
    )
    seed.close()
    _install_fake_filings(monkeypatch, {("AAPL", 2024): _filing(POSITIVE_TEXT)})

    table = btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2024, fy_to=2024, client=fake_client
    )

    assert table["2021"] == {"AAPL": 0.5}
    assert table["2024"]["AAPL"] == pytest.approx(tone(POSITIVE_TEXT, load_lm_dictionary()).net_tone)
    assert table["2024"]["MSFT"] is None


def test_unreadable_existing_table_is_replaced(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path, fake_client: MagicMock
) -> None:
    seed = Cache(cache_db)
    seed.put(btt.TONE_TABLE_CACHE_KEY, b"not-json", ttl_days=365)
    seed.close()
    _install_fake_filings(monkeypatch, {})

    table = btt.build_tone_table(
        coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2024, fy_to=2024, client=fake_client
    )

    assert table == {"2024": {"AAPL": None, "MSFT": None}}


def test_invalid_fy_range_raises(coverage_csv: Path, cache_db: Path, fake_client: MagicMock) -> None:
    with pytest.raises(ValueError):
        btt.build_tone_table(
            coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2025, fy_to=2022, client=fake_client
        )


def test_summary_logs_counts(
    monkeypatch: pytest.MonkeyPatch,
    coverage_csv: Path,
    cache_db: Path,
    fake_client: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _install_fake_filings(monkeypatch, {("AAPL", 2024): _filing(POSITIVE_TEXT)})

    with caplog.at_level(logging.INFO, logger=btt.logger.name):
        btt.build_tone_table(
            coverage_list_path=coverage_csv, cache_db=cache_db, fy_from=2024, fy_to=2024, client=fake_client
        )

    summary = [r.getMessage() for r in caplog.records if "Summary:" in r.getMessage()]
    assert summary == ["Summary: companies=2 fy=2024..2024 entries=2 null=1"]


def test_main_cli_uses_defaults_and_returns_zero(
    monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path
) -> None:
    captured: dict[str, Any] = {}

    def fake_build(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {}

    monkeypatch.setattr(btt, "build_tone_table", fake_build)

    rc = btt.main(["--coverage_list", str(coverage_csv), "--cache-db", str(cache_db), "--limit", "3", "-v"])

    assert rc == 0
    assert captured["coverage_list_path"] == str(coverage_csv)
    assert captured["cache_db"] == str(cache_db)
    assert captured["limit"] == 3
    assert captured["fy_from"] == 2022
    assert captured["fy_to"] == 2025


def test_main_cli_passes_fy_range(monkeypatch: pytest.MonkeyPatch, coverage_csv: Path, cache_db: Path) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(btt, "build_tone_table", lambda **kw: captured.update(kw) or {})

    rc = btt.main(["-u", str(coverage_csv), "-c", str(cache_db), "--fy-from", "2023", "--fy-to", "2024"])

    assert rc == 0
    assert captured["fy_from"] == 2023
    assert captured["fy_to"] == 2024


def test_main_returns_one_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_: Any) -> dict[str, Any]:
        raise FileNotFoundError("missing coverage list")

    monkeypatch.setattr(btt, "build_tone_table", fail)

    assert btt.main(["--coverage_list", "/nonexistent.csv"]) == 1
