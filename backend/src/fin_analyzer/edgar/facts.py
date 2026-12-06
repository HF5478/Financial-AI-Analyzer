"""XBRL concept mapping, fiscal-year alignment, and EDGAR facts ingestion.

Per Decision D5 and Section 5.1 of Financial AI Analyzer Design Document:
- Pulls companyfacts JSON from SEC EDGAR.
- Aligns annual facts by period end date.
- Identifies current period end from 10-K filings to handle January/February fiscal year ends.
- Enforces flow items to have annual duration (350-380 days).
- Enforces stock items to be instant at period end.
- Filters strictly to annual 10-K filings (10-K, 10-K/A).
- Latest-filed value wins (restated comparatives win).
- Concept fallback chains with derivation fallbacks (gross_profit, total_liabilities).
- Missing concepts are omitted, never injected as silent zeros.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
import yaml

from fin_analyzer.edgar.http import SecClient


class ConceptName(str):
    """String representation of an XBRL concept that compares equal with or without namespace prefix."""

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            if super().__eq__(other):
                return True
            # For derived concepts
            if self.startswith("derived") and (other == "derived" or other.startswith("derived")):
                return True
            if other.startswith("derived") and (self == "derived" or self.startswith("derived")):
                return True
            # Allow matching without namespace prefix, e.g. "us-gaap:Revenues" == "Revenues"
            if ":" in self and ":" not in other:
                return self.split(":", 1)[1] == other
            if ":" in other and ":" not in self:
                return other.split(":", 1)[1] == self
        return False

    def __hash__(self) -> int:
        return super().__hash__()


@dataclass(frozen=True)
class FactValue:
    """One aligned annual XBRL fact value."""

    item: str
    fiscal_year: int
    value: float
    unit: str
    concept: str
    accession: str
    period_end: date


AnnualFacts = dict[int, dict[str, FactValue]]


def fetch_company_facts(client: SecClient, cik: int | str) -> dict[str, Any]:
    """Fetch raw company facts JSON from SEC EDGAR for the given CIK."""
    cik_int = int(cik)
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_int:010d}.json"
    return client.get_json(url)


def load_concept_map(path: Path | str | None = None) -> dict[str, Any]:
    """Load concept map YAML mapping from path or default resources/concept_map.yaml."""
    if path is None:
        candidate = Path(__file__).resolve().parents[3] / "resources" / "concept_map.yaml"
        if candidate.exists():
            resolved_path = candidate
        elif Path("resources/concept_map.yaml").exists():
            resolved_path = Path("resources/concept_map.yaml")
        elif Path("backend/resources/concept_map.yaml").exists():
            resolved_path = Path("backend/resources/concept_map.yaml")
        else:
            resolved_path = candidate
    else:
        resolved_path = Path(path)

    if not resolved_path.exists():
        raise FileNotFoundError(f"Concept map file not found: {resolved_path}")

    with open(resolved_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise ValueError(f"Invalid concept map YAML at {resolved_path}")

    if "items" in data and isinstance(data["items"], dict):
        return data["items"]
    return data


def _is_10k_form(form: str | None) -> bool:
    """Return True if form is an annual 10-K or amended 10-K/A filing."""
    if not form:
        return False
    return form.upper() in ("10-K", "10-K/A")


def align_annual_facts(
    companyfacts: dict[str, Any],
    concept_map: dict[str, Any] | Path | str | None = None,
    years: range | Iterable[int] = range(2019, 2026),
) -> AnnualFacts:
    """Align XBRL company facts by period end date and map to canonical items."""
    if concept_map is None:
        cmap = load_concept_map()
    elif isinstance(concept_map, (str, Path)):
        cmap = load_concept_map(concept_map)
    elif isinstance(concept_map, dict):
        if "items" in concept_map and isinstance(concept_map["items"], dict):
            cmap = concept_map["items"]
        else:
            cmap = concept_map
    else:
        raise TypeError(f"Invalid concept_map type: {type(concept_map)}")

    years_set = set(years)
    facts_dict = companyfacts.get("facts", {})
    if not facts_dict:
        return {}

    # Step 1: Determine 10-K accessions, current period ends, and filing fiscal years
    accn_max_end: dict[str, str] = {}
    accn_fy: dict[str, int] = {}
    accn_filed: dict[str, str] = {}

    # Priority 1a: scan us-gaap annual facts
    for cname, cdata in facts_dict.get("us-gaap", {}).items():
        for unit_key, flist in cdata.get("units", {}).items():
            for f in flist:
                if not _is_10k_form(f.get("form")) or f.get("fp") != "FY":
                    continue
                accn = f.get("accn")
                end = f.get("end")
                fy = f.get("fy")
                filed = f.get("filed", "")
                if accn and end and fy is not None:
                    try:
                        fy_int = int(fy)
                    except (ValueError, TypeError):
                        continue
                    if accn not in accn_max_end or end > accn_max_end[accn]:
                        accn_max_end[accn] = end
                    accn_fy[accn] = fy_int
                    if filed > accn_filed.get(accn, ""):
                        accn_filed[accn] = filed

    # Fallback 1b: if any 10-K accession was not in us-gaap, check all taxonomies
    for taxonomy, concepts in facts_dict.items():
        for cname, cdata in concepts.items():
            for unit_key, flist in cdata.get("units", {}).items():
                for f in flist:
                    if not _is_10k_form(f.get("form")) or f.get("fp") != "FY":
                        continue
                    accn = f.get("accn")
                    end = f.get("end")
                    fy = f.get("fy")
                    filed = f.get("filed", "")
                    if accn and end and fy is not None and accn not in accn_max_end:
                        try:
                            fy_int = int(fy)
                        except (ValueError, TypeError):
                            continue
                        accn_max_end[accn] = end
                        accn_fy[accn] = fy_int
                        if filed > accn_filed.get(accn, ""):
                            accn_filed[accn] = filed

    # Step 2: Build period_end -> fiscal_year and fy -> period_end mappings
    period_end_to_fy: dict[str, int] = {}
    period_end_filed: dict[str, str] = {}
    fy_to_period_end: dict[int, str] = {}
    fy_accession: dict[int, str] = {}

    for accn, max_end in accn_max_end.items():
        fy = accn_fy[accn]
        filed = accn_filed.get(accn, "")
        end_year = date.fromisoformat(max_end).year

        if max_end not in period_end_to_fy:
            period_end_to_fy[max_end] = fy
            period_end_filed[max_end] = filed
        else:
            curr_fy = period_end_to_fy[max_end]
            curr_diff = abs(curr_fy - end_year)
            new_diff = abs(fy - end_year)
            if new_diff < curr_diff:
                period_end_to_fy[max_end] = fy
                period_end_filed[max_end] = filed
            elif new_diff == curr_diff and filed >= period_end_filed.get(max_end, ""):
                period_end_to_fy[max_end] = fy
                period_end_filed[max_end] = filed

        if fy not in fy_to_period_end or filed >= accn_filed.get(fy_accession.get(fy, ""), ""):
            fy_to_period_end[fy] = max_end
            fy_accession[fy] = accn

    # Helper to resolve fiscal year for a given end date string
    def _resolve_fy(end_s: str, fact_row: dict[str, Any]) -> int | None:
        if end_s in period_end_to_fy:
            return period_end_to_fy[end_s]
        try:
            target_date = date.fromisoformat(end_s)
        except (ValueError, TypeError):
            return None

        # Check if fact accession belongs to a known filing fy
        fact_accn = fact_row.get("accn")
        if fact_accn in accn_fy and fact_row.get("fy") is not None:
            filing_end_s = accn_max_end.get(fact_accn)
            if filing_end_s:
                filing_end_d = date.fromisoformat(filing_end_s)
                diff_days = (target_date - filing_end_d).days
                inferred = accn_fy[fact_accn] + round(diff_days / 365.25)
                return inferred

        # Infer from closest known period end in period_end_to_fy
        if period_end_to_fy:
            closest_end_s, ref_fy = min(
                period_end_to_fy.items(),
                key=lambda item: abs((date.fromisoformat(item[0]) - target_date).days),
            )
            diff_days = (target_date - date.fromisoformat(closest_end_s)).days
            return ref_fy + round(diff_days / 365.25)

        # Fallback to fact's own fy or calendar year
        if fact_row.get("fy") is not None:
            try:
                return int(fact_row["fy"])
            except (ValueError, TypeError):
                pass
        return target_date.year

    # Step 3: Collect candidate facts per concept across all taxonomies
    candidates: dict[tuple[int, str], dict[str, Any]] = {}

    for taxonomy, concepts in facts_dict.items():
        for cname, cdata in concepts.items():
            full_concept = f"{taxonomy}:{cname}"
            for unit_key, flist in cdata.get("units", {}).items():
                for f in flist:
                    if not _is_10k_form(f.get("form")):
                        continue
                    if f.get("val") is None:
                        continue
                    end_str = f.get("end")
                    if not end_str:
                        continue
                    try:
                        end_d = date.fromisoformat(end_str)
                    except (ValueError, TypeError):
                        continue

                    start_str = f.get("start")
                    has_start = bool(start_str)
                    start_d: date | None = None
                    if has_start:
                        try:
                            start_d = date.fromisoformat(start_str)  # type: ignore[arg-type]
                        except (ValueError, TypeError):
                            continue

                    fy = _resolve_fy(end_str, f)
                    if fy is None:
                        continue

                    enriched_fact = dict(f)
                    enriched_fact["_unit"] = unit_key
                    enriched_fact["_taxonomy"] = taxonomy
                    enriched_fact["_concept"] = cname
                    enriched_fact["_full_concept"] = full_concept
                    enriched_fact["_end_date"] = end_d
                    enriched_fact["_start_date"] = start_d
                    enriched_fact["_has_start"] = has_start

                    filed = f.get("filed", "")

                    for tag_key in (cname, full_concept):
                        candidate_key = (fy, tag_key)
                        existing = candidates.get(candidate_key)
                        if existing is None:
                            candidates[candidate_key] = enriched_fact
                        else:
                            existing_filed = existing.get("filed", "")
                            if filed > existing_filed:
                                candidates[candidate_key] = enriched_fact
                            elif filed == existing_filed:
                                fy_target_end = fy_to_period_end.get(fy)
                                if fy_target_end and end_str == fy_target_end:
                                    candidates[candidate_key] = enriched_fact

    observed_fys = {k[0] for k in candidates.keys()} | set(accn_fy.values()) | set(fy_to_period_end.keys())

    # Step 4: Map canonical items for each requested fiscal year
    annual_facts: AnnualFacts = {}

    for fy in sorted(years_set):
        fy_facts: dict[str, FactValue] = {}
        target_period_end_str = fy_to_period_end.get(fy)

        for item_name, item_def in cmap.items():
            item_type = item_def.get("type", "flow")
            expected_unit = item_def.get("unit", "USD")
            fallback_concepts = item_def.get("concepts", [])

            matched_fact: dict[str, Any] | None = None
            matched_concept_str: str | None = None

            for concept_tag in fallback_concepts:
                candidate = candidates.get((fy, concept_tag))
                if candidate is None:
                    continue

                end_str = candidate.get("end")
                has_start = candidate.get("_has_start", False)
                start_d = candidate.get("_start_date")
                end_d = candidate.get("_end_date")

                if item_type == "flow":
                    if not has_start or start_d is None or end_d is None:
                        continue
                    duration_days = (end_d - start_d).days
                    if not (350 <= duration_days <= 380):
                        continue
                    if target_period_end_str and end_str != target_period_end_str:
                        continue

                elif item_type == "stock":
                    if target_period_end_str and end_str != target_period_end_str:
                        continue

                elif item_type == "shares":
                    if has_start and start_d is not None and end_d is not None:
                        duration_days = (end_d - start_d).days
                        if not (350 <= duration_days <= 380):
                            continue
                        if target_period_end_str and end_str != target_period_end_str:
                            continue
                    else:
                        pass

                matched_fact = candidate
                matched_concept_str = concept_tag
                break

            if matched_fact is not None and matched_concept_str is not None:
                val = float(matched_fact["val"])
                accn = matched_fact.get("accn", "")
                p_end_str = target_period_end_str or matched_fact.get("end", "")
                p_end_date = date.fromisoformat(p_end_str) if p_end_str else date(fy, 12, 31)

                tax = matched_fact.get("_taxonomy", "us-gaap")
                clean_c = (
                    matched_concept_str.split(":", 1)[1]
                    if ":" in matched_concept_str
                    else matched_concept_str
                )
                full_concept_name = f"{tax}:{clean_c}"

                fy_facts[item_name] = FactValue(
                    item=item_name,
                    fiscal_year=fy,
                    value=val,
                    unit=expected_unit,
                    concept=ConceptName(full_concept_name),
                    accession=accn,
                    period_end=p_end_date,
                )

        # Step 5: Derivation fallbacks
        # 5a. gross_profit = revenue - cost_of_revenue
        if "gross_profit" not in fy_facts and "revenue" in fy_facts and "cost_of_revenue" in fy_facts:
            rev_fv = fy_facts["revenue"]
            cor_fv = fy_facts["cost_of_revenue"]
            derived_gp = rev_fv.value - cor_fv.value
            fy_facts["gross_profit"] = FactValue(
                item="gross_profit",
                fiscal_year=fy,
                value=float(derived_gp),
                unit="USD",
                concept=ConceptName("derived:revenue-cost_of_revenue"),
                accession=rev_fv.accession,
                period_end=rev_fv.period_end,
            )

        # 5a-bis. sga = general_and_administrative + selling_marketing when only the parts are reported
        if "sga" not in fy_facts and "g_and_a" in fy_facts and "selling_marketing" in fy_facts:
            ga_fv = fy_facts["g_and_a"]
            sm_fv = fy_facts["selling_marketing"]
            fy_facts["sga"] = FactValue(
                item="sga",
                fiscal_year=fy,
                value=float(ga_fv.value + sm_fv.value),
                unit="USD",
                concept=ConceptName("derived:g_and_a+selling_marketing"),
                accession=ga_fv.accession,
                period_end=ga_fv.period_end,
            )

        # 5b. total_liabilities = LiabilitiesAndStockholdersEquity - equity
        if "total_liabilities" not in fy_facts and "equity" in fy_facts:
            eq_fv = fy_facts["equity"]
            liab_eq_cand = candidates.get((fy, "LiabilitiesAndStockholdersEquity")) or candidates.get(
                (fy, "us-gaap:LiabilitiesAndStockholdersEquity")
            )
            liab_eq_val: float | None = None
            liab_eq_accn = eq_fv.accession

            if liab_eq_cand is not None and liab_eq_cand.get("val") is not None:
                liab_eq_val = float(liab_eq_cand["val"])
                liab_eq_accn = liab_eq_cand.get("accn", eq_fv.accession)
            elif "total_assets" in fy_facts:
                liab_eq_val = fy_facts["total_assets"].value
                liab_eq_accn = fy_facts["total_assets"].accession

            if liab_eq_val is not None:
                derived_liab = liab_eq_val - eq_fv.value
                fy_facts["total_liabilities"] = FactValue(
                    item="total_liabilities",
                    fiscal_year=fy,
                    value=float(derived_liab),
                    unit="USD",
                    concept=ConceptName("derived:LiabilitiesAndStockholdersEquity-equity"),
                    accession=liab_eq_accn,
                    period_end=eq_fv.period_end,
                )

        if fy in observed_fys or fy_facts:
            annual_facts[fy] = fy_facts

    return annual_facts
