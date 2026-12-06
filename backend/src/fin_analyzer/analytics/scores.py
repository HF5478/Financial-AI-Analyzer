"""Health and forensic distress scores engine for Financial AI Analyzer.

Per Section 5.1 and Task 12 of Financial AI Analyzer Design Document:
- Computes deterministic health scores:
  1. Altman Z''-Score (bankruptcy risk for non-manufacturers, book-equity version)
  2. Piotroski F-Score (financial strength via 9 fundamental binary signals)
  3. Beneish M-Score (earnings manipulation detection via 8 accounting variables)
- Explicit status handling: 'ok', 'missing_input', 'undefined'.
- Preserves input component provenance in each ScoreResult.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

from fin_analyzer.edgar.facts import AnnualFacts, FactValue


@dataclass(frozen=True)
class ScoreResult:
    """Immutable calculated composite health score with status and component provenance."""

    name: str
    value: float | None
    label: str | None
    components: dict[str, float | None]
    status: Literal["ok", "missing_input", "undefined"] = "ok"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary representation for API serialization."""
        return {
            "name": self.name,
            "value": self.value,
            "label": self.label,
            "components": dict(self.components),
            "status": self.status,
            "notes": list(self.notes),
        }


def _extract_val(obj: Any) -> float | None:
    """Extract numeric float value from FactValue or primitive float/int."""
    if obj is None:
        return None
    if hasattr(obj, "value"):
        val = obj.value
        return float(val) if val is not None else None
    if isinstance(obj, (int, float)):
        return float(obj)
    return None


def _get_item(facts_dict: Mapping[str, Any], item_name: str) -> float | None:
    """Extract item from year facts dictionary."""
    return _extract_val(facts_dict.get(item_name))


def altman_z2(facts: AnnualFacts | Mapping[int, Any], fy: int) -> ScoreResult:
    """Calculate Altman Z''-Score (non-manufacturer book-equity version).

    Formula (§5.1):
        Altman Z'' = 3.25 + 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4
        (the +3.25 constant is part of the Altman emerging-market Z'' model; the
        2.60 / 1.10 zone cut-offs below are defined for the score *with* it)
        X1 = (current_assets - current_liabilities) / total_assets
        X2 = retained_earnings / total_assets
        X3 = operating_income / total_assets
        X4 = equity / total_liabilities

    Zones:
        safe: Z'' > 2.60 (label="safe")
        grey: 1.10 <= Z'' <= 2.60 (label="grey")
        distress: Z'' < 1.10 (label="distress")
        not_meaningful: book equity <= 0 (label="not_meaningful"). The value is
            still computed, but heavy buybacks can push book equity negative,
            making X4 (and often X2) negative, so the zone is unreliable and
            no distress flag is raised.

    Status:
        missing_input: if any required fact is missing.
        undefined: if total_assets <= 0 or total_liabilities <= 0.
    """
    empty_components = {"X1": None, "X2": None, "X3": None, "X4": None}

    if fy not in facts:
        return ScoreResult(
            name="altman_z2",
            value=None,
            label=None,
            components=empty_components,
            status="missing_input",
        )

    year_facts = facts[fy]
    ca = _get_item(year_facts, "current_assets")
    cl = _get_item(year_facts, "current_liabilities")
    ta = _get_item(year_facts, "total_assets")
    re = _get_item(year_facts, "retained_earnings")
    op = _get_item(year_facts, "operating_income")
    eq = _get_item(year_facts, "equity")
    tl = _get_item(year_facts, "total_liabilities")

    # If total_liabilities is not directly present, check derivation fallback
    if tl is None and ta is not None and eq is not None:
        tl = ta - eq

    # Check for missing required inputs
    required = [ca, cl, ta, re, op, eq, tl]
    if any(v is None for v in required):
        return ScoreResult(
            name="altman_z2",
            value=None,
            label=None,
            components=empty_components,
            status="missing_input",
        )

    # Denominator checks
    if ta <= 0 or tl <= 0:
        return ScoreResult(
            name="altman_z2",
            value=None,
            label=None,
            components=empty_components,
            status="undefined",
        )

    x1 = (ca - cl) / ta
    x2 = re / ta
    x3 = op / ta
    x4 = eq / tl

    z = 3.25 + 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4
    val = round(z, 4)

    notes: list[str] = []
    if eq <= 0:
        label = "not_meaningful"
        notes.append(
            "Book equity is zero or negative (commonly caused by large share "
            "buybacks rather than insolvency), which makes X4 (and often X2) "
            "negative; the Z'' distress zone is unreliable for this company."
        )
    elif val > 2.60:
        label = "safe"
    elif val >= 1.10:
        label = "grey"
    else:
        label = "distress"

    components = {
        "X1": round(x1, 4),
        "X2": round(x2, 4),
        "X3": round(x3, 4),
        "X4": round(x4, 4),
    }

    return ScoreResult(
        name="altman_z2",
        value=val,
        label=label,
        components=components,
        status="ok",
        notes=notes,
    )


