"""Company lookup, financials, and system health API routes.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
import httpx

from fin_analyzer.analytics.flags import detect_flags
from fin_analyzer.analytics.peers import PeerTable, peer_stats
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.analytics.scores import compute_scores
from fin_analyzer.api.schemas import (
    AnalysisResponse,
    CompanyFinancialsResponse,
    CompanyResponse,
    FactValueResponse,
    HealthResponse,
    RatioValueResponse,
    SectorGroupResponse,
)
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.facts import align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import Company, find_company, load_coverage_list
from fin_analyzer.insight.llm import get_writer, ping
from fin_analyzer.market.chs_service import compute_chs_for_company
from fin_analyzer.storage.cache import Cache

router = APIRouter(prefix="/api", tags=["companies"])


def get_coverage_list_path() -> Path:
    """Resolve the path to coverage_list.csv."""
    candidates = [
        Path(__file__).resolve().parents[3] / "resources" / "coverage_list.csv",
        Path(__file__).resolve().parents[2] / "resources" / "coverage_list.csv",
        Path("resources/coverage_list.csv"),
        Path("backend/resources/coverage_list.csv"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return candidates[0]


def get_coverage_list() -> list[Company]:
    """Load tracked coverage_list companies from coverage_list.csv."""
    path = get_coverage_list_path()
    return load_coverage_list(path)


def check_sec_reachable(settings: Settings) -> bool:
    """Check if SEC EDGAR can be contacted cleanly without crashing."""
    try:
        with httpx.Client(
            headers={"User-Agent": settings.sec_user_agent},
            timeout=2.0,
            follow_redirects=True,
        ) as client:
            resp = client.get("https://data.sec.gov")
            return resp.status_code < 500
    except Exception:
        return False


def check_lmstudio_reachable(settings: Settings) -> bool:
    """Check if local LM Studio instance is reachable via ping."""
    try:
        writer = get_writer("local", settings)
        return ping(writer)
    except Exception:
        return False


def _resolve_settings(settings: Settings) -> Settings:
    """Resolve active settings allowing both FastAPI dependency overrides and module monkeypatching."""
    current = get_settings()
    if current is not settings:
        return current
    return settings


@router.get("/health", response_model=HealthResponse)
def get_health(
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Probe external services and configuration health status."""
    cfg = _resolve_settings(settings)
    sec_ok = check_sec_reachable(cfg)
    lmstudio_ok = check_lmstudio_reachable(cfg)
    openrouter_configured = bool(cfg.openrouter_api_key)
    gemini_configured = bool(cfg.gemini_api_key and cfg.gemini_api_key.strip())
    judge_key = gemini_configured if cfg.judge_backend == "gemini" else bool(cfg.openrouter_api_key)
    judge_enabled = bool(cfg.judge_enabled and judge_key)

    return HealthResponse(
        sec_reachable=sec_ok,
        lmstudio_reachable=lmstudio_ok,
        openrouter_configured=openrouter_configured,
        judge_enabled=judge_enabled,
        gemini_configured=gemini_configured,
    )


@router.get("/companies", response_model=list[CompanyResponse])
def search_companies(
    query: str = Query(default="", alias="query"),
    settings: Settings = Depends(get_settings),
) -> list[CompanyResponse]:
    """Search tracked coverage_list companies by ticker prefix or name substring."""
    if not query or not query.strip():
        return []

    coverage_list = get_coverage_list()
    matches = find_company(query, coverage_list)
    return [
        CompanyResponse(
            ticker=c.ticker,
            name=c.name,
            cik=c.cik,
            sic=c.sic,
            sic_description=c.sic_description,
        )
        for c in matches
    ]


# ---------------------------------------------------------------------------
# Sector heat map: coverage companies grouped by SIC major group.
# ---------------------------------------------------------------------------

