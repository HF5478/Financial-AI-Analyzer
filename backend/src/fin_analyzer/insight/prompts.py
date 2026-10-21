"""Prompt templates and message builders for the AI insight generator.

Per Section 5.2 of Financial AI Analyzer Design Document:
- writer_messages: grounded prompt containing the section ledger slice,
  strict rules (no arithmetic, copy exact display, no investment advice, 120-200 words),
  and optional 10-K qualitative excerpts.
- baseline_messages: unconstrained baseline prompt (B0 evaluation condition)
  supplying raw statement values without ledger grounding.
- judge_messages: prompt for LLM-as-a-judge qualitative verification.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fin_analyzer.edgar.facts import FactValue
from fin_analyzer.edgar.universe import Company
from fin_analyzer.insight.ledger import LedgerEntry
from fin_analyzer.insight.sections import Section


@dataclass(frozen=True)
class Excerpt:
    """Qualitative text excerpt from a 10-K filing item (e.g. Item 1A Risk Factors or Item 7 MD&A)."""

    id: str
    item: str
    text: str


WRITER_SYSTEM_PROMPT = """You are a professional financial analyst writing an educational report for retail investors / students.
Your objective is to provide a clear, factual, and accessible analysis for the specified section of the company's financial report.

Strict Rules:
1. Use only numbers from the provided list.
2. Copy them exactly as displayed in the list.
3. Never compute new numbers or perform your own arithmetic.
4. Describe direction in words (e.g., increased, declined, expanded, contracted, improved, deteriorated).
5. No investment advice and no buy/sell recommendations.
6. Length: strictly 120–200 words (120-200 words)."""


BASELINE_SYSTEM_PROMPT = """You are a professional financial analyst writing an educational report for retail investors / students.
Your objective is to write an objective analysis of the company's financial performance for the specified section.

Rules:
1. Target length: strictly 120–200 words (120-200 words).
2. No investment advice and no buy/sell recommendations."""


def writer_messages(
    company: Company,
    fy: int,
    section: Section,
    entries: list[LedgerEntry],
    excerpts: list[Excerpt] | None = None,
) -> list[dict[str, str]]:
    """Build messages for the grounded section writer (Condition B1).

    System prompt enforces role, word count, no advice, and arithmetic prohibition.
    User prompt provides company metadata, section guidance, every ledger entry formatted as:
    `id | label | display | period`, and any optional filing excerpts.
    """
    user_lines: list[str] = [
        f"Company: {company.name} ({company.ticker})",
        f"Fiscal Year: FY{fy}",
        f"Section: {section.title}",
        f"Guidance: {section.guidance}",
        "",
        "Financial Facts (allowed numbers):",
    ]

    for entry in entries:
        user_lines.append(f"{entry.id} | {entry.label} | {entry.display} | {entry.period}")

    if excerpts:
        user_lines.append("")
        user_lines.append("Filing Excerpts (qualitative context):")
        for exc in excerpts:
            exc_id = getattr(exc, "id", None) if hasattr(exc, "id") else exc.get("id")
            exc_text = getattr(exc, "text", None) if hasattr(exc, "text") else exc.get("text")
            user_lines.append(f"[{exc_id}] {exc_text}")

    user_lines.append("")
    user_lines.append("Write the section analysis now following all rules strictly:")

    return [
        {"role": "system", "content": WRITER_SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(user_lines)},
    ]


def baseline_messages(
    company: Company,
    fy: int,
    section: Section,
    raw_facts: dict[str, FactValue] | dict[str, Any],
) -> list[dict[str, str]]:
    """Build messages for the unconstrained baseline writer (Condition B0).

    Used for evaluation experiments comparing unconstrained generation vs ledger-grounded generation.
    Supplies raw uncomputed statement values.
    """
    user_lines: list[str] = [
        f"Company: {company.name} ({company.ticker})",
        f"Fiscal Year: FY{fy}",
        f"Section: {section.title}",
        f"Guidance: {section.guidance}",
        "",
        "Raw Financial Facts:",
    ]

    for item_name, fact in raw_facts.items():
        if hasattr(fact, "value"):
            unit_str = f" {fact.unit}" if getattr(fact, "unit", None) else ""
            user_lines.append(f"{item_name}: {fact.value}{unit_str}")
        elif isinstance(fact, dict) and "value" in fact:
            unit_str = f" {fact.get('unit')}" if fact.get("unit") else ""
            user_lines.append(f"{item_name}: {fact['value']}{unit_str}")
        else:
            user_lines.append(f"{item_name}: {fact}")

    user_lines.append("")
    user_lines.append("Write the section analysis now:")

    return [
        {"role": "system", "content": BASELINE_SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(user_lines)},
    ]


def judge_messages(
    section_text: str,
    entries: list[LedgerEntry],
    excerpts: list[Excerpt] | None = None,
) -> list[dict[str, str]]:
    """Build messages for the LLM judge verifying qualitative claims against ledger and excerpts."""
    sys_prompt = (
        "You are an impartial financial fact-checking judge.\n"
        "Your task is to evaluate the qualitative claims made in a financial report section against the provided financial facts and excerpts.\n"
        "For each distinct factual or causal claim in the text, determine if it is:\n"
        "- 'supported': directly substantiated by the facts or excerpts.\n"
        "- 'contradicted': contradicted by the facts or excerpts.\n"
        "- 'not_verifiable': cannot be verified using only the provided facts or excerpts.\n\n"
        "Respond with a JSON object containing a 'claims' array of objects:\n"
        '{"claims": [{"claim": "<claim text>", "verdict": "supported"|"contradicted"|"not_verifiable", "evidence": ["<id>", ...]}]}'
    )
    user_lines = [
        "Report Section Text:",
        section_text,
        "",
        "Allowed Financial Facts:",
    ]
    for e in entries:
        user_lines.append(f"{e.id} | {e.label} | {e.display} | {e.period}")
    if excerpts:
        user_lines.append("")
        user_lines.append("Filing Excerpts:")
        for exc in excerpts:
            exc_id = getattr(exc, "id", None) if hasattr(exc, "id") else exc.get("id")
            exc_text = getattr(exc, "text", None) if hasattr(exc, "text") else exc.get("text")
            user_lines.append(f"[{exc_id}] {exc_text}")
    user_lines.append("")
    user_lines.append("Evaluate each claim and return valid JSON.")
    return [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": "\n".join(user_lines)},
    ]
