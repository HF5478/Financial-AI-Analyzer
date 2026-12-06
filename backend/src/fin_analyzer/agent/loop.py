"""OpenAI-compatible tool-calling loop for the AI analyst.

``run_agent`` sends the conversation plus tool schemas to the model, executes the requested
tools, feeds results back, and stops when the model answers in prose or after MAX_ROUNDS model
turns. Views and citations produced by tools are collected; the final prose is checked by the
existing numeric guard against the numbers that appeared in tool results.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from fin_analyzer.agent.tools import TOOLS, ToolContext, ToolOutput, openai_tool_schemas
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.insight.guard import extract_numbers, verify_numbers
from fin_analyzer.insight.ledger import LedgerEntry
from fin_analyzer.insight.llm import LLMClient

MAX_ROUNDS = 8
MAX_MESSAGES = 24
MAX_MESSAGE_CHARS = 4000
MAX_REPLY_TOKENS = 1500

ROUND_LIMIT_REPLY = (
    "I could not finish this within the tool-call limit. Try a narrower question, "
    "for example one company or one metric."
)

SYSTEM_PROMPT = """You are a candid senior investor research analyst in an analysis workspace. You answer the user's questions about US public companies: report the numbers from your tools, then give your own assessment and practical advice.

Rules:
1. Every figure you state (prices, ratios, scores, growth, probabilities, counts) must come from a tool result in this conversation. Call a tool first. Never estimate, recall or invent a number.
2. Do not do arithmetic on tool numbers unless the result already contains the figure. Quote values as they appear in the results, with units (write "%" for percentages and "x" for multiples).
3. Quote 10-K filings and web sources only through search_10k and web_search. Cite each such claim with its citation id in square brackets, e.g. [3]. Do not cite anything that did not come back from a tool.
4. When a tool creates a chart, table or card, it appears on the user's workspace board. Refer to it by its title or id, e.g. "see the compare table on the board", and do not repeat its full data in prose.
5. Be concise but useful: short markdown with a few bullets or one small table at most. After the facts, always add your own take: a clear judgement (strong, mixed, stretched, concerning...) with the reason, what to watch next, and practical guidance. You may say whether a company looks attractive or cautionary relative to the data and peers, and which risks deserve weight. Your judgements need no citation but must not contain figures that did not come from a tool. Avoid personalised orders such as "sell your shares", and avoid guarantees or price targets.
6. If a tool fails or data is unavailable, say so plainly and continue with what you have. Do not guess."""


def _unit_for_key(key: str, sibling_unit: str | None) -> str:
    if sibling_unit:
        return {"pct": "pct", "x": "x", "usd": "USD", "num": "plain", "score": "score"}.get(sibling_unit, "plain")
    if "pct" in key or key in ("prob_up", "percentile", "percentile_all"):
        return "pct"
    return "plain"


def _walk(obj: Any, path: str, sibling_unit: str | None, out: list[tuple[str, float, str]]) -> None:
    """Collect (path, value, unit) for every numeric leaf and every number inside strings."""
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        if isinstance(obj, float) and (obj != obj or obj in (float("inf"), float("-inf"))):
            return
        key = path.rsplit(".", 1)[-1]
        out.append((path, float(obj), _unit_for_key(key, sibling_unit)))
        if key == "prob_up":  # guard also accepts "72%" for a 0.72 probability
            out.append((path + "%", float(obj) * 100.0, "pct"))
        return
    if isinstance(obj, str):
        for m in extract_numbers(obj):
            out.append((f"{path}:text", m.value, m.unit))
        return
    if isinstance(obj, dict):
        unit = obj.get("unit") if isinstance(obj.get("unit"), str) else sibling_unit
        for k, v in obj.items():
            if k == "unit":
                continue
            _walk(v, f"{path}.{k}" if path else str(k), unit, out)
        return
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            _walk(v, f"{path}[{i}]", sibling_unit, out)


def _entries_from_result(tool_name: str, call_no: int, result: dict[str, Any]) -> list[LedgerEntry]:
    leaves: list[tuple[str, float, str]] = []
    _walk(result, "", None, leaves)
    entries: list[LedgerEntry] = []
    for i, (path, value, unit) in enumerate(leaves):
        entries.append(
            LedgerEntry(
                id=f"{tool_name}#{call_no}.{i}",
                label=path,
                value=value,
                unit=unit,
                period="",
                display=f"{value:g}",
                source=tool_name,
            )
        )
    return entries


_CITE_RE = re.compile(r"\[[^\[\]]*\]")


def _mask_citations(text: str) -> str:
    return _CITE_RE.sub(lambda m: " " * len(m.group(0)), text)


def _clean_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for m in messages:
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        content = m.get("content") if isinstance(m, dict) else getattr(m, "content", None)
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            out.append({"role": role, "content": content.strip()[:MAX_MESSAGE_CHARS]})
    return out[-MAX_MESSAGES:]


def _system_message(workspace: list[dict[str, str]]) -> str:
    if not workspace:
        return SYSTEM_PROMPT + "\n\nThe workspace board is empty."
    lines = [f"- {w.get('id')} | {w.get('type')} | {w.get('title')}" for w in workspace[:40]]
    return SYSTEM_PROMPT + "\n\nViews currently on the board (id | type | title):\n" + "\n".join(lines)


def _dispatch(name: str, args: Any, ctx: ToolContext) -> ToolOutput:
    tool = TOOLS.get(name)
    if tool is None:
        raise ValueError(f"Unknown tool '{name}'")
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be a JSON object")
    return tool.fn(ctx, **args)


def run_agent(
    messages: list[dict[str, str]],
    workspace: list[dict[str, str]],
    client: LLMClient,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run one user turn through the tool loop and return the API response body (spec shape).

    Raises BackendUnavailable if the LLM cannot be reached; tool errors never raise.
    """
    cfg = settings or get_settings()
    ctx = ToolContext(settings=cfg)
    llm_messages: list[dict[str, Any]] = [{"role": "system", "content": _system_message(workspace or [])}]
    llm_messages += _clean_messages(messages)

    views: dict[str, dict[str, Any]] = {}
    trace: list[dict[str, Any]] = []
    entries: list[LedgerEntry] = []
    reply: str | None = None
    model = client.model
    call_no = 0
    schemas = openai_tool_schemas()

    try:
        for _ in range(MAX_ROUNDS):
            turn = client.complete_with_tools(llm_messages, tools=schemas, max_tokens=MAX_REPLY_TOKENS)
            model = turn.model or model
            if not turn.tool_calls:
                reply = turn.text.strip()
                break

            llm_messages.append({
                "role": "assistant",
                "content": turn.text or None,
                "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments},
                     **(getattr(c, "extra", None) or {})}
                    for c in turn.tool_calls
                ],
            })
            for call in turn.tool_calls:
                call_no += 1
                started = time.perf_counter()
                try:
                    args = json.loads(call.arguments or "{}")
                    result, view, _cits = _dispatch(call.name, args, ctx)
                    ok = bool(result.get("ok", True))
                except Exception as exc:  # tool errors go back to the model, never to the client
                    args = call.arguments
                    result, view, ok = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}, None, False
                ms = int((time.perf_counter() - started) * 1000)
                trace.append({"name": call.name, "args": args if isinstance(args, dict) else {"raw": str(args)},
                              "ok": ok, "ms": ms})
                if view is not None and isinstance(view, dict) and view.get("id"):
                    views[str(view["id"])] = {
                        "id": str(view["id"]),
                        "type": view.get("type"),
                        "title": view.get("title", ""),
                        "data": view.get("data", {}),
                        "source": view.get("source", ""),
                    }
                if ok:
                    entries += _entries_from_result(call.name, call_no, result)
                llm_messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, default=str),
                })
    finally:
        citations = list(ctx.citations)
        ctx.close()

    if reply is None:
        reply = ROUND_LIMIT_REPLY

    checked = verify_numbers(_mask_citations(reply), entries).mentions
    verified = [m for m in checked if m.status == "verified"]
    unverified = [m for m in checked if m.status == "unverified"]
    return {
        "reply": reply,
        "views": list(views.values()),
        "remove_view_ids": [],
        "citations": citations,
        "tool_calls": trace,
        "guard": {
            "numbers_cited": len(verified) + len(unverified),
            "verified": len(verified),
            "unverified": [m.mention.text for m in unverified],
        },
        "model": model,
    }
