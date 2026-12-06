"""Dechow, Ge, Larson & Sloan (2011) F-score (Model 1) for accrual-based misstatement risk.

Reference: Dechow, P., Ge, W., Larson, C., & Sloan, R. (2011). Predicting Material
Accounting Misstatements. Contemporary Accounting Research, 28(1), 17-82.

Model 1 (accrual and financial-performance variables, year t, with avgTA_t = (TA_t + TA_{t-1}) / 2):
    x = -7.893 + 0.790*rsst_acc + 2.518*ch_rec + 1.191*ch_inv + 1.979*soft_assets
        + 0.171*ch_cs - 0.932*ch_roa + 1.029*issue
    prob = exp(x) / (1 + exp(x))
    F = prob / 0.0037

Variables:
    WC      = (current_assets - (cash + short_term_investments)) - (current_liabilities - debt_current)
    NCO     = (total_assets - current_assets - long_term_investments)
              - (total_liabilities - current_liabilities - long_term_debt)
    FIN     = (short_term_investments + long_term_investments)
              - (long_term_debt + debt_current + preferred_stock)
    rsst_acc     = (dWC + dNCO + dFIN) / avgTA_t
    ch_rec       = d(receivables) / avgTA_t
    ch_inv       = d(inventory) / avgTA_t
    soft_assets  = (total_assets - ppe_net - cash) / total_assets            (year t)
    ch_cs        = (cash_sales_t - cash_sales_{t-1}) / cash_sales_{t-1}
                   with cash_sales = revenue - d(receivables)
    ch_roa       = NI_t / avgTA_t - NI_{t-1} / avgTA_{t-1}
    issue        = 1 if proceeds from long-term debt or common stock issuance in year t > 0, else 0

Fallbacks (recorded in components as 1.0 when used):
    - fallback_ta_t2: TA_{t-2} missing, so avgTA_{t-1} is replaced by TA_{t-1}.
    - fallback_cash_sales_t1: receivables_{t-2} missing, so cash_sales_{t-1} is replaced by
      revenue_{t-1} (i.e. the t-1 receivables change is assumed to be zero).

Missing-item policy:
    - Core items (total_assets, current_assets, current_liabilities, total_liabilities
      (fallback total_assets - equity), cash, receivables, revenue, net_income, ppe_net)
      are required for both t and t-1; otherwise status="missing_input".
    - Optional items (short_term_investments, long_term_investments, debt_current,
      long_term_debt, preferred_stock, inventory, proceeds_debt_issuance,
      proceeds_stock_issuance) default to 0 when missing. Each year-level default is
      flagged in components as defaulted_<item> = 1.0.

Status:
    missing_input: fy or fy-1 absent, or a required core item is missing.
    undefined:     a scaling denominator is zero or negative (avgTA_t, total_assets_t,
                   avgTA_{t-1}, cash_sales_{t-1}).

Labels (F-score):
    F < 1.0                  -> "normal"
    1.0 <= F < 1.85          -> "above_normal"
    1.85 <= F < 2.45         -> "substantial"
    F >= 2.45                -> "high"
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from fin_analyzer.analytics.scores import ScoreResult, _get_item
from fin_analyzer.edgar.facts import AnnualFacts

_INTERCEPT = -7.893
_COEFFS = {
    "rsst_acc": 0.790,
    "ch_rec": 2.518,
    "ch_inv": 1.191,
    "soft_assets": 1.979,
    "ch_cs": 0.171,
    "ch_roa": -0.932,
    "issue": 1.029,
}
_BASE_RATE = 0.0037

_OPTIONAL_ITEMS = (
    "short_term_investments",
    "long_term_investments",
    "debt_current",
    "long_term_debt",
    "preferred_stock",
    "inventory",
    "proceeds_debt_issuance",
    "proceeds_stock_issuance",
)

_FALLBACK_FLAGS = ("fallback_ta_t2", "fallback_cash_sales_t1")

_VARIABLE_KEYS = ("RSST_ACC", "CH_REC", "CH_INV", "SOFT_ASSETS", "CH_CS", "CH_ROA", "ISSUE", "PROB")

_COMPONENT_KEYS = (
    *_VARIABLE_KEYS,
    *(f"defaulted_{name}" for name in _OPTIONAL_ITEMS),
    *_FALLBACK_FLAGS,
)


def _empty_components() -> dict[str, float | None]:
    return {key: None for key in _COMPONENT_KEYS}


def _result(status: str, components: dict[str, float | None] | None = None,
            value: float | None = None, label: str | None = None,
            notes: list[str] | None = None) -> ScoreResult:
    return ScoreResult(
        name="dechow_f",
        value=value,
        label=label,
        components=components if components is not None else _empty_components(),
        status=status,  # type: ignore[arg-type]
        notes=notes or [],
    )


def _core_items(year_facts: Mapping[str, Any]) -> dict[str, float | None]:
    """Read the required core items for one fiscal year (total_liabilities has a TA - equity fallback)."""
    total_liabilities = _get_item(year_facts, "total_liabilities")
    total_assets = _get_item(year_facts, "total_assets")
    if total_liabilities is None and total_assets is not None:
        equity = _get_item(year_facts, "equity")
        if equity is not None:
            total_liabilities = total_assets - equity
    return {
        "total_assets": total_assets,
        "current_assets": _get_item(year_facts, "current_assets"),
        "current_liabilities": _get_item(year_facts, "current_liabilities"),
        "total_liabilities": total_liabilities,
        "cash": _get_item(year_facts, "cash"),
        "receivables": _get_item(year_facts, "receivables"),
        "revenue": _get_item(year_facts, "revenue"),
        "net_income": _get_item(year_facts, "net_income"),
        "ppe_net": _get_item(year_facts, "ppe_net"),
    }


def _optional_items(year_facts: Mapping[str, Any]) -> tuple[dict[str, float], set[str]]:
    """Read optional items for one fiscal year, defaulting missing ones to 0.0."""
    values: dict[str, float] = {}
    defaulted: set[str] = set()
    for name in _OPTIONAL_ITEMS:
        value = _get_item(year_facts, name)
        if value is None:
            defaulted.add(name)
            value = 0.0
        values[name] = value
    return values, defaulted


def _working_capital(core: dict[str, float], opt: dict[str, float]) -> float:
    cash_and_sti = core["cash"] + opt["short_term_investments"]
    non_debt_cl = core["current_liabilities"] - opt["debt_current"]
    return (core["current_assets"] - cash_and_sti) - non_debt_cl


def _net_clean_operating_assets(core: dict[str, float], opt: dict[str, float]) -> float:
    operating_assets = core["total_assets"] - core["current_assets"] - opt["long_term_investments"]
    operating_liabilities = (
        core["total_liabilities"] - core["current_liabilities"] - opt["long_term_debt"]
    )
    return operating_assets - operating_liabilities


def _financing_assets(core: dict[str, float], opt: dict[str, float]) -> float:
    financial_assets = opt["short_term_investments"] + opt["long_term_investments"]
    financial_liabilities = (
        opt["long_term_debt"] + opt["debt_current"] + opt["preferred_stock"]
    )
    return financial_assets - financial_liabilities


def _f_label(f_score: float) -> str:
    """Map an F-score to its risk label (Dechow et al. 2011 cut-offs)."""
    if f_score < 1.0:
        return "normal"
    if f_score < 1.85:
        return "above_normal"
    if f_score < 2.45:
        return "substantial"
    return "high"


def _sigmoid(x: float) -> float:
    """Numerically stable exp(x) / (1 + exp(x))."""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    exp_x = math.exp(x)
    return exp_x / (1.0 + exp_x)


def dechow_f(facts: AnnualFacts | Mapping[int, Any], fy: int) -> ScoreResult:
    """Calculate the Dechow, Ge, Larson & Sloan (2011) F-score, Model 1.

    Needs year fy and fy - 1; fy - 2 is optional (see module docstring for fallbacks).
    Returns ScoreResult with name="dechow_f", value=F (rounded to 6 decimals), and
    label in {"normal", "above_normal", "substantial", "high"}.
    """
    prev_fy = fy - 1
    if fy not in facts or prev_fy not in facts:
        return _result("missing_input")

    t_facts = facts[fy]
    p_facts = facts[prev_fy]
    pp_facts = facts.get(fy - 2)

    core_t = _core_items(t_facts)
    core_p = _core_items(p_facts)
    if any(v is None for v in core_t.values()) or any(v is None for v in core_p.values()):
        return _result("missing_input")

    opt_t, defaulted_t = _optional_items(t_facts)
    opt_p, defaulted_p = _optional_items(p_facts)
    defaulted = defaulted_t | defaulted_p

    fallback_ta_t2 = False
    fallback_cash_sales_t1 = False

    # Average total assets (t and t-1). avgTA_{t-1} falls back to TA_{t-1} without TA_{t-2}.
    ta_t = core_t["total_assets"]
    ta_p = core_p["total_assets"]
    avg_ta_t = (ta_t + ta_p) / 2.0

    ta_pp = _get_item(pp_facts, "total_assets") if pp_facts is not None else None
    if ta_pp is None:
        fallback_ta_t2 = True
        avg_ta_p = ta_p
    else:
        avg_ta_p = (ta_p + ta_pp) / 2.0

    if ta_t <= 0 or avg_ta_t <= 0 or avg_ta_p <= 0:
        return _result("undefined")

    # Accrual variables
    d_wc = _working_capital(core_t, opt_t) - _working_capital(core_p, opt_p)
    d_nco = _net_clean_operating_assets(core_t, opt_t) - _net_clean_operating_assets(core_p, opt_p)
    d_fin = _financing_assets(core_t, opt_t) - _financing_assets(core_p, opt_p)
    rsst_acc = (d_wc + d_nco + d_fin) / avg_ta_t

    d_rec = core_t["receivables"] - core_p["receivables"]
    ch_rec = d_rec / avg_ta_t
    ch_inv = (opt_t["inventory"] - opt_p["inventory"]) / avg_ta_t

    soft_assets = (ta_t - core_t["ppe_net"] - core_t["cash"]) / ta_t

    # Cash sales growth. cash_sales_{t-1} needs receivables_{t-2}; without it, assume
    # no receivables change in t-1 so cash_sales_{t-1} = revenue_{t-1}.
    cash_sales_t = core_t["revenue"] - d_rec
    rec_pp = _get_item(pp_facts, "receivables") if pp_facts is not None else None
    if rec_pp is None:
        fallback_cash_sales_t1 = True
        cash_sales_p = core_p["revenue"]
    else:
        cash_sales_p = core_p["revenue"] - (core_p["receivables"] - rec_pp)
    if cash_sales_p <= 0:
        return _result("undefined")
    ch_cs = (cash_sales_t - cash_sales_p) / cash_sales_p

    # Change in return on assets
    roa_t = core_t["net_income"] / avg_ta_t
    roa_p = core_p["net_income"] / avg_ta_p
    ch_roa = roa_t - roa_p

    # Issuance flag. Proxy: any debt or common-stock proceeds in year t. This includes revolver
    # draws and employee option / ESPP proceeds, so it over-flags relative to the paper's
    # securities-issuance definition.
    issue = 1.0 if (opt_t["proceeds_debt_issuance"] > 0 or opt_t["proceeds_stock_issuance"] > 0) else 0.0

    x = (
        _INTERCEPT
        + _COEFFS["rsst_acc"] * rsst_acc
        + _COEFFS["ch_rec"] * ch_rec
        + _COEFFS["ch_inv"] * ch_inv
        + _COEFFS["soft_assets"] * soft_assets
        + _COEFFS["ch_cs"] * ch_cs
        + _COEFFS["ch_roa"] * ch_roa
        + _COEFFS["issue"] * issue
    )
    prob = _sigmoid(x)
    f_score = prob / _BASE_RATE
    label = _f_label(f_score)

    components: dict[str, float | None] = {
        "RSST_ACC": round(rsst_acc, 6),
        "CH_REC": round(ch_rec, 6),
        "CH_INV": round(ch_inv, 6),
        "SOFT_ASSETS": round(soft_assets, 6),
        "CH_CS": round(ch_cs, 6),
        "CH_ROA": round(ch_roa, 6),
        "ISSUE": issue,
        "PROB": round(prob, 6),
    }
    for name in _OPTIONAL_ITEMS:
        components[f"defaulted_{name}"] = 1.0 if name in defaulted else 0.0
    components["fallback_ta_t2"] = 1.0 if fallback_ta_t2 else 0.0
    components["fallback_cash_sales_t1"] = 1.0 if fallback_cash_sales_t1 else 0.0

    notes: list[str] = []
    material_defaults = sorted(n for n in defaulted if n in ("long_term_debt", "debt_current"))
    if material_defaults:
        notes.append(
            "Not reported and treated as zero: "
            + ", ".join(material_defaults).replace("_", " ")
            + ". This can shift the accrual measure; read the score with caution."
        )
    if abs(rsst_acc) > 0.5:
        notes.append(
            "Very large accrual change (RSST_ACC), usually caused by an acquisition, merger or "
            "restructuring rather than accounting manipulation; read the score with caution."
        )
    if issue:
        notes.append(
            "ISSUE is set by any debt or stock proceeds (including revolver draws and employee "
            "share plans), so it can overstate genuine securities issuance."
        )
    if fallback_ta_t2 or fallback_cash_sales_t1:
        notes.append("Prior-year data was incomplete, so simplified denominators were used.")

    return _result(
        "ok",
        components=components,
        notes=notes,
        value=round(f_score, 6),
        label=label,
    )