#: Friendly labels keyed by SIC major group (first two SIC digits). Groups not
#: listed here fall back to the most common sic_description inside the group.
SIC_MAJOR_GROUP_LABELS: dict[str, str] = {
    "01": "Agriculture",
    "02": "Agriculture",
    "07": "Agricultural Services",
    "08": "Forestry",
    "09": "Fishing",
    "10": "Metal Mining",
    "12": "Coal Mining",
    "13": "Oil & Gas",
    "14": "Mining & Quarrying",
    "15": "Construction",
    "16": "Heavy Construction",
    "17": "Specialty Contractors",
    "20": "Food & Beverage",
    "21": "Tobacco",
    "22": "Textiles",
    "23": "Apparel",
    "24": "Wood Products",
    "25": "Furniture",
    "26": "Paper & Packaging",
    "27": "Printing & Publishing",
    "28": "Chemicals & Pharma",
    "29": "Petroleum Refining",
    "30": "Rubber & Plastics",
    "31": "Leather",
    "32": "Cement & Glass",
    "33": "Steel & Metals",
    "34": "Fabricated Metals",
    "35": "Industrial Machinery & Computers",
    "36": "Electronics & Semiconductors",
    "37": "Transport Equipment",
    "38": "Instruments & Medical Devices",
    "39": "Misc Manufacturing",
    "40": "Railroads",
    "41": "Local Transit",
    "42": "Trucking & Warehousing",
    "43": "Postal & Couriers",
    "44": "Shipping",
    "45": "Airlines & Air Transport",
    "46": "Pipelines",
    "47": "Transportation Services",
    "48": "Telecom & Media",
    "49": "Utilities",
    "50": "Wholesale Durables",
    "51": "Wholesale Nondurables",
    "52": "Building Materials Retail",
    "53": "General Merchandise Retail",
    "54": "Grocery Retail",
    "55": "Auto Dealers & Gas Stations",
    "56": "Apparel Retail",
    "57": "Home Furnishings Retail",
    "58": "Restaurants",
    "59": "Specialty & Drug Retail",
    "70": "Hotels & Lodging",
    "72": "Personal Services",
    "73": "Business Services & Software",
    "75": "Auto Repair Services",
    "76": "Misc Repair Services",
    "78": "Media & Entertainment",
    "79": "Amusement & Recreation",
    "80": "Healthcare Services",
    "81": "Legal Services",
    "82": "Education Services",
    "83": "Social Services",
    "84": "Museums & Gardens",
    "86": "Membership Organizations",
    "87": "Engineering & Consulting",
    "88": "Private Households",
    "89": "Misc Services",
}

#: Groups with fewer companies than this are merged into one "Other" sector.
SECTOR_MIN_COMPANIES = 3
OTHER_SECTOR_LABEL = "Other"
OTHER_SIC_GROUP = "other"


def _sic_major_group(sic: int) -> str:
    """Two-digit SIC major group for a four-digit SIC code (e.g. 3571 -> "35")."""
    return f"{sic // 100:02d}"


def _sector_label(group: str, members: list[Company]) -> str:
    """Friendly label for a major group, else its most common SIC description."""
    if group in SIC_MAJOR_GROUP_LABELS:
        return SIC_MAJOR_GROUP_LABELS[group]
    descriptions = Counter(c.sic_description for c in members if c.sic_description)
    if descriptions:
        return descriptions.most_common(1)[0][0]
    return f"SIC {group}xx"


def build_sector_groups(companies: list[Company]) -> list[SectorGroupResponse]:
    """Group companies by SIC major group, merging small groups into "Other".

    Result is sorted by company count (descending, then label); companies inside
    each group are sorted by ticker so the response is deterministic.
    """
    buckets: dict[str, list[Company]] = {}
    for company in companies:
        buckets.setdefault(_sic_major_group(company.sic), []).append(company)

    kept: list[tuple[str, str, list[Company]]] = []
    small: list[Company] = []
    for group, members in buckets.items():
        if len(members) < SECTOR_MIN_COMPANIES:
            small.extend(members)
        else:
            kept.append((group, _sector_label(group, members), members))
    if small:
        kept.append((OTHER_SIC_GROUP, OTHER_SECTOR_LABEL, small))

    kept.sort(key=lambda item: (-len(item[2]), item[1]))
    return [
        SectorGroupResponse(
            sector=label,
            sic_group=group,
            count=len(members),
            companies=[
                CompanyResponse(
                    ticker=c.ticker,
                    name=c.name,
                    cik=c.cik,
                    sic=c.sic,
                    sic_description=c.sic_description,
                )
                for c in sorted(members, key=lambda c: c.ticker)
            ],
        )
        for group, label, members in kept
    ]


