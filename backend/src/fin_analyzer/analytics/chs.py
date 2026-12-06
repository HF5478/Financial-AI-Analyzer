"""Campbell, Hilscher & Szilagyi (2008) 12-month-ahead failure probability.

Reference: Campbell, J. Y., Hilscher, J., & Szilagyi, J. (2008). In Search of Distress Risk.
Journal of Finance, 63(6), 2899-2939. Coefficients are Table IV (NBER w12362 Table 4),
"12-month lag" column, verified against the paper text:

    x = -9.164 - 20.264*NIMTAAVG + 1.416*TLMTA - 7.129*EXRETAVG + 1.411*SIGMA
        - 0.045*RSIZE - 2.132*CASHMTA + 0.075*MB - 0.058*PRICE
    P = 1 / (1 + exp(-x))

Variables, evaluated at the fiscal year end ``T`` of ``fy`` (look-ahead free):
    ME        = unadjusted price at T x shares outstanding (XBRL balance-sheet count
                ``common_shares_outstanding``; falls back to the cover-page count with a note)
    MTA       = ME + total liabilities (fallback total_assets - equity)
    NIMTAAVG  = (1-phi^3)/(1-phi^12) * (NIMTA_q1 + phi^3 NIMTA_q2 + phi^6 NIMTA_q3 + phi^9 NIMTA_q4)
                phi = 2^(-1/3), q1 = most recent quarter, NIMTA_q = quarterly NI / MTA.
                Facts only expose annual data, so by default each quarter is annual NI / 4
                (a note says so). Pass ``quarterly_ni`` (most recent first) to override.
    TLMTA     = total liabilities / MTA
    CASHMTA   = (cash + short_term_investments) / MTA   (short-term investments default to 0)
    EXRETAVG  = (1-phi)/(1-phi^12) * sum_{k=0..11} phi^k EXRET_{T-k}, EXRET = monthly
                log(1+R_stock) - log(1+R_S&P500), using dividend-adjusted closes at calendar
                month steps back from T (12 months).
    SIGMA     = sample std of daily adjusted-close returns over the 3 months to T, x sqrt(252)
    RSIZE     = log(ME / total S&P 500 market value). APPROXIMATION: total S&P 500 market value
                = ^GSPC close at T x 8.5e9 (rough index divisor). The RSIZE coefficient is -0.045,
                so a 10% error in the divisor moves x by only ~0.004.
    MB        = ME / adjusted BE, adjusted BE = BE + 0.1 (ME - BE); if <= 0, BE is set to $1.
    PRICE     = log(min(price at T, 15))

Not implemented: the paper winsorises every input at the 5th/95th cross-sectional percentile.
We do not winsorise single-company inputs; the batch percentile ranks are rank-based, so they
are unaffected by winsorising monotone inputs.

Status:
    missing_input: no fiscal-year-end date, prices/index prices missing or too short, or a
                   required fact (net income, total liabilities, cash, equity, shares) absent.
    undefined:     MTA <= 0 or ME <= 0.

Label (only when a cross-sectional table is available, see ``apply_percentiles``), by percentile
of P within the coverage universe: low (<50), moderate (50-90), elevated (90-97.5), high (>=97.5).
"""

from __future__ import annotations

import calendar
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from fin_analyzer.analytics.peers import peer_group, percentile_rank
from fin_analyzer.analytics.scores import ScoreResult, _get_item
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.market.prices import PriceSeries
from fin_analyzer.storage.cache import Cache

COEFFS = {
    "intercept": -9.164,
    "NIMTAAVG": -20.264,
    "TLMTA": 1.416,
    "EXRETAVG": -7.129,
    "SIGMA": 1.411,
    "RSIZE": -0.045,
    "CASHMTA": -2.132,
    "MB": 0.075,
    "PRICE": -0.058,
}
PHI = 2.0 ** (-1.0 / 3.0)
SP500_DIVISOR = 8.5e9
CHS_TABLE_CACHE_KEY = "chs_table_v1"
CHS_TABLE_TTL_DAYS = 365
MIN_SIGMA_RETURNS = 40
MIN_PEERS = 3

_COMPONENT_KEYS = (
    "NIMTAAVG", "TLMTA", "EXRETAVG", "SIGMA", "RSIZE", "CASHMTA", "MB", "PRICE",
    "logit_x", "ME", "MTA",
)

ChsTable = dict[str, dict[str, float | None]]


