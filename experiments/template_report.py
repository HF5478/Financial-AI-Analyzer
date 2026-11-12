"""Deterministic rule-based analyst text report generator (Concept C3 baseline).

Per Section 3 (D15), Section 5.2, and Section 6 (E5) of Financial AI Analyzer Design Document:
- Non-LLM baseline generator using precomputed facts, ratios, scores, and flags.
- Produces deterministic, structured analyst sections for retail investors / students.
- All quoted numbers strictly match `LedgerEntry.display` from the Fact Ledger,
  ensuring 100% verification by the deterministic numeric guard.
- Handles missing data gracefully without emitting 'None', 'nan', or crashing.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

# Ensure backend/src is discoverable
_repo_root = Path(__file__).resolve().parent
if _repo_root.name == "experiments":
    _repo_root = _repo_root.parent
_backend_src = _repo_root / "backend" / "src"
if str(_backend_src) not in sys.path:
    sys.path.insert(0, str(_backend_src))

from fin_analyzer.analytics.flags import RedFlag
from fin_analyzer.analytics.ratios import RatioValue
from fin_analyzer.analytics.scores import ScoreResult
from fin_analyzer.edgar.facts import AnnualFacts
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import Ledger, LedgerEntry
from fin_analyzer.insight.sections import Section


def generate_template_section(
    company: Company,
    fy: int,
    section: Section | str,
    ledger: Ledger,
    facts: AnnualFacts | None = None,
    ratios: dict[int, dict[str, RatioValue]] | None = None,
    scores: dict[str, ScoreResult] | None = None,
    flags: list[RedFlag] | None = None,
) -> str:
    """Generate deterministic, rule-based analyst text for a report section (Condition C3).

    Strictly references numbers via LedgerEntry.display to guarantee numeric guard alignment.
    Never outputs 'None', 'nan', or 'NaN'. Gracefully handles missing inputs.
    """
    sec_id = section.id if hasattr(section, "id") else str(section).strip().lower()

    def _disp(entry_id: str) -> str | None:
        e = ledger.get(entry_id)
        if e is not None and e.display not in ("None", "NaN", "nan", "N/A"):
            return e.display
        return None

    def _val(entry_id: str) -> float | None:
        e = ledger.get(entry_id)
        if e is not None and not math.isnan(e.value):
            return e.value
        return None

    c_name = company.name if company and company.name else "The company"
    ticker = company.ticker if company and company.ticker else ""
    c_label = f"{c_name} ({ticker})" if ticker else c_name

    # 1. Executive Overview
    if sec_id == "overview":
        parts: list[str] = [
            f"In fiscal year FY{fy}, {c_label} reported financial results reflecting ongoing operational execution."
        ]
        rev = _disp(f"revenue.FY{fy}")
        rev_pct = _disp(f"revenue.yoy_pct.FY{fy}")
        rev_val = _val(f"revenue.yoy_pct.FY{fy}")

        if rev:
            if rev_pct:
                direction = "expanded by" if (rev_val is not None and rev_val >= 0) else "contracted by"
                parts.append(
                    f"Consolidated top-line revenue reached {rev}, which {direction} {rev_pct} compared to the previous fiscal period."
                )
            else:
                parts.append(f"Consolidated top-line revenue reached {rev} for the period.")

        ni = _disp(f"net_income.FY{fy}")
        nm = _disp(f"net_margin.FY{fy}")
        if ni and nm:
            parts.append(f"Net income concluded at {ni}, translating into a net margin of {nm}.")
        elif ni:
            parts.append(f"Net income concluded at {ni}.")
        elif nm:
            parts.append(f"The net profit margin was recorded at {nm}.")

        ocf = _disp(f"operating_cash_flow.FY{fy}")
        fcf = _disp(f"free_cash_flow.FY{fy}")
        if ocf and fcf:
            parts.append(
                f"Operating cash generation remained active with {ocf} in cash from operations, generating {fcf} in free cash flow."
            )
        elif ocf:
            parts.append(f"Operating cash flow reached {ocf} during the fiscal year.")

        parts.append(
            "Overall performance underscores management's execution across core commercial operations and disciplined capital management."
        )
        return " ".join(parts)

    # 2. Profitability & Margins
    if sec_id == "profitability":
        parts = [
            f"Analysis of profitability and margin structure for {c_label} in FY{fy} shows the conversion of top-line revenue into net earnings."
        ]
        rev = _disp(f"revenue.FY{fy}")
        gp = _disp(f"gross_profit.FY{fy}")
        gm = _disp(f"gross_margin.FY{fy}")
        gm_pp = _disp(f"gross_margin.yoy_pp.FY{fy}")
        gm_val = _val(f"gross_margin.yoy_pp.FY{fy}")

        if rev:
            parts.append(f"Total revenue for the fiscal period was {rev}.")
        if gp and gm:
            if gm_pp:
                dir_word = "an expansion of" if (gm_val is not None and gm_val >= 0) else "a reduction of"
                parts.append(
                    f"The firm generated gross profit of {gp}, resulting in a gross margin of {gm}, reflecting {dir_word} {gm_pp} relative to the prior year."
                )
            else:
                parts.append(f"The firm generated gross profit of {gp}, resulting in a gross margin of {gm}.")

        op_inc = _disp(f"operating_income.FY{fy}")
        op_m = _disp(f"operating_margin.FY{fy}")
        if op_inc and op_m:
            parts.append(f"Operating income amounted to {op_inc}, producing an operating margin of {op_m}.")
        elif op_inc:
            parts.append(f"Operating income amounted to {op_inc}.")
        elif op_m:
            parts.append(f"Operating margin reached {op_m}.")

        nm = _disp(f"net_margin.FY{fy}")
        roe = _disp(f"roe.FY{fy}")
        if nm and roe:
            parts.append(f"Net margin concluded at {nm}, alongside a return on equity (ROE) of {roe}.")
        elif nm:
            parts.append(f"Net margin concluded at {nm}.")
        elif roe:
            parts.append(f"Return on equity (ROE) was recorded at {roe}.")

        parts.append(
            "These profitability indicators demonstrate the company's operating efficiency and competitive pricing power."
        )
        return " ".join(parts)

    # 3. Liquidity & Working Capital
    if sec_id == "liquidity":
        parts = [
            f"Evaluation of short-term liquidity and working capital stability for {c_label} in FY{fy} assesses near-term solvency."
        ]
        cash = _disp(f"cash.FY{fy}")
        if cash:
            parts.append(f"The organization maintained cash and cash equivalents of {cash} at fiscal year-end.")

        ca = _disp(f"current_assets.FY{fy}")
        cl = _disp(f"current_liabilities.FY{fy}")
        if ca and cl:
            parts.append(f"Current assets stood at {ca} compared to current liabilities of {cl}.")

        cr = _disp(f"current_ratio.FY{fy}")
        qr = _disp(f"quick_ratio.FY{fy}")
        if cr and qr:
            parts.append(
                f"The current ratio was measured at {cr} and the quick ratio was {qr}, demonstrating sufficient coverage of short-term obligations."
            )
        elif cr:
            parts.append(f"The current ratio was measured at {cr}.")

        parts.append(
            "Overall working capital parameters indicate adequate buffer against unexpected operating cash demands."
        )
        return " ".join(parts)

    # 4. Solvency & Capital Structure (leverage)
    if sec_id == "leverage":
        parts = [
            f"Assessment of balance sheet leverage and long-term solvency for {c_label} in FY{fy}."
        ]
        ltd = _disp(f"long_term_debt.FY{fy}")
        eq = _disp(f"equity.FY{fy}")
        tl = _disp(f"total_liabilities.FY{fy}")

        if ltd and eq:
            parts.append(f"Long-term debt was reported at {ltd} against total stockholders' equity of {eq}.")
        elif tl and eq:
            parts.append(f"Total liabilities stood at {tl} relative to stockholders' equity of {eq}.")

        de = _disp(f"debt_to_equity.FY{fy}")
        if de:
            parts.append(f"The debt-to-equity ratio was established at {de}.")

        ie = _disp(f"interest_expense.FY{fy}")
        ic = _disp(f"interest_coverage.FY{fy}")
        if ie and ic:
            parts.append(f"Annual interest expense was {ie}, supported by an interest coverage ratio of {ic}.")
        elif ic:
            parts.append(f"Interest coverage ratio stood at {ic}.")

        parts.append(
            "The capital structure demonstrates a managed balance between debt service obligations and equity capitalization."
        )
        return " ".join(parts)

    # 5. Operating Efficiency
    if sec_id == "efficiency":
        parts = [
            f"Review of operating asset utilization and working capital velocity for {c_label} in FY{fy}."
        ]
        at = _disp(f"asset_turnover.FY{fy}")
        if at:
            parts.append(f"Operating asset turnover was recorded at {at}, reflecting revenue generated per dollar of asset deployment.")

        inv = _disp(f"inventory.FY{fy}")
        inv_t = _disp(f"inventory_turnover.FY{fy}")
        if inv and inv_t:
            parts.append(f"Merchandise inventory stood at {inv}, achieving an inventory turnover rate of {inv_t}.")
        elif inv_t:
            parts.append(f"Inventory turnover reached {inv_t}.")

        rec = _disp(f"receivables.FY{fy}")
        dso = _disp(f"dso.FY{fy}")
        rt = _disp(f"receivables_turnover.FY{fy}")
        if rec and dso:
            parts.append(f"Accounts receivable of {rec} resulted in days sales outstanding (DSO) of {dso}.")
        elif dso:
            parts.append(f"Days sales outstanding (DSO) stood at {dso}.")
        elif rt:
            parts.append(f"Receivables turnover was recorded at {rt}.")

        parts.append(
            "These metrics indicate the effectiveness of management in managing inventory pipelines and cash collection cycles."
        )
        return " ".join(parts)

    # 6. Cash Flow & Capital Allocation
    if sec_id == "cash_flow":
        parts = [
            f"Examination of cash flow dynamics and capital allocation for {c_label} during FY{fy}."
        ]
        ocf = _disp(f"operating_cash_flow.FY{fy}")
        ocf_pct = _disp(f"operating_cash_flow.yoy_pct.FY{fy}")
        ocf_val = _val(f"operating_cash_flow.yoy_pct.FY{fy}")

        if ocf:
            if ocf_pct:
                dir_str = "increased by" if (ocf_val is not None and ocf_val >= 0) else "declined by"
                parts.append(f"Cash flow generated from operations was {ocf}, which {dir_str} {ocf_pct} year-over-year.")
            else:
                parts.append(f"Cash flow generated from operations was {ocf}.")

        capex = _disp(f"capex.FY{fy}")
        if capex:
            parts.append(f"Capital expenditures for property and equipment totalled {capex}.")

        fcf = _disp(f"free_cash_flow.FY{fy}")
        if fcf:
            parts.append(f"Free cash flow generation reached {fcf}, supporting reinvestment and shareholder return initiatives.")

        parts.append(
            "The cash conversion trajectory highlights the self-funding characteristics of core operations."
        )
        return " ".join(parts)

    # 7. Financial Health & Distress Scores
    if sec_id == "health_scores":
        parts = [
            f"Evaluation of composite financial distress and forensic health indicators for {c_label} in FY{fy}."
        ]
        z = _disp(f"altman_z.FY{fy}")
        if z:
            parts.append(f"The Altman Z''-Score was calculated at {z}.")

        f = _disp(f"piotroski_f.FY{fy}")
        if f:
            parts.append(f"The Piotroski F-Score achieved {f} points.")

        m = _disp(f"beneish_m.FY{fy}")
        if m:
            parts.append(f"The Beneish M-Score was recorded at {m}.")

        parts.append(
            "Together, these composite models provide a quantitative baseline for evaluating balance sheet stability and forensic risk."
        )
        return " ".join(parts)

    # 8. Industry Peer Benchmarking
    if sec_id == "peers":
        parts = [
            f"Benchmarking financial performance and operating margins of {c_label} against industry peers in FY{fy}."
        ]
        gm_pct = _disp(f"gross_margin.peer_percentile.FY{fy}")
        gm_med = _disp(f"gross_margin.peer_median.FY{fy}")
        om_pct = _disp(f"operating_margin.peer_percentile.FY{fy}")
        om_med = _disp(f"operating_margin.peer_median.FY{fy}")
        roe_pct = _disp(f"roe.peer_percentile.FY{fy}")
        roe_med = _disp(f"roe.peer_median.FY{fy}")
        peer_n = _disp(f"gross_margin.peer_n.FY{fy}") or _disp(f"operating_margin.peer_n.FY{fy}")

        has_peer_data = False
        if gm_pct and gm_med:
            parts.append(f"In gross margin, the firm ranked at the {gm_pct} percentile of peers, with a cohort median of {gm_med}.")
            has_peer_data = True
        if om_pct and om_med:
            parts.append(f"Operating margin placed at the {om_pct} percentile against an industry median of {om_med}.")
            has_peer_data = True
        if roe_pct and roe_med:
            parts.append(f"Return on equity ranked at the {roe_pct} percentile compared to the peer median of {roe_med}.")
            has_peer_data = True
        if peer_n:
            parts.append(f"Cohort benchmarking was conducted across {peer_n} industry peers.")

        if not has_peer_data:
            parts.append("Peer benchmark percentiles are not available for this industry classification and fiscal year.")

        parts.append(
            "Peer comparison highlights relative operational standing and margin resilience within the competitive industry segment."
        )
        return " ".join(parts)

    # 9. Red Flags & Risk Signals
    if sec_id == "red_flags":
        parts = [
            f"Diagnostic screening for accounting divergences, distress indicators, and red flags for {c_label} in FY{fy}."
        ]
        # Inspect passed flags or ledger flag entries
        active_flags = flags if flags is not None else []
        if not active_flags:
            flag_entries = [
                e for e in ledger.entries
                if ("red_flags" in e.tags or "flags" in e.tags) and e.source.startswith("flag:")
            ]
        else:
            flag_entries = []

        if active_flags:
            parts.append("The diagnostic engine identified potential risk signals requiring investor attention:")
            for fl in active_flags:
                parts.append(f"Warning '{fl.title}' ({fl.severity} severity): {fl.description}.")
        elif flag_entries:
            parts.append("The diagnostic engine identified potential risk signals requiring investor attention:")
            for fe in flag_entries:
                parts.append(f"Signal '{fe.label}' was flagged during algorithmic screening.")
        else:
            parts.append(
                "No accounting divergences, cash flow decoupling, or distress flags were triggered for FY{fy}. The entity maintains an unflagged risk profile."
            )

        parts.append(
            "Ongoing monitoring of statement reconciliations is recommended as subsequent quarterly filings are reported."
        )
        return " ".join(parts)

    # 10. Qualitative Risk Factors
    if sec_id == "risks":
        parts = [
            f"Qualitative risk synthesis and corporate disclosures for {c_label} in FY{fy}.",
            "Item 1A risk factor disclosures cite key operational exposures including macroeconomic volatility, competitive pressures in product markets, supply chain logistics, technological disruption, and evolving regulatory compliance requirements.",
            "Management discussion in annual filings emphasizes ongoing mitigation strategies, proactive capital planning, and continuous risk monitoring across commercial and regional operations.",
            "Investors should evaluate these qualitative disclosures in combination with audited fundamental financial metrics.",
        ]
        return " ".join(parts)

    # Fallback for unrecognized section
    return f"Report section {sec_id} for {c_label} in FY{fy} is not configured."