@router.get("/sectors", response_model=list[SectorGroupResponse])
def list_sectors() -> list[SectorGroupResponse]:
    """Coverage companies grouped by industry (SIC major group) for the landing-page heat map."""
    return build_sector_groups(get_coverage_list())


@router.get("/companies/{ticker}/financials", response_model=CompanyFinancialsResponse)
def get_company_financials(
    ticker: str,
    settings: Settings = Depends(get_settings),
) -> CompanyFinancialsResponse:
    """Retrieve aligned XBRL facts and deterministic ratios per fiscal year."""
    cfg = _resolve_settings(settings)
    coverage_list = get_coverage_list()
    matches = [c for c in coverage_list if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"Company '{ticker}' not found",
        )
    company = matches[0]

    cache = Cache(cfg.cache_db)
    sec_client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
    raw_facts = fetch_company_facts(sec_client, company.cik)
    annual_facts = align_annual_facts(raw_facts)
    computed_ratios = compute_ratios(annual_facts)

    all_years = sorted(set(annual_facts.keys()) | set(computed_ratios.keys()))

    facts_resp: dict[int, dict[str, FactValueResponse]] = {}
    ratios_resp: dict[int, dict[str, RatioValueResponse]] = {}

    for fy in all_years:
        if fy in annual_facts:
            facts_resp[fy] = {
                item_name: FactValueResponse(
                    item=fv.item,
                    fiscal_year=fv.fiscal_year,
                    value=fv.value,
                    unit=fv.unit,
                    concept=str(fv.concept),
                    accession=fv.accession,
                    period_end=str(fv.period_end),
                )
                for item_name, fv in annual_facts[fy].items()
            }
        else:
            facts_resp[fy] = {}

        if fy in computed_ratios:
            ratios_resp[fy] = {
                r_name: RatioValueResponse(
                    value=rv.value,
                    unit=rv.unit,
                    status=rv.status,
                    inputs=rv.inputs,
                )
                for r_name, rv in computed_ratios[fy].items()
            }
        else:
            ratios_resp[fy] = {}

    return CompanyFinancialsResponse(
        ticker=company.ticker,
        fiscal_years=all_years,
        facts=facts_resp,
        ratios=ratios_resp,
    )


@router.get("/companies/{ticker}/analysis", response_model=AnalysisResponse)
def get_company_analysis(
    ticker: str,
    fy: int = Query(...),
    settings: Settings = Depends(get_settings),
) -> AnalysisResponse:
    """Retrieve company analysis overview with health scores, flags and peer stats."""
    cfg = _resolve_settings(settings)
    coverage_list = get_coverage_list()
    matches = [c for c in coverage_list if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"Company '{ticker}' not found",
        )
    company = matches[0]

    peers_dict: dict[str, Any] = {}
    try:
        cache = Cache(cfg.cache_db)
        sec_client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
        raw_facts = fetch_company_facts(sec_client, company.cik)
        annual_facts = align_annual_facts(raw_facts)
        computed_ratios = compute_ratios(annual_facts)
        scores = compute_scores(annual_facts, fy)

        flags = detect_flags(annual_facts, computed_ratios, scores, fy)

        # CHS needs market prices (Yahoo); it degrades to missing_input and never raises.
        scores["chs"] = compute_chs_for_company(company, annual_facts, fy, cache, coverage_list)

        try:
            table = PeerTable.load(cache)
            if not table.get_ratios(company.ticker, fy) and fy in computed_ratios:
                if company.ticker.upper() not in table.data:
                    table.data[company.ticker.upper()] = {}
                table.data[company.ticker.upper()][fy] = {
                    k: rv.value for k, rv in computed_ratios[fy].items()
                }
            peers = peer_stats(company.ticker, fy, table, coverage_list)
            peers_dict = {k: v.to_dict() for k, v in peers.items()}
        except Exception:
            peers_dict = {}
    except Exception:
        scores = compute_scores({}, fy)
        flags = detect_flags({}, {}, scores, fy)
        peers_dict = {}

    return AnalysisResponse(
        ticker=company.ticker,
        fy=fy,
        scores=scores,
        flags=[f.to_dict() for f in flags],
        peers=peers_dict,
    )
