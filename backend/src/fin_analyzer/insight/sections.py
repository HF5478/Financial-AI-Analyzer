"""Fixed report sections and guidance definitions.

Per Section 4.4 and Section 5.1 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    """Report section definition with tag filtering and writer guidance."""

    id: str
    title: str
    tags: set[str]
    guidance: str

    def __post_init__(self) -> None:
        if not isinstance(self.tags, set):
            object.__setattr__(self, "tags", set(self.tags))

    def __hash__(self) -> int:
        return hash((self.id, self.title, frozenset(self.tags), self.guidance))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Section):
            return False
        return (
            self.id == other.id
            and self.title == other.title
            and self.tags == other.tags
            and self.guidance == other.guidance
        )


SECTIONS: list[Section] = [
    Section(
        id="overview",
        title="Executive Overview",
        tags={"overview"},
        guidance="Summarize overall company performance, strategic highlights, and top-level financial trajectory.",
    ),
    Section(
        id="profitability",
        title="Profitability & Margins",
        tags={"profitability"},
        guidance="Analyze revenue, gross margin, operating margin, net margin, and return on equity (ROE) trends.",
    ),
    Section(
        id="liquidity",
        title="Liquidity & Working Capital",
        tags={"liquidity"},
        guidance="Evaluate short-term liquidity, working capital health, cash reserves, and current and quick ratios.",
    ),
    Section(
        id="leverage",
        title="Solvency & Capital Structure",
        tags={"leverage", "solvency"},
        guidance="Assess capital structure, long-term debt obligations, debt-to-equity ratio, and interest coverage.",
    ),
    Section(
        id="efficiency",
        title="Operating Efficiency",
        tags={"efficiency"},
        guidance="Review operating asset turnover, inventory turnover, and days sales outstanding (DSO).",
    ),
    Section(
        id="cash_flow",
        title="Cash Flow & Capital Allocation",
        tags={"cash_flow"},
        guidance="Examine operating cash flow generation, capital expenditures (capex), free cash flow, and cash conversion.",
    ),
    Section(
        id="health_scores",
        title="Financial Health & Distress Scores",
        tags={"health_scores", "scores"},
        guidance="Discuss composite financial health and distress indicators such as Altman Z-Score and Piotroski F-Score.",
    ),
    Section(
        id="peers",
        title="Industry Peer Benchmarking",
        tags={"peers"},
        guidance="Benchmark profitability, margin profiles, and operational performance against industry peers.",
    ),
    Section(
        id="red_flags",
        title="Red Flags & Risk Signals",
        tags={"red_flags", "flags"},
        guidance="Highlight potential warning signs, margin compression, accounting divergences, or liquidity strain.",
    ),
    Section(
        id="risks",
        title="Qualitative Risk Factors",
        tags={"risks", "risk_factors"},
        guidance="Synthesize qualitative operational, macroeconomic, and regulatory risk disclosures from 10-K filings.",
    ),
]

SECTIONS_BY_ID: dict[str, Section] = {s.id: s for s in SECTIONS}


def get_section(section_id: str) -> Section:
    """Retrieve section definition by id, raising KeyError if not found."""
    if section_id not in SECTIONS_BY_ID:
        raise KeyError(f"Unknown report section id: '{section_id}'")
    return SECTIONS_BY_ID[section_id]