def piotroski_f(facts: AnnualFacts | Mapping[int, Any], fy: int) -> ScoreResult:
    """Calculate Piotroski F-Score (9 binary signals), aligned to Piotroski (2000).

    Needs year fy and fy - 1; fy - 2 total assets is used when available.
    Signals:
        1. ROA_t > 0, with ROA_t = net_income_t / total_assets_{t-1}
           (beginning-of-year assets)
        2. CFO > 0 (operating_cash_flow > 0)
        3. ROA_t > ROA_{t-1}, with ROA_{t-1} = net_income_{t-1} / total_assets_{t-2}
        4. Accrual: operating_cash_flow > net_income
        5. Leverage strictly decreased:
           LTD_t / avg(TA_t, TA_{t-1}) < LTD_{t-1} / avg(TA_{t-1}, TA_{t-2}).
           Exception: if long-term debt is zero or missing in both years the
           signal is 1 (no leverage to reduce).
        6. Current ratio improved (CA/CL, t vs t-1)
        7. No dilution: shares_outstanding_t <= shares_outstanding_{t-1}
        8. Gross margin improved (gross_profit/revenue, t vs t-1)
        9. Asset turnover improved: rev_t / TA_{t-1} > rev_{t-1} / TA_{t-2}

    Fallback: if total assets for fy - 2 are unavailable (only two years of
    data), the affected comparisons (signals 3, 5, 9 and the prior-year ROA)
    use end-of-year denominators for the prior year (TA_{t-1}) and TA_t for
    the current-year ROA/turnover instead of returning missing_input. This is
    recorded in ``ScoreResult.notes``.

    Labels:
        >= 7: "strong"
        4-6:  "moderate"
        <= 3: "weak"
    """
    empty_components = {
        "roa": None,
        "cfo": None,
        "delta_roa": None,
        "accrual": None,
        "delta_leverage": None,
        "delta_current_ratio": None,
        "no_dilution": None,
        "delta_gross_margin": None,
        "delta_asset_turnover": None,
    }

    prev_fy = fy - 1
    if fy not in facts or prev_fy not in facts:
        return ScoreResult(
            name="piotroski_f",
            value=None,
            label=None,
            components=empty_components,
            status="missing_input",
        )

    t = facts[fy]
    p = facts[prev_fy]

    ni_t = _get_item(t, "net_income")
    ta_t = _get_item(t, "total_assets")
    ocf_t = _get_item(t, "operating_cash_flow")
    ca_t = _get_item(t, "current_assets")
    cl_t = _get_item(t, "current_liabilities")
    so_t = _get_item(t, "shares_outstanding")
    rev_t = _get_item(t, "revenue")
    gp_t = _get_item(t, "gross_profit")
    if gp_t is None and rev_t is not None:
        cor_t = _get_item(t, "cost_of_revenue")
        if cor_t is not None:
            gp_t = rev_t - cor_t

    # Companies with no debt omit the tag entirely, so absence is treated as zero debt
    # (and disclosed in the notes below) rather than failing the whole score.
    ltd_t = _get_item(t, "long_term_debt")
    ltd_missing = ltd_t is None
    if ltd_t is None:
        ltd_t = 0.0

    ni_p = _get_item(p, "net_income")
    ta_p = _get_item(p, "total_assets")
    ta_pp = None
    if (fy - 2) in facts:
        ta_pp = _get_item(facts[fy - 2], "total_assets")
    if ta_pp is not None and ta_pp <= 0:
        ta_pp = None
    ca_p = _get_item(p, "current_assets")
    cl_p = _get_item(p, "current_liabilities")
    so_p = _get_item(p, "shares_outstanding")
    rev_p = _get_item(p, "revenue")
    gp_p = _get_item(p, "gross_profit")
    if gp_p is None and rev_p is not None:
        cor_p = _get_item(p, "cost_of_revenue")
        if cor_p is not None:
            gp_p = rev_p - cor_p

    ltd_p = _get_item(p, "long_term_debt")
    ltd_missing = ltd_missing or ltd_p is None
    if ltd_p is None:
        ltd_p = 0.0

    required = [
        ni_t, ta_t, ocf_t, ca_t, cl_t, so_t, rev_t, gp_t,
        ni_p, ta_p, ca_p, cl_p, so_p, rev_p, gp_p,
    ]
    if any(v is None for v in required):
        return ScoreResult(
            name="piotroski_f",
            value=None,
            label=None,
            components=empty_components,
            status="missing_input",
        )

    # Denominators check
    if ta_t <= 0 or ta_p <= 0 or cl_t <= 0 or cl_p <= 0 or rev_t <= 0 or rev_p <= 0:
        return ScoreResult(
            name="piotroski_f",
            value=None,
            label=None,
            components=empty_components,
            status="undefined",
        )

    notes: list[str] = []
    if ltd_missing:
        notes.append(
            "No long-term debt figure was reported for one or both years; it is treated "
            "as zero, so the leverage signal may be a pass by default."
        )
    if ta_pp is not None:
        # Piotroski (2000): beginning-of-year asset denominators.
        roa_t = ni_t / ta_p
        roa_p = ni_p / ta_pp
        at_t = rev_t / ta_p
        at_p = rev_p / ta_pp
        avg_ta_t = (ta_t + ta_p) / 2.0
        avg_ta_p = (ta_p + ta_pp) / 2.0
    else:
        # Fallback: no fy-2 balance sheet; use end-of-year denominators.
        notes.append(
            f"Total assets for FY{fy - 2} unavailable; ROA, asset turnover and "
            "leverage use end-of-year total assets instead of beginning-of-year "
            "(Piotroski 2000) denominators."
        )
        roa_t = ni_t / ta_t
        roa_p = ni_p / ta_p
        at_t = rev_t / ta_t
        at_p = rev_p / ta_p
        avg_ta_t = ta_t
        avg_ta_p = ta_p

    cr_t = ca_t / cl_t
    cr_p = ca_p / cl_p

    gm_t = gp_t / rev_t
    gm_p = gp_p / rev_p

    lev_t = ltd_t / avg_ta_t
    lev_p = ltd_p / avg_ta_p

    s1 = 1.0 if roa_t > 0 else 0.0
    s2 = 1.0 if ocf_t > 0 else 0.0
    s3 = 1.0 if roa_t > roa_p else 0.0
    s4 = 1.0 if ocf_t > ni_t else 0.0
    if ltd_t == 0 and ltd_p == 0:
        s5 = 1.0  # no debt in either year: nothing to reduce
    else:
        s5 = 1.0 if lev_t < lev_p else 0.0
    s6 = 1.0 if cr_t > cr_p else 0.0
    s7 = 1.0 if so_t <= so_p else 0.0
    s8 = 1.0 if gm_t > gm_p else 0.0
    s9 = 1.0 if at_t > at_p else 0.0

    components = {
        "roa": s1,
        "cfo": s2,
        "delta_roa": s3,
        "accrual": s4,
        "delta_leverage": s5,
        "delta_current_ratio": s6,
        "no_dilution": s7,
        "delta_gross_margin": s8,
        "delta_asset_turnover": s9,
    }

    score = int(sum(components.values()))

    # Piotroski (2000): 8-9 = high (strong), 0-1 = low (weak).
    if score >= 8:
        label = "strong"
    elif score >= 2:
        label = "moderate"
    else:
        label = "weak"

    return ScoreResult(
        name="piotroski_f",
        value=float(score),
        label=label,
        components=components,
        status="ok",
        notes=notes,
    )


