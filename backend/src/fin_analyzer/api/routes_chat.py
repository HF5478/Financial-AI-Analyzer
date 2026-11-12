"""Grounded chat Q&A API route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from fin_analyzer.api.routes_companies import get_coverage_list
from fin_analyzer.api.routes_report import _resolve_settings
from fin_analyzer.api.schemas import ChatRequest, ChatResponse, MentionResponse
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.insight.chat import answer_question
from fin_analyzer.insight.llm import BackendUnavailable

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/companies/{ticker}/chat", response_model=ChatResponse)
def chat_with_company(
    ticker: str,
    body: ChatRequest,
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    """Answer a question about a company using only ledger facts and 10-K excerpts."""
    matches = [c for c in get_coverage_list() if c.ticker.upper() == ticker.strip().upper()]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    if not body.question.strip():
        raise HTTPException(status_code=422, detail="Question must not be blank")

    try:
        result = answer_question(
            company=matches[0],
            fy=body.fy,
            question=body.question,
            backend=body.backend,
            history=[t.model_dump() for t in body.history],
            settings=_resolve_settings(settings),
        )
    except BackendUnavailable as err:
        raise HTTPException(
            status_code=503, detail=f"Backend '{err.backend}' unavailable: {err}"
        ) from err
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err

    return ChatResponse(
        answer=result.answer,
        mentions=[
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
            for m in result.mentions
        ],
        unsupported_rate=result.unsupported_rate,
        model=result.model,
        latency_s=result.latency_s,
        cited_ids=result.cited_ids,
    )
