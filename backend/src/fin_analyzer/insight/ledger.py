"""Fact ledger and canonical value formatting.

Per Section 4.3, Section 5.1, and Section 5.2 of Financial AI Analyzer Design Document:
- Immutable LedgerEntry with canonical display representations.
- Canonical format_value function with scale-aware units, unicode minus signs, and exact decimal bounds.
- Ledger slice method filtering entries by section tags and fiscal year relevance.
- build_ledger function combining annual XBRL facts, ratios, YoY deltas, and extras.
- Strict uniqueness invariant across all LedgerEntry IDs.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import math
from typing import Any

from fin_analyzer.analytics.peers import PeerStat
from fin_analyzer.analytics.ratios import RATIO_DEFS, RatioValue
from fin_analyzer.analytics.trends import yoy
from fin_analyzer.edgar.facts import AnnualFacts
from fin_analyzer.edgar.coverage_list import Company

# Unicode minus sign
MINUS = "\u2212"

# Key ratios that receive the "overview" tag in addition to their category tag
KEY_RATIOS: frozenset[str] = frozenset(
    {"gross_margin", "net_margin", "roe", "current_ratio", "free_cash_flow"}
)

# Canonical fact labels
FACT_LABELS: dict[str, str] = {
    "revenue": "Revenue",
    "cost_of_revenue": "Cost of revenue",
    "gross_profit": "Gross profit",
    "operating_income": "Operating income",
    "net_income": "Net income",
    "interest_expense": "Interest expense",
    "sga": "Selling, general and administrative expense",
    "d_and_a": "Depreciation and amortization",
    "total_assets": "Total assets",
    "current_assets": "Current assets",
    "current_liabilities": "Current liabilities",
    "total_liabilities": "Total liabilities",
    "equity": "Stockholders' equity",
    "retained_earnings": "Retained earnings",
    "cash": "Cash and cash equivalents",
    "receivables": "Accounts receivable",
    "inventory": "Inventory",
    "ppe_net": "Property, plant and equipment, net",
    "long_term_debt": "Long-term debt",
    "operating_cash_flow": "Operating cash flow",
    "capex": "Capital expenditures",
    "shares_outstanding": "Common shares outstanding",
}

# Canonical fact section tags
FACT_TAGS: dict[str, tuple[str, ...]] = {
    "revenue": ("overview", "profitability"),
    "cost_of_revenue": ("profitability",),
    "gross_profit": ("overview", "profitability"),
    "operating_income": ("overview", "profitability"),
    "net_income": ("overview", "profitability"),
    "interest_expense": ("leverage", "solvency"),
    "sga": ("profitability", "efficiency"),
    "d_and_a": ("profitability", "cash_flow"),
    "total_assets": ("overview", "liquidity", "leverage", "solvency"),
    "current_assets": ("overview", "liquidity"),
    "current_liabilities": ("overview", "liquidity", "leverage", "solvency"),
    "total_liabilities": ("overview", "leverage", "solvency"),
    "equity": ("overview", "leverage", "solvency"),
    "retained_earnings": ("leverage", "solvency", "profitability"),
    "cash": ("overview", "liquidity", "cash_flow"),
    "receivables": ("liquidity", "efficiency"),
    "inventory": ("liquidity", "efficiency"),
    "ppe_net": ("efficiency", "cash_flow"),
    "long_term_debt": ("leverage", "solvency"),
    "operating_cash_flow": ("overview", "cash_flow"),
    "capex": ("overview", "cash_flow"),
    "shares_outstanding": ("overview",),
}


@dataclass(frozen=True)
class LedgerEntry:
    """One immutable canonical financial datum that the LLM is allowed to quote."""

    id: str
    label: str
    value: float
    unit: str
    period: str
    display: str
    source: str
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.tags, tuple):
            object.__setattr__(self, "tags", tuple(self.tags))


def format_value(value: float, unit: str) -> str:
    """Format numeric value into canonical display string with exact precision.

    Formatting rules:
    - pct: 1 decimal place with "%" (e.g. 46.2% -> "46.2%"). Negative: "−5.1%". Zero: "0.0%".
    - pp: 1 decimal place with " pp" (e.g. 2.0 -> "2.0 pp"). Negative: "−1.5 pp". Zero: "0.0 pp".
    - x: 2 decimal places with "x" (e.g. 1.45 -> "1.45x", 2.0 -> "2.00x"). Negative: "−1.45x".
    - USD: Scale with 1 decimal place using K/M/B/T suffixes:
        >= 1e12: "$X.X trillion" (or negative: "−$X.X trillion")
        >= 1e9: "$X.X billion" (or negative: "−$X.X billion")
        >= 1e6: "$X.X million" (or negative: "−$X.X million")
        >= 1e3: "$X.X thousand" (or negative: "−$X.X thousand")
        < 1e3: "$X.X" (or negative: "−$X.X", zero: "$0.0")
    - score: 2 decimal places (e.g. 2.61 -> "2.61", -1.78 -> "−1.78").
    - count: integer string (e.g. 9 -> "9", 0 -> "0").
    - days: 1 decimal place or integer count followed by " days" (e.g. 42.1 -> "42.1 days").
    """
    if value is None:
        return "N/A"

    try:
        val_float = float(value)
    except (ValueError, TypeError):
        return str(value)

    if math.isnan(val_float):
        return "NaN"

    if math.isinf(val_float):
        return f"{MINUS}Inf" if val_float < 0 else "Inf"

    if unit == "pct":
        rounded = round(val_float, 1)
        if abs(rounded) == 0.0 or rounded == 0.0:
            return "0.0%"
        if rounded < 0:
            return f"{MINUS}{abs(rounded):.1f}%"
        return f"{rounded:.1f}%"

    if unit == "pp":
        rounded = round(val_float, 1)
        if abs(rounded) == 0.0 or rounded == 0.0:
            return "0.0 pp"
        if rounded < 0:
            return f"{MINUS}{abs(rounded):.1f} pp"
        return f"{rounded:.1f} pp"

    if unit == "x":
        rounded = round(val_float, 2)
        if abs(rounded) == 0.0 or rounded == 0.0:
            return "0.00x"
        if rounded < 0:
            return f"{MINUS}{abs(rounded):.2f}x"
        return f"{rounded:.2f}x"

    if unit == "USD/shares":
        rounded = round(val_float, 2)
        if rounded == 0.0:
            return "$0.00"
        if rounded < 0:
            return f"{MINUS}${abs(rounded):.2f}"
        return f"${rounded:.2f}"

    if unit == "USD":
        abs_val = abs(val_float)
        if round(abs_val, 1) == 0.0:
            return "$0.0"

        sign = MINUS if val_float < 0 else ""
        if abs_val >= 1e12:
            scaled = abs_val / 1e12
            suffix = " trillion"
        elif abs_val >= 1e9:
            scaled = abs_val / 1e9
            suffix = " billion"
        elif abs_val >= 1e6:
            scaled = abs_val / 1e6
            suffix = " million"
        elif abs_val >= 1e3:
            scaled = abs_val / 1e3
            suffix = " thousand"
        else:
            scaled = abs_val
            suffix = ""

        return f"{sign}${scaled:.1f}{suffix}"

    if unit == "score":
        rounded = round(val_float, 2)
        if abs(rounded) == 0.0 or rounded == 0.0:
            return "0.00"
        if rounded < 0:
            return f"{MINUS}{abs(rounded):.2f}"
        return f"{rounded:.2f}"

    if unit in ("count", "shares"):
        rounded_int = int(round(val_float))
        if rounded_int == 0:
            return "0"
        if rounded_int < 0:
            return f"{MINUS}{abs(rounded_int)}"
        return f"{rounded_int}"

    if unit == "days":
        if isinstance(value, int):
            if value == 0:
                return "0 days"
            if value < 0:
                return f"{MINUS}{abs(value)} days"
            return f"{value} days"
        rounded = round(val_float, 1)
        if abs(rounded) == 0.0 or rounded == 0.0:
            return "0.0 days"
        if rounded < 0:
            return f"{MINUS}{abs(rounded):.1f} days"
        return f"{rounded:.1f} days"

    return f"{value}"


@dataclass(frozen=True)
class Ledger:
    """Fact ledger containing canonical entries with tag and period slicing."""

    entries: list[LedgerEntry]

    def slice(
        self,
        tags: set[str] | Iterable[str],
        fy: int | None = None,
    ) -> list[LedgerEntry]:
        """Return entries that match ANY tag in tags, filtered by fiscal year relevance if provided."""
        tags_set = set(tags)
        result: list[LedgerEntry] = []
        for entry in self.entries:
            if not (set(entry.tags) & tags_set):
                continue
            if fy is not None:
                fy_str = str(fy)
                fy_short = fy_str[-2:]
                is_relevant = (
                    entry.period == f"FY{fy}"
                    or fy_str in entry.period
                    or f"FY{fy}" in entry.id
                    or f".{fy_short}" in entry.id
                    or fy_str in entry.id
                )
                if not is_relevant:
                    continue
            result.append(entry)
        return result

    def get(self, entry_id: str, default: Any = None) -> LedgerEntry | None:
        """Find entry by unique id."""
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        return default

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self):
        return iter(self.entries)

    def __getitem__(self, index: int) -> LedgerEntry:
        return self.entries[index]


def build_ledger(
    company: Company,
    facts: AnnualFacts,
    ratios: dict[int, dict[str, RatioValue]],
    fy: int,
    extras: dict | None = None,
) -> Ledger:
    """Build the canonical Fact Ledger for the given fiscal year.

    Invariants & Structure:
    1. Annual facts: for all available years in facts (including fy and fy-1).
       Each fact gets logical tags and canonical display representation.
    2. Ratios: for all available years in ratios where status == "ok" and value is not None.
       Metadata from RATIO_DEFS determines label, unit, and category.
       Key ratios (gross_margin, net_margin, roe, current_ratio, free_cash_flow) also receive "overview".
    3. Year-over-year deltas for current year fy:
       - Facts: revenue.yoy_pct.FY{fy} (pct) and revenue.yoy_abs.FY{fy} (USD/count).
       - Ratios:
         - pct-unit ratios: {ratio_id}.yoy_pp.FY{fy} (pp) and {ratio_id}.yoy_pct.FY{fy} (pct).
         - x-unit or days-unit ratios: {ratio_id}.yoy_abs.FY{fy}.
         - USD-unit ratios: {ratio_id}.yoy_abs.FY{fy} (USD) and {ratio_id}.yoy_pct.FY{fy} (pct).
    4. Extras (if provided): health scores, peer stats, red flags.
    5. STRICT ID UNIQUENESS GUARANTEE across all entries.
    """
    entries: list[LedgerEntry] = []
    seen_ids: set[str] = set()
    entries_by_id: dict[str, LedgerEntry] = {}

    def add_entry(entry: LedgerEntry) -> None:
        if entry.id not in seen_ids:
            seen_ids.add(entry.id)
            entries.append(entry)
            entries_by_id[entry.id] = entry

    # ------------------------------------------------------------------
    # 1. Annual facts (all available years, ordered chronologically)
    # ------------------------------------------------------------------
    for yr in sorted(facts.keys()):
        yr_facts = facts[yr]
        for item_name, fact_val in yr_facts.items():
            if fact_val is None or fact_val.value is None:
                continue
            try:
                val = float(fact_val.value)
            except (ValueError, TypeError):
                continue
            if math.isnan(val):
                continue

            entry_id = f"{item_name}.FY{yr}"
            label = FACT_LABELS.get(item_name, item_name.replace("_", " ").capitalize())
            unit = fact_val.unit or "USD"
            display = format_value(val, unit)
            source = f"xbrl:{fact_val.concept}"
            tags = FACT_TAGS.get(item_name, ("overview",))

            add_entry(
                LedgerEntry(
                    id=entry_id,
                    label=label,
                    value=val,
                    unit=unit,
                    period=f"FY{yr}",
                    display=display,
                    source=source,
                    tags=tags,
                )
            )

    # ------------------------------------------------------------------
    # 2. Ratios (all available years where status == 'ok')
    # ------------------------------------------------------------------
    for yr in sorted(ratios.keys()):
        yr_ratios = ratios[yr]
        for ratio_id, ratio_val in yr_ratios.items():
            if ratio_val is None or getattr(ratio_val, "status", None) != "ok":
                continue
            raw_val = getattr(ratio_val, "value", None)
            if raw_val is None:
                continue
            try:
                val = float(raw_val)
            except (ValueError, TypeError):
                continue
            if math.isnan(val):
                continue

            entry_id = f"{ratio_id}.FY{yr}"
            ratio_def = RATIO_DEFS.get(ratio_id)

            if ratio_def is not None:
                label = ratio_def.label
                unit = ratio_def.unit
                category = ratio_def.category
            else:
                label = ratio_id.replace("_", " ").capitalize()
                unit = getattr(ratio_val, "unit", "pct")
                category = "other"

            # Build tag set
            tag_list = [category]
            if category == "leverage":
                tag_list.append("solvency")
            if ratio_id in KEY_RATIOS or ratio_id in ("revenue_growth", "net_income_growth"):
                tag_list.append("overview")
            if category == "growth":
                tag_list.append("profitability")

            display = format_value(val, unit)
            source = f"ratio:{ratio_id}"

            add_entry(
                LedgerEntry(
                    id=entry_id,
                    label=label,
                    value=val,
                    unit=unit,
                    period=f"FY{yr}",
                    display=display,
                    source=source,
                    tags=tuple(sorted(set(tag_list))),
                )
            )

    # ------------------------------------------------------------------
    # 3. Year-over-Year (YoY) deltas for fiscal year fy
    # ------------------------------------------------------------------
    prior_fy = fy - 1

    # 3a. Facts YoY deltas
    if fy in facts and prior_fy in facts:
        curr_facts = facts[fy]
        prev_facts = facts[prior_fy]

        for item_name in sorted(set(curr_facts.keys()) | set(prev_facts.keys())):
            curr_fv = curr_facts.get(item_name)
            prev_fv = prev_facts.get(item_name)

            if (
                curr_fv is None
                or prev_fv is None
                or curr_fv.value is None
                or prev_fv.value is None
            ):
                continue

            try:
                c_val = float(curr_fv.value)
                p_val = float(prev_fv.value)
            except (ValueError, TypeError):
                continue
            if math.isnan(c_val) or math.isnan(p_val):
                continue

            unit = curr_fv.unit or "USD"
            series = {prior_fy: p_val, fy: c_val}
            delta = yoy(series, unit=unit).get(fy, {})

            base_label = FACT_LABELS.get(item_name, item_name.replace("_", " ").capitalize())
            base_tags = FACT_TAGS.get(item_name, ("overview",))

            # % change
            pct_chg = delta.get("pct_change")
            if pct_chg is not None and not math.isnan(pct_chg):
                add_entry(
                    LedgerEntry(
                        id=f"{item_name}.yoy_pct.FY{fy}",
                        label=f"{base_label} YoY (%)",
                        value=float(pct_chg),
                        unit="pct",
                        period=f"FY{fy}",
                        display=format_value(pct_chg, "pct"),
                        source=f"yoy_pct({item_name}.FY{fy}, {item_name}.FY{prior_fy})",
                        tags=base_tags,
                    )
                )

            # Absolute change
            abs_chg = delta.get("abs_change")
            if abs_chg is not None and not math.isnan(abs_chg):
                val_unit = "USD" if unit == "USD" else ("count" if unit in ("shares", "count") else unit)
                add_entry(
                    LedgerEntry(
                        id=f"{item_name}.yoy_abs.FY{fy}",
                        label=f"{base_label} YoY change",
                        value=float(abs_chg),
                        unit=val_unit,
                        period=f"FY{fy}",
                        display=format_value(abs_chg, val_unit),
                        source=f"yoy_abs({item_name}.FY{fy}, {item_name}.FY{prior_fy})",
                        tags=base_tags,
                    )
                )

    # 3b. Ratios YoY deltas
    if fy in ratios and prior_fy in ratios:
        curr_ratios = ratios[fy]
        prev_ratios = ratios[prior_fy]

        for ratio_id in sorted(set(curr_ratios.keys()) | set(prev_ratios.keys())):
            curr_rv = curr_ratios.get(ratio_id)
            prev_rv = prev_ratios.get(ratio_id)

            if (
                curr_rv is None
                or prev_rv is None
                or getattr(curr_rv, "status", None) != "ok"
                or getattr(prev_rv, "status", None) != "ok"
                or getattr(curr_rv, "value", None) is None
                or getattr(prev_rv, "value", None) is None
            ):
                continue

            try:
                c_val = float(curr_rv.value)
                p_val = float(prev_rv.value)
            except (ValueError, TypeError):
                continue
            if math.isnan(c_val) or math.isnan(p_val):
                continue

            ratio_def = RATIO_DEFS.get(ratio_id)
            unit = ratio_def.unit if ratio_def else getattr(curr_rv, "unit", "pct")
            label = ratio_def.label if ratio_def else ratio_id.replace("_", " ").capitalize()
            category = ratio_def.category if ratio_def else "other"

            tag_list = [category]
            if category == "leverage":
                tag_list.append("solvency")
            if ratio_id in KEY_RATIOS or ratio_id in ("revenue_growth", "net_income_growth"):
                tag_list.append("overview")
            ratio_tags = tuple(sorted(set(tag_list)))

            series = {prior_fy: p_val, fy: c_val}
            delta = yoy(series, unit=unit).get(fy, {})

            if unit == "pct":
                pp_chg = delta.get("pp_change")
                if pp_chg is not None and not math.isnan(pp_chg):
                    add_entry(
                        LedgerEntry(
                            id=f"{ratio_id}.yoy_pp.FY{fy}",
                            label=f"{label} YoY (pp)",
                            value=float(pp_chg),
                            unit="pp",
                            period=f"FY{fy}",
                            display=format_value(pp_chg, "pp"),
                            source=f"yoy_pp({ratio_id}.FY{fy}, {ratio_id}.FY{prior_fy})",
                            tags=ratio_tags,
                        )
                    )
                pct_chg = delta.get("pct_change")
                if pct_chg is not None and not math.isnan(pct_chg):
                    add_entry(
                        LedgerEntry(
                            id=f"{ratio_id}.yoy_pct.FY{fy}",
                            label=f"{label} YoY (%)",
                            value=float(pct_chg),
                            unit="pct",
                            period=f"FY{fy}",
                            display=format_value(pct_chg, "pct"),
                            source=f"yoy_pct({ratio_id}.FY{fy}, {ratio_id}.FY{prior_fy})",
                            tags=ratio_tags,
                        )
                    )

            elif unit in ("x", "days"):
                abs_chg = delta.get("abs_change")
                if abs_chg is not None and not math.isnan(abs_chg):
                    add_entry(
                        LedgerEntry(
                            id=f"{ratio_id}.yoy_abs.FY{fy}",
                            label=f"{label} YoY change",
                            value=float(abs_chg),
                            unit=unit,
                            period=f"FY{fy}",
                            display=format_value(abs_chg, unit),
                            source=f"yoy_abs({ratio_id}.FY{fy}, {ratio_id}.FY{prior_fy})",
                            tags=ratio_tags,
                        )
                    )

            elif unit == "USD":
                abs_chg = delta.get("abs_change")
                if abs_chg is not None and not math.isnan(abs_chg):
                    add_entry(
                        LedgerEntry(
                            id=f"{ratio_id}.yoy_abs.FY{fy}",
                            label=f"{label} YoY change",
                            value=float(abs_chg),
                            unit="USD",
                            period=f"FY{fy}",
                            display=format_value(abs_chg, "USD"),
                            source=f"yoy_abs({ratio_id}.FY{fy}, {ratio_id}.FY{prior_fy})",
                            tags=ratio_tags,
                        )
                    )
                pct_chg = delta.get("pct_change")
                if pct_chg is not None and not math.isnan(pct_chg):
                    add_entry(
                        LedgerEntry(
                            id=f"{ratio_id}.yoy_pct.FY{fy}",
                            label=f"{label} YoY (%)",
                            value=float(pct_chg),
                            unit="pct",
                            period=f"FY{fy}",
                            display=format_value(pct_chg, "pct"),
                            source=f"yoy_pct({ratio_id}.FY{fy}, {ratio_id}.FY{prior_fy})",
                            tags=ratio_tags,
                        )
                    )

    # ------------------------------------------------------------------
    # 4. Extras (health scores, peer stats, red flags)
    # ------------------------------------------------------------------
    def _add_red_flag(flag: Any) -> None:
        flag_id = getattr(flag, "id", "unknown_flag")
        e_id = flag_id if f"FY{fy}" in flag_id else f"{flag_id}.FY{fy}"
        label = getattr(flag, "title", flag_id.replace("_", " ").capitalize())
        flag_entry = LedgerEntry(
            id=e_id,
            label=label,
            value=1.0,
            unit="count",
            period=f"FY{fy}",
            display=format_value(1.0, "count"),
            source=f"flag:{flag_id}",
            tags=("red_flags", "flags"),
        )
        add_entry(flag_entry)

        # Tag evidence entries with red_flags/flags so red_flags report slice includes them
        ev_ids = getattr(flag, "evidence_ids", []) or []
        for ev_id in ev_ids:
            if ev_id in entries_by_id:
                old_e = entries_by_id[ev_id]
                if not ({"red_flags", "flags"} <= set(old_e.tags)):
                    new_tags = tuple(sorted(set(old_e.tags) | {"red_flags", "flags"}))
                    new_entry = LedgerEntry(
                        id=old_e.id,
                        label=old_e.label,
                        value=old_e.value,
                        unit=old_e.unit,
                        period=old_e.period,
                        display=old_e.display,
                        source=old_e.source,
                        tags=new_tags,
                    )
                    entries_by_id[ev_id] = new_entry
                    for idx, ent in enumerate(entries):
                        if ent.id == ev_id:
                            entries[idx] = new_entry
                            break

    def _add_peer_stat(ratio_id: str, stat: Any) -> None:
        is_obj = isinstance(stat, PeerStat) or (hasattr(stat, "percentile") and hasattr(stat, "peer_median") and hasattr(stat, "n"))
        is_map = isinstance(stat, dict) and ("percentile" in stat or "peer_median" in stat or "n" in stat)
        if not (is_obj or is_map):
            return

        pct = getattr(stat, "percentile", None) if is_obj else stat.get("percentile")
        med = getattr(stat, "peer_median", None) if is_obj else stat.get("peer_median")
        n = getattr(stat, "n", None) if is_obj else stat.get("n")
        val = getattr(stat, "value", None) if is_obj else stat.get("value")

        ratio_def = RATIO_DEFS.get(ratio_id)
        ratio_label = ratio_def.label if ratio_def else ratio_id.replace("_", " ").capitalize()
        ratio_unit = ratio_def.unit if ratio_def else "score"

        if pct is not None and not (isinstance(pct, float) and math.isnan(pct)):
            p_val = float(pct)
            add_entry(
                LedgerEntry(
                    id=f"{ratio_id}.peer_percentile.FY{fy}",
                    label=f"{ratio_label} peer percentile",
                    value=p_val,
                    unit="pct",
                    period=f"FY{fy}",
                    display=format_value(p_val, "pct"),
                    source=f"peers.{ratio_id}.percentile",
                    tags=("peers",),
                )
            )

        if med is not None and not (isinstance(med, float) and math.isnan(med)):
            m_val = float(med)
            add_entry(
                LedgerEntry(
                    id=f"{ratio_id}.peer_median.FY{fy}",
                    label=f"{ratio_label} peer median",
                    value=m_val,
                    unit=ratio_unit,
                    period=f"FY{fy}",
                    display=format_value(m_val, ratio_unit),
                    source=f"peers.{ratio_id}.peer_median",
                    tags=("peers",),
                )
            )

        if n is not None:
            n_val = float(n)
            add_entry(
                LedgerEntry(
                    id=f"{ratio_id}.peer_n.FY{fy}",
                    label=f"{ratio_label} peer cohort size",
                    value=n_val,
                    unit="count",
                    period=f"FY{fy}",
                    display=format_value(n_val, "count"),
                    source=f"peers.{ratio_id}.n",
                    tags=("peers",),
                )
            )

        ev_id = f"{ratio_id}.FY{fy}"
        if ev_id in entries_by_id:
            old_e = entries_by_id[ev_id]
            if "peers" not in old_e.tags:
                new_tags = tuple(sorted(set(old_e.tags) | {"peers"}))
                new_entry = LedgerEntry(
                    id=old_e.id,
                    label=old_e.label,
                    value=old_e.value,
                    unit=old_e.unit,
                    period=old_e.period,
                    display=old_e.display,
                    source=old_e.source,
                    tags=new_tags,
                )
                entries_by_id[ev_id] = new_entry
                for idx, ent in enumerate(entries):
                    if ent.id == ev_id:
                        entries[idx] = new_entry
                        break
        elif val is not None and not (isinstance(val, float) and math.isnan(val)):
            v_val = float(val)
            add_entry(
                LedgerEntry(
                    id=f"{ratio_id}.peer_value.FY{fy}",
                    label=f"{ratio_label} target value",
                    value=v_val,
                    unit=ratio_unit,
                    period=f"FY{fy}",
                    display=format_value(v_val, ratio_unit),
                    source=f"peers.{ratio_id}.value",
                    tags=("peers",),
                )
            )

    def _add_chs(sub_k: str, result: Any, cat_tags: tuple[str, ...]) -> None:
        """Campbell-Hilscher-Szilagyi failure probability, stored in percent with 4 decimals.

        The guard compares the mention's value (e.g. "0.0123%") with the entry value within
        the mention's own decimals, so the probability is kept in percent unrounded.
        Percentile ranks (when a coverage table exists) are added as separate pct entries.
        """
        prob_pct = float(result.value) * 100.0
        add_entry(
            LedgerEntry(
                id=f"{sub_k}.FY{fy}",
                label="CHS 12-month failure probability",
                value=prob_pct,
                unit="pct",
                period=f"FY{fy}",
                display=f"{prob_pct:.4f}%",
                source=f"extra:scores.{sub_k}",
                tags=cat_tags,
            )
        )
        comps = getattr(result, "components", {}) or {}
        for comp_key, comp_label in (
            ("percentile_all", "CHS percentile vs coverage"),
            ("percentile_peers", "CHS percentile vs peers"),
        ):
            pv = comps.get(comp_key)
            if pv is None:
                continue
            add_entry(
                LedgerEntry(
                    id=f"{sub_k}_{comp_key}.FY{fy}",
                    label=comp_label,
                    value=float(pv),
                    unit="pct",
                    period=f"FY{fy}",
                    display=format_value(float(pv), "pct"),
                    source=f"extra:scores.{sub_k}.{comp_key}",
                    tags=cat_tags,
                )
            )

    def _add_tone(t_obj: Any) -> None:
        net_tone = getattr(t_obj, "net_tone", None)
        if net_tone is None and isinstance(t_obj, dict):
            net_tone = t_obj.get("net_tone")
        unc_share = getattr(t_obj, "uncertainty_share", None)
        if unc_share is None and isinstance(t_obj, dict):
            unc_share = t_obj.get("uncertainty_share")

        if net_tone is not None:
            try:
                f_net = float(net_tone)
                if not math.isnan(f_net):
                    sign_str = f"+{f_net:.2f}" if f_net >= 0 else f"{f_net:.2f}"
                    add_entry(
                        LedgerEntry(
                            id=f"net_tone.FY{fy}",
                            label="Net tone",
                            value=f_net,
                            unit="score",
                            period=f"FY{fy}",
                            display=sign_str,
                            source="sentiment:net_tone",
                            tags=("sentiment", "tone", "overview"),
                        )
                    )
            except (ValueError, TypeError):
                pass

        if unc_share is not None:
            try:
                f_unc = float(unc_share)
                if not math.isnan(f_unc):
                    unc_pct = f_unc * 100.0 if 0.0 <= f_unc <= 1.0 else f_unc
                    add_entry(
                        LedgerEntry(
                            id=f"uncertainty_share.FY{fy}",
                            label="Uncertainty share",
                            value=unc_pct,
                            unit="pct",
                            period=f"FY{fy}",
                            display=format_value(unc_pct, "pct"),
                            source="sentiment:uncertainty_share",
                            tags=("sentiment", "tone", "overview"),
                        )
                    )
            except (ValueError, TypeError):
                pass

    if extras:
        if isinstance(extras, (list, tuple, set)):
            for item in extras:
                if isinstance(item, LedgerEntry):
                    add_entry(item)
                elif hasattr(item, "severity") and hasattr(item, "evidence_ids"):
                    _add_red_flag(item)
                elif hasattr(item, "net_tone") or (isinstance(item, dict) and "net_tone" in item):
                    _add_tone(item)
        elif isinstance(extras, dict):
            for key, val in extras.items():
                if key in ("tone", "sentiment"):
                    _add_tone(val)
                elif isinstance(val, LedgerEntry):
                    add_entry(val)
                elif hasattr(val, "severity") and hasattr(val, "evidence_ids"):
                    _add_red_flag(val)
                elif hasattr(val, "net_tone"):
                    _add_tone(val)
                elif isinstance(val, (list, tuple, set)):
                    for item in val:
                        if isinstance(item, LedgerEntry):
                            add_entry(item)
                        elif hasattr(item, "severity") and hasattr(item, "evidence_ids"):
                            _add_red_flag(item)
                elif isinstance(val, dict):
                    if "value" in val:
                        e_id = key if f"FY{fy}" in key else f"{key}.FY{fy}"
                        e_val = float(val["value"])
                        e_unit = val.get("unit", "score")
                        e_label = val.get("label", key.replace("_", " ").capitalize())
                        e_tags = tuple(val.get("tags", (key,)))
                        e_period = val.get("period", f"FY{fy}")
                        e_display = val.get("display", format_value(e_val, e_unit))
                        e_source = val.get("source", f"extra:{key}")
                        add_entry(
                            LedgerEntry(
                                id=e_id,
                                label=e_label,
                                value=e_val,
                                unit=e_unit,
                                period=e_period,
                                display=e_display,
                                source=e_source,
                                tags=e_tags,
                            )
                        )
                    else:
                        cat = key
                        cat_tags = [cat]
                        if cat in ("health_scores", "scores"):
                            cat_tags = ["health_scores", "scores"]
                        elif cat in ("red_flags", "flags"):
                            cat_tags = ["red_flags", "flags"]
                        elif cat in ("peers", "peer_benchmarks"):
                            cat_tags = ["peers"]

                        for sub_k, sub_v in val.items():
                            if isinstance(sub_v, LedgerEntry):
                                add_entry(sub_v)
                            elif hasattr(sub_v, "severity") and hasattr(sub_v, "evidence_ids"):
                                _add_red_flag(sub_v)
                            elif isinstance(sub_v, PeerStat) or (hasattr(sub_v, "peer_median") and hasattr(sub_v, "percentile")) or (isinstance(sub_v, dict) and ("peer_median" in sub_v or "percentile" in sub_v)):
                                _add_peer_stat(sub_k, sub_v)
                            elif isinstance(sub_v, (int, float)):
                                e_id = sub_k if f"FY{fy}" in sub_k else f"{sub_k}.FY{fy}"
                                if any(t in sub_k for t in ("altman", "z_score", "m_score", "score")):
                                    u = "score"
                                elif any(t in sub_k for t in ("piotroski", "f_score", "count")):
                                    u = "count"
                                elif any(t in sub_k for t in ("percentile", "pct", "margin")):
                                    u = "pct"
                                else:
                                    u = "score"
                                add_entry(
                                    LedgerEntry(
                                        id=e_id,
                                        label=sub_k.replace("_", " ").capitalize(),
                                        value=float(sub_v),
                                        unit=u,
                                        period=f"FY{fy}",
                                        display=format_value(float(sub_v), u),
                                        source=f"extra:{cat}.{sub_k}",
                                        tags=tuple(cat_tags),
                                    )
                                )
                            elif isinstance(sub_v, dict) and "value" in sub_v:
                                if sub_v["value"] is not None:
                                    e_id = sub_k if f"FY{fy}" in sub_k else f"{sub_k}.FY{fy}"
                                    e_val = float(sub_v["value"])
                                    e_unit = sub_v.get("unit", "score")
                                    e_label = sub_v.get("label", sub_k.replace("_", " ").capitalize())
                                    e_tags = tuple(sub_v.get("tags", tuple(cat_tags)))
                                    e_period = sub_v.get("period", f"FY{fy}")
                                    e_display = sub_v.get("display", format_value(e_val, e_unit))
                                    e_source = sub_v.get("source", f"extra:{cat}.{sub_k}")
                                    add_entry(
                                        LedgerEntry(
                                            id=e_id,
                                            label=e_label,
                                            value=e_val,
                                            unit=e_unit,
                                            period=e_period,
                                            display=e_display,
                                            source=e_source,
                                            tags=e_tags,
                                        )
                                    )
                            elif hasattr(sub_v, "value") and not isinstance(sub_v, (int, float)):
                                if getattr(sub_v, "value", None) is not None and "chs" in sub_k:
                                    _add_chs(sub_k, sub_v, tuple(cat_tags))
                                elif getattr(sub_v, "value", None) is not None:
                                    e_id = sub_k if f"FY{fy}" in sub_k else f"{sub_k}.FY{fy}"
                                    e_val = float(sub_v.value)
                                    if any(t in sub_k for t in ("altman", "z_score", "m_score", "score", "beneish")):
                                        e_unit = "score"
                                    elif any(t in sub_k for t in ("piotroski", "f_score", "count")):
                                        e_unit = "count"
                                    else:
                                        e_unit = "score"
                                    if "altman" in sub_k:
                                        e_label = "Altman Z''-Score"
                                    elif "piotroski" in sub_k:
                                        e_label = "Piotroski F-Score"
                                    elif "beneish" in sub_k:
                                        e_label = "Beneish M-Score"
                                    elif "dechow" in sub_k:
                                        e_label = "Dechow F-Score"
                                    else:
                                        e_label = sub_k.replace("_", " ").capitalize()
                                    e_tags = tuple(cat_tags)
                                    e_period = f"FY{fy}"
                                    e_display = format_value(e_val, e_unit)
                                    e_source = f"extra:{cat}.{sub_k}"
                                    add_entry(
                                        LedgerEntry(
                                            id=e_id,
                                            label=e_label,
                                            value=e_val,
                                            unit=e_unit,
                                            period=e_period,
                                            display=e_display,
                                            source=e_source,
                                            tags=e_tags,
                                        )
                                    )
                elif isinstance(val, (int, float)):
                    e_id = key if f"FY{fy}" in key else f"{key}.FY{fy}"
                    add_entry(
                        LedgerEntry(
                            id=e_id,
                            label=key.replace("_", " ").capitalize(),
                            value=float(val),
                            unit="score",
                            period=f"FY{fy}",
                            display=format_value(float(val), "score"),
                            source=f"extra:{key}",
                            tags=(key,),
                        )
                    )

    return Ledger(entries=entries)
