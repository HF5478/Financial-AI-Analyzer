"""Tests for peer benchmarking, cohort resolution, percentile ranking, and PeerTable."""

from pathlib import Path
import pytest

from fin_analyzer.analytics.peers import (
    PeerStat,
    PeerTable,
    peer_group,
    peer_stats,
    percentile_rank,
)
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.storage.cache import Cache


def make_company(ticker: str, sic: int, name: str = "", cik: int = 1000) -> Company:
    """Helper to construct immutable Company instances."""
    return Company(
        ticker=ticker.upper(),
        cik=cik,
        name=name or f"{ticker} Inc.",
        sic=sic,
        sic_description=f"SIC {sic}",
    )


# ======================================================================
# 1. Peer Group Resolution Tests (§3 D7)
# ======================================================================


def test_peer_group_two_digit_sic() -> None:
    """Verify peer matching groups by 2-digit SIC when >= min_peers matches exist."""
    target = make_company("AAPL", 3571, cik=320193)
    peers_same_2digit = [
        make_company("HPQ", 3570),
        make_company("WDC", 3572),
        make_company("STX", 3572),
        make_company("NTAP", 3572),
        make_company("PSTG", 3575),
    ]
    other_1digit = [
        make_company("INTC", 3674),
        make_company("TXN", 3674),
    ]
    other_industry = [
        make_company("MSFT", 7372),
        make_company("GOOGL", 7370),
    ]

    coverage_list = [target] + peers_same_2digit + other_1digit + other_industry
    matched = peer_group(target, coverage_list, min_peers=5)

    assert len(matched) == 6  # target + 5 peers
    for c in matched:
        assert c.sic // 100 == 35
    assert all(c.ticker not in ("INTC", "TXN", "MSFT", "GOOGL") for c in matched)


def test_peer_group_widens_to_one_digit() -> None:
    """Verify peer matching widens to 1-digit SIC when 2-digit SIC has fewer than min_peers."""
    target = make_company("AAPL", 3571)
    sparse_2digit = [
        make_company("HPQ", 3570),  # Only 2 in 35xx total with target
    ]
    wider_1digit = [
        make_company("INTC", 3674),
        make_company("TXN", 3674),
        make_company("BA", 3721),
        make_company("CAT", 3531),
    ]
    different_1digit = [
        make_company("MSFT", 7372),
        make_company("WMT", 5331),
    ]

    coverage_list = [target] + sparse_2digit + wider_1digit + different_1digit
    matched = peer_group(target, coverage_list, min_peers=5)

    # 35xx has only 2 (< 5), so widens to 3xxx (target + HPQ + INTC + TXN + BA + CAT = 6)
    assert len(matched) == 6
    for c in matched:
        assert c.sic // 1000 == 3
    assert all(c.ticker not in ("MSFT", "WMT") for c in matched)


def test_peer_group_fallback_to_all_non_financial() -> None:
    """Verify peer matching falls back to all non-financials if 1-digit has < min_peers."""
    target = make_company("XOM", 1311)
    sparse_1digit = [
        make_company("CVX", 1311),  # Only 2 in 1xxx
    ]
    tech = [
        make_company("AAPL", 3571),
        make_company("MSFT", 7372),
    ]
    financial_bank = [
        make_company("JPM", 6021),  # Financial - must be excluded!
        make_company("BAC", 6021),
    ]

    coverage_list = [target] + sparse_1digit + tech + financial_bank
    matched = peer_group(target, coverage_list, min_peers=5)

    # Fallback to all non-financial companies in coverage_list (target + CVX + AAPL + MSFT = 4)
    assert len(matched) == 4
    tickers = {c.ticker for c in matched}
    assert tickers == {"XOM", "CVX", "AAPL", "MSFT"}
    assert "JPM" not in tickers
    assert "BAC" not in tickers


# ======================================================================
# 2. Percentile Rank Calculation with Ties (§3 D7)
# ======================================================================


