"""LLM-as-a-judge for qualitative claims verification.

Per Section 5.2 and Task 15 of Financial AI Analyzer Design Document:
- Qualitative claim verifier comparing section text against verified ledger facts and excerpts.
- JudgeVerdict data structure with claim, verdict ('supported' | 'contradicted' | 'not_verifiable'), evidence.
- judge_messages: Constructs system and user prompts requesting structured JSON output.
- judge_section: Executes completion with retry mechanism on malformed JSON, markdown-fence stripping, and strict verdict validation.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Literal

from fin_analyzer.insight.ledger import LedgerEntry
from fin_analyzer.insight.llm import LLMClient

JudgeVerdictType = Literal["supported", "contradicted", "not_verifiable"]
VALID_JUDGE_VERDICTS: frozenset[str] = frozenset(
    {"supported", "contradicted", "not_verifiable"}
)

JUDGE_SYSTEM_PROMPT = (
    "You are an impartial qualitative claim verifier comparing text against verified ledger facts and excerpts.\n"
    "Your task is to evaluate the qualitative claims made in a financial report section against the provided financial facts and excerpts.\n"
    "For each distinct factual or causal claim in the text, determine if it is:\n"
    "- 'supported': directly substantiated by the facts or excerpts.\n"
    "- 'contradicted': contradicted by the facts or excerpts.\n"
    "- 'not_verifiable': cannot be verified using only the provided facts or excerpts.\n\n"
    "You must output JSON in the following format:\n"
    '{"claims": [{"claim": "<claim text>", "verdict": "supported"|"contradicted"|"not_verifiable", "evidence": ["<id>", ...]}]}'
)


class JudgeFailed(Exception):
    """Raised when LLM-as-a-judge fails to return a valid structured verdict payload."""

    pass


@dataclass(frozen=True)
class JudgeVerdict:
    """Qualitative verdict emitted by LLM judge for a specific claim."""

    claim: str
    verdict: Literal["supported", "contradicted", "not_verifiable"]
    evidence: list[str]

    def __post_init__(self) -> None:
        if self.verdict not in VALID_JUDGE_VERDICTS:
            raise ValueError(
                f"Invalid verdict {self.verdict!r}. Must be one of {sorted(VALID_JUDGE_VERDICTS)}"
            )
        if not isinstance(self.evidence, list):
            object.__setattr__(self, "evidence", list(self.evidence))

    def to_dict(self) -> dict[str, Any]:
        """Convert verdict instance to JSON-serializable dictionary."""
        return {
            "claim": self.claim,
            "verdict": self.verdict,
            "evidence": list(self.evidence),
        }


def judge_messages(
    section_text: str,
    entries: list[LedgerEntry],
    excerpts: list[Any] | None = None,
) -> list[dict[str, str]]:
    """Build messages for the LLM judge verifying qualitative claims against ledger and excerpts.

    System prompt sets role as qualitative claim verifier comparing text against verified ledger facts and excerpts.
    User prompt includes the section text, ledger slice (id | label | display | period), and any excerpts.
    """
    user_lines = [
        "Report Section Text:",
        section_text,
        "",
        "Financial Facts (ledger slice):",
    ]
    for e in entries:
        user_lines.append(f"{e.id} | {e.label} | {e.display} | {e.period}")

    if excerpts:
        user_lines.append("")
        user_lines.append("Filing Excerpts:")
        for exc in excerpts:
            if hasattr(exc, "id") and hasattr(exc, "text"):
                exc_id = exc.id
                exc_text = exc.text
            elif isinstance(exc, dict):
                exc_id = exc.get("id", "")
                exc_text = exc.get("text", "")
            else:
                exc_id = "excerpt"
                exc_text = str(exc)
            user_lines.append(f"[{exc_id}] {exc_text}")

    user_lines.append("")
    user_lines.append("Evaluate each claim and return valid JSON.")
    return [
        {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(user_lines)},
    ]


def _clean_json_text(raw_text: str) -> str:
    """Strip markdown code fence wrapper (```json ... ``` or ``` ... ```) if present."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_verdicts(raw_text: str) -> list[JudgeVerdict]:
    """Parse JSON string into list of JudgeVerdict instances, validating schema and values."""
    cleaned = _clean_json_text(raw_text)
    data = json.loads(cleaned)

    if isinstance(data, dict):
        if "claims" not in data:
            raise ValueError("Missing required 'claims' key in JSON response")
        raw_claims = data["claims"]
        if not isinstance(raw_claims, list):
            raise ValueError("Field 'claims' must be a list")
    elif isinstance(data, list):
        raw_claims = data
    else:
        raise ValueError("Expected JSON object with 'claims' list or JSON list")

    verdicts: list[JudgeVerdict] = []
    for item in raw_claims:
        if not isinstance(item, dict):
            raise ValueError(f"Claim item must be a JSON object, got {type(item).__name__}")
        if "claim" not in item:
            raise ValueError("Missing required field 'claim' in claim item")
        if "verdict" not in item:
            raise ValueError("Missing required field 'verdict' in claim item")
        if "evidence" not in item:
            raise ValueError("Missing required field 'evidence' in claim item")

        claim_val = str(item["claim"]).strip()

        verdict_val = str(item["verdict"]).strip().lower()
        if verdict_val not in VALID_JUDGE_VERDICTS:
            raise ValueError(
                f"Invalid verdict {verdict_val!r}. Must be one of {sorted(VALID_JUDGE_VERDICTS)}"
            )

        raw_ev = item["evidence"]
        if not isinstance(raw_ev, list):
            raise ValueError("Field 'evidence' must be a list")
        ev_list = [str(e) for e in raw_ev]

        verdicts.append(
            JudgeVerdict(
                claim=claim_val,
                verdict=verdict_val,  # type: ignore[arg-type]
                evidence=ev_list,
            )
        )
    return verdicts


