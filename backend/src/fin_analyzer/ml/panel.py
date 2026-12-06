"""Company x fiscal-year feature panel, built offline from the SQLite cache.

Point-in-time (PIT) rule
------------------------
Row (ticker, fy=t) may only be used on/after ``filed_date`` (the original 10-K filing date for
fiscal year t). To keep restated numbers out of old rows, every row is computed from a *filtered*
copy of the company facts that keeps only 10-K facts with ``filed <= filed_date(t)``. So FY t's
figures are "as first reported" (plus anything amended before the filing date, i.e. nothing).

Labels need the future and live in ``lbl_*`` columns (never features): EPS / net income of FY t and
t+1 as they appear in the FY t+1 10-K (same-basis, split-adjusted comparatives). They are NaN
when FY t+1 has not been filed.

Columns
-------
identity: ticker, cik, sic, fy, fy_end, filed_date
raw levels (not features): eps_diluted, net_income, revenue, equity, total_assets, shares_out
features: everything else except ``lbl_*`` and the identity/raw columns (see ``feature_columns``).
Missing values stay NaN.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from fin_analyzer.analytics.chs import CHS_TABLE_CACHE_KEY
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.analytics.scores import compute_scores
from fin_analyzer.analytics.tone_peers import TONE_TABLE_CACHE_KEY
from fin_analyzer.edgar.coverage_list import Company, load_coverage_list
from fin_analyzer.edgar.facts import AnnualFacts, align_annual_facts, load_concept_map
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
FY_RANGE = range(2005, 2027)

IDENTITY_COLS = ["ticker", "cik", "sic", "fy", "fy_end", "filed_date"]
RAW_COLS = ["eps_diluted", "net_income", "revenue", "equity", "total_assets", "shares_out"]
LABEL_COLS = [
    "lbl_eps_cur", "lbl_eps_next", "lbl_ni_cur", "lbl_ni_next", "lbl_next_filed_date",
]
# Fact items whose YoY % change becomes a feature.
YOY_ITEMS = ["revenue", "net_income", "operating_cash_flow", "total_assets", "operating_income"]
PP_RATIOS = ["gross_margin", "operating_margin", "net_margin"]


def feature_columns(panel: pd.DataFrame) -> list[str]:
    """Model feature columns of a panel (excludes identity, raw levels and labels)."""
    skip = set(IDENTITY_COLS) | set(RAW_COLS) | set(LABEL_COLS)
    return [c for c in panel.columns if c not in skip and not c.startswith("lbl_")]


# --------------------------------------------------------------------------- facts loading
def load_cached_facts(cache: Cache, cik: int) -> dict[str, Any] | None:
    """Read companyfacts JSON from the cache ignoring TTL (the history is append-only)."""
    url = FACTS_URL.format(cik=int(cik))
    blob = cache.get(url)
    if blob is None:  # expired rows are purged by Cache.get; read stale rows directly
        try:
            row = cache._conn.execute("SELECT data FROM cache WHERE key = ?", (url,)).fetchone()
            cache._conn.commit()
            blob = row[0] if row else None
        except Exception:
            blob = None
    if not blob:
        return None
    try:
        return json.loads(blob)
    except Exception:
        return None


def _annual_or_instant(f: Mapping[str, Any]) -> bool:
    """True for instant facts and for duration facts of annual length (350-380 days).

    align_annual_facts rejects every other duration anyway; dropping quarterly / YTD facts
    up front stops them from shadowing the annual value when only one filing is visible
    (the aligner keeps a single candidate per fiscal year and concept).
    """
    start, end = f.get("start"), f.get("end")
    if not start:
        return True
    try:
        return 350 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 380
    except (TypeError, ValueError):
        return False


def _true_period_ends(raw: Mapping[str, Any]) -> dict[str, str]:
    """Per 10-K accession, the fiscal-year end: the latest end among the well-supported (>=20% of
    the top count) annual-length duration facts. Stray later "ends" (subsequent events, maturities) are ignored."""
    counts: dict[str, dict[str, int]] = {}
    for tax, concepts in raw.get("facts", {}).items():
        for cdata in concepts.values():
            for flist in cdata.get("units", {}).values():
                for f in flist:
                    if str(f.get("form", "")).upper() not in ("10-K", "10-K/A") or not f.get("start"):
                        continue
                    if f.get("fp") != "FY" or not _annual_or_instant(f) or not f.get("accn"):
                        continue
                    c = counts.setdefault(f["accn"], {})
                    c[f["end"]] = c.get(f["end"], 0) + 1
    out: dict[str, str] = {}
    for a, c in counts.items():
        top = max(c.values())
        out[a] = max(e for e, n in c.items() if n >= 0.2 * top)  # latest well-supported end
    return out


def _tenk_only(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Keep only what align_annual_facts uses: 10-K facts of annual (or instant) type, and drop
    facts dated after the filing's own fiscal-year end (forward-looking items that otherwise
    corrupt the aligner's period-end detection)."""
    true_end = _true_period_ends(raw)
    out: dict[str, Any] = {}
    for tax, concepts in raw.get("facts", {}).items():
        t_out: dict[str, Any] = {}
        for cname, cdata in concepts.items():
            units: dict[str, list] = {}
            for unit, flist in cdata.get("units", {}).items():
                keep = [
                    f for f in flist
                    if str(f.get("form", "")).upper() in ("10-K", "10-K/A")
                    and f.get("filed")
                    and _annual_or_instant(f)
                    and not (f.get("accn") in true_end and f.get("end", "") > true_end[f["accn"]])
                ]
                if keep:
                    units[unit] = keep
            if units:
                t_out[cname] = {"units": units}
        if t_out:
            out[tax] = t_out
    return {"facts": out}


