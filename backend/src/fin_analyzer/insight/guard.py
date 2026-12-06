"""Deterministic numeric grounding guard for AI generated insights.

Per Section 5.2 and Section 4.3 of Financial AI Analyzer Design Document:
- Extract numeric mentions with exact character spans, scale normalisation,
  accounting parentheses handling, and decimals tracking.
- Classify mentions as verified, unverified, or ignored against the Fact Ledger.
- Enforce unit compatibility and scale-aware rounding tolerance.
- Compute unsupported-number rate metric for section verification.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Literal

from fin_analyzer.insight.ledger import LedgerEntry

# Allowed units per specification
UnitType = Literal["pct", "pp", "x", "USD", "plain"]
StatusType = Literal["verified", "unverified", "ignored"]


@dataclass(frozen=True)
class NumberMention:
    """A numeric mention extracted from text."""

    text: str
    start: int
    end: int
    value: float
    unit: UnitType
    decimals: int


@dataclass(frozen=True)
class CheckedMention:
    """A numeric mention verified against the fact ledger."""

    mention: NumberMention
    status: StatusType
    entry_id: str | None = None


@dataclass(frozen=True)
class GuardResult:
    """Result of running the numeric grounding guard over a text."""

    mentions: list[CheckedMention]
    unsupported_rate: float | None


# Scale keywords and suffixes
_SCALE_WORDS = r"(?:trillions?|billions?|millions?|thousands?)"
_SCALE_LETTERS = r"[kmbtKMBT]"
_SCALE_GROUP = rf"(?:{_SCALE_WORDS}|{_SCALE_LETTERS})"

# Units: pp, %, x/×
_UNIT_PP = r"(?:percentage[\s\-]points?|\bpp\b)"
_UNIT_PCT = r"(?:%|\bpercentages?\b|\bpercents?\b)"
_UNIT_X = r"[xX\u00d7]"
_UNIT_GROUP = rf"(?:{_UNIT_PP}|{_UNIT_PCT}|{_UNIT_X})"

# Prefix characters: optional sign (including unicode minus, en-dash, em-dash) and/or currency symbol
_PREFIX_CHARS = r"[\+\-\u2212\u2013\u2014]"
_STD_PREFIX = rf"(?:{_PREFIX_CHARS}\s*\$|\$\s*{_PREFIX_CHARS}|{_PREFIX_CHARS}|\$)"

# Number pattern components: commas must be followed by digits so trailing commas aren't swallowed
_NUMBER_CORE = r"(?:\d+(?:,\d+)*(?:\.\d+)?|\.\d+)"

# 1. Fiscal labels: FY2024, FY24, FY 2024, Fiscal 2024, Q1-Q4, 1Q-4Q, H1-H2
_FISCAL_PATTERN = (
    r"(?<![a-zA-Z0-9_])"
    r"(?:"
    r"(?:FY|Fiscal\s*Year|Fiscal)\s*(?:19|20)?\d{2,4}"
    r"|(?:Q[1-4]|[1-4]Q)(?:\s*(?:FY\s*)?(?:19|20)?\d{2,4})?"
    r"|(?:H[1-2]|[1-2]H)(?:\s*(?:FY\s*)?(?:19|20)?\d{2,4})?"
    r")"
    r"(?![a-zA-Z0-9_])"
)

# 2. Ordinals: 1st, 2nd, 3rd, 4th, etc.
_ORDINAL_PATTERN = r"(?<![a-zA-Z0-9_])\d+(?:\.\d+)?(?:st|nd|rd|th)(?![a-zA-Z0-9_])"

# 3. Parentheses accounting numbers: e.g. (45.0) million, ($45.0) million, ($45.0 million), (45.0)
_PAREN_PREFIX = rf"(?:\$?\s*{_PREFIX_CHARS}|\$|{_PREFIX_CHARS}\s*\$?)"
_PAREN_PATTERN = (
    r"(?<![a-zA-Z0-9_])"
    rf"\(\s*(?:{_PAREN_PREFIX}\s*)?"
    rf"{_NUMBER_CORE}"
    rf"(?:\s*{_SCALE_GROUP})?"
    rf"(?:\s*{_UNIT_GROUP})?\s*\)"
    rf"(?:\s*{_SCALE_GROUP})?"
    rf"(?:\s*{_UNIT_GROUP})?"
    r"(?![a-zA-Z0-9_])"
)

# 4. Standard numbers
_STD_NUMBER_PATTERN = (
    r"(?<![a-zA-Z0-9_])"
    rf"(?:{_STD_PREFIX}\s*)?"
    rf"{_NUMBER_CORE}"
    rf"(?:\s*{_SCALE_GROUP})?"
    rf"(?:\s*{_UNIT_GROUP})?"
    r"(?![a-zA-Z0-9_])"
)

# Unified tokenizer regex
_TOKENIZER_RE = re.compile(
    rf"({_FISCAL_PATTERN})|({_ORDINAL_PATTERN})|({_PAREN_PATTERN})|({_STD_NUMBER_PATTERN})",
    re.IGNORECASE,
)


def _extract_scale(text: str) -> float:
    """Extract numeric scale multiplier from string."""
    if re.search(r"\btrillions?\b", text, re.IGNORECASE):
        return 1e12
    if re.search(r"\bbillions?\b", text, re.IGNORECASE):
        return 1e9
    if re.search(r"\bmillions?\b", text, re.IGNORECASE):
        return 1e6
    if re.search(r"\bthousands?\b", text, re.IGNORECASE):
        return 1e3

    # Single-letter scale suffix attached to digit or closing parenthesis
    if re.search(r"(?:[\d\)]\s*)[tT]\b", text):
        return 1e12
    if re.search(r"(?:[\d\)]\s*)[bB]\b", text):
        return 1e9
    if re.search(r"(?:[\d\)]\s*)[mM]\b", text):
        return 1e6
    if re.search(r"(?:[\d\)]\s*)[kK]\b", text):
        return 1e3

    return 1.0


def _extract_unit(text: str) -> UnitType:
    """Determine canonical unit for numeric mention."""
    if re.search(r"(?:percentage[\s\-]points?|\bpp\b)", text, re.IGNORECASE):
        return "pp"
    if re.search(r"(?:%|\bpercentages?\b|\bpercents?\b)", text, re.IGNORECASE):
        return "pct"
    if re.search(r"(?:[\d\)]\s*)[xX\u00d7]\b|(?:[\d\)]\s*)\u00d7", text):
        return "x"
    if "$" in text:
        return "USD"
    return "plain"


def _is_fiscal_label(text: str) -> bool:
    """Check if token is a fiscal period label (FY2024, Q4, etc.)."""
    return bool(
        re.search(
            r"^(?:FY|Fiscal\s*Year|Fiscal)\s*(?:19|20)?\d{2,4}$"
            r"|^(?:Q[1-4]|[1-4]Q)(?:\s*(?:FY\s*)?(?:19|20)?\d{2,4})?$"
            r"|^(?:H[1-2]|[1-2]H)(?:\s*(?:FY\s*)?(?:19|20)?\d{2,4})?$",
            text.strip(),
            re.IGNORECASE,
        )
    )


def _is_ordinal(text: str) -> bool:
    """Check if token is an ordinal number (1st, 2nd, etc.)."""
    return bool(re.search(r"^\d+(?:st|nd|rd|th)$", text.strip(), re.IGNORECASE))


def extract_numbers(text: str) -> list[NumberMention]:
    """Extract numeric mentions from text with character spans, values, units, and decimals."""
    mentions: list[NumberMention] = []

    for match in _TOKENIZER_RE.finditer(text):
        raw_text = match.group(0)
        start, end = match.start(), match.end()

        # Group 1: Fiscal label (FY2024, Q4, etc.)
        if match.group(1) is not None:
            num_match = re.search(r"\d+", raw_text)
            val = float(num_match.group(0)) if num_match else 0.0
            mentions.append(
                NumberMention(
                    text=raw_text,
                    start=start,
                    end=end,
                    value=val,
                    unit="plain",
                    decimals=0,
                )
            )
            continue

        # Group 2: Ordinal (1st, 2nd, 3rd, etc.)
        if match.group(2) is not None:
            # A decimal ordinal such as "35.5th" is a percentile rank: check it as a percentage
            # against the ledger instead of splitting it into "35" and ".5th".
            if "." in raw_text:
                digits = re.match(r"\d+\.\d+", raw_text)
                if digits:
                    mentions.append(
                        NumberMention(
                            text=raw_text,
                            start=start,
                            end=end,
                            value=float(digits.group(0)),
                            unit="pct",
                            decimals=len(digits.group(0).split(".")[1]),
                        )
                    )
                    continue
            num_match = re.search(r"\d+", raw_text)
            val = float(num_match.group(0)) if num_match else 0.0
            mentions.append(
                NumberMention(
                    text=raw_text,
                    start=start,
                    end=end,
                    value=val,
                    unit="plain",
                    decimals=0,
                )
            )
            continue

        # Group 3: Parentheses accounting number (e.g. (45.0) million, ($45.0) million)
        if match.group(3) is not None:
            scale = _extract_scale(raw_text)
            unit = _extract_unit(raw_text)
            num_match = re.search(r"(?:\d+(?:,\d+)*(?:\.\d+)?|\.\d+)", raw_text)
            if not num_match:
                continue
            digit_str = num_match.group(0)
            decimals = len(digit_str.split(".")[1]) if "." in digit_str else 0
            raw_val = float(digit_str.replace(",", ""))
            value = -1.0 * abs(raw_val) * scale
            mentions.append(
                NumberMention(
                    text=raw_text,
                    start=start,
                    end=end,
                    value=value,
                    unit=unit,
                    decimals=decimals,
                )
            )
            continue

        # Group 4: Standard number
        if match.group(4) is not None:
            scale = _extract_scale(raw_text)
            unit = _extract_unit(raw_text)
            num_match = re.search(r"(?:\d+(?:,\d+)*(?:\.\d+)?|\.\d+)", raw_text)
            if not num_match:
                continue
            digit_str = num_match.group(0)
            decimals = len(digit_str.split(".")[1]) if "." in digit_str else 0
            raw_val = float(digit_str.replace(",", ""))

            prefix_str = raw_text[: num_match.start()]
            is_neg = any(s in prefix_str for s in ("-", "\u2212", "\u2013", "\u2014"))
            value = (-abs(raw_val) if is_neg else raw_val) * scale

            mentions.append(
                NumberMention(
                    text=raw_text,
                    start=start,
                    end=end,
                    value=value,
                    unit=unit,
                    decimals=decimals,
                )
            )

    return mentions


def verify_numbers(text: str, entries: list[LedgerEntry]) -> GuardResult:
    """Verify extracted numeric mentions against a list of ledger entries.

    Classification rules:
    - Ignored:
      a) 4-digit integers 1990-2100 with unit "plain" (calendar years).
      b) Fiscal period labels (e.g. FY2024, FY24, Q4).
      c) Ordinals (1st, 2nd, 3rd, 4th...).
      d) Unitless integers <= 12 matching no ledger entry.
    - Verified:
      Matches a ledger entry with compatible unit and difference within rounding tolerance.
      Comparing absolute values (loss amounts match negative or positive statements).
    - Unverified:
      Checkable numeric mention with no matching ledger entry.
    """
    mentions = extract_numbers(text)
    checked_mentions: list[CheckedMention] = []

    for mention in mentions:
        # Rule a: 4-digit calendar years 1990-2100 without unit
        is_year = (
            mention.unit == "plain"
            and mention.decimals == 0
            and 1990 <= mention.value <= 2100
            and mention.value == int(mention.value)
            and not ("$" in mention.text or "%" in mention.text)
        )
        if is_year:
            checked_mentions.append(
                CheckedMention(mention=mention, status="ignored", entry_id=None)
            )
            continue

        # Rule b: Fiscal period labels
        if _is_fiscal_label(mention.text):
            checked_mentions.append(
                CheckedMention(mention=mention, status="ignored", entry_id=None)
            )
            continue

        # Rule c: Ordinals
        if _is_ordinal(mention.text):
            checked_mentions.append(
                CheckedMention(mention=mention, status="ignored", entry_id=None)
            )
            continue

        # Check unit compatibility with ledger entries
        scale = _extract_scale(mention.text)
        if mention.unit == "USD":
            compat_units = {"USD", "USD/shares"}
        elif mention.unit == "pct":
            compat_units = {"pct"}
        elif mention.unit == "pp":
            compat_units = {"pp"}
        elif mention.unit == "x":
            compat_units = {"x"}
        elif mention.unit == "plain":
            compat_units = {"USD", "score", "count", "shares", "plain", "days"} if scale > 1.0 else {"score", "count", "shares", "plain", "days"}
        else:
            compat_units = set()

        # Tolerance: half a unit of the last digit shown, times scale
        tolerance = 0.5 * (10.0 ** (-mention.decimals)) * scale
        epsilon = 1e-12 * scale

        best_entry: LedgerEntry | None = None
        best_diff = float("inf")

        for entry in entries:
            if entry.unit not in compat_units:
                continue
            if math.isnan(entry.value):
                continue

            # Compare absolute values (direction is qualitative)
            diff = abs(abs(mention.value) - abs(entry.value))
            if diff <= tolerance + epsilon:
                # Closest match, earlier entry breaks ties
                if diff < best_diff - 1e-12:
                    best_diff = diff
                    best_entry = entry

        # Contextual fiscal year alignment: if an entry was matched and text uniquely specifies
        # a fiscal year (e.g. "In FY2024..."), align with the entry for that fiscal year if present
        if best_entry is not None and re.search(r"\.FY\d{4}$", best_entry.id):
            fy_matches = re.findall(r"\bFY(\d{4})\b", text, re.IGNORECASE)
            if fy_matches:
                unique_fys = set(fy_matches)
                if len(unique_fys) == 1:
                    target_fy = next(iter(unique_fys))
                    candidate_id = re.sub(r"\.FY\d{4}$", f".FY{target_fy}", best_entry.id)
                    for e in entries:
                        if e.id == candidate_id:
                            best_entry = e
                            break

        if best_entry is not None:
            checked_mentions.append(
                CheckedMention(
                    mention=mention,
                    status="verified",
                    entry_id=best_entry.id,
                )
            )
        else:
            # Rule d: Unitless integer <= 12 matching no ledger entry -> ignored
            is_unitless_int_le_12 = (
                mention.unit == "plain"
                and mention.decimals == 0
                and mention.value == int(mention.value)
                and 0 <= abs(mention.value) <= 12
            )
            if is_unitless_int_le_12:
                checked_mentions.append(
                    CheckedMention(mention=mention, status="ignored", entry_id=None)
                )
            else:
                checked_mentions.append(
                    CheckedMention(mention=mention, status="unverified", entry_id=None)
                )

    verified_count = sum(1 for m in checked_mentions if m.status == "verified")
    unverified_count = sum(1 for m in checked_mentions if m.status == "unverified")
    checkable_count = verified_count + unverified_count

    unsupported_rate = (
        unverified_count / checkable_count if checkable_count > 0 else None
    )

    return GuardResult(mentions=checked_mentions, unsupported_rate=unsupported_rate)