def judge_section(
    client: LLMClient,
    section_text: str,
    entries: list[LedgerEntry],
    excerpts: list[Any] | None = None,
) -> list[JudgeVerdict]:
    """Run qualitative claim verification using LLM-as-a-judge.

    Calls client.complete(messages=messages, json_mode=True, temperature=0.0).
    Parses JSON into list[JudgeVerdict].
    If JSON is invalid, malformed, or missing required fields, retries once with a format reminder appended to messages.
    If second call also fails, raises JudgeFailed.
    Rejects any verdict value that is not 'supported', 'contradicted', or 'not_verifiable'.
    Handles markdown-fenced json (strip ```json ... ```) gracefully.
    """
    messages = judge_messages(section_text, entries, excerpts)
    try:
        result = client.complete(messages=messages, json_mode=True, temperature=0.0)
        return _parse_verdicts(result.text)
    except Exception as first_exc:
        # Retry once with a format reminder appended to messages
        raw_text = getattr(result, "text", "") if "result" in locals() else ""
        retry_messages = list(messages)
        if raw_text:
            retry_messages.append({"role": "assistant", "content": raw_text})
        retry_messages.append(
            {
                "role": "user",
                "content": (
                    "Your previous response was invalid, malformed, or missing required fields. "
                    "Please respond ONLY with a valid JSON object matching this schema:\n"
                    '{"claims": [{"claim": "<claim text>", "verdict": "supported"|"contradicted"|"not_verifiable", "evidence": ["<id>", ...]}]}'
                ),
            }
        )
        try:
            retry_result = client.complete(
                messages=retry_messages, json_mode=True, temperature=0.0
            )
            return _parse_verdicts(retry_result.text)
        except Exception as second_exc:
            raise JudgeFailed(
                f"LLM judge failed after retry. Initial error: {first_exc}. Retry error: {second_exc}"
            ) from second_exc
