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
from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.insight.ledger import LedgerEntry
from fin_analyzer.insight.retrieval import Excerpt
from fin_analyzer.insight.sections import Section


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


FULL_REPORT_SYSTEM_PROMPT = """You are a senior financial analyst writing ONE complete annual report for retail investors / students.
Your objective is a single cohesive document covering every topic listed in the user message, in the order given. Do not just recite numbers: for each topic state the facts, then give your own assessment of what they mean and practical guidance on what an investor should do with that information.

Rules:
1. Use only numbers from the provided Financial Facts list. Copy them exactly as displayed. Never invent, round, convert or compute numbers. This applies to every sentence, including your assessment and advice: do not introduce any figure that is not in the list.
2. Never perform your own arithmetic. Describe direction in words (increased, declined, expanded, contracted, improved, deteriorated).
2b. Do not state any benchmark, threshold or rule-of-thumb number that is not in the list (for example "below 1.0x" or "above 2%"). Use words instead ("below parity", "comfortably above"). Write percentile ranks with the exact listed value, e.g. "the 35.5th percentile".
3. Be opinionated and useful. In every topic body: (a) state the key figures, (b) give a clear judgement (e.g. strong, healthy, mixed, stretched, concerning) and explain why, (c) say what would change your view or what to watch next. You may say whether the picture looks attractive or cautionary and offer practical, general guidance (what to monitor, what to investigate further, which risks deserve weight, how a long-term vs short-term investor might read it). Avoid personalised instructions such as "sell your shares", and avoid guarantees or price predictions.
4. Qualitative risk statements must be grounded in the Filing Excerpts and cite them inline using their bracketed id, e.g. [E12]. Do not cite ids that are not listed. Your own judgements need no citation, but must follow from the cited facts.
5. Output Markdown only. Use exactly one "## " heading per topic, using the exact topic title given, in the given order, followed by the topic body (roughly 130-220 words per topic: facts first, then "Assessment" and "What to watch" in plain prose or short bold-led sentences).
6. Start with a "## Executive Summary" section (roughly 100-160 words) that synthesizes the whole report and states your overall view.
7. End with a "## Bottom Line" section (roughly 80-140 words) with a clear overall assessment, the main strengths and risks, and concrete next steps for an investor researching this company.
8. Do not add any other "## " headings. Do not write a title line or preamble before the Executive Summary."""


def full_report_messages(
    company: Company,
    fy: int,
    sections: list[Section],
    entries: list[LedgerEntry],
    excerpts: list[Excerpt] | None = None,
) -> list[dict[str, str]]:
    """Build messages for the single-call full report writer.

    One ledger list covers every requested section; the user message names each topic
    with its guidance so the model writes all of them in one completion.
    """
    user_lines: list[str] = [
        f"Company: {company.name} ({company.ticker})",
        f"Fiscal Year: FY{fy}",
        "",
        "Topics (write one ## heading per topic, in this order):",
    ]
    for section in sections:
        user_lines.append(f"- {section.title} :: {section.guidance}")

    user_lines.append("")
    user_lines.append("Financial Facts (allowed numbers):")
    for entry in entries:
        user_lines.append(f"{entry.id} | {entry.label} | {entry.display} | {entry.period}")

    if excerpts:
        user_lines.append("")
        user_lines.append("Filing Excerpts (qualitative context, cite as [id]):")
        for exc in excerpts:
            user_lines.append(f"[{exc.id}] {exc.text}")

    user_lines.append("")
    user_lines.append("Write the full report now following all rules strictly:")

    return [
        {"role": "system", "content": FULL_REPORT_SYSTEM_PROMPT},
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


from fin_analyzer.insight.judge import judge_messages
