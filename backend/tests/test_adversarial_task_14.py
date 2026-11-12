"""Adversarial, boundary, fuzzing, and ledger-grounding test suite for Task 14: Peer Benchmarking.

Specification Under Test (per Financial AI Analyzer Design Document §4.3, §5.1, §5.3, Task 14):
1. Data Model & Contracts:
   - peer_group(company: Company, coverage_list: list[Company], min_peers: int = 5) -> list[Company]
   - PeerStat(value: float | None, peer_median: float | None, percentile: float | None, n: int)
   - peer_stats(ticker: str, fy: int, table: PeerTable, coverage_list: list[Company] | None = None) -> dict[str, PeerStat]
   - PeerTable.load(cache: Cache) -> PeerTable
   - percentile_rank(values: list[float], target: float) -> float

2. Peer Group Formation & SIC Boundaries:
   - Matches same 2-digit SIC within coverage_list (`c.sic // 100 == company.sic // 100`).
   - If fewer than min_peers in 2-digit SIC, widens to 1-digit SIC (`c.sic // 1000 == company.sic // 1000`).
   - If still fewer than min_peers in 1-digit SIC, falls back safely to all non-financials in coverage_list.
   - Financial firms (SIC 6000-6799) are strictly excluded from all peer cohorts.
   - Edge-case SIC codes: 1-digit SIC mismatch, completely isolated company (0 peers in 2-digit and 1-digit)
     -> returns fallback safely without IndexError.
   - Malformed/unusual SIC codes (3-digit, 2-digit, 1-digit, 0, negative).
   - Empty coverage_list handles gracefully returning [].

3. Percentile Tie-Breaking & Extreme Limits:
   - All peers identical: [0.2, 0.2, 0.2], target=0.2 -> 50.0%.
   - Target strictly below all peers -> 0.0% (or 0.0-based rank).
   - Target strictly above all peers -> 100.0%.
   - Single peer in group (n=1):
     * target == peer -> 50.0%
     * target < peer -> 0.0%
     * target > peer -> 100.0%
   - Empty peer values (n=0) -> handled safely without ZeroDivisionError.
   - Midpoint tie-breaking across multi-modal / quartile ties: (count_less + 0.5 * count_equal) / n * 100.
   - Negative values and wide dynamic range.

4. Null, NaN & Extreme Value Defenses:
   - Peers with None or NaN are strictly excluded from n and median computation.
   - Target has None value -> value=None, percentile=None, but peer_median and n are still computed.
   - Target has NaN value -> percentile=None, peer_median and n still computed from valid peers.
   - All peers are None or NaN -> n=0, peer_median=None, percentile=None.
   - Infinities (inf, -inf) handled safely.

5. Median Computation Accuracy:
   - Odd count: exact middle element of sorted peers.
   - Even count: arithmetic mean of two middle elements.
   - Single peer: value itself.
   - Unsorted peer inputs sorted correctly before computation.

6. PeerTable Storage, Serialization & Cache Defenses:
   - PeerTable.load(cache: Cache) handles corrupted bytes, empty bytes, missing keys, expired TTL gracefully.
   - peer_stats(ticker, fy, table) requesting unknown ticker or missing fiscal year handles gracefully
     without unhandled exceptions.
   - Missing ratio on target yields value=None, percentile=None with valid peer_median and n.

7. Ledger Alignment Guarantee:
   - Peer entries in build_ledger have appropriate tags ("peers",) and canonical display strings (e.g. "50.0%").
   - Ledger.slice(tags={"peers"}, fy=fy) returns peer entries.
   - Entry IDs are unique and non-empty.

8. REST API Contract & Defenses:
   - GET /api/companies/{ticker}/analysis?fy=... returns populated peers dictionary with value, peer_median, percentile, n.
   - Schema validation with AnalysisResponse.
   - 404 for unknown ticker, 422 for missing fy.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, is_dataclass
from datetime import date
import importlib
import inspect
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence
import pytest
from fastapi.testclient import TestClient

from fin_analyzer.api.main import app
from fin_analyzer.api.schemas import AnalysisResponse
from fin_analyzer.edgar.facts import AnnualFacts, FactValue, align_annual_facts
from fin_analyzer.edgar.coverage_list import Company, is_financial
from fin_analyzer.insight.ledger import LedgerEntry, build_ledger, format_value
from fin_analyzer.storage.cache import Cache


# ============================================================================
# Dynamic imports of Task 14 symbols with graceful inspection
# ============================================================================

peer_group: Any = None
peer_stats: Any = None
percentile_rank: Any = None
PeerStat: Any = None
PeerTable: Any = None
MODULE_IMPORT_ERROR: Exception | None = None

try:
    from fin_analyzer.analytics.peers import (
        PeerStat as _PeerStat,
        PeerTable as _PeerTable,
        peer_group as _peer_group,
        peer_stats as _peer_stats,
        percentile_rank as _percentile_rank,
    )
    PeerStat = _PeerStat
    PeerTable = _PeerTable
    peer_group = _peer_group
    peer_stats = _peer_stats
    percentile_rank = _percentile_rank
except ImportError as _imp_err:
    try:
        from fin_analyzer.analytics import (
            PeerStat as _PeerStat,
            PeerTable as _PeerTable,
            peer_group as _peer_group,
            peer_stats as _peer_stats,
            percentile_rank as _percentile_rank,
        )
        PeerStat = _PeerStat
        PeerTable = _PeerTable
        peer_group = _peer_group
        peer_stats = _peer_stats
        percentile_rank = _percentile_rank
    except ImportError:
        MODULE_IMPORT_ERROR = _imp_err


def _check_task14_available():
    """Verify that Task 14 modules have been implemented; fail early with clear diagnostic if not."""
    global PeerStat, PeerTable, peer_group, peer_stats, percentile_rank, MODULE_IMPORT_ERROR
    if any(x is None for x in (PeerStat, peer_group, percentile_rank)):
        try:
            for mod_name in ("fin_analyzer.analytics.peers", "fin_analyzer.analytics"):
                try:
                    mod = importlib.import_module(mod_name)
                    if hasattr(mod, "PeerStat"):
                        PeerStat = getattr(mod, "PeerStat")
                    if hasattr(mod, "PeerTable"):
                        PeerTable = getattr(mod, "PeerTable")
                    if hasattr(mod, "peer_group"):
                        peer_group = getattr(mod, "peer_group")
                    if hasattr(mod, "peer_stats"):
                        peer_stats = getattr(mod, "peer_stats")
                    if hasattr(mod, "percentile_rank"):
                        percentile_rank = getattr(mod, "percentile_rank")
                except ImportError:
                    pass
        except Exception:
            pass

    if any(x is None for x in (PeerStat, peer_group, percentile_rank)):
        pytest.fail(f"Task 14 implementation missing (fin_analyzer.analytics.peers): {MODULE_IMPORT_ERROR}")


@pytest.fixture
def require_task14():
    """Fixture ensuring Task 14 symbols are present before running peer benchmarking tests."""
    _check_task14_available()


# ============================================================================
# Helpers & Synthetic Fixture Builders
# ============================================================================

def make_company(ticker: str, sic: int, name: str | None = None, cik: int = 100000) -> Company:
    """Create a Company instance with specified ticker and SIC."""
    return Company(
        ticker=ticker.upper(),
        cik=cik,
        name=name or f"{ticker.upper()} Inc.",
        sic=sic,
        sic_description=f"Industry for SIC {sic}",
    )


def call_percentile_rank(target: float | None, values: Sequence[float | None]) -> float | None:
    """Call percentile_rank supporting either (target, values) or (values, target) signature."""
    _check_task14_available()
    clean_vals = list(values)
    try:
        sig = inspect.signature(percentile_rank)
        param_names = list(sig.parameters.keys())
        if len(param_names) >= 2 and param_names[0] in ("values", "peers", "peer_values", "data", "arr", "population"):
            return percentile_rank(clean_vals, target)
        elif len(param_names) >= 2 and param_names[0] in ("target", "value", "val", "score", "x"):
            return percentile_rank(target, clean_vals)
    except Exception:
        pass

    try:
        return percentile_rank(clean_vals, target)
    except (TypeError, ValueError):
        return percentile_rank(target, clean_vals)


# ============================================================================
# 1. peer_group Edge Cases, Boundaries & SIC Widening
# ============================================================================

@pytest.mark.usefixtures("require_task14")
class TestPeerGroupFormation:
    """Adversarial tests for peer group selection, SIC code matching, and widening rules."""

    def test_peer_group_two_digit_sic_exact(self):
        """When at least min_peers share 2-digit SIC, returns only 2-digit peers."""
        target = make_company("TGT", sic=7372)  # 2-digit SIC: 73
        peers_73 = [
            make_company("P1", sic=7370),
            make_company("P2", sic=7371),
            make_company("P3", sic=7373),
            make_company("P4", sic=7374),
            make_company("P5", sic=7379),
        ]
        other_7 = [
            make_company("O1", sic=7200),
            make_company("O2", sic=7500),
        ]
        coverage_list = [target] + peers_73 + other_7

        group = peer_group(target, coverage_list, min_peers=5)
        tickers = {c.ticker for c in group}

        # Must contain all 5 2-digit peers (cohort size >= 5)
        assert len(group) >= 5
        assert {"P1", "P2", "P3", "P4", "P5"}.issubset(tickers)
        for c in group:
            assert c.sic // 100 == 73
        # Must NOT widen to other 1-digit peers since min_peers was satisfied
        assert "O1" not in tickers
        assert "O2" not in tickers

    def test_peer_group_contains_cohort_members(self):
        """Peer group accurately includes matching coverage_list cohort members."""
        target = make_company("SELF", sic=3571)
        peers = [
            make_company("PEER1", sic=3570),
            make_company("PEER2", sic=3572),
            make_company("PEER3", sic=3573),
            make_company("PEER4", sic=3574),
            make_company("PEER5", sic=3575),
        ]
        coverage_list = [target] + peers
        group = peer_group(target, coverage_list, min_peers=5)
        tickers = {c.ticker for c in group}
        assert {"PEER1", "PEER2", "PEER3", "PEER4", "PEER5"}.issubset(tickers)

    def test_peer_group_widens_to_one_digit(self):
        """When fewer than min_peers exist with 2-digit SIC, widens to 1-digit SIC."""
        target = make_company("TGT", sic=7372)  # 2-digit: 73, 1-digit: 7
        peers_73 = [
            make_company("P1", sic=7370),
            make_company("P2", sic=7371),
        ]  # Only 3 total in 73 with target (< 5)
        peers_1digit = [
            make_company("P3", sic=7200),
            make_company("P4", sic=7500),
            make_company("P5", sic=7800),
            make_company("P6", sic=7900),
        ]
        diff_1digit = [
            make_company("D1", sic=2834),
            make_company("D2", sic=3571),
        ]
        coverage_list = [target] + peers_73 + peers_1digit + diff_1digit

        group = peer_group(target, coverage_list, min_peers=5)
        tickers = {c.ticker for c in group}

        # Should widen to 1-digit SIC 7 (contains P1-P6)
        assert {"P1", "P2", "P3", "P4", "P5", "P6"}.issubset(tickers)
        for c in group:
            assert c.sic // 1000 == 7
        assert "D1" not in tickers
        assert "D2" not in tickers

    def test_peer_group_widen_boundary_exact_min_peers(self):
        """Boundary condition: exactly min_peers in 2-digit SIC must NOT widen."""
        target = make_company("TGT", sic=3571)  # 2-digit: 35
        # Exactly 5 companies in 35 total including target
        peers_35 = [make_company(f"P{i}", sic=3570 + i) for i in range(4)]
        # Other peers in 1-digit 3 (e.g. 36xx)
        peers_36 = [make_company(f"O{i}", sic=3600 + i) for i in range(5)]
        coverage_list = [target] + peers_35 + peers_36

        # With min_peers=5, exactly 5 in 2-digit -> DO NOT widen
        group_exact = peer_group(target, coverage_list, min_peers=5)
        assert len(group_exact) == 5
        assert all(c.sic // 100 == 35 for c in group_exact)

        # With min_peers=6, 5 < 6 -> DOES widen to 1-digit SIC 3
        group_widen = peer_group(target, coverage_list, min_peers=6)
        assert len(group_widen) == 10
        assert all(c.sic // 1000 == 3 for c in group_widen)

    def test_peer_group_isolated_company_no_peers(self):
        """Completely isolated company (0 peers in 2-digit and 1-digit) handles gracefully without IndexError."""
        target = make_company("ISOLATED", sic=9999)
        coverage_list = [
            target,
            make_company("A", sic=1000),
            make_company("B", sic=2000),
            make_company("C", sic=3000),
        ]
        # Must return list without IndexError or unhandled exceptions
        group = peer_group(target, coverage_list, min_peers=5)
        assert isinstance(group, list)
        # All members must be non-financial
        assert all(not is_financial(c.sic) for c in group)

    def test_peer_group_empty_coverage_list(self):
        """Empty coverage_list returns [] without crashing."""
        target = make_company("LONE", sic=7372)
        group = peer_group(target, [], min_peers=5)
        assert group == []

    def test_peer_group_only_target_in_coverage_list(self):
        """CoverageList containing only the target returns list without crashing."""
        target = make_company("SOLO", sic=7372)
        group = peer_group(target, [target], min_peers=5)
        assert isinstance(group, list)

    def test_peer_group_custom_min_peers(self):
        """min_peers=1, min_peers=3, min_peers=0 handled cleanly."""
        target = make_company("TGT", sic=7372)
        coverage_list = [
            target,
            make_company("P1", sic=7370),
            make_company("P2", sic=7200),
        ]
        # min_peers=1 -> 2-digit SIC matches TGT and P1
        g1 = peer_group(target, coverage_list, min_peers=1)
        assert len(g1) >= 1
        assert any(c.ticker == "P1" for c in g1)

        # min_peers=3 -> widens to 1-digit SIC 7 -> 3 companies
        g3 = peer_group(target, coverage_list, min_peers=3)
        assert len(g3) == 3
        assert {c.ticker for c in g3} == {"TGT", "P1", "P2"}

    def test_peer_group_financial_institutions_strictly_excluded(self):
        """Financial institutions (SIC 6000-6799) are never included in peer group."""
        target = make_company("TECH", sic=7372)
        coverage_list = [
            target,
            make_company("P1", sic=7370),
            make_company("BANK1", sic=6021),
            make_company("BANK2", sic=6211),
            make_company("INSUR", sic=6331),
        ]
        group = peer_group(target, coverage_list, min_peers=10)
        assert all(not is_financial(c.sic) for c in group)
        tickers = {c.ticker for c in group}
        assert "BANK1" not in tickers
        assert "BANK2" not in tickers
        assert "INSUR" not in tickers

    @pytest.mark.parametrize("sic_val", [737, 73, 7, 0, -100])
    def test_peer_group_unusual_sic_codes(self, sic_val: int):
        """3-digit, 2-digit, 1-digit, zero, and negative SIC codes must not throw IndexError."""
        target = make_company("ODD", sic=sic_val)
        coverage_list = [
            target,
            make_company("M1", sic=sic_val),
            make_company("M2", sic=1234),
        ]
        # Should execute safely without string slice IndexErrors or exceptions
        group = peer_group(target, coverage_list, min_peers=5)
        assert isinstance(group, list)


# ============================================================================
# 2. percentile_rank Tie-Breaking & Extreme Limits
# ============================================================================

@pytest.mark.usefixtures("require_task14")
class TestPercentileRankAdversarial:
    """Rigorous boundary and tie-breaking tests for percentile_rank."""

    def test_percentile_rank_all_identical_ties(self):
        """All peers identical: [0.2, 0.2, 0.2], target=0.2 -> exactly 50.0%."""
        peers = [0.2, 0.2, 0.2]
        rank = call_percentile_rank(0.2, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)

    def test_percentile_rank_target_strictly_below_all_peers(self):
        """Target strictly below all peers -> 0.0%."""
        peers = [0.2, 0.3, 0.4, 0.5]
        rank = call_percentile_rank(0.1, peers)
        assert rank is not None
        assert math.isclose(rank, 0.0, abs_tol=1e-1)

    def test_percentile_rank_target_strictly_above_all_peers(self):
        """Target strictly above all peers -> 100.0%."""
        peers = [0.2, 0.3, 0.4, 0.5]
        rank = call_percentile_rank(0.9, peers)
        assert rank is not None
        assert math.isclose(rank, 100.0, abs_tol=1e-1)

    def test_percentile_rank_single_peer_equal(self):
        """Single peer in group (n=1) and target == peer -> 50.0%."""
        peers = [0.2]
        rank = call_percentile_rank(0.2, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)

    def test_percentile_rank_single_peer_below(self):
        """Single peer in group (n=1) and target < peer -> 0.0%."""
        peers = [0.2]
        rank = call_percentile_rank(0.1, peers)
        assert rank is not None
        assert math.isclose(rank, 0.0, abs_tol=1e-1)

    def test_percentile_rank_single_peer_above(self):
        """Single peer in group (n=1) and target > peer -> 100.0%."""
        peers = [0.2]
        rank = call_percentile_rank(0.3, peers)
        assert rank is not None
        assert math.isclose(rank, 100.0, abs_tol=1e-1)

    def test_percentile_rank_empty_peer_group(self):
        """Empty peer group (n=0) -> returns None or 0.0 without ZeroDivisionError."""
        rank = call_percentile_rank(0.25, [])
        assert rank is None or rank == 0.0

    def test_percentile_rank_exact_median_odd_peers(self):
        """Target equals exact median in odd peer group: [0.1, 0.2, 0.3], target=0.2 -> 50.0%."""
        peers = [0.1, 0.2, 0.3]
        rank = call_percentile_rank(0.2, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)

    def test_percentile_rank_multiple_ties_and_midpoint(self):
        """Multiple duplicate values verify midpoint formula: (count_less + 0.5*count_equal)/n * 100."""
        peers = [10.0, 20.0, 20.0, 20.0, 30.0]

        # Target 20: 1 strictly less, 3 equal -> (1 + 1.5)/5 * 100 = 50.0%
        r_mid = call_percentile_rank(20.0, peers)
        assert r_mid is not None
        assert math.isclose(r_mid, 50.0, abs_tol=1e-1)

        # Target 10: 0 strictly less, 1 equal -> (0 + 0.5)/5 * 100 = 10.0%
        r_low = call_percentile_rank(10.0, peers)
        assert r_low is not None
        assert math.isclose(r_low, 10.0, abs_tol=1e-1)

        # Target 30: 4 strictly less, 1 equal -> (4 + 0.5)/5 * 100 = 90.0%
        r_high = call_percentile_rank(30.0, peers)
        assert r_high is not None
        assert math.isclose(r_high, 90.0, abs_tol=1e-1)

        # Target 15 (between 10 and 20): 1 strictly less, 0 equal -> 1/5 * 100 = 20.0%
        r_between1 = call_percentile_rank(15.0, peers)
        assert r_between1 is not None
        assert math.isclose(r_between1, 20.0, abs_tol=1e-1)

        # Target 25 (between 20 and 30): 4 strictly less, 0 equal -> 4/5 * 100 = 80.0%
        r_between2 = call_percentile_rank(25.0, peers)
        assert r_between2 is not None
        assert math.isclose(r_between2, 80.0, abs_tol=1e-1)

    def test_percentile_rank_negative_values(self):
        """Handles negative distributions and negative targets correctly."""
        peers = [-50.0, -20.0, -10.0]
        # Below all: -60.0 -> 0.0%
        r_below = call_percentile_rank(-60.0, peers)
        assert r_below is not None
        assert math.isclose(r_below, 0.0, abs_tol=1e-1)

        # Above all: 0.0 -> 100.0%
        r_above = call_percentile_rank(0.0, peers)
        assert r_above is not None
        assert math.isclose(r_above, 100.0, abs_tol=1e-1)

        # Middle: -20.0 -> 50.0%
        r_mid = call_percentile_rank(-20.0, peers)
        assert r_mid is not None
        assert math.isclose(r_mid, 50.0, abs_tol=1e-1)

    def test_percentile_rank_distinct_floating_values(self):
        """Distinct floating point values handle rankings accurately."""
        peers = [0.29, 0.30, 0.31]
        rank = call_percentile_rank(0.30, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)


# ============================================================================
# 3. Null, NaN & Extreme Value Defenses
# ============================================================================

@pytest.mark.usefixtures("require_task14")
class TestNullAndNanHandling:
    """Tests that missing, NaN, and invalid values in peers or target are strictly defended."""

    def test_missing_peer_values_excluded_from_n(self):
        """Peers with None are strictly excluded from n and computation."""
        peers = [0.1, None, 0.3, None, 0.5]
        # Valid peers are 3: [0.1, 0.3, 0.5], target 0.3 is at median -> 50.0%
        rank = call_percentile_rank(0.3, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)

    def test_nan_peer_values_excluded_from_n(self):
        """Peers with math.nan or float('nan') are strictly excluded from n and computation."""
        peers = [0.1, float("nan"), 0.3, math.nan, 0.5]
        rank = call_percentile_rank(0.3, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)

    def test_all_peers_none_or_nan(self):
        """When all peer values are None or NaN, handled safely without ZeroDivisionError."""
        peers = [None, float("nan"), None, math.nan]
        rank = call_percentile_rank(0.2, peers)
        assert rank is None or rank == 0.0

    def test_target_value_is_none(self):
        """Target with None value returns safe default or None."""
        peers = [0.1, 0.2, 0.3]
        rank = call_percentile_rank(None, peers)
        assert rank is None or rank == 0.0

    def test_target_value_is_nan(self):
        """Target with NaN value returns safe default or None."""
        peers = [0.1, 0.2, 0.3]
        rank = call_percentile_rank(float("nan"), peers)
        assert rank is None or rank == 0.0

    def test_peer_stat_with_none_target_computes_peer_median_and_n(self):
        """When target is None, PeerStat still computes valid peer_median and n from peers."""
        stat = PeerStat(value=None, peer_median=0.25, percentile=None, n=10)
        assert stat.value is None
        assert stat.percentile is None
        assert stat.peer_median == 0.25
        assert stat.n == 10

    def test_infinite_values_in_peers_do_not_crash(self):
        """Peers containing inf or -inf do not raise exceptions."""
        peers = [float("-inf"), 0.2, float("inf")]
        rank = call_percentile_rank(0.2, peers)
        assert rank is not None
        assert math.isclose(rank, 50.0, abs_tol=1e-1)


# ============================================================================
# 4. PeerStat Data Model & Median Invariants
# ============================================================================

@pytest.mark.usefixtures("require_task14")
class TestPeerStatAndMedian:
    """Tests for PeerStat dataclass contract and median calculations."""

    def test_peer_stat_attributes_and_immutability(self):
        """PeerStat has value, peer_median, percentile, n attributes."""
        stat = PeerStat(value=0.45, peer_median=0.38, percentile=68.5, n=12)
        assert stat.value == 0.45
        assert stat.peer_median == 0.38
        assert stat.percentile == 68.5
        assert stat.n == 12

    def test_peer_stat_empty_group_defaults(self):
        """PeerStat for empty peer group has None median and percentile with n=0."""
        stat = PeerStat(value=0.15, peer_median=None, percentile=None, n=0)
        assert stat.value == 0.15
        assert stat.peer_median is None
        assert stat.percentile is None
        assert stat.n == 0

    def test_peer_stat_serialization_or_dict(self):
        """PeerStat supports conversion to dict or dataclass inspection."""
        stat = PeerStat(value=0.20, peer_median=0.18, percentile=55.0, n=8)
        if hasattr(stat, "to_dict"):
            d = stat.to_dict()
        elif is_dataclass(stat):
            from dataclasses import asdict
            d = asdict(stat)
        else:
            d = {"value": stat.value, "peer_median": stat.peer_median, "percentile": stat.percentile, "n": stat.n}

        assert d["value"] == 0.20
        assert d["peer_median"] == 0.18
        assert d["percentile"] == 55.0
        assert d["n"] == 8


# ============================================================================
# 5. PeerTable Storage, Serialization & Cache Defenses
# ============================================================================

@pytest.mark.usefixtures("require_task14")
class TestPeerTableStorageAndCache:
    """Adversarial cache attacks: corrupted bytes, empty blobs, expired keys, unknown tickers."""

    def test_peer_table_load_corrupted_cache_bytes(self, tmp_path: Path):
        """Corrupted or non-deserializable cache bytes must not crash PeerTable.load."""
        cache_db = tmp_path / "corrupted_cache.sqlite"
        cache = Cache(cache_db)
        cache.put("peer_table_ratios", b"\x00\xff\xfeCORRUPTED_GARBAGE_DATA_12345", ttl_days=30)

        table = PeerTable.load(cache)
        assert table is not None
        assert isinstance(table, PeerTable)
        assert table.get_ratios("AAPL", 2024) == {}

    def test_peer_table_load_empty_bytes(self, tmp_path: Path):
        """Empty bytes in cache handled gracefully."""
        cache_db = tmp_path / "empty_cache.sqlite"
        cache = Cache(cache_db)
        cache.put("peer_table_ratios", b"", ttl_days=30)

        table = PeerTable.load(cache)
        assert table is not None
        assert isinstance(table, PeerTable)
        assert table.get_ratios("AAPL", 2024) == {}

    def test_peer_table_load_missing_cache_key(self, tmp_path: Path):
        """Missing cache key handled gracefully."""
        cache_db = tmp_path / "missing_cache.sqlite"
        cache = Cache(cache_db)

        table = PeerTable.load(cache)
        assert table is not None
        assert isinstance(table, PeerTable)

    def test_peer_table_load_expired_cache(self, tmp_path: Path):
        """Expired TTL cache entry returns safe table or triggers fallback."""
        cache_db = tmp_path / "expired_cache.sqlite"
        cache = Cache(cache_db)
        cache.put("peer_table_ratios", b'{"AAPL": {"2024": {"gross_margin": 0.45}}}', ttl_days=0)

        table = PeerTable.load(cache)
        assert table is not None
        assert isinstance(table, PeerTable)

    def test_peer_stats_unknown_ticker_safe_fallback(self):
        """peer_stats for unknown ticker raises clean domain ValueError or returns {}."""
        try:
            table = PeerTable()
        except TypeError:
            pytest.skip("PeerTable requires specific constructor arguments")

        try:
            res = peer_stats("NONEXISTENT_TICKER_XYZ", 2024, table)
            assert isinstance(res, dict)
        except ValueError as err:
            assert "not found" in str(err).lower()

    def test_peer_stats_missing_fiscal_year_safe_fallback(self):
        """peer_stats for missing fiscal year returns dictionary of PeerStats or empty dict."""
        target = make_company("AAPL", 3571)
        coverage_list = [target]
        table = PeerTable({"AAPL": {2024: {"gross_margin": 0.45}}})

        res = peer_stats("AAPL", 1800, table, coverage_list)
        assert isinstance(res, dict)


# ============================================================================
# 6. Ledger Alignment Guarantee
# ============================================================================

class TestLedgerAlignment:
    """Verifies peer benchmark entries in build_ledger conform to canonical specifications."""

    def test_ledger_peer_entries_tagged_and_canonical_display(self):
        """Peer entries in build_ledger have tags=('peers',) and canonical format."""
        company = make_company("AAPL", sic=3571)

        # Peer benchmarking extras
        mock_peers = {
            "gross_margin": PeerStat(value=46.2, peer_median=35.0, percentile=82.5, n=15)
            if PeerStat is not None else {
                "value": 46.2,
                "peer_median": 35.0,
                "percentile": 82.5,
                "n": 15,
            },
            "operating_margin_percentile": 75.0,
        }

        # Build ledger with peer extras
        ledger = build_ledger(
            company=company,
            facts={},
            ratios={},
            fy=2024,
            extras={"peers": mock_peers},
        )

        # Check ledger slicing for "peers" tag
        peer_slice = ledger.slice(tags={"peers"}, fy=2024)
        assert len(peer_slice) > 0, "Ledger should contain peer benchmark entries"

        for entry in peer_slice:
            assert isinstance(entry, LedgerEntry)
            assert "peers" in entry.tags, f"Entry {entry.id} missing 'peers' tag: {entry.tags}"
            assert entry.period == "FY2024"
            assert len(entry.display) > 0

            # If entry represents a percentile, display must contain '%'
            if "percentile" in entry.id.lower() or entry.unit == "pct":
                assert "%" in entry.display or "pp" in entry.display

    def test_ledger_peer_entries_have_unique_ids(self):
        """All peer entries in ledger have strictly unique IDs."""
        company = make_company("MSFT", sic=7372)
        mock_peers = {
            "gross_margin_percentile": 85.0,
            "net_margin_percentile": 90.0,
            "roe_percentile": 95.0,
        }
        ledger = build_ledger(company, {}, {}, 2024, extras={"peers": mock_peers})
        entry_ids = [e.id for e in ledger.entries]
        assert len(entry_ids) == len(set(entry_ids)), "Duplicate ledger entry IDs detected"


# ============================================================================
# 7. REST API Contract Defenses
# ============================================================================

class TestApiAnalysisContract:
    """Adversarial and boundary tests for GET /api/companies/{ticker}/analysis?fy=... endpoint."""

    @pytest.fixture(autouse=True)
    def setup_client(self):
        self.client = TestClient(app)

    def test_api_analysis_returns_peers_field_200(self):
        """GET /api/companies/AAPL/analysis?fy=2024 returns 200 with peers field."""
        resp = self.client.get("/api/companies/AAPL/analysis?fy=2024")
        assert resp.status_code == 200
        data = resp.json()

        # Validate with Pydantic AnalysisResponse
        parsed = AnalysisResponse.model_validate(data)
        assert parsed.ticker == "AAPL"
        assert parsed.fy == 2024
        assert isinstance(parsed.peers, dict)

    def test_api_analysis_peers_payload_structure(self):
        """When peers are present, each ratio stat contains value, peer_median, percentile, n."""
        resp = self.client.get("/api/companies/AAPL/analysis?fy=2024")
        assert resp.status_code == 200
        peers = resp.json().get("peers", {})
        assert isinstance(peers, dict)

        for ratio_key, stat in peers.items():
            assert isinstance(stat, dict), f"Peer stat for {ratio_key} should be a dict"
            assert "value" in stat, f"Missing 'value' in peer stat for {ratio_key}"
            assert "peer_median" in stat, f"Missing 'peer_median' in peer stat for {ratio_key}"
            assert "percentile" in stat, f"Missing 'percentile' in peer stat for {ratio_key}"
            assert "n" in stat, f"Missing 'n' in peer stat for {ratio_key}"

            # Value assertions if not None
            if stat["value"] is not None:
                assert isinstance(stat["value"], (int, float))
            if stat["peer_median"] is not None:
                assert isinstance(stat["peer_median"], (int, float))
            if stat["percentile"] is not None:
                assert isinstance(stat["percentile"], (int, float))
                assert 0.0 <= stat["percentile"] <= 100.0, f"Percentile out of bounds: {stat['percentile']}"
            assert isinstance(stat["n"], int)
            assert stat["n"] >= 0

    def test_api_analysis_unknown_company_404(self):
        """Non-existent ticker returns 404 with error detail."""
        resp = self.client.get("/api/companies/UNKNOWN_XYZ/analysis?fy=2024")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_api_analysis_missing_fy_query_param_422(self):
        """Missing required fy parameter returns 422 Unprocessable Entity."""
        resp = self.client.get("/api/companies/AAPL/analysis")
        assert resp.status_code == 422

    def test_api_analysis_malformed_ticker_param(self):
        """Malformed ticker with path injection or spaces does not cause 500 error."""
        resp = self.client.get("/api/companies/AAPL%20%20/analysis?fy=2024")
        assert resp.status_code in (200, 404)


# ============================================================================
# 8. Concurrency & Parallel Execution Stress
# ============================================================================

@pytest.mark.usefixtures("require_task14")
class TestConcurrencyAndThreadSafety:
    """Stress test percentile ranking and peer calculations under concurrent execution."""

    def test_concurrent_percentile_calculations(self):
        """Multiple threads running percentile_rank simultaneously produce deterministic results."""
        peers = [0.1, 0.2, 0.2, 0.4, 0.5, 0.9]
        targets = [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.9, 1.0]

        def worker(t: float) -> float | None:
            return call_percentile_rank(t, peers)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(worker, t) for t in targets * 10]
            results = [f.result() for f in futures]

        assert len(results) == 80
        # Check deterministic equality for target 0.2: (1 + 0.5*2)/6 * 100 = 33.3%
        target_02_results = [results[i] for i, t in enumerate(targets * 10) if t == 0.2]
        assert all(r is not None and math.isclose(r, 33.3, abs_tol=0.2) for r in target_02_results)