def add_months(d: date, months: int) -> date:
    """Shift ``d`` by calendar months, clamping the day to the target month length."""
    total = d.year * 12 + (d.month - 1) + months
    y, m = divmod(total, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def weighted_nimta(quarterly_nimta: Sequence[float]) -> float:
    """NIMTAAVG from four quarterly NI/MTA values, most recent first."""
    if len(quarterly_nimta) != 4:
        raise ValueError("need exactly 4 quarterly NIMTA values")
    scale = (1 - PHI**3) / (1 - PHI**12)
    return scale * sum(PHI ** (3 * i) * v for i, v in enumerate(quarterly_nimta))


def weighted_exret(monthly_exret: Sequence[float]) -> float:
    """EXRETAVG from 12 monthly excess log returns, most recent first."""
    if len(monthly_exret) != 12:
        raise ValueError("need exactly 12 monthly EXRET values")
    scale = (1 - PHI) / (1 - PHI**12)
    return scale * sum(PHI**k * v for k, v in enumerate(monthly_exret))


def logistic(x: float) -> float:
    """Numerically stable logistic function."""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def _fail(status: str, note: str, notes: list[str] | None = None) -> ScoreResult:
    return ScoreResult(
        name="chs",
        value=None,
        label=None,
        components={k: None for k in _COMPONENT_KEYS},
        status=status,  # type: ignore[arg-type]
        notes=[*(notes or []), note],
    )


def _fy_end(year_facts: Mapping[str, Any]) -> date | None:
    for key in ("total_assets", "net_income", "equity"):
        pe = getattr(year_facts.get(key), "period_end", None)
        if isinstance(pe, date):
            return pe
    for fv in year_facts.values():
        pe = getattr(fv, "period_end", None)
        if isinstance(pe, date):
            return pe
    return None


def _monthly_exret(
    stock: PriceSeries, index: PriceSeries, fy_end: date
) -> list[float] | None:
    s_px: list[float] = []
    i_px: list[float] = []
    for k in range(13):
        t = add_months(fy_end, -k)
        sp = stock.adj_on_or_before(t)
        ip = index.adj_on_or_before(t)
        if sp is None or ip is None or sp <= 0 or ip <= 0:
            return None
        s_px.append(sp)
        i_px.append(ip)
    return [
        math.log(s_px[k] / s_px[k + 1]) - math.log(i_px[k] / i_px[k + 1]) for k in range(12)
    ]


def _sigma(stock: PriceSeries, fy_end: date) -> float | None:
    start = add_months(fy_end, -3)
    rets: list[float] = []
    for i in range(1, len(stock.dates)):
        if start < stock.dates[i] <= fy_end and stock.adj_close[i - 1] > 0:
            rets.append(stock.adj_close[i] / stock.adj_close[i - 1] - 1.0)
    if len(rets) < MIN_SIGMA_RETURNS:
        return None
    return statistics.stdev(rets) * math.sqrt(252.0)


def chs_score(
    facts: Mapping[int, Any],
    fy: int,
    prices: PriceSeries | None,
    index_prices: PriceSeries | None,
    *,
    quarterly_ni: Sequence[float] | None = None,
    fy_end: date | None = None,
    sp500_divisor: float = SP500_DIVISOR,
) -> ScoreResult:
    """Compute the CHS 12-month failure probability for ``fy`` (see module docstring)."""
    if fy not in facts:
        return _fail("missing_input", f"No fiscal-year facts for FY{fy}.")
    yf_ = facts[fy]
    end = fy_end or _fy_end(yf_)
    if end is None:
        return _fail("missing_input", "Fiscal year end date unavailable.")
    if prices is None or index_prices is None:
        return _fail("missing_input", "Price history unavailable (Yahoo Finance fetch failed or ticker not found).")

    notes: list[str] = []
    px = prices.unadjusted_close_on_or_before(end)
    idx = index_prices.close_on_or_before(end)
    if px is None or px <= 0 or idx is None or idx <= 0:
        return _fail("missing_input", f"No price within 7 days before fiscal year end {end.isoformat()}.")

    exrets = _monthly_exret(prices, index_prices, end)
    if exrets is None:
        return _fail("missing_input", "Fewer than 12 months of price history before fiscal year end.")
    sigma = _sigma(prices, end)
    if sigma is None:
        return _fail("missing_input", "Too few daily returns in the 3 months before fiscal year end.")

    shares = _get_item(yf_, "common_shares_outstanding")
    if shares is None:
        shares = _get_item(yf_, "shares_outstanding")
        if shares is not None:
            notes.append(
                "Shares from the cover-page / weighted-average count (balance-sheet share count unavailable); "
                "cover-page counts are dated after fiscal year end."
            )
    total_assets = _get_item(yf_, "total_assets")
    equity = _get_item(yf_, "equity")
    liabilities = _get_item(yf_, "total_liabilities")
    if liabilities is None and total_assets is not None and equity is not None:
        liabilities = total_assets - equity
    ni = _get_item(yf_, "net_income")
    cash = _get_item(yf_, "cash")
    missing = [n for n, v in (("shares", shares), ("total_liabilities", liabilities),
                              ("equity", equity), ("net_income", ni), ("cash", cash)) if v is None]
    if missing:
        return _fail("missing_input", f"Missing inputs: {', '.join(missing)}.", notes)
    assert shares is not None and liabilities is not None and equity is not None
    assert ni is not None and cash is not None
    sti = _get_item(yf_, "short_term_investments") or 0.0

    me = px * shares
    mta = me + liabilities
    if me <= 0 or mta <= 0:
        return _fail("undefined", "Market equity or market total assets is not positive.", notes)

    if quarterly_ni is not None:
        q_ni = list(quarterly_ni)
        if len(q_ni) != 4:
            return _fail("missing_input", "quarterly_ni must have 4 values.", notes)
    else:
        q_ni = [ni / 4.0] * 4
        notes.append(
            "Quarterly net income unavailable from annual XBRL facts; each of the 4 quarters is "
            "approximated as annual net income / 4."
        )
    nimta_avg = weighted_nimta([q / mta for q in q_ni])
    tlmta = liabilities / mta
    cashmta = (cash + sti) / mta
    exretavg = weighted_exret(exrets)
    total_sp_mv = idx * sp500_divisor
    rsize = math.log(me / total_sp_mv)

    adj_be = equity + 0.1 * (me - equity)
    if adj_be <= 0:
        adj_be = 1.0
        notes.append("Adjusted book equity <= 0; set to $1 following CHS, so MB is very large.")
    mb = me / adj_be
    price_var = math.log(min(px, 15.0))

    x = (
        COEFFS["intercept"]
        + COEFFS["NIMTAAVG"] * nimta_avg
        + COEFFS["TLMTA"] * tlmta
        + COEFFS["EXRETAVG"] * exretavg
        + COEFFS["SIGMA"] * sigma
        + COEFFS["RSIZE"] * rsize
        + COEFFS["CASHMTA"] * cashmta
        + COEFFS["MB"] * mb
        + COEFFS["PRICE"] * price_var
    )
    prob = logistic(x)
    notes.append("RSIZE uses ^GSPC close x 8.5e9 as an approximation of total S&P 500 market value.")
    notes.append("Inputs are not winsorised (paper: 5th/95th cross-sectional percentiles).")

    return ScoreResult(
        name="chs",
        value=prob,
        label=None,
        components={
            "NIMTAAVG": nimta_avg, "TLMTA": tlmta, "EXRETAVG": exretavg, "SIGMA": sigma,
            "RSIZE": rsize, "CASHMTA": cashmta, "MB": mb, "PRICE": price_var,
            "logit_x": x, "ME": me, "MTA": mta,
        },
        status="ok",
        notes=notes,
    )


# --------------------------------------------------------------------------
# Cross-sectional table and percentile labelling
# --------------------------------------------------------------------------

def label_from_percentile(pct: float) -> str:
    """low (<50th), moderate (50-90th), elevated (90-97.5th), high (>=97.5th)."""
    if pct < 50.0:
        return "low"
    if pct < 90.0:
        return "moderate"
    if pct < 97.5:
        return "elevated"
    return "high"


def load_chs_table(cache: Cache) -> ChsTable:
    """Read the cached CHS table ``{"<fy>": {"TICKER": prob|null}}``; {} when absent/unreadable."""
    blob = cache.get(CHS_TABLE_CACHE_KEY)
    if not blob:
        return {}
    try:
        raw = json.loads(blob.decode("utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    out: ChsTable = {}
    for fy, per in raw.items():
        if not isinstance(per, dict):
            continue
        clean: dict[str, float | None] = {}
        for t, v in per.items():
            try:
                f = None if v is None or isinstance(v, bool) else float(v)
            except (TypeError, ValueError):
                f = None
            clean[str(t).strip().upper()] = None if f is None or math.isnan(f) or math.isinf(f) else f
        out[str(fy)] = clean
    return out


def apply_percentiles(
    result: ScoreResult,
    table: ChsTable | None,
    fy: int,
    ticker: str,
    coverage_list: Sequence[Company],
) -> ScoreResult:
    """Attach percentile ranks (vs coverage and vs SIC peers) and the label from the table.

    Returns ``result`` unchanged (label None) plus a note when no table is available.
    """
    if result.status != "ok" or result.value is None:
        return result
    per = (table or {}).get(str(fy), {})
    values = [v for v in per.values() if v is not None]
    if len(values) < MIN_PEERS:
        return replace(result, notes=[*result.notes, "No CHS coverage table for this fiscal year; label unavailable. Run scripts/build_chs_table.py."])

    pct_all = percentile_rank(values, result.value)
    comps = dict(result.components)
    comps["percentile_all"] = pct_all
    comps["table_n"] = float(len(values))

    notes = list(result.notes)
    matches = [c for c in coverage_list if c.ticker.upper() == ticker.strip().upper()]
    if matches:
        peer_vals = [
            v for p in peer_group(matches[0], list(coverage_list))
            if (v := per.get(p.ticker.strip().upper())) is not None
        ]
        if len(peer_vals) >= MIN_PEERS:
            comps["percentile_peers"] = percentile_rank(peer_vals, result.value)
            comps["peer_n"] = float(len(peer_vals))
        else:
            notes.append("Too few peers in the CHS table for a peer percentile.")
    return replace(result, label=label_from_percentile(pct_all), components=comps, notes=notes)
