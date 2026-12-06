"""Regression tests for why report figures were flagged unverified, and for citation excerpts."""

from __future__ import annotations

from fin_analyzer.insight.full_report import _merge_headings, _supported_by_excerpt, _with_excerpt_support
from fin_analyzer.insight.guard import extract_numbers, verify_numbers
from fin_analyzer.insight.ledger import LedgerEntry, format_value
from fin_analyzer.insight.retrieval import Excerpt


def _entry(id_: str, value: float, unit: str, display: str) -> LedgerEntry:
    return LedgerEntry(
        id=id_, label=id_, value=value, unit=unit, period="FY2025", display=display, source="test", tags=("peers",)
    )


def test_decimal_ordinal_is_one_percentile_mention_and_verifies() -> None:
    text = "Asset turnover is in the 35.5th percentile versus peers."
    mentions = [m for m in extract_numbers(text) if m.text != "FY2025"]
    assert [(m.text, m.value, m.unit, m.decimals) for m in mentions] == [("35.5th", 35.5, "pct", 1)]

    result = verify_numbers(text, [_entry("asset_turnover.peer_percentile.FY2025", 35.5, "pct", "35.5%")])
    assert [m.status for m in result.mentions] == ["verified"]


def test_decimal_ordinal_not_in_ledger_is_unverified() -> None:
    result = verify_numbers("It ranks in the 61.2nd percentile.", [_entry("x", 35.5, "pct", "35.5%")])
    assert [m.status for m in result.mentions] == ["unverified"]


def test_integer_ordinals_are_still_ignored() -> None:
    result = verify_numbers("It ranked 1st and 3rd.", [])
    assert all(m.status == "ignored" for m in result.mentions)


def test_per_share_values_verify_against_dollar_mentions() -> None:
    entries = [_entry("eps_diluted.FY2025", 13.64, "USD/shares", format_value(13.64, "USD/shares"))]
    assert entries[0].display == "$13.64"
    result = verify_numbers("Diluted EPS of $13.64 rose.", entries)
    assert [m.status for m in result.mentions] == ["verified"]


def test_per_share_display_is_rounded() -> None:
    assert format_value(1.8399999999999999, "USD/shares") == "$1.84"
    assert format_value(-0.5, "USD/shares").endswith("$0.50")


def test_merge_headings_folds_titles_into_next_paragraph() -> None:
    body = " ".join(["word"] * 40) + "."
    chunks = [
        Excerpt(id="MD1", item="7", text="ITEM 7. MANAGEMENT'S DISCUSSION"),
        Excerpt(id="MD2", item="7", text="OVERVIEW"),
        Excerpt(id="MD3", item="7", text=body),
        Excerpt(id="MD4", item="7", text="Too short to cite."),
    ]
    merged = _merge_headings(chunks, "MD")
    assert [e.id for e in merged] == ["MD1"]
    assert merged[0].text.splitlines()[:2] == ["ITEM 7. MANAGEMENT'S DISCUSSION", "OVERVIEW"]
    assert merged[0].text.endswith(body)
    assert merged[0].item == "7"


def test_figures_stated_verbatim_in_a_cited_passage_are_verified() -> None:
    excerpts = [Excerpt(id="MD31", item="7", text="Intelligent Cloud revenue was $106,265 million, up 21%, and 7% growth overall.")]
    text = "Intelligent Cloud revenue of $106,265 million rose 21% [MD31], and 99,999 million."
    guarded = _with_excerpt_support(verify_numbers(text, []), excerpts)
    by_text = {m.mention.text: m for m in guarded.mentions}
    assert by_text["$106,265 million"].status == "verified"
    assert by_text["$106,265 million"].entry_id == "MD31"
    assert by_text["21%"].status == "verified"
    assert by_text["99,999 million"].status == "unverified"
    assert guarded.unsupported_rate is not None and 0 < guarded.unsupported_rate < 1


def test_short_ambiguous_numbers_are_not_promoted() -> None:
    excerpts = [Excerpt(id="RF1", item="1A", text="We employ 120 people across 45 offices in 3 regions.")]
    assert _supported_by_excerpt("120", "plain", excerpts) is None
    assert _supported_by_excerpt("$45 million", "USD", excerpts) is None
