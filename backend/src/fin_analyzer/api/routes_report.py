"""Report section definitions and insight generation API routes.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException

from fin_analyzer.api.routes_companies import get_coverage_list
from fin_analyzer.api.schemas import (
    ExcerptResponse,
    FullReportRequest,
    FullReportResponse,
    GenerateReportRequest,
    JudgeVerdictResponse,
    MentionResponse,
    SectionItemResponse,
    SectionReportResponse,
)
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.insight.full_report import generate_full_report, get_cached_full_report
from fin_analyzer.insight.llm import BackendUnavailable
from fin_analyzer.insight.sections import SECTIONS, SECTIONS_BY_ID
from fin_analyzer.insight.writer import generate_section

router = APIRouter(prefix="/api", tags=["report"])


def _resolve_settings(settings: Settings) -> Settings:
    """Resolve active settings allowing both FastAPI dependency overrides and module monkeypatching."""
    current = get_settings()
    if current is not settings:
        return current
    return settings


@router.get("/report/sections", response_model=list[SectionItemResponse])
def get_report_sections() -> list[SectionItemResponse]:
    """Return list of available insight report sections."""
    return [
        SectionItemResponse(id=s.id, title=s.title, available=True)
        for s in SECTIONS
    ]


@router.get(
    "/companies/{ticker}/report",
    response_model=FullReportResponse,
)
def get_saved_company_report(
    ticker: str,
    fy: int | None = None,
    backend: Literal["local", "openrouter", "gemini"] = "local",
    judge: bool = False,
    settings: Settings = Depends(get_settings),
) -> FullReportResponse:
    """Return an already-generated report from the cache without calling a model.

    404 when nothing is saved (never generated, expired after 7 days, or settings differ).
    """
    coverage_list = get_coverage_list()
    matches = [c for c in coverage_list if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    company = matches[0]
    year = fy if fy is not None else date.today().year - 1
    payload = get_cached_full_report(
        company.ticker, year, backend, judge, settings=_resolve_settings(settings)
    )
    if payload is None:
        raise HTTPException(status_code=404, detail="No saved report")
    return FullReportResponse(**payload)


@router.post(
    "/companies/{ticker}/report",
    response_model=FullReportResponse,
)
def generate_company_full_report(
    ticker: str,
    body: FullReportRequest,
    settings: Settings = Depends(get_settings),
) -> FullReportResponse:
    """Generate one consolidated, verified report covering every section topic in a single LLM call.

    Cached per company, fiscal year and model for 7 days; pass refresh=true to regenerate.
    fy defaults to the latest completed fiscal year (current year minus one).
    """
    coverage_list = get_coverage_list()
    matches = [c for c in coverage_list if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    company = matches[0]

    fy = body.fy if body.fy is not None else date.today().year - 1
    cfg = _resolve_settings(settings)
    try:
        payload = generate_full_report(
            ticker=company.ticker,
            fy=fy,
            backend=body.backend,
            judge=body.judge,
            refresh=body.refresh,
            company=company,
            settings=cfg,
        )
    except BackendUnavailable as err:
        raise HTTPException(
            status_code=503,
            detail=f"Backend '{err.backend}' unavailable: {err}",
        ) from err
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err

    return FullReportResponse(**payload)


@router.post(
    "/companies/{ticker}/report/{section_id}",
    response_model=SectionReportResponse,
)
def generate_company_report_section(
    ticker: str,
    section_id: str,
    body: GenerateReportRequest,
    settings: Settings = Depends(get_settings),
) -> SectionReportResponse:
    """Generate a grounded and verified insight report section."""
    # 1. Validate section_id
    if section_id not in SECTIONS_BY_ID:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown report section id: '{section_id}'",
        )

    # 2. Case-insensitive ticker lookup
    coverage_list = get_coverage_list()
    matches = [c for c in coverage_list if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"Company '{ticker}' not found",
        )
    company = matches[0]

    # 3. Invoke generate_section
    cfg = _resolve_settings(settings)
    try:
        report = generate_section(
            ticker=company.ticker,
            fy=body.fy,
            section_id=section_id,
            backend=body.backend,
            judge=body.judge,
            settings=cfg,
        )
    except BackendUnavailable as err:
        raise HTTPException(
            status_code=503,
            detail=f"Backend '{err.backend}' unavailable: {err}",
        ) from err
    except KeyError as err:
        raise HTTPException(
            status_code=404,
            detail=str(err),
        ) from err

    # 4. Transform to SectionReportResponse
    mentions = [
        MentionResponse(
            text=m.mention.text,
            start=m.mention.start,
            end=m.mention.end,
            value=m.mention.value,
            unit=m.mention.unit,
            decimals=m.mention.decimals,
            status=m.status,
            entry_id=m.entry_id,
        )
        for m in report.mentions
    ]

    verdicts: list[JudgeVerdictResponse] | None = None
    if report.verdicts is not None:
        verdicts = [
            JudgeVerdictResponse(
                claim=v.claim,
                verdict=v.verdict,
                evidence=v.evidence,
            )
            for v in report.verdicts
        ]

    excerpts: list[ExcerptResponse] | None = None
    if report.excerpts is not None:
        excerpts = [
            ExcerptResponse(
                id=e.id,
                item=e.item,
                text=e.text,
            )
            for e in report.excerpts
        ]

    return SectionReportResponse(
        section_id=report.section_id,
        text=report.text,
        mentions=mentions,
        unsupported_rate=report.unsupported_rate,
        verdicts=verdicts,
        model=report.model,
        latency_s=report.latency_s,
        judged=report.judged,
        excerpts=excerpts,
    )
