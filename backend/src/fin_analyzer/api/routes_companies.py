"""Company lookup, financials, and system health API routes.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
import httpx

from fin_analyzer.analytics.flags import detect_flags
from fin_analyzer.analytics.peers import PeerTable, peer_stats
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.analytics.scores import compute_scores
from fin_analyzer.analytics.sentiment import load_lm_dictionary, tone
from fin_analyzer.api.schemas import (
    AnalysisResponse,
    CompanyFinancialsResponse,
    CompanyResponse,
    FactValueResponse,
    HealthResponse,
    RatioValueResponse,
)
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.edgar.facts import align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.filing_text import get_10k_sections
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import Company, find_company, load_coverage_list
from fin_analyzer.insight.llm import get_writer, ping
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
    judge_enabled = bool(cfg.judge_enabled and cfg.openrouter_api_key)

    return HealthResponse(
        sec_reachable=sec_ok,
        lmstudio_reachable=lmstudio_ok,
        openrouter_configured=openrouter_configured,
        judge_enabled=judge_enabled,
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
    """Retrieve company analysis overview with health scores, flags, and peer stats."""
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
    tone_dict: dict[str, Any] | None = None
    try:
        cache = Cache(cfg.cache_db)
        sec_client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
        raw_facts = fetch_company_facts(sec_client, company.cik)
        annual_facts = align_annual_facts(raw_facts)
        computed_ratios = compute_ratios(annual_facts)
        scores = compute_scores(annual_facts, fy)

        # Loughran-McDonald sentiment tone analysis (Task 18)
        tone_res = None
        try:
            sections = get_10k_sections(company.ticker, fy, cache=cache)
            sec_text = " ".join(v for v in sections.values() if v) if sections else ""
            if sec_text.strip():  # empty => filing text unavailable; no tone, no fabricated flag
                lm_dict = load_lm_dictionary()
                tone_res = tone(sec_text, lm_dict)
                tone_dict = tone_res.to_dict()
        except Exception:
            tone_res = None
            tone_dict = None

        flags = detect_flags(annual_facts, computed_ratios, scores, fy, tone=tone_res)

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
        tone_dict = None

    return AnalysisResponse(
        ticker=company.ticker,
        fy=fy,
        scores=scores,
        flags=[f.to_dict() for f in flags],
        peers=peers_dict,
        tone=tone_dict,
    )