def beneish_m(facts: AnnualFacts | Mapping[int, Any], fy: int) -> ScoreResult:
    """Calculate Beneish M-Score (8-variable earnings manipulation model).

    Needs year fy and fy - 1.
    Variables:
        - DSRI = (receivables_t / revenue_t) / (receivables_{t-1} / revenue_{t-1})
        - GMI = [(revenue_{t-1} - cost_of_revenue_{t-1}) / revenue_{t-1}] / [(revenue_t - cost_of_revenue_t) / revenue_t]
        - AQI = (1 - (current_assets_t + ppe_net_t) / total_assets_t) / (1 - (current_assets_{t-1} + ppe_net_{t-1}) / total_assets_{t-1})
        - SGI = revenue_t / revenue_{t-1}
        - DEPI = (d_and_a_{t-1} / (ppe_net_{t-1} + d_and_a_{t-1})) / (d_and_a_t / (ppe_net_t + d_and_a_t))
        - SGAI = (sga_t / revenue_t) / (sga_{t-1} / revenue_{t-1})
        - LVGI = (total_liabilities_t / total_assets_t) / (total_liabilities_{t-1} / total_assets_{t-1})
        - TATA = (net_income_t - operating_cash_flow_t) / total_assets_t

    Beneish M:
        M = -4.84 + 0.920*DSRI + 0.528*GMI + 0.404*AQI + 0.892*SGI + 0.115*DEPI - 0.172*SGAI + 4.679*TATA - 0.327*LVGI

    Threshold:
        M > -1.78 -> label="possible_manipulator"
        else      -> label="non_manipulator"
    """
    empty_components = {
        "DSRI": None,
        "GMI": None,
        "AQI": None,
        "SGI": None,
        "DEPI": None,
        "SGAI": None,
        "LVGI": None,
        "TATA": None,
    }

    prev_fy = fy - 1
    if fy not in facts or prev_fy not in facts:
        return ScoreResult(
            name="beneish_m",
            value=None,
            label=None,
            components=empty_components,
            status="missing_input",
        )

    t = facts[fy]
    p = facts[prev_fy]

    rec_t = _get_item(t, "receivables")
    rev_t = _get_item(t, "revenue")
    cor_t = _get_item(t, "cost_of_revenue")
    gp_t = _get_item(t, "gross_profit")
    if cor_t is None and gp_t is not None and rev_t is not None:
        cor_t = rev_t - gp_t
    elif gp_t is None and cor_t is not None and rev_t is not None:
        gp_t = rev_t - cor_t

    ca_t = _get_item(t, "current_assets")
    ppe_t = _get_item(t, "ppe_net")
    ta_t = _get_item(t, "total_assets")
    da_t = _get_item(t, "d_and_a")
    sga_t = _get_item(t, "sga")
    tl_t = _get_item(t, "total_liabilities")
    if tl_t is None and ta_t is not None:
        eq_t = _get_item(t, "equity")
        if eq_t is not None:
            tl_t = ta_t - eq_t

    ni_t = _get_item(t, "net_income")
    ocf_t = _get_item(t, "operating_cash_flow")

    rec_p = _get_item(p, "receivables")
    rev_p = _get_item(p, "revenue")
    cor_p = _get_item(p, "cost_of_revenue")
    gp_p = _get_item(p, "gross_profit")
    if cor_p is None and gp_p is not None and rev_p is not None:
        cor_p = rev_p - gp_p
    elif gp_p is None and cor_p is not None and rev_p is not None:
        gp_p = rev_p - cor_p

    ca_p = _get_item(p, "current_assets")
    ppe_p = _get_item(p, "ppe_net")
    ta_p = _get_item(p, "total_assets")
    da_p = _get_item(p, "d_and_a")
    sga_p = _get_item(p, "sga")
    tl_p = _get_item(p, "total_liabilities")
    if tl_p is None and ta_p is not None:
        eq_p = _get_item(p, "equity")
        if eq_p is not None:
            tl_p = ta_p - eq_p

    required = [
        rec_t, rev_t, cor_t, ca_t, ppe_t, ta_t, da_t, sga_t, tl_t, ni_t, ocf_t,
        rec_p, rev_p, cor_p, ca_p, ppe_p, ta_p, da_p, sga_p, tl_p,
    ]
    if any(v is None for v in required):
        return ScoreResult(
            name="beneish_m",
            value=None,
            label=None,
            components=empty_components,
            status="missing_input",
        )

    # Denominator validations
    try:
        if rev_t <= 0 or rev_p <= 0 or ta_t <= 0 or ta_p <= 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )

        # 1. DSRI
        dsri_num = rec_t / rev_t
        dsri_den = rec_p / rev_p
        if dsri_den == 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        dsri = dsri_num / dsri_den

        # 2. GMI
        gm_p = (rev_p - cor_p) / rev_p
        gm_t = (rev_t - cor_t) / rev_t
        if gm_t == 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        gmi = gm_p / gm_t

        # 3. AQI
        non_ca_ppe_t = 1.0 - (ca_t + ppe_t) / ta_t
        non_ca_ppe_p = 1.0 - (ca_p + ppe_p) / ta_p
        if non_ca_ppe_p == 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        aqi = non_ca_ppe_t / non_ca_ppe_p

        # 4. SGI
        sgi = rev_t / rev_p

        # 5. DEPI
        dep_base_p = ppe_p + da_p
        dep_base_t = ppe_t + da_t
        if dep_base_p <= 0 or dep_base_t <= 0 or da_t <= 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        dep_rate_p = da_p / dep_base_p
        dep_rate_t = da_t / dep_base_t
        if dep_rate_t == 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        depi = dep_rate_p / dep_rate_t

        # 6. SGAI
        sgai_t = sga_t / rev_t
        sgai_p = sga_p / rev_p
        if sgai_p == 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        sgai = sgai_t / sgai_p

        # 7. LVGI
        lvgi_t = tl_t / ta_t
        lvgi_p = tl_p / ta_p
        if lvgi_p == 0:
            return ScoreResult(
                name="beneish_m",
                value=None,
                label=None,
                components=empty_components,
                status="undefined",
            )
        lvgi = lvgi_t / lvgi_p

        # 8. TATA
        tata = (ni_t - ocf_t) / ta_t

        m = (
            -4.84
            + 0.920 * dsri
            + 0.528 * gmi
            + 0.404 * aqi
            + 0.892 * sgi
            + 0.115 * depi
            - 0.172 * sgai
            + 4.679 * tata
            - 0.327 * lvgi
        )
        val = round(m, 4)

        label = "possible_manipulator" if m > -1.78 else "non_manipulator"

        notes: list[str] = []
        if m > -1.78 and sgi > 1.20:
            notes.append(
                "High sales growth (SGI > 1.20) is a known false-positive driver "
                "of the Beneish M-Score; the model was fitted on 1982-1992 "
                "manipulators. Treat this as a screen, not a verdict."
            )

        extreme = [
            name
            for name, v in (("DSRI", dsri), ("GMI", gmi), ("AQI", aqi), ("SGI", sgi), ("DEPI", depi), ("SGAI", sgai))
            if v < 0.2 or v > 5
        ]
        if extreme:
            notes.append(
                f"Extreme component(s) {', '.join(extreme)} (outside 0.2-5x) can dominate the "
                "score, typically after a revenue collapse, merger or restructuring; read the "
                "result with caution."
            )

        components = {
            "DSRI": round(dsri, 4),
            "GMI": round(gmi, 4),
            "AQI": round(aqi, 4),
            "SGI": round(sgi, 4),
            "DEPI": round(depi, 4),
            "SGAI": round(sgai, 4),
            "LVGI": round(lvgi, 4),
            "TATA": round(tata, 4),
        }

        return ScoreResult(
            name="beneish_m",
            value=val,
            label=label,
            components=components,
            status="ok",
            notes=notes,
        )

    except ZeroDivisionError:
        return ScoreResult(
            name="beneish_m",
            value=None,
            label=None,
            components=empty_components,
            status="undefined",
        )


def compute_scores(
    facts: AnnualFacts | Mapping[int, Any], fy: int
) -> dict[str, ScoreResult]:
    """Compute the composite financial health and forensic distress scores.

    Parameters
    ----------
    facts: AnnualFacts | Mapping[int, Any]
        Aligned annual facts mapping fiscal_year -> dict of FactValue or numeric facts.
    fy: int
        Target fiscal year.

    Returns
    -------
    dict[str, ScoreResult]
        Mapping containing:
        - "altman_z2": Altman Z''-Score
        - "piotroski_f": Piotroski F-Score
        - "beneish_m": Beneish M-Score
        - "dechow_f": Dechow et al. (2011) F-score (misstatement risk)

    The market-based CHS failure probability needs prices and is added separately
    (see fin_analyzer.market.chs_service).
    """
    from fin_analyzer.analytics.dechow import dechow_f  # local import: dechow imports this module

    return {
        "altman_z2": altman_z2(facts, fy),
        "piotroski_f": piotroski_f(facts, fy),
        "beneish_m": beneish_m(facts, fy),
        "dechow_f": dechow_f(facts, fy),
    }
