# Financial AI Analyzer

**Grounded and verified LLM analysis of SEC filings.**
AIN 4311 Special Topics in Artificial Intelligence Engineering, Bahçeşehir University, Fall 2026-27.

Large language models write fluent financial text, but they often state wrong numbers. Financial AI Analyzer is a web application for the 405 non-financial S&P 500 companies. It reads their 10-K filings, writes an analyst-style report, and shows which numbers in that report are verified.

The key design rule: **Python computes every number, the LLM only writes the sentences around them, and a guard checks every number it wrote.**

## What it does

- **Financial analytics (SS1):** pulls XBRL facts from SEC EDGAR, maps them to 33 standard line items, and computes ratios, trends, red flags and industry peer percentiles.
- **Five published risk scores:** Altman Z'', Piotroski F, Beneish M, Dechow F and CHS.
- **AI report (SS2):** a fact ledger holds every allowed number. An LLM writes each section from its ledger slice, a number guard marks each number verified or unverified, and an LLM judge labels qualitative claims as supported, contradicted or not verifiable. Filing excerpts are retrieved with TF-IDF and cited as `[E12]`.
- **AI Analyst:** a chat agent with 10 tools that answers questions with tables, charts and quotes built from the same verified data.
- **Earnings-direction model:** predicts whether next year's EPS will rise, using a walk-forward test with no look-ahead (gradient boosting, accuracy 68.1%, AUC 0.658 out of sample).
- **Web app (SS3):** a React dashboard on a FastAPI backend, with price charts, a sector map, a compare page, and light and dark themes.

## Main results

| Experiment | Setup | Result |
|---|---|---|
| E1 | 20 companies, 160 values vs published statements | 128 of 128 confirmable values match |
| E2 | 49 companies x 4 sections, grounded vs free writer | 0.02% vs 58.0% unsupported numbers |
| E3 | 1,268 judged claims; 40 labelled twice | 0.3% vs 4.1% contradicted; 85% agreement (kappa 0.57) |
| E4 | 3,270 out-of-sample company-years | 68.1% accuracy vs 63.6% baseline; AUC 0.658 |

Full result tables are in [`experiments/results`](experiments/results).

## Architecture

```
SEC EDGAR (XBRL) ──► concept map ──► ratios / scores / flags ──► fact ledger
                                                                    │
10-K text (Items 1A, 7) ──► TF-IDF retrieval ──────────────► prompt ─┤
                                                                    ▼
                                         LLM writer ──► number guard ──► LLM judge ──► report
```

| Folder | Content |
|---|---|
| `backend/src/fin_analyzer/edgar` | SEC client, concept map, fiscal-year alignment |
| `backend/src/fin_analyzer/analytics` | ratios, scores, flags, peers, trends |
| `backend/src/fin_analyzer/insight` | ledger, prompts, writer, guard, judge, retrieval, chat |
| `backend/src/fin_analyzer/api` | FastAPI routes |
| `backend/scripts` | data building, model training, experiment runners |
| `backend/models` | trained earnings model |
| `frontend` | React + TypeScript + Vite + Tailwind + Recharts |
| `experiments` | reference set, E1 checks, results |

## Requirements

- macOS or Linux
- [uv](https://docs.astral.sh/uv/) and Python 3.14 (uv installs it for you)
- Node.js 20 or newer and npm
- Optional, for the AI report and AI Analyst, one of:
  - [LM Studio](https://lmstudio.ai/) running a local model (default `spark-x2.5-4b` at `http://localhost:1234/v1`)
  - an [OpenRouter](https://openrouter.ai/) API key for hosted models

## Setup and launch

### 1. Configure the backend

```bash
cd backend
cp .env.example .env
```

Edit `backend/.env`:

- `SEC_USER_AGENT`: **required.** The SEC asks for a contact address, for example `"FinancialAIAnalyzer you@example.com"`.
- `OPENROUTER_API_KEY`: optional, needed only for hosted models.
- The other settings (models, cache path) have working defaults.

### 2. Start the backend (port 8000)

```bash
cd backend
uv sync
uv run uvicorn fin_analyzer.api.main:app --port 8000
```

The first request for a company downloads its SEC data into a local SQLite cache (`backend/data/cache.sqlite`). It is slower the first time and fast afterwards.

### 3. Start the frontend (port 5173)

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. The dev server proxies API calls to the backend on port 8000.

## Using the app

1. **Search** for a company (for example `AAPL`) on the start page.
2. **Overview** shows the price chart with 10-K filing dates, KPI cards, risk scores and peers.
3. **AI Report** generates the written report. Green numbers are verified against the ledger, orange numbers are unverified. Click a citation to open the filing passage.
4. **AI Analyst** lets you ask questions in chat. Tables, charts and quotes appear on the board next to the chat.
5. **Models** shows the probability that EPS rises, its top drivers, and the test metrics. The model is labelled experimental.
6. **Compare** puts several companies side by side. Use the radial logo menu to switch between Dashboard and AI Analyst.

## Run the tests

```bash
cd backend && uv run pytest -q
cd frontend && npx vitest run && npx tsc -b
```

## Reproduce the experiments

Run from the repository root.

```bash
# E1: reference check and data accuracy
cd backend && uv run python ../experiments/verify_reference_text.py
cd backend && uv run python ../experiments/check_reference.py

# E4: earnings panel, training and evaluation
cd backend && uv run python scripts/build_ml_datasets.py
cd backend && uv run python scripts/train_earnings_model.py

# E2, E3 and the E4 LLM arm (need OPENROUTER_API_KEY)
cd backend && uv run python scripts/run_e2.py --tickers $(cat data/experiments/e2_tickers.txt) && uv run python scripts/run_e3.py
cd backend && uv run python ../experiments/run_llm_earnings.py
```

Random seeds are fixed (seed 42 for the E2/E3 sample). Results are written to `experiments/results`.

## Limitations

- The price source (Yahoo Finance through `yfinance`) is unofficial. A stale series is served if it is blocked.
- Coverage is limited to large U.S. non-financial companies.
- The earnings panel has survivorship bias, so its accuracy is an upper bound. The gain over the majority rule is modest (+4.5 points) and partly the known accrual effect.
- E2 to E4 tested one hosted writer and one judge model. The judge was checked against 40 independently labelled claims by a single labeller.
- The unsupported-number rate counts numbers that are correct but not in the ledger, so it is not an error rate.

## AI assistance

Generative AI tools (Claude Code) were used as a coding assistant, as disclosed in the project report. All design decisions, checks and reported results were verified by the author.

## Author

Hocine Ferhat, 2355468. Bahçeşehir University, December 2026.

## Data sources

SEC EDGAR (XBRL companyfacts and 10-K documents), Yahoo Finance, and an S&P 500 constituent snapshot. Scoring formulas come from their published papers (Altman, Piotroski, Beneish, Dechow, Campbell-Hilscher-Szilagyi).
