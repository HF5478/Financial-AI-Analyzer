"""Financial ratios engine for Financial AI Analyzer.

Per Section 5.1 of Financial AI Analyzer Design Document:
- Computes deterministic financial ratios from annual XBRL facts.
- Explicit status handling: 'ok', 'missing_input' (never silent zeros), 'undefined' (div-by-zero).
- Preserves input provenance in each RatioValue.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping

from fin_analyzer.edgar.facts import AnnualFacts, FactValue


@dataclass(frozen=True)
class RatioValue:
    """Immutable calculated ratio value with status and input provenance."""

    value: float | None
    unit: Literal["pct", "x", "USD", "days"]
    status: Literal["ok", "missing_input", "undefined"]
    inputs: dict[str, float]


@dataclass(frozen=True)
class RatioDef:
    """Metadata definition of a financial ratio."""

    id: str
    label: str
    category: str
    unit: Literal["pct", "x", "USD", "days"]
    inputs: list[str]
    description: str


RATIO_ALIASES: dict[str, str] = {
    "debt_ratio": "liabilities_to_assets",
    "total_debt_to_assets": "liabilities_to_assets",
    "liabilities_to_assets_ratio": "liabilities_to_assets",
}


class RatioDefsDict(dict[str, RatioDef]):
    """Dictionary of ratio definitions supporting ratio alias lookups."""

    def __getitem__(self, key: str) -> RatioDef:
        if super().__contains__(key):
            return super().__getitem__(key)
        if key in RATIO_ALIASES:
            return super().__getitem__(RATIO_ALIASES[key])
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        if super().__contains__(key):
            return super().get(key, default)
        if key in RATIO_ALIASES:
            return super().get(RATIO_ALIASES[key], default)
        return default

    def __contains__(self, key: object) -> bool:
        if super().__contains__(key):
            return True
        if isinstance(key, str) and key in RATIO_ALIASES:
            return super().__contains__(RATIO_ALIASES[key])
        return False


class RatioDict(dict[str, RatioValue]):
    """Dictionary of computed ratio values supporting ratio alias lookups."""

    def __getitem__(self, key: str) -> RatioValue:
        if super().__contains__(key):
            return super().__getitem__(key)
        if key in RATIO_ALIASES:
            return super().__getitem__(RATIO_ALIASES[key])
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        if super().__contains__(key):
            return super().get(key, default)
        if key in RATIO_ALIASES:
            return super().get(RATIO_ALIASES[key], default)
        return default

    def __contains__(self, key: object) -> bool:
        if super().__contains__(key):
            return True
        if isinstance(key, str) and key in RATIO_ALIASES:
            return super().__contains__(RATIO_ALIASES[key])
        return False


_RAW_RATIO_DEFS: list[RatioDef] = [
    RatioDef(
        id="gross_margin",
        label="Gross margin",
        category="profitability",
        unit="pct",
        inputs=["gross_profit", "revenue"],
        description="Gross profit divided by revenue as a percentage.",
    ),
    RatioDef(
        id="operating_margin",
        label="Operating margin",
        category="profitability",
        unit="pct",
        inputs=["operating_income", "revenue"],
        description="Operating income divided by revenue as a percentage.",
    ),
    RatioDef(
        id="net_margin",
        label="Net margin",
        category="profitability",
        unit="pct",
        inputs=["net_income", "revenue"],
        description="Net income divided by revenue as a percentage.",
    ),
    RatioDef(
        id="roa",
        label="Return on assets",
        category="profitability",
        unit="pct",
        inputs=["net_income", "total_assets"],
        description="Net income divided by total assets as a percentage.",
    ),
    RatioDef(
        id="roe",
        label="Return on equity",
        category="profitability",
        unit="pct",
        inputs=["net_income", "equity"],
        description="Net income divided by shareholders' equity as a percentage.",
    ),
    RatioDef(
        id="current_ratio",
        label="Current ratio",
        category="liquidity",
        unit="x",
        inputs=["current_assets", "current_liabilities"],
        description="Current assets divided by current liabilities.",
    ),
    RatioDef(
        id="quick_ratio",
        label="Quick ratio",
        category="liquidity",
        unit="x",
        inputs=["cash", "receivables", "current_liabilities"],
        description="Liquid assets (cash + receivables or current assets - inventory) divided by current liabilities.",
    ),
    RatioDef(
        id="cash_ratio",
        label="Cash ratio",
        category="liquidity",
        unit="x",
        inputs=["cash", "current_liabilities"],
        description="Cash and cash equivalents divided by current liabilities.",
    ),
    RatioDef(
        id="debt_to_equity",
        label="Debt to equity",
        category="leverage",
        unit="x",
        inputs=["long_term_debt", "equity"],
        description="Long-term debt divided by shareholders' equity.",
    ),
    RatioDef(
        id="liabilities_to_assets",
        label="Liabilities to assets",
        category="leverage",
        unit="pct",
        inputs=["total_liabilities", "total_assets"],
        description="Total liabilities divided by total assets as a percentage.",
    ),
    RatioDef(
        id="interest_coverage",
        label="Interest coverage",
        category="leverage",
        unit="x",
        inputs=["operating_income", "interest_expense"],
        description="Operating income divided by interest expense.",
    ),
    RatioDef(
        id="asset_turnover",
        label="Asset turnover",
        category="efficiency",
        unit="x",
        inputs=["revenue", "total_assets"],
        description="Revenue divided by total assets.",
    ),
    RatioDef(
        id="inventory_turnover",
        label="Inventory turnover",
        category="efficiency",
        unit="x",
        inputs=["cost_of_revenue", "inventory"],
        description="Cost of revenue divided by inventory.",
    ),
    RatioDef(
        id="receivables_turnover",
        label="Receivables turnover",
        category="efficiency",
        unit="x",
        inputs=["revenue", "receivables"],
        description="Revenue divided by receivables.",
    ),
    RatioDef(
        id="dso",
        label="Days sales outstanding",
        category="efficiency",
        unit="days",
        inputs=["receivables", "revenue"],
        description="Days sales outstanding (receivables / revenue * 365).",
    ),
    RatioDef(
        id="operating_cash_flow_margin",
        label="Operating cash flow margin",
        category="cash_flow",
        unit="pct",
        inputs=["operating_cash_flow", "revenue"],
        description="Operating cash flow divided by revenue as a percentage.",
    ),
    RatioDef(
        id="free_cash_flow",
        label="Free cash flow",
        category="cash_flow",
        unit="USD",
        inputs=["operating_cash_flow", "capex"],
        description="Operating cash flow minus capital expenditures.",
    ),
    RatioDef(
        id="fcf_margin",
        label="FCF margin",
        category="cash_flow",
        unit="pct",
        inputs=["free_cash_flow", "revenue"],
        description="Free cash flow divided by revenue as a percentage.",
    ),
    RatioDef(
        id="cash_conversion",
        label="Cash conversion",
        category="cash_flow",
        unit="x",
        inputs=["operating_cash_flow", "net_income"],
        description="Operating cash flow divided by net income.",
    ),
    RatioDef(
        id="revenue_growth",
        label="Revenue growth",
        category="growth",
        unit="pct",
        inputs=["revenue"],
        description="Year-over-year revenue growth as a percentage.",
    ),
    RatioDef(
        id="net_income_growth",
        label="Net income growth",
        category="growth",
        unit="pct",
        inputs=["net_income"],
        description="Year-over-year net income growth as a percentage.",
    ),
]

RATIO_DEFS: dict[str, RatioDef] = RatioDefsDict({r.id: r for r in _RAW_RATIO_DEFS})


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


def _compute_division(
    num_val: float | None,
    num_name: str,
    den_val: float | None,
    den_name: str,
    unit: Literal["pct", "x", "USD", "days"],
    multiplier: float = 1.0,
) -> RatioValue:
    """Generic ratio calculator with status and zero-division protection."""
    inputs: dict[str, float] = {}
    if num_val is not None:
        inputs[num_name] = num_val
    if den_val is not None:
        inputs[den_name] = den_val

    if num_val is None or den_val is None:
        return RatioValue(value=None, unit=unit, status="missing_input", inputs=inputs)

    if abs(den_val) < 1e-12:
        return RatioValue(value=None, unit=unit, status="undefined", inputs=inputs)

    val = float((num_val / den_val) * multiplier)
    return RatioValue(value=val, unit=unit, status="ok", inputs=inputs)


def compute_ratios(facts: AnnualFacts | Mapping[int, Any]) -> dict[int, dict[str, RatioValue]]:
    """Compute financial ratios for all available fiscal years in facts.

    Parameters
    ----------
    facts: AnnualFacts | Mapping[int, Any]
        Aligned annual facts mapping fiscal_year -> dict of FactValue or numeric facts.

    Returns
    -------
    dict[int, dict[str, RatioValue]]
        Mapping of fiscal_year -> dict of ratio_id -> RatioValue.
    """
    results: dict[int, dict[str, RatioValue]] = {}
    years = sorted(facts.keys())

    for fy in years:
        fy_facts = facts.get(fy, {})
        ratios_for_year: dict[str, RatioValue] = RatioDict()

        # Extract all potential canonical items
        rev = _extract_val(fy_facts.get("revenue"))
        cor = _extract_val(fy_facts.get("cost_of_revenue"))
        gp = _extract_val(fy_facts.get("gross_profit"))
        op = _extract_val(fy_facts.get("operating_income"))
        ni = _extract_val(fy_facts.get("net_income"))
        ie = _extract_val(fy_facts.get("interest_expense"))
        ta = _extract_val(fy_facts.get("total_assets"))
        ca = _extract_val(fy_facts.get("current_assets"))
        cl = _extract_val(fy_facts.get("current_liabilities"))
        tl = _extract_val(fy_facts.get("total_liabilities"))
        eq = _extract_val(fy_facts.get("equity"))
        cash = _extract_val(fy_facts.get("cash"))
        rec = _extract_val(fy_facts.get("receivables"))
        inv = _extract_val(fy_facts.get("inventory"))
        ltd = _extract_val(fy_facts.get("long_term_debt"))
        ocf = _extract_val(fy_facts.get("operating_cash_flow"))
        capex = _extract_val(fy_facts.get("capex"))

        # 1. gross_margin: (gross_profit / revenue) * 100 [pct]
        ratios_for_year["gross_margin"] = _compute_division(
            gp, "gross_profit", rev, "revenue", "pct", 100.0
        )

        # 2. operating_margin: (operating_income / revenue) * 100 [pct]
        ratios_for_year["operating_margin"] = _compute_division(
            op, "operating_income", rev, "revenue", "pct", 100.0
        )

        # 3. net_margin: (net_income / revenue) * 100 [pct]
        ratios_for_year["net_margin"] = _compute_division(
            ni, "net_income", rev, "revenue", "pct", 100.0
        )

        # 4. roa: (net_income / total_assets) * 100 [pct]
        ratios_for_year["roa"] = _compute_division(
            ni, "net_income", ta, "total_assets", "pct", 100.0
        )

        # 5. roe: (net_income / equity) * 100 [pct]
        ratios_for_year["roe"] = _compute_division(
            ni, "net_income", eq, "equity", "pct", 100.0
        )

        # 6. current_ratio: current_assets / current_liabilities [x]
        ratios_for_year["current_ratio"] = _compute_division(
            ca, "current_assets", cl, "current_liabilities", "x", 1.0
        )

        # 7. quick_ratio: (cash + receivables) / current_liabilities
        # fallback: (current_assets - inventory) / current_liabilities
        quick_inputs: dict[str, float] = {}
        if cash is not None:
            quick_inputs["cash"] = cash
        if rec is not None:
            quick_inputs["receivables"] = rec
        if ca is not None:
            quick_inputs["current_assets"] = ca
        if inv is not None:
            quick_inputs["inventory"] = inv
        if cl is not None:
            quick_inputs["current_liabilities"] = cl

        quick_num: float | None = None
        if cash is not None and rec is not None:
            quick_num = cash + rec
        elif ca is not None and inv is not None:
            quick_num = ca - inv

        if quick_num is None or cl is None:
            ratios_for_year["quick_ratio"] = RatioValue(
                value=None, unit="x", status="missing_input", inputs=quick_inputs
            )
        elif abs(cl) < 1e-12:
            ratios_for_year["quick_ratio"] = RatioValue(
                value=None, unit="x", status="undefined", inputs=quick_inputs
            )
        else:
            ratios_for_year["quick_ratio"] = RatioValue(
                value=float(quick_num / cl), unit="x", status="ok", inputs=quick_inputs
            )

        # 8. cash_ratio: cash / current_liabilities [x]
        ratios_for_year["cash_ratio"] = _compute_division(
            cash, "cash", cl, "current_liabilities", "x", 1.0
        )

        # 9. debt_to_equity: long_term_debt / equity [x]
        ratios_for_year["debt_to_equity"] = _compute_division(
            ltd, "long_term_debt", eq, "equity", "x", 1.0
        )

        # 10. liabilities_to_assets: (total_liabilities / total_assets) * 100 [pct]
        ratios_for_year["liabilities_to_assets"] = _compute_division(
            tl, "total_liabilities", ta, "total_assets", "pct", 100.0
        )

        # 11. interest_coverage: operating_income / interest_expense [x]
        ratios_for_year["interest_coverage"] = _compute_division(
            op, "operating_income", ie, "interest_expense", "x", 1.0
        )

        # 12. asset_turnover: revenue / total_assets [x]
        ratios_for_year["asset_turnover"] = _compute_division(
            rev, "revenue", ta, "total_assets", "x", 1.0
        )

        # 13. inventory_turnover: cost_of_revenue / inventory [x]
        ratios_for_year["inventory_turnover"] = _compute_division(
            cor, "cost_of_revenue", inv, "inventory", "x", 1.0
        )

        # 14. receivables_turnover: revenue / receivables [x]
        ratios_for_year["receivables_turnover"] = _compute_division(
            rev, "revenue", rec, "receivables", "x", 1.0
        )

        # 15. dso: (receivables / revenue) * 365.0 [days]
        ratios_for_year["dso"] = _compute_division(
            rec, "receivables", rev, "revenue", "days", 365.0
        )

        # 16. operating_cash_flow_margin: (operating_cash_flow / revenue) * 100 [pct]
        ratios_for_year["operating_cash_flow_margin"] = _compute_division(
            ocf, "operating_cash_flow", rev, "revenue", "pct", 100.0
        )

        # 17. free_cash_flow: operating_cash_flow - capex [USD]
        fcf_inputs: dict[str, float] = {}
        if ocf is not None:
            fcf_inputs["operating_cash_flow"] = ocf
        if capex is not None:
            fcf_inputs["capex"] = capex

        fcf_val: float | None = None
        if ocf is None or capex is None:
            ratios_for_year["free_cash_flow"] = RatioValue(
                value=None, unit="USD", status="missing_input", inputs=fcf_inputs
            )
        else:
            fcf_val = float(ocf - capex)
            ratios_for_year["free_cash_flow"] = RatioValue(
                value=fcf_val, unit="USD", status="ok", inputs=fcf_inputs
            )

        # 18. fcf_margin: (free_cash_flow / revenue) * 100 [pct]
        fcf_margin_inputs: dict[str, float] = dict(fcf_inputs)
        if rev is not None:
            fcf_margin_inputs["revenue"] = rev
        # Check if facts explicitly supplied free_cash_flow
        explicit_fcf = _extract_val(fy_facts.get("free_cash_flow"))
        effective_fcf = explicit_fcf if explicit_fcf is not None else fcf_val
        if effective_fcf is not None:
            fcf_margin_inputs["free_cash_flow"] = effective_fcf

        if effective_fcf is None or rev is None:
            ratios_for_year["fcf_margin"] = RatioValue(
                value=None, unit="pct", status="missing_input", inputs=fcf_margin_inputs
            )
        elif abs(rev) < 1e-12:
            ratios_for_year["fcf_margin"] = RatioValue(
                value=None, unit="pct", status="undefined", inputs=fcf_margin_inputs
            )
        else:
            ratios_for_year["fcf_margin"] = RatioValue(
                value=float((effective_fcf / rev) * 100.0),
                unit="pct",
                status="ok",
                inputs=fcf_margin_inputs,
            )

        # 19. cash_conversion: operating_cash_flow / net_income [x]
        ratios_for_year["cash_conversion"] = _compute_division(
            ocf, "operating_cash_flow", ni, "net_income", "x", 1.0
        )

        # Multi-year growth ratios: revenue_growth, net_income_growth
        prev_year = fy - 1
        prev_year_in_facts = prev_year in facts
        prev_facts = facts.get(prev_year, {}) if prev_year_in_facts else {}

        # 20. revenue_growth: ((revenue_t - revenue_prev) / abs(revenue_prev)) * 100 [pct]
        rev_prev = _extract_val(prev_facts.get("revenue"))
        rev_growth_inputs: dict[str, float] = {}
        if rev is not None:
            rev_growth_inputs["revenue"] = rev
            rev_growth_inputs["revenue_t"] = rev
        if rev_prev is not None:
            rev_growth_inputs["revenue_prev"] = rev_prev

        if not prev_year_in_facts or rev is None or rev_prev is None:
            ratios_for_year["revenue_growth"] = RatioValue(
                value=None, unit="pct", status="missing_input", inputs=rev_growth_inputs
            )
        elif abs(rev_prev) < 1e-12:
            ratios_for_year["revenue_growth"] = RatioValue(
                value=None, unit="pct", status="undefined", inputs=rev_growth_inputs
            )
        else:
            ratios_for_year["revenue_growth"] = RatioValue(
                value=float(((rev - rev_prev) / abs(rev_prev)) * 100.0),
                unit="pct",
                status="ok",
                inputs=rev_growth_inputs,
            )

        # 21. net_income_growth: ((net_income_t - net_income_prev) / abs(net_income_prev)) * 100 [pct]
        ni_prev = _extract_val(prev_facts.get("net_income"))
        ni_growth_inputs: dict[str, float] = {}
        if ni is not None:
            ni_growth_inputs["net_income"] = ni
            ni_growth_inputs["net_income_t"] = ni
        if ni_prev is not None:
            ni_growth_inputs["net_income_prev"] = ni_prev

        if not prev_year_in_facts or ni is None or ni_prev is None:
            ratios_for_year["net_income_growth"] = RatioValue(
                value=None, unit="pct", status="missing_input", inputs=ni_growth_inputs
            )
        elif abs(ni_prev) < 1e-12:
            ratios_for_year["net_income_growth"] = RatioValue(
                value=None, unit="pct", status="undefined", inputs=ni_growth_inputs
            )
        else:
            ratios_for_year["net_income_growth"] = RatioValue(
                value=float(((ni - ni_prev) / abs(ni_prev)) * 100.0),
                unit="pct",
                status="ok",
                inputs=ni_growth_inputs,
            )

        results[fy] = ratios_for_year

    return results
