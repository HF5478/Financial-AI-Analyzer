"""Rule-based forensic and financial distress red flags engine.

Per Section 5.1 and Task 13 of Financial AI Analyzer Design Document:
- RedFlag immutable dataclass with id, severity, title, description, evidence_ids.
- detect_flags executes §5.1 rule-based checks:
  1. receivables_outpace_revenue: Receivables YoY % > Revenue YoY % (with Receivables YoY > 0).
  2. inventory_outpace_revenue: Inventory YoY % > Revenue YoY % (with Inventory YoY > 0).
  3. ni_positive_ocf_negative: Net income > 0 and Operating cash flow < 0 in year fy.
  4. gross_margin_contraction: Consecutive declines in gross margin (GM_fy < GM_{fy-1} < GM_{fy-2}).
  5. interest_coverage_deteriorating: Interest coverage in year fy < 1.5 (high if < 1.0 else warning).
  6. altman_distress: Altman Z'' score < 1.10 (or label == "distress").
  7. beneish_manipulation: Beneish M score > -1.78 (or label == "possible_manipulator").
  8. liabilities_outpace_assets: Liabilities YoY % > Assets YoY % (with Liabilities YoY > 0).
  9. tone_gap: Item 7 (MD&A) net tone > 0.0 while revenue YoY % < 0 and gross margin YoY < 0.
     Skipped when Item 7 is unavailable (no words).
- Safeguards: Missing or undefined data prevents flags from triggering without crashing.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Literal

from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.analytics.scores import ScoreResult
from fin_analyzer.analytics.trends import yoy
from fin_analyzer.edgar.facts import AnnualFacts


@dataclass(frozen=True)
class RedFlag:
    """Immutable detected accounting or operational red flag indicator."""

    id: str
    severity: Literal["info", "warning", "high"]
    title: str
    description: str
    evidence_ids: list[str]

    def __post_init__(self) -> None:
        if not isinstance(self.evidence_ids, list):
            object.__setattr__(self, "evidence_ids", list(self.evidence_ids))

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary representation for API serialization."""
        return {
            "id": self.id,
            "severity": self.severity,
            "title": self.title,
            "description": self.description,
            "evidence_ids": list(self.evidence_ids),
        }


def _extract_fact(facts: AnnualFacts, fy: int, item: str) -> float | None:
    """Extract numeric fact value with derivation fallbacks."""
    if fy not in facts:
        return None
    year_data = facts[fy]
    if item not in year_data:
        # Fallback derivation for total_liabilities: total_assets - equity
        if item == "total_liabilities" and "total_assets" in year_data and "equity" in year_data:
            ta = _extract_fact(facts, fy, "total_assets")
            eq = _extract_fact(facts, fy, "equity")
            if ta is not None and eq is not None:
                return ta - eq
        return None

    fv = year_data[item]
    if fv is None:
        return None
    if hasattr(fv, "value"):
        val = fv.value
    elif isinstance(fv, (int, float)):
        val = fv
    elif isinstance(fv, dict) and "value" in fv:
        val = fv["value"]
    else:
        return None

    if val is None:
        return None
    try:
        fval = float(val)
        return None if math.isnan(fval) else fval
    except (ValueError, TypeError):
        return None


def _fact_yoy_pct(facts: AnnualFacts, fy: int, item: str) -> float | None:
    """Compute YoY percentage change for a fact item matching canonical ledger logic."""
    curr = _extract_fact(facts, fy, item)
    prev = _extract_fact(facts, fy - 1, item)
    if curr is None or prev is None:
        return None
    delta = yoy({fy - 1: prev, fy: curr}).get(fy, {})
    pct = delta.get("pct_change")
    if pct is None or math.isnan(pct):
        return None
    return float(pct)