def _filter_filed(raw10k: Mapping[str, Any], cutoff: str) -> dict[str, Any]:
    """Keep only facts filed on/before ``cutoff`` (ISO date string)."""
    out: dict[str, Any] = {}
    for tax, concepts in raw10k["facts"].items():
        t_out: dict[str, Any] = {}
        for cname, cdata in concepts.items():
            units = {}
            for unit, flist in cdata["units"].items():
                keep = [f for f in flist if f["filed"] <= cutoff]
                if keep:
                    units[unit] = keep
            if units:
                t_out[cname] = {"units": units}
        if t_out:
            out[tax] = t_out
    return {"facts": out}


@dataclass(frozen=True)
class Filing:
    """An original annual report: fiscal-year end and filing date."""

    end: str
    filed: str
    form: str


def annual_filings(raw10k: Mapping[str, Any]) -> list[Filing]:
    """Original 10-K filings (one per fiscal-year end; 10-K/A only if no 10-K exists).

    As in api/routes_prices._filing_events: per accession, the filing date and the latest FY
    period end not after it (later "ends" are forward-looking items such as debt maturities).
    """
    per_accn: dict[str, dict[str, str]] = {}
    for cdata in raw10k["facts"].get("us-gaap", {}).values():
        for flist in cdata["units"].values():
            for f in flist:
                if f.get("fp") != "FY":
                    continue
                accn, filed_s, end_s = f.get("accn"), f.get("filed"), f.get("end")
                if not (accn and filed_s and end_s) or end_s > filed_s:
                    continue
                rec = per_accn.setdefault(
                    accn, {"filed": filed_s, "end": end_s, "form": str(f["form"]).upper()}
                )
                if end_s > rec["end"]:
                    rec["end"] = end_s
    best: dict[str, Filing] = {}
    for rec in per_accn.values():
        cand = Filing(rec["end"], rec["filed"], rec["form"])
        cur = best.get(cand.end)
        if cur is None:
            best[cand.end] = cand
            continue
        # prefer original 10-K over 10-K/A, then the earliest filing
        key_new = (cand.form != "10-K", cand.filed)
        key_cur = (cur.form != "10-K", cur.filed)
        if key_new < key_cur:
            best[cand.end] = cand
    return sorted(best.values(), key=lambda x: x.end)


# --------------------------------------------------------------------------- row computation
def _val(fv: Any) -> float | None:
    if fv is None:
        return None
    v = getattr(fv, "value", fv)
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _item(facts: AnnualFacts, fy: int, name: str) -> float | None:
    return _val(facts.get(fy, {}).get(name))


def _eps(facts: AnnualFacts, fy: int) -> float | None:
    e = _item(facts, fy, "eps_diluted")
    return e if e is not None else _item(facts, fy, "eps_basic")


