"""AI Insight engine for Financial AI Analyzer.

Per Section 5.2 of Financial AI Analyzer Design Document:
- Fact ledger and canonical formatting.
- Fixed report sections and guidance.
- Grounded prompts, numeric guard, LLM gateway, and section writer.
"""

from fin_analyzer.insight.ledger import (
    Ledger,
    LedgerEntry,
    build_ledger,
    format_value,
)
from fin_analyzer.insight.sections import (
    SECTIONS,
    SECTIONS_BY_ID,
    Section,
    get_section,
)

__all__ = [
    "Ledger",
    "LedgerEntry",
    "Section",
    "SECTIONS",
    "SECTIONS_BY_ID",
    "build_ledger",
    "format_value",
    "get_section",
]