def _extract_ratio(
    ratios: dict[int, dict[str, RatioValue]],
    facts: AnnualFacts,
    fy: int,
    ratio_id: str,
) -> float | None:
    """Extract ratio float value for fiscal year with fallback to facts derivation."""
    if fy in ratios and ratio_id in ratios[fy]:
        rv = ratios[fy][ratio_id]
        if rv is not None and getattr(rv, "status", None) == "ok":
            v = getattr(rv, "value", None)
            if v is not None:
                try:
                    fv = float(v)
                    if not math.isnan(fv):
                        return fv
                except (ValueError, TypeError):
                    pass

    # Derivation fallback from facts if ratio not precomputed
    if ratio_id == "gross_margin":
        gp = _extract_fact(facts, fy, "gross_profit")
        rev = _extract_fact(facts, fy, "revenue")
        if gp is not None and rev is not None and rev > 0:
            return (gp / rev) * 100.0
    elif ratio_id == "interest_coverage":
        ebit = _extract_fact(facts, fy, "operating_income")
        ie = _extract_fact(facts, fy, "interest_expense")
        if ebit is not None and ie is not None and ie > 0:
            return ebit / ie

    return None


def _extract_score(
    scores: dict[str, ScoreResult],
    score_name: str,
) -> tuple[float | None, str | None]:
    """Extract score value and label if score status is ok."""
    if score_name in scores:
        sr = scores[score_name]
        if sr is not None and getattr(sr, "status", None) == "ok":
            val = getattr(sr, "value", None)
            lbl = getattr(sr, "label", None)
            if val is not None:
                try:
                    fval = float(val)
                    if not math.isnan(fval):
                        return fval, str(lbl) if lbl else None
                except (ValueError, TypeError):
                    pass
    return None, None