def _pct_change(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or prev == 0:
        return None
    return (cur - prev) / abs(prev)


def _nan(x: float | None) -> float:
    return float("nan") if x is None else float(x)


def _year_features(facts: AnnualFacts, ratios: Mapping[int, Mapping[str, Any]], fy: int) -> dict[str, float]:
    """Features at FY ``fy`` using only the (PIT-filtered) facts."""
    feats: dict[str, float] = {}
    for rid, rv in ratios.get(fy, {}).items():
        feats[f"ratio__{rid}"] = _nan(_val(rv))
    ta = _item(facts, fy, "total_assets")
    feats["log_total_assets"] = math.log(ta) if ta and ta > 0 else float("nan")

    for item in YOY_ITEMS:
        feats[f"yoy__{item}"] = _nan(_pct_change(_item(facts, fy, item), _item(facts, fy - 1, item)))
        feats[f"yoy_prev__{item}"] = _nan(
            _pct_change(_item(facts, fy - 1, item), _item(facts, fy - 2, item))
        )
    for rid in PP_RATIOS:
        cur = _val(ratios.get(fy, {}).get(rid))
        prev = _val(ratios.get(fy - 1, {}).get(rid))
        feats[f"pp__{rid}"] = _nan(None if cur is None or prev is None else cur - prev)

    eps, eps1, eps2 = _eps(facts, fy), _eps(facts, fy - 1), _eps(facts, fy - 2)
    ni, ni1 = _item(facts, fy, "net_income"), _item(facts, fy - 1, "net_income")
    feats["eps_up_prev"] = _nan(None if eps is None or eps1 is None else float(eps > eps1))
    feats["eps_up_prev2"] = _nan(None if eps1 is None or eps2 is None else float(eps1 > eps2))
    feats["ni_up_prev"] = _nan(None if ni is None or ni1 is None else float(ni > ni1))
    feats["eps_chg_scaled"] = _nan(
        None if eps is None or eps1 is None or eps1 == 0 else (eps - eps1) / abs(eps1)
    )
    # earnings scaled by assets (size-free level of profitability and accruals)
    ocf = _item(facts, fy, "operating_cash_flow")
    feats["ni_to_assets"] = _nan(None if ni is None or not ta else ni / ta)
    feats["accruals_to_assets"] = _nan(
        None if ni is None or ocf is None or not ta else (ni - ocf) / ta
    )

    for sname, res in compute_scores(facts, fy).items():
        feats[f"score__{sname}"] = _nan(res.value)
        for comp, cv in res.components.items():
            if comp.startswith("defaulted_") or comp.startswith("fallback_"):
                continue
            feats[f"score__{sname}__{comp}"] = _nan(_val(cv))
    return feats


def _table_value(table: Mapping[str, Mapping[str, float | None]], fy: int, ticker: str) -> float:
    v = table.get(str(fy), {}).get(ticker)
    return float("nan") if v is None else float(v)


def _load_json_table(cache: Cache, key: str) -> dict[str, dict[str, float | None]]:
    blob = cache.get(key)
    if not blob:
        return {}
    try:
        raw = json.loads(blob.decode("utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def company_rows(
    company: Company,
    raw: Mapping[str, Any],
    tone: Mapping[str, Mapping[str, float | None]] | None = None,
    chs: Mapping[str, Mapping[str, float | None]] | None = None,
    concept_map: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """All fiscal-year rows for one company from its raw companyfacts JSON."""
    tone, chs = tone or {}, chs or {}
    raw10k = _tenk_only(raw)
    filings = annual_filings(raw10k)
    ticker = company.ticker.upper()
    cmap = concept_map or load_concept_map()

    # PIT alignment per filing; identify the fiscal year the filing reports.
    aligned: list[tuple[Filing, int, AnnualFacts]] = []
    for fl in filings:
        pit = _filter_filed(raw10k, fl.filed)
        facts = align_annual_facts(pit, cmap, years=FY_RANGE)
        fys = [
            fy for fy, items in facts.items()
            if any(_is_end(v.period_end, fl.end) for v in items.values())
        ]
        if not fys:
            continue
        aligned.append((fl, max(fys), facts))

    by_fy: dict[int, tuple[Filing, AnnualFacts]] = {}
    for fl, fy, facts in aligned:
        if fy not in by_fy or fl.end > by_fy[fy][0].end:
            by_fy[fy] = (fl, facts)

    rows: list[dict[str, Any]] = []
    for fy, (fl, facts) in sorted(by_fy.items()):
        if _item(facts, fy, "total_assets") is None and _item(facts, fy, "revenue") is None:
            continue  # nothing usable reported for that year
        ratios = compute_ratios({y: facts[y] for y in (fy - 2, fy - 1, fy) if y in facts})
        row: dict[str, Any] = {
            "ticker": ticker, "cik": company.cik, "sic": company.sic, "fy": fy,
            "fy_end": fl.end, "filed_date": fl.filed,
            "eps_diluted": _nan(_eps(facts, fy)),
            "net_income": _nan(_item(facts, fy, "net_income")),
            "revenue": _nan(_item(facts, fy, "revenue")),
            "equity": _nan(_item(facts, fy, "equity")),
            "total_assets": _nan(_item(facts, fy, "total_assets")),
            "shares_out": _nan(
                _item(facts, fy, "common_shares_outstanding") or _item(facts, fy, "shares_outstanding")
            ),
            "eps_is_basic": float(_item(facts, fy, "eps_diluted") is None and _eps(facts, fy) is not None),
        }
        row.update(_year_features(facts, ratios, fy))
        row["tone__net_tone"] = _table_value(tone, fy, ticker)
        row["chs__prob"] = _table_value(chs, fy, ticker)

        # Labels: FY t / t+1 earnings as reported in the t+1 10-K (needs that filing).
        nxt = by_fy.get(fy + 1)
        if nxt is not None and 340 <= _days(fl.end, nxt[0].end) <= 400:
            nfacts = nxt[1]
            row["lbl_eps_cur"] = _nan(_eps(nfacts, fy))
            row["lbl_eps_next"] = _nan(_eps(nfacts, fy + 1))
            row["lbl_ni_cur"] = _nan(_item(nfacts, fy, "net_income"))
            row["lbl_ni_next"] = _nan(_item(nfacts, fy + 1, "net_income"))
            row["lbl_next_filed_date"] = nxt[0].filed
        else:
            for c in LABEL_COLS[:-1]:
                row[c] = float("nan")
            row["lbl_next_filed_date"] = None
        rows.append(row)
    return rows


def _is_end(d: date, end_s: str) -> bool:
    return d.isoformat() == end_s


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# --------------------------------------------------------------------------- public API
def build_panel(
    cache: Cache,
    tickers: Iterable[str] | None = None,
    coverage: list[Company] | None = None,
    coverage_list_path: Any = None,
    skipped: list[str] | None = None,
) -> pd.DataFrame:
    """Build the company x fiscal-year panel from cached facts only (no network).

    Tickers whose facts are not cached are logged and skipped (also appended to ``skipped``).
    """
    if coverage is None:
        if coverage_list_path is None:
            from fin_analyzer.analytics.peers import _find_coverage_list_path

            coverage_list_path = _find_coverage_list_path()
        coverage = load_coverage_list(coverage_list_path)
    if tickers is not None:
        wanted = {t.upper() for t in tickers}
        coverage = [c for c in coverage if c.ticker.upper() in wanted]

    tone = _load_json_table(cache, TONE_TABLE_CACHE_KEY)
    chs = _load_json_table(cache, CHS_TABLE_CACHE_KEY)
    cmap = load_concept_map()

    rows: list[dict[str, Any]] = []
    for company in coverage:
        raw = load_cached_facts(cache, company.cik)
        if raw is None:
            logger.warning("No cached facts for %s (CIK %s); skipping", company.ticker, company.cik)
            if skipped is not None:
                skipped.append(company.ticker.upper())
            continue
        try:
            rows.extend(company_rows(company, raw, tone, chs, cmap))
        except Exception as exc:  # one bad company must not sink the panel
            logger.warning("Panel failed for %s: %s", company.ticker, exc)
            if skipped is not None:
                skipped.append(company.ticker.upper())
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["fy_end"] = pd.to_datetime(df["fy_end"])
    df["filed_date"] = pd.to_datetime(df["filed_date"])
    df["lbl_next_filed_date"] = pd.to_datetime(df["lbl_next_filed_date"])
    return df.sort_values(["ticker", "fy"]).reset_index(drop=True)