def test_percentile_rank_ties() -> None:
    """Verify mid-rank percentile computation with exact tie credit."""
    # Case 1: Standard tie
    values = [10.0, 20.0, 20.0, 30.0]
    # target = 20.0: less = 1 (10.0), equal = 2 (20.0, 20.0) -> (1 + 0.5 * 2) / 4 * 100 = 50.0%
    assert percentile_rank(values, 20.0) == 50.0

    # Case 2: Target is the minimum
    # target = 10.0: less = 0, equal = 1 -> 0.5 / 4 * 100 = 12.5%
    assert percentile_rank(values, 10.0) == 12.5

    # Case 3: Target is the maximum
    # target = 30.0: less = 3, equal = 1 -> 3.5 / 4 * 100 = 87.5%
    assert percentile_rank(values, 30.0) == 87.5

    # Case 4: All values identical
    all_same = [42.0, 42.0, 42.0, 42.0, 42.0]
    # (0 + 0.5 * 5) / 5 * 100 = 50.0%
    assert percentile_rank(all_same, 42.0) == 50.0

    # Case 5: Empty values or NaN
    assert percentile_rank([], 10.0) == 0.0
    assert percentile_rank([1.0, 2.0], float("nan")) == 0.0


# ======================================================================
# 3. Missing Peer Values Excluded from Cohort n
# ======================================================================


def test_missing_peer_values_excluded_from_n() -> None:
    """Verify None and NaN values are strictly excluded from n and median."""
    target = make_company("TGT", 3571)
    peers = [
        make_company("P1", 3571),
        make_company("P2", 3571),
        make_company("P3", 3571),
        make_company("P4", 3571),
    ]
    coverage_list = [target] + peers

    table_data = {
        "TGT": {2024: {"gross_margin": 0.40}},
        "P1": {2024: {"gross_margin": 0.30}},
        "P2": {2024: {"gross_margin": 0.50}},
        "P3": {2024: {"gross_margin": None}},  # Explicit None
        "P4": {2024: {"gross_margin": float("nan")}},  # NaN
    }
    table = PeerTable(table_data)

    stats = peer_stats("TGT", 2024, table, coverage_list)
    gm_stat = stats["gross_margin"]

    # Cohort should only count TGT (0.40), P1 (0.30), P2 (0.50) -> n = 3
    assert gm_stat.n == 3
    assert gm_stat.value == 0.40
    assert gm_stat.peer_median == 0.40  # median of [0.30, 0.40, 0.50] is 0.40
    assert gm_stat.percentile == 50.0   # (1 + 0.5*1)/3 * 100 = 50.0%


# ======================================================================
# 4. Peer Stats Calculation
# ======================================================================


def test_peer_stats_calculation() -> None:
    """Verify multi-ratio calculations, formatting dictionary, and edge cases."""
    target = make_company("ALPHA", 3571)
    p1 = make_company("BETA", 3571)
    p2 = make_company("GAMMA", 3571)
    coverage_list = [target, p1, p2]

    table_data = {
        "ALPHA": {2024: {"gross_margin": 0.45, "net_margin": 0.15, "current_ratio": 1.8}},
        "BETA": {2024: {"gross_margin": 0.35, "net_margin": 0.10, "current_ratio": 1.2}},
        "GAMMA": {2024: {"gross_margin": 0.55, "net_margin": 0.20, "current_ratio": 2.4}},
    }
    table = PeerTable(table_data)

    stats = peer_stats("ALPHA", 2024, table, coverage_list)

    assert "gross_margin" in stats
    gm = stats["gross_margin"]
    assert isinstance(gm, PeerStat)
    assert gm.value == 0.45
    assert gm.peer_median == 0.45
    assert gm.percentile == 50.0
    assert gm.n == 3

    d = gm.to_dict()
    assert d == {
        "value": 0.45,
        "peer_median": 0.45,
        "percentile": 50.0,
        "n": 3,
    }

    # Test target missing a ratio:
    table_data["ALPHA"][2024]["current_ratio"] = None
    stats2 = peer_stats("ALPHA", 2024, PeerTable(table_data), coverage_list)
    cr = stats2["current_ratio"]
    assert cr.value is None
    assert cr.peer_median == 1.8  # median of [1.2, 2.4] is (1.2+2.4)/2 = 1.8
    assert cr.percentile is None
    assert cr.n == 2


# ======================================================================
# 5. Peer Table Save & Load Persistence
# ======================================================================