def detect_flags(
    facts: AnnualFacts,
    ratios: dict[int, dict[str, RatioValue]],
    scores: dict[str, ScoreResult],
    fy: int,
    tone: Any | None = None,
) -> list[RedFlag]:
    """Detect rule-based forensic red flags and risk signals for fiscal year fy.

    Parameters
    ----------
    facts : AnnualFacts
        Historical aligned XBRL annual facts.
    ratios : dict[int, dict[str, RatioValue]]
        Historical computed financial ratios by year.
    scores : dict[str, ScoreResult]
        Calculated composite health scores for fiscal year fy.
    fy : int
        Target fiscal year.
    tone : Any | None, default None
        Optional Loughran-McDonald sentiment tone results (Task 18).

    Returns
    -------
    list[RedFlag]
        List of triggered red flags with severity, description, and canonical evidence IDs.
    """
    flags: list[RedFlag] = []

    # -------------------------------------------------------------------------
    # 1. Receivables outpace revenue
    # Trigger: Receivables YoY % > Revenue YoY % (with Receivables YoY > 0)
    # -------------------------------------------------------------------------
    rec_yoy = _fact_yoy_pct(facts, fy, "receivables")
    rev_yoy = _fact_yoy_pct(facts, fy, "revenue")
    if rec_yoy is not None and rev_yoy is not None:
        if rec_yoy > 0 and rec_yoy > rev_yoy:
            flags.append(
                RedFlag(
                    id="receivables_outpace_revenue",
                    severity="warning",
                    title="Receivables Outpacing Revenue Growth",
                    description=(
                        f"Accounts receivable grew by {rec_yoy:.1f}% YoY in FY{fy}, "
                        f"outpacing revenue growth of {rev_yoy:.1f}%. "
                        "This may indicate aggressive revenue recognition, extended customer payment terms, or collection difficulties."
                    ),
                    evidence_ids=[
                        f"receivables.yoy_pct.FY{fy}",
                        f"revenue.yoy_pct.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 2. Inventory outpace revenue
    # Trigger: Inventory YoY % > Revenue YoY % (with Inventory YoY > 0)
    # -------------------------------------------------------------------------
    inv_yoy = _fact_yoy_pct(facts, fy, "inventory")
    if inv_yoy is not None and rev_yoy is not None:
        if inv_yoy > 0 and inv_yoy > rev_yoy:
            flags.append(
                RedFlag(
                    id="inventory_outpace_revenue",
                    severity="warning",
                    title="Inventory Outpacing Revenue Growth",
                    description=(
                        f"Inventory grew by {inv_yoy:.1f}% YoY in FY{fy}, "
                        f"outpacing revenue growth of {rev_yoy:.1f}%. "
                        "This may point to unsold stock buildup, slowing customer demand, or potential write-down risk."
                    ),
                    evidence_ids=[
                        f"inventory.yoy_pct.FY{fy}",
                        f"revenue.yoy_pct.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 3. Positive Net Income with Negative Operating Cash Flow
    # Trigger: Net income > 0 and Operating cash flow < 0 in year fy
    # -------------------------------------------------------------------------
    ni_val = _extract_fact(facts, fy, "net_income")
    ocf_val = _extract_fact(facts, fy, "operating_cash_flow")
    if ni_val is not None and ocf_val is not None:
        if ni_val > 0 and ocf_val < 0:
            flags.append(
                RedFlag(
                    id="ni_positive_ocf_negative",
                    severity="high",
                    title="Positive Net Income with Negative Operating Cash Flow",
                    description=(
                        f"Net income is positive at ${ni_val:,.0f} in FY{fy}, "
                        f"while operating cash flow is negative at ${ocf_val:,.0f}. "
                        "Divergence between accrual profit and operational cash generation signals high earnings quality risk or working capital drain."
                    ),
                    evidence_ids=[
                        f"net_income.FY{fy}",
                        f"operating_cash_flow.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 4. Gross margin contraction
    # Trigger: Consecutive declines in gross margin (GM_fy < GM_{fy-1} < GM_{fy-2})
    # -------------------------------------------------------------------------
    gm_fy = _extract_ratio(ratios, facts, fy, "gross_margin")
    gm_prev1 = _extract_ratio(ratios, facts, fy - 1, "gross_margin")
    gm_prev2 = _extract_ratio(ratios, facts, fy - 2, "gross_margin")
    if gm_fy is not None and gm_prev1 is not None and gm_prev2 is not None:
        if gm_fy < gm_prev1 < gm_prev2:
            flags.append(
                RedFlag(
                    id="gross_margin_contraction",
                    severity="warning",
                    title="Consecutive Gross Margin Contraction",
                    description=(
                        f"Gross margin contracted for two consecutive years: "
                        f"{gm_prev2:.1f}% in FY{fy-2} to {gm_prev1:.1f}% in FY{fy-1} to {gm_fy:.1f}% in FY{fy}. "
                        "Persistent margin erosion suggests pricing pressure, rising input costs, or weakening competitive positioning."
                    ),
                    evidence_ids=[
                        f"gross_margin.FY{fy}",
                        f"gross_margin.FY{fy-1}",
                        f"gross_margin.FY{fy-2}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 5. Interest coverage deteriorating
    # Trigger: Interest coverage in year fy is < 1.5 (high if < 1.0 else warning)
    # -------------------------------------------------------------------------
    ic_val = _extract_ratio(ratios, facts, fy, "interest_coverage")
    if ic_val is not None:
        if ic_val < 1.5:
            severity: Literal["high", "warning"] = "high" if ic_val < 1.0 else "warning"
            flags.append(
                RedFlag(
                    id="interest_coverage_deteriorating",
                    severity=severity,
                    title="Deteriorating Interest Coverage",
                    description=(
                        f"Interest coverage in FY{fy} is {ic_val:.2f}x, which is below the safe threshold of 1.5x"
                        + (" (operating earnings fail to cover interest obligations)." if ic_val < 1.0 else ".")
                    ),
                    evidence_ids=[
                        f"interest_coverage.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 6. Altman distress
    # Trigger: Altman Z'' score < 1.10 (or label == "distress")
    # -------------------------------------------------------------------------
    z_val, z_lbl = _extract_score(scores, "altman_z2")
    if z_val is not None:
        # "not_meaningful" (negative book equity) is never flagged as distress.
        if z_lbl != "not_meaningful" and (z_val < 1.10 or z_lbl == "distress"):
            flags.append(
                RedFlag(
                    id="altman_distress",
                    severity="high",
                    title="Altman Z''-Score in Distress Zone",
                    description=(
                        f"Altman Z''-Score of {z_val:.2f} in FY{fy} is in the distress zone (< 1.10), "
                        "indicating significantly elevated risk of financial distress or insolvency."
                    ),
                    evidence_ids=[
                        f"altman_z2.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 7. Beneish manipulation
    # Trigger: Beneish M score > -1.78 (or label == "possible_manipulator")
    # -------------------------------------------------------------------------
    m_val, m_lbl = _extract_score(scores, "beneish_m")
    if m_val is not None:
        if m_val > -1.78 or m_lbl == "possible_manipulator":
            m_desc = (
                f"Beneish M-Score of {m_val:.2f} in FY{fy} is above the −1.78 threshold, "
                "indicating accounting distortions consistent with possible financial statement manipulation. "
                "This is a screen, not a verdict."
            )
            m_sgi = getattr(scores.get("beneish_m"), "components", {}).get("SGI")
            if m_sgi is not None and m_sgi > 1.20:
                m_desc += (
                    " High sales growth (SGI > 1.20) is a known false-positive driver "
                    "(the model was fitted on 1982-1992 manipulators)."
                )
            flags.append(
                RedFlag(
                    id="beneish_manipulation",
                    severity="high",
                    title="Beneish M-Score Indicates Possible Manipulation",
                    description=m_desc,
                    evidence_ids=[
                        f"beneish_m.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 8. Liabilities outpace assets
    # Trigger: Total liabilities YoY % > Total assets YoY % (with Liabilities YoY > 0)
    # -------------------------------------------------------------------------
    tl_yoy = _fact_yoy_pct(facts, fy, "total_liabilities")
    ta_yoy = _fact_yoy_pct(facts, fy, "total_assets")
    if tl_yoy is not None and ta_yoy is not None:
        if tl_yoy > 0 and tl_yoy > ta_yoy:
            flags.append(
                RedFlag(
                    id="liabilities_outpace_assets",
                    severity="warning",
                    title="Liabilities Outpacing Asset Growth",
                    description=(
                        f"Total liabilities grew by {tl_yoy:.1f}% YoY in FY{fy}, "
                        f"outpacing total asset growth of {ta_yoy:.1f}%. "
                        "This indicates increasing financial leverage and balance sheet risk."
                    ),
                    evidence_ids=[
                        f"total_liabilities.yoy_pct.FY{fy}",
                        f"total_assets.yoy_pct.FY{fy}",
                    ],
                )
            )

    # -------------------------------------------------------------------------
    # 9. Tone gap (Management tone divergence)
    # Trigger: Item 7 (MD&A) tone is available (words > 0), net_tone > 0.0,
    #          revenue YoY % < 0, gross margin YoY < 0.
    # The tone argument must be the Item 7 ToneResult only; Item 1A is never used here.
    # -------------------------------------------------------------------------
    words_val = getattr(tone, "words", None) if tone is not None else None
    if tone is not None and words_val is None and isinstance(tone, dict):
        words_val = tone.get("words")
    if tone is not None and words_val != 0:
        net_tone_val = getattr(tone, "net_tone", None)
        if net_tone_val is None and isinstance(tone, dict):
            net_tone_val = tone.get("net_tone")
        if net_tone_val is not None:
            try:
                f_net_tone = float(net_tone_val)
                if not math.isnan(f_net_tone) and f_net_tone > 0.0:
                    rev_yoy = _fact_yoy_pct(facts, fy, "revenue")
                    gm_fy = _extract_ratio(ratios, facts, fy, "gross_margin")
                    gm_prev = _extract_ratio(ratios, facts, fy - 1, "gross_margin")
                    if (
                        rev_yoy is not None
                        and rev_yoy < 0.0
                        and gm_fy is not None
                        and gm_prev is not None
                        and gm_fy < gm_prev
                    ):
                        flags.append(
                            RedFlag(
                                id="tone_gap",
                                severity="warning",
                                title="Divergent Management Tone (Tone Gap)",
                                description=(
                                    f"Management tone is net positive ({f_net_tone:+.2f}) despite deteriorating operating fundamentals: "
                                    f"revenue declined by {abs(rev_yoy):.1f}% YoY and gross margin contracted from {gm_prev:.1f}% to {gm_fy:.1f}% in FY{fy}. "
                                    "Divergence between narrative tone and financial realities indicates narrative distortion or optimism bias."
                                ),
                                evidence_ids=[
                                    f"net_tone.FY{fy}",
                                    f"revenue.yoy_pct.FY{fy}",
                                ],
                            )
                        )
            except (ValueError, TypeError):
                pass

    return flags
