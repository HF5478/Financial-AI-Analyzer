# AI analyst agent

Backend for the "AI Analyst" window. An OpenAI-compatible tool-calling loop (OpenRouter) answers
investor questions by calling tools that wrap the existing analytics. Numbers come from tool
results; the final prose goes through the numeric guard (`insight/guard.py`).

## Files
- `tools.py`: the tools, their JSON schemas and the `TOOLS` registry.
- `loop.py`: `run_agent(messages, workspace, client, settings)`; system prompt, max 8 model turns,
  views, citations, tool trace, and the guard.
- `data.py`: data seams (coverage list, SEC facts, cache). Tests monkeypatch these.
- `../api/routes_agent.py`: `POST /api/agent/chat`, `GET /api/agent/status`.

## Tools
| Tool | Purpose | View |
|---|---|---|
| `resolve_company(query)` | Find companies by ticker or name | none |
| `get_financials(ticker, years)` | Multi-year statement items and key ratios | `financials_table` |
| `compare_companies(tickers[2..8], metrics?)` | Ratios side by side at each latest FY | `compare_table` |
| `get_scores(tickers)` | Altman Z'', Piotroski F, Beneish M, Dechow F, CHS | `scores_panel` |
| `get_price_history(tickers, range, rebased)` | Closes over 1m/6m/1y/5y/max, rebased to 100 | `price_chart` |
| `get_quote(ticker)` | Last close with 1-day, 1-year, 5-year change | `kpi` |
| `earnings_outlook(tickers)` | Cached earnings-direction probability and drivers | `earnings_outlook` |
| `search_10k(ticker, query, fy?, section?)` | Item 1A / Item 7 passages, cited as `[n]` | `filing_quotes` |
| `screen(criteria, limit)` | Threshold screen over the cached peer ratio table | `screen_results` |
| `web_search(query)` | Tavily, else OpenRouter `:online`; else `web_search_unavailable` | `web_results` |

Price tools use the cache and yfinance. `search_10k` uses cached 10-K text. `earnings_outlook`
reads the `ml_predictions_v1` cache key. `screen` reads `peer_table_ratios`.

## Environment
| Variable | Default | Notes |
|---|---|---|
| `OPENROUTER_API_KEY` | empty | Required. Without it the agent returns 503 `llm_unavailable`. |
| `AGENT_MODEL` | `deepseek/deepseek-v4.1-flash-1017` | Any OpenRouter model id that supports tool calling. |
| `TAVILY_API_KEY` | empty | Optional. Preferred web search when set. |

## Try it
Start the API, then:

```bash
curl -s http://localhost:8000/api/agent/status

curl -s -X POST http://localhost:8000/api/agent/chat \
  -H 'content-type: application/json' \
  -d '{"messages":[{"role":"user","content":"Compare AAPL, MSFT and NVDA on gross margin and ROE"}],"workspace":[]}'
```

The status response is `{"available", "model", "web_search"}`. The chat response is `{reply, views,
remove_view_ids, citations, tool_calls, guard, model}`. Without a key, chat returns HTTP 503 with
`{"error": "llm_unavailable", "message": ...}`.

## Tests
`cd backend && uv run pytest -q tests/test_agent_*.py`. These use a scripted fake LLM and offline
data (committed companyfacts fixtures, synthetic prices, canned 10-K text). No test needs a key or
the network.
