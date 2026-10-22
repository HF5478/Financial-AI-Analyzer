"""AI Insight engine for Financial AI Analyzer.

Per Section 5.2 of Financial AI Analyzer Design Document:
- Fact ledger and canonical formatting.
- Fixed report sections and guidance.
- Grounded prompts, numeric guard, LLM gateway, and section writer.
"""

from typing import TYPE_CHECKING, Any

from fin_analyzer.insight.guard import (
    CheckedMention,
    GuardResult,
    NumberMention,
    extract_numbers,
    verify_numbers,
)
from fin_analyzer.insight.judge import (
    JudgeFailed,
    JudgeVerdict,
    judge_messages,
    judge_section,
)
from fin_analyzer.insight.ledger import (
    Ledger,
    LedgerEntry,
    build_ledger,
    format_value,
)
from fin_analyzer.insight.prompts import (
    baseline_messages,
    writer_messages,
)
from fin_analyzer.insight.retrieval import (
    Excerpt,
    ExcerptIndex,
    chunk,
)
from fin_analyzer.insight.sections import (
    SECTIONS,
    SECTIONS_BY_ID,
    Section,
    get_section,
)
from fin_analyzer.insight.writer import (
    SectionReport,
    generate_section,
)

if TYPE_CHECKING:
    from fin_analyzer.insight.llm import (
        BackendUnavailable,
        LLMClient,
        LLMResult,
        get_judge,
        get_writer,
        ping,
    )

__all__ = [
    "BackendUnavailable",
    "CheckedMention",
    "Excerpt",
    "ExcerptIndex",
    "GuardResult",
    "JudgeFailed",
    "JudgeVerdict",
    "LLMClient",
    "LLMResult",
    "Ledger",
    "LedgerEntry",
    "NumberMention",
    "Section",
    "SECTIONS",
    "SECTIONS_BY_ID",
    "SectionReport",
    "baseline_messages",
    "build_ledger",
    "chunk",
    "extract_numbers",
    "format_value",
    "generate_section",
    "get_judge",
    "get_section",
    "get_writer",
    "judge_messages",
    "judge_section",
    "ping",
    "verify_numbers",
    "writer_messages",
]


def __getattr__(name: str) -> Any:
    if name in {
        "BackendUnavailable",
        "LLMClient",
        "LLMResult",
        "get_judge",
        "get_writer",
        "ping",
    }:
        import fin_analyzer.insight.llm as llm

        return getattr(llm, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
