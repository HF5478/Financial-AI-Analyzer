"""Tools the AI analyst can call. Every number shown to the user comes from one of these.

Each tool is a plain function ``tool(ctx, **args) -> (result, view, citations)``:
- ``result``: JSON-serialisable dict sent back to the LLM (always has ``"ok"``).
- ``view``: optional View dict (see the AI Analyst spec) rendered on the workspace board.
- ``citations``: list of citation dicts (10-K excerpts or web results) referenced by id.

Errors raise; the loop turns them into ``{"ok": false, "error": ...}`` for the model.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
import math
import re
from typing import Any

import httpx
import openai

from fin_analyzer.agent import data
from fin_analyzer.analytics.peers import PeerTable
from fin_analyzer.analytics.ratios import RATIO_DEFS
from fin_analyzer.analytics.scores import compute_scores
from fin_analyzer.api.routes_models import build_models_response, load_ml_predictions
from fin_analyzer.api.routes_prices import RANGE_DAYS, _downsample, _slice
from fin_analyzer.config import Settings
from fin_analyzer.edgar.coverage_list import find_company
from fin_analyzer.edgar.filing_text import get_10k_sections
from fin_analyzer.insight.ledger import FACT_LABELS
from fin_analyzer.insight.llm import LLMClient
from fin_analyzer.insight.retrieval import Excerpt, ExcerptIndex, chunk
from fin_analyzer.market.chs_service import compute_chs_for_company
from fin_analyzer.market.prices import PriceSeries, get_prices
from fin_analyzer.storage.cache import Cache

ToolOutput = tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]]

COMPARE_MIN, COMPARE_MAX = 2, 8
MULTI_MAX = 8
SCREEN_DEFAULT, SCREEN_MAX = 25, 50
SCREEN_OPS = {">", ">=", "<", "<=", "=="}
PRICE_RANGES = tuple(RANGE_DAYS)

# Default compare metrics: ratio id -> higher/lower is better (None = no judgement).
COMPARE_DEFAULTS: dict[str, str | None] = {
    "revenue_growth": "higher",
    "gross_margin": "higher",
    "operating_margin": "higher",
    "net_margin": "higher",
    "roe": "higher",
    "roa": "higher",
    "fcf_margin": "higher",
    "interest_coverage": "higher",
    "current_ratio": None,
    "debt_to_equity": "lower",
    "dso": "lower",
}

_UNIT_MAP = {"pct": "pct", "x": "x", "USD": "usd", "days": "num"}

# Financial statement items shown by get_financials (subset of FACT_LABELS, in display order).
FINANCIAL_ITEMS = (
    "revenue", "gross_profit", "operating_income", "net_income", "operating_cash_flow",
    "capex", "total_assets", "total_liabilities", "equity", "cash", "long_term_debt",
)
FINANCIAL_RATIOS = ("gross_margin", "operating_margin", "net_margin", "roe", "current_ratio", "debt_to_equity")


@dataclass
class ToolContext:
    """Per-turn state shared by tools: settings, cache handle and citation numbering."""

    settings: Settings
    _cache: Cache | None = None
    citations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def cache(self) -> Cache:
        if self._cache is None:
            self._cache = data.open_cache(self.settings)
        return self._cache

    def add_citation(
        self,
        *,
        kind: str,
        title: str,
        snippet: str,
        url: str | None = None,
        ticker: str | None = None,
        fy: int | None = None,
        section: str | None = None,
    ) -> str:
        cid = str(len(self.citations) + 1)
        self.citations.append(
            {
                "id": cid,
                "kind": kind,
                "title": title,
                "url": url,
                "ticker": ticker,
                "fy": fy,
                "section": section,
                "snippet": snippet[:300],
            }
        )
        return cid

    def close(self) -> None:
        if self._cache is not None:
            self._cache.close()
            self._cache = None


# --------------------------------------------------------------------------- helpers


def _slug(text: str, limit: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit] or "q"


def _norm_tickers(tickers: Any, lo: int, hi: int) -> list[str]:
    if not isinstance(tickers, list) or not all(isinstance(t, str) for t in tickers):
        raise ValueError("tickers must be a list of strings")
    out: list[str] = []
    for t in tickers:
        clean = t.strip().upper()
        if clean and clean not in out:
            out.append(clean)
    if not lo <= len(out) <= hi:
        raise ValueError(f"Provide between {lo} and {hi} distinct tickers (got {len(out)}).")
    return out


def _latest_fy(ratios: dict[int, dict[str, Any]]) -> int | None:
    fys = sorted(fy for fy, vals in ratios.items() if any(rv.status == "ok" for rv in vals.values()))
    return fys[-1] if fys else None


def _round(x: float | None, nd: int = 4) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


def _load_prices(ctx: ToolContext, tickers: list[str]) -> dict[str, PriceSeries | None]:
    series = get_prices(tickers, cache=ctx.cache)
    return {t: series.get(t) for t in tickers}


# --------------------------------------------------------------------------- tools


def resolve_company(ctx: ToolContext, query: str) -> ToolOutput:
    """Find coverage-list companies by ticker or name (fuzzy)."""
    if not query or not query.strip():
        raise ValueError("query must not be blank")
    matches = find_company(query, data.coverage())[:5]
    return (
        {
            "ok": True,
            "query": query,
            "matches": [{"ticker": c.ticker, "name": c.name, "cik": c.cik} for c in matches],
        },
        None,
        [],
    )


def get_financials(ctx: ToolContext, ticker: str, years: int = 5) -> ToolOutput:
    """Multi-year statement items and key ratios for one company (financials_table view)."""
    years = max(1, min(int(years), 10))
    company = data.get_company(ticker)
    facts = data.load_facts(company, ctx.settings, ctx.cache)
    ratios = data.load_ratios(facts)
    fys = sorted(facts)[-years:]
    if not fys:
        raise ValueError(f"No annual filings found for {company.ticker}.")

    rows: list[dict[str, Any]] = []
    for item in FINANCIAL_ITEMS:
        values = {str(fy): _round(facts[fy][item].value, 2) if item in facts.get(fy, {}) else None for fy in fys}
        if any(v is not None for v in values.values()):
            rows.append({"label": FACT_LABELS.get(item, item), "unit": "usd", "values": values, "key": item})
    for rid in FINANCIAL_RATIOS:
        rdef = RATIO_DEFS[rid]
        values = {
            str(fy): _round(ratios[fy][rid].value) if fy in ratios and rid in ratios[fy] else None for fy in fys
        }
        if any(v is not None for v in values.values()):
            rows.append({"label": rdef.label, "unit": _UNIT_MAP[rdef.unit], "values": values, "key": rid})

    view_rows = [{k: v for k, v in r.items() if k != "key"} for r in rows]
    view = {
        "id": f"financials:{company.ticker}",
        "type": "financials_table",
        "title": f"{company.ticker} financials",
        "data": {"ticker": company.ticker, "years": fys, "rows": view_rows},
        "source": "SEC XBRL companyfacts; computed ratios",
    }
    result = {
        "ok": True,
        "ticker": company.ticker,
        "years": fys,
        "rows": [{"label": r["label"], "unit": r["unit"], "values": r["values"]} for r in rows],
    }
    return result, view, []


def compare_companies(ctx: ToolContext, tickers: list[str], metrics: list[str] | None = None) -> ToolOutput:
    """Side-by-side ratios for 2..8 companies, each at its latest fiscal year (compare_table view)."""
    syms = _norm_tickers(tickers, COMPARE_MIN, COMPARE_MAX)
    if metrics:
        unknown = [m for m in metrics if m not in RATIO_DEFS]
        if unknown:
            raise ValueError(f"Unknown metrics: {unknown}. Valid ids: {sorted(RATIO_DEFS)}")
        metric_ids = list(dict.fromkeys(metrics))
    else:
        metric_ids = list(COMPARE_DEFAULTS)

    fy_by: dict[str, int] = {}
    ratios_by: dict[str, dict[int, dict[str, Any]]] = {}
    for sym in syms:
        company = data.get_company(sym)
        facts = data.load_facts(company, ctx.settings, ctx.cache)
        ratios = data.load_ratios(facts)
        fy = _latest_fy(ratios)
        if fy is None:
            raise ValueError(f"No computable ratios for {sym}.")
        fy_by[sym] = fy
        ratios_by[sym] = ratios

    rows: list[dict[str, Any]] = []
    for mid in metric_ids:
        rdef = RATIO_DEFS[mid]
        values = {
            sym: _round(ratios_by[sym][fy_by[sym]][mid].value)
            if mid in ratios_by[sym][fy_by[sym]] else None
            for sym in syms
        }
        better = COMPARE_DEFAULTS.get(mid) if mid in COMPARE_DEFAULTS else None
        rows.append(
            {"metric": mid, "label": rdef.label, "unit": _UNIT_MAP[rdef.unit], "values": values, "better": better}
        )

    view = {
        "id": "compare:" + "-".join(syms),
        "type": "compare_table",
        "title": "Compare " + " vs ".join(syms),
        "data": {"tickers": syms, "rows": rows, "fy": fy_by},
        "source": "SEC XBRL companyfacts; computed ratios",
    }
    result = {
        "ok": True,
        "tickers": syms,
        "fy": fy_by,
        "rows": [{"metric": r["metric"], "label": r["label"], "unit": r["unit"], "values": r["values"]} for r in rows],
    }
    return result, view, []


def get_scores(ctx: ToolContext, tickers: list[str]) -> ToolOutput:
    """Altman Z'', Piotroski F, Beneish M, Dechow F and CHS for 1..8 companies (scores_panel view)."""
    syms = _norm_tickers(tickers, 1, MULTI_MAX)
    scores_view: dict[str, dict[str, Any]] = {}
    result_scores: dict[str, dict[str, Any]] = {}
    for sym in syms:
        company = data.get_company(sym)
        facts = data.load_facts(company, ctx.settings, ctx.cache)
        fy = _latest_fy(data.load_ratios(facts))
        if fy is None:
            raise ValueError(f"No annual facts for {sym}.")
        res = compute_scores(facts, fy)
        chs = compute_chs_for_company(company, facts, fy, ctx.cache)
        res_chs = {"value": _round(chs.value), "label": chs.label, "percentile": _round(chs.components.get("percentile_all"), 2)}
        entry: dict[str, Any] = {}
        for name in ("altman_z2", "piotroski_f", "beneish_m", "dechow_f"):
            r = res[name]
            entry[name] = {"value": _round(r.value), "label": r.label}
        entry["chs"] = res_chs
        scores_view[sym] = entry
        result_scores[sym] = {"fy": fy, **entry}

    view = {
        "id": "scores:" + "-".join(syms),
        "type": "scores_panel",
        "title": "Health and risk scores " + ", ".join(syms),
        "data": {"tickers": syms, "scores": scores_view},
        "source": "SEC XBRL companyfacts; CHS from price history",
    }
    return {"ok": True, "scores": result_scores}, view, []


def get_price_history(ctx: ToolContext, tickers: list[str], range: str = "1y", rebased: bool = True) -> ToolOutput:
    """Daily closes for 1..8 tickers over a range (price_chart view). Rebased = first close becomes 100."""
    if range not in PRICE_RANGES:
        raise ValueError(f"range must be one of {list(PRICE_RANGES)}")
    syms = _norm_tickers(tickers, 1, MULTI_MAX)
    prices = _load_prices(ctx, syms)

    series_out: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []
    missing: list[str] = []
    for sym in syms:
        stock = prices.get(sym)
        if stock is None or len(stock) == 0:
            missing.append(sym)
            continue
        days = RANGE_DAYS[range]
        start = None if days is None else stock.dates[-1] - timedelta(days=days)
        idx = _downsample(_slice(stock, start), stock)
        closes = [stock.close[i] for i in idx]
        first, last = closes[0], closes[-1]
        change = (last / first - 1.0) * 100.0 if first else None
        points = [
            {
                "date": stock.dates[i].isoformat(),
                "value": _round(stock.close[i] / first * 100.0 if rebased and first else stock.close[i], 4),
            }
            for i in idx
        ]
        series_out.append(
            {"ticker": sym, "points": points, "last": _round(last, 4), "change_pct": _round(change, 4)}
        )
        summary.append(
            {
                "ticker": sym,
                "first_date": stock.dates[idx[0]].isoformat(),
                "last_date": stock.dates[idx[-1]].isoformat(),
                "last_close": _round(last, 4),
                "change_pct": _round(change, 4),
                "high": _round(max(closes), 4),
                "low": _round(min(closes), 4),
                "points_shown": len(points),
            }
        )
    if not series_out:
        raise ValueError("Price history unavailable for " + ", ".join(syms))

    view = {
        "id": f"price:{'-'.join(syms)}:{range}:{'rebased' if rebased else 'absolute'}",
        "type": "price_chart",
        "title": f"Price {range} " + ", ".join(syms),
        "data": {"range": range, "rebased": bool(rebased), "series": series_out},
        "source": "Yahoo Finance via yfinance",
    }
    result = {"ok": True, "range": range, "rebased": bool(rebased), "series": summary, "missing": missing}
    return result, view, []


def get_quote(ctx: ToolContext, ticker: str) -> ToolOutput:
    """Latest close with 1-day, 1-year and 5-year change (kpi view)."""
    sym = ticker.strip().upper()
    stock = _load_prices(ctx, [sym]).get(sym)
    if stock is None or len(stock) < 2:
        raise ValueError(f"Price data unavailable for {sym}.")
    last_d = stock.dates[-1]
    last = stock.close[-1]
    one_day = (last / stock.close[-2] - 1.0) * 100.0 if stock.close[-2] else None

    def _ret(days: int) -> float | None:
        base = stock.close_on_or_before(last_d - timedelta(days=days))
        return (last / base - 1.0) * 100.0 if base else None

    one_y, five_y = _ret(365), _ret(1826)
    items = [
        {"label": "Last close", "value": _round(last, 2), "unit": "usd", "change_pct": _round(one_day, 4)},
        {"label": "1-year change", "value": _round(one_y, 4), "unit": "pct", "change_pct": None},
        {"label": "5-year change", "value": _round(five_y, 4), "unit": "pct", "change_pct": None},
    ]
    view = {
        "id": f"kpi:{sym}",
        "type": "kpi",
        "title": f"{sym} quote",
        "data": {"ticker": sym, "items": items},
        "source": "Yahoo Finance via yfinance",
    }
    result = {"ok": True, "ticker": sym, "as_of": last_d.isoformat(), "items": items}
    return result, view, []


def earnings_outlook(ctx: ToolContext, tickers: list[str]) -> ToolOutput:
    """Cached earnings-direction model probabilities and drivers (earnings_outlook view)."""
    syms = _norm_tickers(tickers, 1, MULTI_MAX)
    payload = load_ml_predictions(ctx.cache)
    section = payload.get("earnings") if isinstance(payload.get("earnings"), dict) else None
    model_version = section.get("model_version") if section else None
    metrics = dict(section.get("metrics") or {}) if section and isinstance(section.get("metrics"), dict) else {}
    items: list[dict[str, Any]] = []
    missing: list[str] = []
    for sym in syms:
        single = build_models_response(payload, sym).earnings
        pred = single.prediction if single else None
        if pred is None:
            missing.append(sym)
            continue
        items.append(
            {
                "ticker": sym,
                "fy": pred.fy,
                "prob_up": _round(pred.prob_up, 4),
                "drivers": [{"label": d.label, "contribution": _round(d.contribution, 4)} for d in pred.drivers],
            }
        )
    result: dict[str, Any] = {"ok": True, "model_version": model_version,
                              "metrics": metrics, "items": items, "missing": missing}
    if not items:
        result["note"] = "No trained earnings prediction is cached for these tickers."
        return result, None, []
    view = {
        "id": "earnings:" + "-".join(syms),
        "type": "earnings_outlook",
        "title": "Earnings outlook " + ", ".join(syms),
        "data": {"items": items, "metrics": metrics},
        "source": "Cached earnings-direction model (ml_predictions_v1)",
    }
    return result, view, []


def search_10k(
    ctx: ToolContext, ticker: str, query: str, fy: int | None = None, section: str | None = None
) -> ToolOutput:
    """Retrieve the most relevant 10-K Item 1A / Item 7 passages (filing_quotes view with citation ids)."""
    if not query or not query.strip():
        raise ValueError("query must not be blank")
    company = data.get_company(ticker)
    if section is not None and section not in ("1A", "7"):
        raise ValueError("section must be '1A' (risk factors) or '7' (MD&A)")
    if fy is None:
        facts = data.load_facts(company, ctx.settings, ctx.cache)
        if not facts:
            raise ValueError(f"No annual filings found for {company.ticker}.")
        fy = max(facts)
    fy = int(fy)
    sections = get_10k_sections(company.ticker, fy, cache=ctx.cache)
    wanted = [section] if section else ["1A", "7"]
    chunks: list[Excerpt] = []
    for item in wanted:
        chunks += chunk(sections.get(item, "") or "", item=item, id_prefix=f"{item}-")  # type: ignore[arg-type]
    if not chunks:
        return (
            {"ok": True, "ticker": company.ticker, "fy": fy, "quotes": [],
             "note": "10-K text is not available for this filing (not cached or not fetched)."},
            None,
            [],
        )
    hits = ExcerptIndex.build(chunks).search(query, k=4)
    quotes: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    view_quotes: list[dict[str, Any]] = []
    for ex in hits:
        cid = ctx.add_citation(
            kind="10k",
            title=f"{company.ticker} FY{fy} 10-K, Item {ex.item}",
            snippet=ex.text,
            ticker=company.ticker,
            fy=fy,
            section=ex.item,
        )
        quotes.append({"citation_id": cid, "section": ex.item, "text": ex.text})
        view_quotes.append({"ticker": company.ticker, "fy": fy, "section": ex.item, "text": ex.text, "citation_id": cid})
        citations.append(ctx.citations[-1])
    view = {
        "id": f"quotes:{company.ticker}:{_slug(query)}",
        "type": "filing_quotes",
        "title": f"{company.ticker} 10-K: {query.strip()[:60]}",
        "data": {"quotes": view_quotes},
        "source": f"{company.ticker} FY{fy} 10-K (Items 1A/7)",
    }
    return {"ok": True, "ticker": company.ticker, "fy": fy, "quotes": quotes}, view, citations


def screen(ctx: ToolContext, criteria: list[dict[str, Any]], limit: int = SCREEN_DEFAULT) -> ToolOutput:
    """Filter the cached peer ratio table by metric thresholds (screen_results view)."""
    if not isinstance(criteria, list) or not criteria:
        raise ValueError("criteria must be a non-empty list of {metric, op, value}")
    parsed: list[tuple[str, str, float]] = []
    for c in criteria:
        metric, op, value = c.get("metric"), c.get("op"), c.get("value")
        if metric not in RATIO_DEFS:
            raise ValueError(f"Unknown metric '{metric}'. Valid ids: {sorted(RATIO_DEFS)}")
        if op not in SCREEN_OPS:
            raise ValueError(f"op must be one of {sorted(SCREEN_OPS)}")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("value must be a number")
        parsed.append((metric, op, float(value)))

    table = PeerTable.load(ctx.cache)
    if not table.data:
        return (
            {"ok": False, "error": "screen_unavailable",
             "message": "The peer ratio table is not built yet (peer_table_ratios missing)."},
            None,
            [],
        )
    fys = [fy for by_fy in table.data.values() for fy in by_fy if isinstance(fy, int)]
    fy = max(fys) if fys else None
    names = {c.ticker.upper(): c.name for c in data.coverage()}
    ops: dict[str, Callable[[float, float], bool]] = {
        ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
        "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, "==": lambda a, b: a == b,
    }
    matched: list[dict[str, Any]] = []
    for ticker in sorted(table.data):
        ratios = table.get_ratios(ticker, fy) if fy is not None else {}
        ok = True
        for metric, op, value in parsed:
            v = ratios.get(metric)
            if v is None or not ops[op](float(v), value):
                ok = False
                break
        if ok:
            matched.append({
                "ticker": ticker,
                "name": names.get(ticker, ticker),
                "values": {m: _round(ratios.get(m)) for m, _, _ in parsed},
            })
    cap = max(1, min(int(limit), SCREEN_MAX))
    rows = matched[:cap]
    criteria_text = "; ".join(f"{m} {op} {v:g}" for m, op, v in parsed)
    view = {
        "id": f"screen:{_slug(criteria_text)}",
        "type": "screen_results",
        "title": f"Screen: {criteria_text}"[:80],
        "data": {"criteria": criteria_text, "rows": rows},
        "source": f"Peer ratio table, FY{fy}",
    }
    return {"ok": True, "fy": fy, "criteria": criteria_text, "matched": len(matched), "rows": rows}, view, []


def _tavily_search(query: str, api_key: str) -> list[dict[str, str]]:
    resp = httpx.post(
        "https://api.tavily.com/search",
        json={"api_key": api_key, "query": query, "max_results": 5, "search_depth": "basic"},
        timeout=20.0,
    )
    resp.raise_for_status()
    out: list[dict[str, str]] = []
    for r in resp.json().get("results", []):
        out.append({"title": str(r.get("title", "")), "url": str(r.get("url", "")), "snippet": str(r.get("content", ""))})
    return out


def _openrouter_web_search(query: str, api_key: str, model: str) -> list[dict[str, str]]:
    """OpenRouter ':online' sub-call; sources come back as url_citation annotations."""
    client = LLMClient(base_url="https://openrouter.ai/api/v1", api_key=api_key,
                       model=f"{model}:online", timeout_s=60.0, backend_name="openrouter")
    try:
        response = client.client.chat.completions.create(
            model=client.model,
            messages=[
                {"role": "system", "content": "Search the web and list the most relevant sources briefly."},
                {"role": "user", "content": query},
            ],
            max_tokens=600,
        )
    finally:
        client.close()
    msg = response.choices[0].message
    annotations = getattr(msg, "annotations", None) or []
    out: list[dict[str, str]] = []
    for ann in annotations:
        raw = ann.model_dump() if hasattr(ann, "model_dump") else dict(ann)
        uc = raw.get("url_citation") or {}
        if uc.get("url"):
            out.append({"title": str(uc.get("title", "")), "url": str(uc["url"]), "snippet": str(uc.get("content", ""))})
    if not out and msg.content:
        out.append({"title": "Web answer", "url": "", "snippet": str(msg.content)})
    return out[:5]


def web_search(ctx: ToolContext, query: str) -> ToolOutput:
    """Web search via Tavily, else OpenRouter ':online'; otherwise reports web_search_unavailable."""
    if not query or not query.strip():
        raise ValueError("query must not be blank")
    s = ctx.settings
    try:
        if s.tavily_api_key and s.tavily_api_key.strip():
            hits = _tavily_search(query, s.tavily_api_key)
        elif s.openrouter_api_key and s.openrouter_api_key.strip():
            hits = _openrouter_web_search(query, s.openrouter_api_key, s.agent_model)
        else:
            return (
                {"ok": False, "error": "web_search_unavailable",
                 "message": "Web search is not configured. Set TAVILY_API_KEY or OPENROUTER_API_KEY."},
                None,
                [],
            )
    except (httpx.HTTPError, openai.OpenAIError) as err:
        return ({"ok": False, "error": "web_search_failed", "message": str(err)[:200]}, None, [])

    results: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    for h in hits:
        cid = ctx.add_citation(kind="web", title=h["title"] or h["url"], snippet=h["snippet"], url=h["url"] or None)
        results.append({"title": h["title"], "url": h["url"], "snippet": h["snippet"], "citation_id": cid})
        citations.append(ctx.citations[-1])
    view = {
        "id": f"web:{_slug(query)}",
        "type": "web_results",
        "title": f"Web: {query.strip()[:60]}",
        "data": {"query": query, "results": results},
        "source": "Web search",
    }
    return {"ok": True, "query": query, "results": results}, view, citations


# --------------------------------------------------------------------------- registry


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[..., ToolOutput]

    def schema(self) -> dict[str, Any]:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                  "parameters": self.parameters}}


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


_TICKERS = {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MULTI_MAX}
_TICKER = {"type": "string", "description": "Ticker symbol, e.g. AAPL"}

TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("resolve_company", "Find companies in the coverage list by ticker or name.",
         _obj({"query": {"type": "string"}}, ["query"]), resolve_company),
    Tool("get_financials", "Multi-year income statement, balance sheet, cash flow items and key ratios for one company.",
         _obj({"ticker": _TICKER, "years": {"type": "integer", "minimum": 1, "maximum": 10}}, ["ticker"]),
         get_financials),
    Tool("compare_companies",
         "Compare 2 to 8 companies side by side on ratios (margins, returns, growth, leverage) at each latest fiscal year.",
         _obj({"tickers": {**_TICKERS, "minItems": 2, "maxItems": COMPARE_MAX},
               "metrics": {"type": "array", "items": {"type": "string", "enum": sorted(RATIO_DEFS)}}},
              ["tickers"]),
         compare_companies),
    Tool("get_scores", "Financial health and distress scores (Altman Z'', Piotroski F, Beneish M, Dechow F) and the CHS failure probability for 1 to 8 companies.",
         _obj({"tickers": _TICKERS}, ["tickers"]), get_scores),
    Tool("get_price_history",
         "Daily share price history for 1 to 8 tickers over a range; rebased=true indexes each series to 100 at the start.",
         _obj({"tickers": _TICKERS, "range": {"type": "string", "enum": list(PRICE_RANGES)},
               "rebased": {"type": "boolean"}}, ["tickers"]),
         get_price_history),
    Tool("get_quote", "Latest share price with 1-day, 1-year and 5-year change for one ticker.",
         _obj({"ticker": _TICKER}, ["ticker"]), get_quote),
    Tool("earnings_outlook",
         "Cached model probability that next-year earnings rise, with the main drivers, for 1 to 8 tickers.",
         _obj({"tickers": _TICKERS}, ["tickers"]), earnings_outlook),
    Tool("search_10k",
         "Search a company's 10-K risk factors (Item 1A) and MD&A (Item 7). Returns quotes with citation ids to cite as [n].",
         _obj({"ticker": _TICKER, "query": {"type": "string"},
               "fy": {"type": "integer", "description": "Fiscal year; defaults to the latest"},
               "section": {"type": "string", "enum": ["1A", "7"]}}, ["ticker", "query"]),
         search_10k),
    Tool("screen",
         "Screen the 405-company coverage on ratio thresholds, e.g. gross_margin > 40 and debt_to_equity < 1.",
         _obj({"criteria": {"type": "array", "minItems": 1, "items": _obj({
                   "metric": {"type": "string", "enum": sorted(RATIO_DEFS)},
                   "op": {"type": "string", "enum": sorted(SCREEN_OPS)},
                   "value": {"type": "number"}}, ["metric", "op", "value"])},
               "limit": {"type": "integer", "minimum": 1, "maximum": SCREEN_MAX}}, ["criteria"]),
         screen),
    Tool("web_search", "Search the web for recent news or context. Returns results with citation ids to cite as [n].",
         _obj({"query": {"type": "string"}}, ["query"]), web_search),
]}


def openai_tool_schemas() -> list[dict[str, Any]]:
    return [t.schema() for t in TOOLS.values()]