def test_peer_table_save_load(tmp_path: Path) -> None:
    """Verify SQLite cache serialization and deserialization of PeerTable."""
    db_file = tmp_path / "test_peers_cache.sqlite"
    cache = Cache(db_file)

    sample_data = {
        "AAPL": {
            2023: {"gross_margin": 0.441, "net_margin": 0.253},
            2024: {"gross_margin": 0.462, "net_margin": 0.264},
        },
        "MSFT": {
            2024: {"gross_margin": 0.698, "net_margin": 0.359},
        },
    }

    original_table = PeerTable(sample_data)
    original_table.save(cache)

    # Load from cache
    loaded_table = PeerTable.load(cache)
    assert loaded_table.get_ratios("AAPL", 2024) == {"gross_margin": 0.462, "net_margin": 0.264}
    assert loaded_table.get_ratios("aapl", 2023) == {"gross_margin": 0.441, "net_margin": 0.253}
    assert loaded_table.get_ratios("msft", 2024) == {"gross_margin": 0.698, "net_margin": 0.359}
    assert loaded_table.get_ratios("UNKNOWN", 2024) == {}
    assert loaded_table.get_ratios("AAPL", 2020) == {}

    # Empty cache returns empty PeerTable
    empty_cache = Cache(tmp_path / "empty.sqlite")
    empty_table = PeerTable.load(empty_cache)
    assert empty_table.data == {}
    assert empty_table.get_ratios("AAPL", 2024) == {}


# ======================================================================
# 6. Ledger PeerStat Integration Tests
# ======================================================================


def test_ledger_peer_stat_integration() -> None:
    """Verify build_ledger properly converts PeerStat into ledger entries with tags ('peers',)."""
    from fin_analyzer.insight.ledger import build_ledger

    company = make_company("AAPL", 3571)
    peers_extras = {
        "gross_margin": PeerStat(
            value=0.462,
            peer_median=0.415,
            percentile=75.0,
            n=8,
        ),
        "current_ratio": PeerStat(
            value=1.45,
            peer_median=1.20,
            percentile=60.0,
            n=8,
        ),
    }

    ledger = build_ledger(
        company=company,
        facts={},
        ratios={},
        fy=2024,
        extras={"peers": peers_extras},
    )

    peer_entries = ledger.slice(tags={"peers"}, fy=2024)
    entry_ids = {e.id for e in peer_entries}

    assert "gross_margin.peer_percentile.FY2024" in entry_ids
    assert "gross_margin.peer_median.FY2024" in entry_ids
    assert "gross_margin.peer_n.FY2024" in entry_ids
    assert "gross_margin.peer_value.FY2024" in entry_ids

    pct_entry = ledger.get("gross_margin.peer_percentile.FY2024")
    assert pct_entry is not None
    assert pct_entry.value == 75.0
    assert pct_entry.unit == "pct"
    assert pct_entry.display == "75.0%"
    assert "peers" in pct_entry.tags

    med_entry = ledger.get("gross_margin.peer_median.FY2024")
    assert med_entry is not None
    assert med_entry.value == 0.415
    assert med_entry.unit == "pct"
    assert "peers" in med_entry.tags

    n_entry = ledger.get("gross_margin.peer_n.FY2024")
    assert n_entry is not None
    assert n_entry.value == 8.0
    assert n_entry.unit == "count"
    assert n_entry.display == "8"
    assert "peers" in n_entry.tags


# ======================================================================
# 7. Build Peer Table Script CLI Tests
# ======================================================================


def test_build_peer_table_cli(tmp_path: Path) -> None:
    """Verify scripts/build_peer_table.py CLI execution."""
    from scripts.build_peer_table import main

    coverage_list_csv = tmp_path / "test_coverage_list.csv"
    coverage_list_csv.write_text(
        "ticker,cik,name,sic,sic_description\n"
        "AAPL,320193,Apple Inc.,3571,Electronic Computers\n",
        encoding="utf-8",
    )
    cache_db = tmp_path / "cli_cache.sqlite"

    exit_code = main([
        "--coverage_list", str(coverage_list_csv),
        "--cache-db", str(cache_db),
        "--limit", "1",
    ])
    assert exit_code == 0

    cache = Cache(cache_db)
    table = PeerTable.load(cache)
    assert "AAPL" in table.data
    cache.close()
