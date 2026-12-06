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
    gemini_configured: bool = False


class CompanyResponse(BaseModel):
    """Company coverage_list search result item."""

    ticker: str
    name: str
    cik: int
    sic: int
    sic_description: str


class SectorGroupResponse(BaseModel):
    """Coverage companies sharing a SIC major group (first two SIC digits), for the sector heat map."""

    sector: str
    sic_group: str
    count: int
    companies: list[CompanyResponse]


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


class ToneResultResponse(BaseModel):
    """Loughran-McDonald counts and scores for one text section."""

    positive: int
    negative: int
    uncertainty: int
    words: int
    net_tone: float | None
    uncertainty_share: float | None


class RiskIntensityResponse(BaseModel):
    """Negative and uncertainty words per 1,000 words of Item 1A (risk factors)."""

    negative_per_1k: float | None
    uncertainty_per_1k: float | None
    words: int


class ToneHistoryItemResponse(BaseModel):
    """Item 7 net tone for one fiscal year."""

    fy: int
    net_tone: float | None
    words: int


def _empty_tone_result() -> ToneResultResponse:
    return ToneResultResponse(
        positive=0,
        negative=0,
        uncertainty=0,
        words=0,
        net_tone=None,
        uncertainty_share=None,
    )


def _empty_risk_intensity() -> RiskIntensityResponse:
    return RiskIntensityResponse(negative_per_1k=None, uncertainty_per_1k=None, words=0)


class ToneAnalysisResponse(BaseModel):
    """Management tone block. Main tone is Item 7 (MD&A) only; Item 1A is reported separately.

    The defaults describe "no filing text": nothing is available and nothing is shown as 0.
    """

    item7: ToneResultResponse = Field(default_factory=_empty_tone_result)
    item7_available: bool = False
    risk_1a: RiskIntensityResponse = Field(default_factory=_empty_risk_intensity)
    history: list[ToneHistoryItemResponse] = Field(default_factory=list)
    peer_median: float | None = None
    peer_count: int = 0
    change_vs_prior: float | None = None


class AnalysisResponse(BaseModel):
    """Company analysis overview (health scores, red flags, peers)."""

    ticker: str
    fy: int
    scores: dict[str, Any] = Field(default_factory=dict)
    flags: list[Any] = Field(default_factory=list)
    peers: dict[str, Any] = Field(default_factory=dict)


class SectionItemResponse(BaseModel):
    """Report section definition item."""

    id: str
    title: str
    available: bool = True


class GenerateReportRequest(BaseModel):
    """Payload to request section insight generation."""

    fy: int
    backend: Literal["local", "openrouter", "gemini"] = "local"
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


class FullReportRequest(BaseModel):
    """Payload to generate the single consolidated report."""

    fy: int | None = None
    backend: Literal["local", "openrouter", "gemini"] = "local"
    judge: bool = False
    refresh: bool = False


class FullReportSectionStat(BaseModel):
    """Per-heading numeric verification for the consolidated report."""

    id: str
    title: str
    numbers_cited: int
    verified: int
    unverified: list[str]


class FullReportTotals(BaseModel):
    """Whole-report numeric and judge totals."""

    numbers_cited: int
    verified: int
    unverified: int
    unverified_mentions: list[str]
    verified_pct: float | None
    unsupported_rate: float | None
    word_count: int
    sections_expected: int
    sections_found: int
    missing_sections: list[str]
    judged: bool
    verdict_counts: dict[str, int] | None = None


class FullReportResponse(BaseModel):
    """One consolidated, verified Markdown report."""

    ticker: str
    fy: int
    markdown: str
    sections: list[FullReportSectionStat]
    totals: FullReportTotals
    model: str
    latency_ms: int
    generated_at: str
    cached: bool
    mentions: list[MentionResponse]
    excerpts: list[ExcerptResponse] | None = None
    verdicts: list[JudgeVerdictResponse] | None = None


class ChatTurn(BaseModel):
    """One prior chat turn."""

    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """Payload for grounded chat Q&A."""

    question: str = Field(min_length=1, max_length=1000)
    fy: int
    backend: Literal["local", "openrouter", "gemini"] = "local"
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class ChatResponse(BaseModel):
    """Verified chat answer."""

    answer: str
    mentions: list[MentionResponse]
    unsupported_rate: float | None
    model: str
    latency_s: float
    cited_ids: list[str] = Field(default_factory=list)
