"""Pydantic schemas for the Financial AI Analyzer REST API.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """System health and backend reachability status."""

    sec_reachable: bool
    lmstudio_reachable: bool
    openrouter_configured: bool
    judge_enabled: bool


class CompanyResponse(BaseModel):
    """Company coverage_list search result item."""

    ticker: str
    name: str
    cik: int
    sic: int
    sic_description: str


class FactValueResponse(BaseModel):
    """Canonical XBRL fact value for a fiscal year."""

    item: str
    fiscal_year: int
    value: float
    unit: str
    concept: str
    accession: str
    period_end: str


class RatioValueResponse(BaseModel):
    """Financial ratio value and status."""

    value: float | None
    unit: str
    status: str
    inputs: dict[str, float]


class CompanyFinancialsResponse(BaseModel):
    """Aligned financial facts and computed ratios per fiscal year."""

    ticker: str
    fiscal_years: list[int]
    facts: dict[int, dict[str, FactValueResponse]]
    ratios: dict[int, dict[str, RatioValueResponse]]


class AnalysisResponse(BaseModel):
    """Company analysis overview (health scores, red flags, peers, tone)."""

    ticker: str
    fy: int
    scores: dict[str, Any] = Field(default_factory=dict)
    flags: list[Any] = Field(default_factory=list)
    peers: dict[str, Any] = Field(default_factory=dict)
    tone: Any | None = None


class SectionItemResponse(BaseModel):
    """Report section definition item."""

    id: str
    title: str
    available: bool = True


class GenerateReportRequest(BaseModel):
    """Payload to request section insight generation."""

    fy: int
    backend: Literal["local", "openrouter"] = "local"
    judge: bool = False


class MentionResponse(BaseModel):
    """Verified or unverified numeric mention with character span."""

    text: str
    start: int
    end: int
    value: float
    unit: str
    decimals: int
    status: Literal["verified", "unverified", "ignored"]
    entry_id: str | None = None


class JudgeVerdictResponse(BaseModel):
    """LLM-as-a-judge qualitative claim verdict."""

    claim: str
    verdict: Literal["supported", "contradicted", "not_verifiable"]
    evidence: list[str] = Field(default_factory=list)


class ExcerptResponse(BaseModel):
    """Qualitative 10-K text excerpt item."""

    id: str
    item: str
    text: str


class SectionReportResponse(BaseModel):
    """Verified section report output."""

    section_id: str
    text: str
    mentions: list[MentionResponse]
    unsupported_rate: float | None
    verdicts: list[JudgeVerdictResponse] | None = None
    model: str
    latency_s: float
    judged: bool
    excerpts: list[ExcerptResponse] | None = None


class ChatTurn(BaseModel):
    """One prior chat turn."""

    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """Payload for grounded chat Q&A."""

    question: str = Field(min_length=1, max_length=1000)
    fy: int
    backend: Literal["local", "openrouter"] = "local"
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class ChatResponse(BaseModel):
    """Verified chat answer."""

    answer: str
    mentions: list[MentionResponse]
    unsupported_rate: float | None
    model: str
    latency_s: float
    cited_ids: list[str] = Field(default_factory=list)
