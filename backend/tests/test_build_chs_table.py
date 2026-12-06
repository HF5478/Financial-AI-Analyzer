"""Tests for scripts/build_chs_table.py with mocked prices and SEC facts (no network)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from scripts import build_chs_table as bct
from fin_analyzer.storage.cache import Cache
from tests.test_chs import FLAT_INDEX, FLAT_STOCK, make_facts


def test_build_table_writes_cache(tmp_path: Path, monkeypatch) -> None:
    csv = tmp_path / "cov.csv"
    csv.write_text(
        "ticker,cik,name,sic,sic_description\nAAA,1,A Inc,2834,Pharma\nBBB,2,B Inc,2834,Pharma\n",
        encoding="utf-8",
    )
    # Bypass XBRL alignment: return ready-made annual facts.
    monkeypatch.setattr(bct, "align_annual_facts", lambda raw, years=None: make_facts())

    def fetcher(symbols, start, end):
        return {s: (FLAT_INDEX if s.startswith("^") else (FLAT_STOCK if s == "AAA" else None)) for s in symbols}

    db = tmp_path / "c.sqlite"
    table = bct.build_chs_table(
        coverage_list_path=csv, cache_db=db, fy_from=2024, fy_to=2024,
        client=object(), price_fetcher=fetcher, facts_loader=lambda c, cik: {},
    )
    assert 0 < table["2024"]["AAA"] < 1
    assert table["2024"]["BBB"] is None  # no prices -> null
    cache = Cache(db)
    stored = json.loads(cache.get("chs_table_v1"))
    assert stored == table
    cache.close()
