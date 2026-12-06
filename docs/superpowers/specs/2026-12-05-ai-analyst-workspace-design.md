# AI Analyst window (chat + workspace)

Date: 2026-12-05. Status: approach B chosen by user; user asked for build via two Haiku agents.

## Intent
A second window beside the existing dashboard: an AI-first "AI Analyst" where an investor talks to an AI that answers
with real data rendered as charts/tables/cards on a workspace board. Demo centrepiece, but designed as something an
investor would actually use. Keeps the project's core idea: numbers shown come from tools (data), never from LLM prose;
prose is checked by the existing numeric guard.

## Goals / non-goals / anti-goals
- Goals: chat (left) + workspace board (right) that the AI fills with views; compare 2..N companies; current price and
  multi-year change; scores, earnings-model outlook; quotes from 10-K filings with section/year citations; web search
  with links; screening across the 405-company coverage.
- Non-goals: streaming tokens (v1 is request/response with a "thinking" state), user accounts, persistence across
  browsers beyond localStorage, trading.
- Anti-goals: numbers in views that don't come from tool results; uncited web/10-K claims; a page that crashes when no
  LLM key is set (must show "AI offline" cleanly).

## Approaches considered
- A. Chat thread with inline views — simplest; earlier views scroll away.
- B. Chat + workspace board (CHOSEN) — AI adds/updates "views" on a board the user can pin, remove and reorder.
- C. Dashboard with a chat sidebar — keeps the old UI primary; not AI-first. Rejected.

## Architecture
Backend agent loop (OpenAI-compatible tool calling via existing insight/llm.py LLMClient; OpenRouter backend; model
from env `AGENT_MODEL`, default a strong tool-calling model). Max ~8 tool rounds per user turn. Tools return JSON;
the agent's final answer references views by id. Each tool result that is displayable becomes a View.

### API contract (both agents MUST follow exactly)
`POST /api/agent/chat`
Request: `{"messages": [{"role": "user"|"assistant", "content": str}], "workspace": [{"id": str, "type": str, "title": str}]}`
(workspace = summaries of views currently on the board, so the AI can refer to/replace them)
Response 200:
```
{
  "reply": str,                       // markdown prose
  "views": [View],                    // new or updated views (same id = replace)
  "remove_view_ids": [str],
  "citations": [{"id": str, "kind": "10k"|"web", "title": str, "url": str|null, "ticker": str|null,
                 "fy": int|null, "section": str|null, "snippet": str}],
  "tool_calls": [{"name": str, "args": object, "ok": bool, "ms": int}],
  "guard": {"numbers_cited": int, "verified": int, "unverified": [str]},
  "model": str
}
```
Response 503: `{"error": "llm_unavailable", "message": str}` when no LLM backend is configured/reachable.
`GET /api/agent/status` -> `{"available": bool, "model": str|null, "web_search": bool}`.

View = `{"id": str, "type": ViewType, "title": str, "data": object, "source": str}` where ViewType and data:
- `compare_table`: `{"tickers": [str], "rows": [{"metric": str, "label": str, "unit": "pct"|"x"|"usd"|"num"|"score",
   "values": {TICKER: number|null}, "better": "higher"|"lower"|null}], "fy": {TICKER: int}}`
- `price_chart`: `{"range": "1m"|"6m"|"1y"|"5y"|"max", "rebased": bool, "series": [{"ticker": str,
   "points": [{"date": str, "value": number}], "last": number, "change_pct": number}]}`
- `scores_panel`: `{"tickers": [str], "scores": {TICKER: {"altman_z2": {"value","label"}, "piotroski_f": {...},
   "beneish_m": {...}, "dechow_f": {...}, "chs": {"value","label","percentile"}}}}`
- `earnings_outlook`: `{"items": [{"ticker", "fy", "prob_up", "drivers": [{"label","contribution"}]}], "metrics": object}`
- `filing_quotes`: `{"quotes": [{"ticker", "fy", "section", "text", "citation_id"}]}`
- `web_results`: `{"query": str, "results": [{"title", "url", "snippet", "citation_id"}]}`
- `financials_table`: `{"ticker": str, "years": [int], "rows": [{"label": str, "unit": str, "values": {YEAR: number|null}}]}`
- `screen_results`: `{"criteria": str, "rows": [{"ticker", "name", "values": {metric: number|null}}]}`
- `kpi`: `{"ticker": str, "items": [{"label", "value", "unit", "change_pct"|null}]}`

### Tools (backend)
resolve_company(query) · get_financials(ticker, years) · compare_companies(tickers[2..8], metrics?) ·
get_scores(tickers) · get_price_history(tickers, range, rebased) · get_quote(ticker) (latest price + 1d/1y/5y change) ·
earnings_outlook(tickers) · search_10k(ticker, query, fy?, section?) (existing retrieval over cached Item 1A/7 text;
returns quotes with citation ids) · screen(criteria: list of {metric, op, value}, limit) over the peer/ratio tables ·
web_search(query) (Tavily if TAVILY_API_KEY; else OpenRouter `:online`/web plugin sub-call; else disabled and the tool
says so).
All reuse existing modules (ratios, scores, chs_service, market/prices, routes_models cache, retrieval, peers).

## Frontend
- Top-level switch in App header: "Dashboard" | "AI Analyst". Existing dashboard unchanged.
- AI Analyst page: left chat column (messages, markdown, citation chips [1] linking to quotes/URLs, tool-call trace
  collapsed "Used: compare_companies, get_price_history", guard badge "12/12 numbers verified"), input with suggested
  prompts. Right workspace: responsive grid of view cards; each card has pin, remove, expand; reorder by drag or up/down
  buttons (no new heavy deps); workspace persisted in localStorage; "Clear board".
- View renderers per ViewType, reusing recharts and existing styling; unknown type -> JSON fallback card.
- Offline: if /api/agent/status says unavailable -> banner "AI offline — add OPENROUTER_API_KEY to backend/.env",
  input disabled, demo of what's possible.
- Disclaimer: "Educational analysis. Not investment advice."

## Builder calls (Claude's, correctable)
Request/response (no streaming); OpenRouter tool calling; Tavily optional; localStorage workspace; max 8 tool rounds;
default AGENT_MODEL env-configurable.
