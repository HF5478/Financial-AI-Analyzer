# Financial AI Analyzer

**Grounded and verified LLM analysis of SEC filings.**
AIN 4311 Special Topics in Artificial Intelligence Engineering, Bahçeşehir University, Fall 2026-27.

Project page: <https://hf5478.github.io/Financial-AI-Analyzer/>

Large language models write fluent financial text, but they often state wrong numbers. Financial AI Analyzer is a web application that reads the SEC data of 405 non-financial S&P 500 companies, writes an analyst-style report, and marks which numbers in it are verified.

The design rule: **Python computes the financial figures, the LLM writes the sentences around them, and a guard checks the numbers it wrote.**

## What it does

- **Financial analytics:** pulls XBRL company facts from SEC EDGAR, maps them to 33 standard line items, and computes ratios, year-over-year trends, red flags and industry (SIC) peer percentiles.
- **Five published risk scores:** Altman Z'', Piotroski F, Beneish M, Dechow F and CHS (Campbell-Hilscher-Szilagyi).
- **AI report:** a fact ledger holds the allowed numbers. The LLM writes from it, a number guard marks each number verified or unverified, and an optional LLM judge labels qualitative claims as supported, contradicted or not verifiable. Passages from 10-K Items 1A and 7 are retrieved with TF-IDF and cited.
- **Chat:** questions about a single company.
- **AI Analyst:** a tool-calling agent with 10 tools that answers with tables, charts and filing quotes.
- **Earnings-direction model:** estimates the probability that next year's EPS will rise.
- **Web app:** a React dashboard on a FastAPI backend, with price charts, a sector map, a compare page, and light and dark themes.

## How it works

```mermaid
flowchart LR
    X[SEC EDGAR XBRL facts] --> M[Concept map]
    M --> C[Ratios, scores, flags, peers]
    C --> L[Fact ledger]
    T[10-K Items 1A and 7] --> R[TF-IDF retrieval]
    L --> P[Prompt]
    R --> P
    P --> W[LLM writer]
    W --> G[Number guard]
    L --> G
    G --> J[LLM judge, optional]
    G --> O[Report with verification marks]
    J --> O
```

SEC responses, filing text, prices and generated reports are cached in a local SQLite file.

## Requirements

- [uv](https://docs.astral.sh/uv/) and Python 3.14 or newer
- Node.js and npm
- Optional, for the LLM features:
  - [LM Studio](https://lmstudio.ai/) serving a local model (default `spark-x2.5-4b` at `http://localhost:1234/v1`), for the report and chat
  - an [OpenRouter](https://openrouter.ai/) or Google Gemini API key, for the report, chat and AI Analyst

Without an LLM you can still use the financial data, scores, flags and prices.

## Setup

### 1. Configure the backend

```bash
cd backend
cp .env.example .env
```

Edit `backend/.env`:

| Setting | Use |
|---|---|
| `SEC_USER_AGENT` | Set this to your own contact address, as the SEC requires, for example `"FinancialAIAnalyzer you@example.com"`. |
| `OPENROUTER_API_KEY` | Optional. Hosted writer and AI Analyst. |
| `GEMINI_API_KEY` | Optional. Not listed in `.env.example`; add it to use Gemini. |
| `JUDGE_MODEL` | Empty by default, which leaves the judge off. Set a model id to enable it. |
| `TAVILY_API_KEY` | Optional. Web search for the AI Analyst. |

The model names, LM Studio URL and cache path have defaults in `backend/src/fin_analyzer/config.py`.

### 2. Start the backend (port 8000)

```bash
cd backend
uv sync
uv run uvicorn fin_analyzer.api.main:app --port 8000
```

Run it from `backend/`: the `.env` file and the cache path (`data/cache.sqlite`) are relative to the current directory. The first request for a company downloads its SEC data, so it is slower than later ones.

### 3. Start the frontend (port 5173)

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. The dev server proxies `/api` to the backend on port 8000. `npm run build` makes a production build in `frontend/dist`.

### 4. Optional: build the cross-company tables

A fresh clone has an empty cache. Peer comparison and screening need data for many companies, and the Models tab needs predictions written to the cache. Run these in order; the first one downloads SEC data for every covered company and takes a while.

```bash
cd backend
uv run python scripts/build_peer_table.py      # SEC facts and peer ratios
uv run python scripts/build_chs_table.py       # CHS scores (uses Yahoo Finance)
uv run python scripts/build_tone_table.py      # 10-K tone
uv run python scripts/build_ml_datasets.py     # earnings panel
uv run python scripts/train_earnings_model.py  # model and predictions
```

The last command overwrites the committed model file and the `E4_*` files in `experiments/results`.

## Using the app

1. Search for a company (for example `AAPL`) on the start page.
2. The company page has tabs for Overview, Ratios, Health Scores, Peers, Red Flags, Models, AI Report and Chat.
3. In **AI Report**, choose a backend (Local, OpenRouter or Gemini) and generate. Verified numbers are highlighted green and unverified numbers amber. Click a citation to open the filing passage.
4. **Compare** puts several companies side by side.
5. The menu around the logo switches between Dashboard and AI Analyst.

The output is educational analysis generated with AI assistance. It is not investment advice.

## Tests

```bash
cd backend && uv run pytest -q
cd frontend && npx vitest run && npx tsc -b
```

## Results

### Data accuracy (E1)

The reference set holds 160 values from 20 companies. 128 of them could be confirmed in the text of the rendered 10-K, and the pipeline matches all 128. Against all 160 values it matches 152; the other 8 are reported as missing, with no mismatches. See [`E1.md`](experiments/results/E1.md).

### Earnings direction (E4)

Walk-forward test on 3,270 company-years (2016-2024), training on years up to T-2 for test year T.

| Model | Accuracy | AUC |
|---|---|---|
| Gradient boosting | 68.1% | 0.658 |
| Logistic regression | 66.0% | 0.646 |
| Majority class (baseline) | 63.6% | 0.508 |

The gain is modest and partly explained by the known accruals effect. Full details and a leakage audit are in [`E4_earnings_direction.md`](experiments/results/E4_earnings_direction.md). The LLM comparison arm of E4 has not been run.

### Grounding and judge experiments (E2, E3)

| Measure | Setup | Grounded | Free writer |
| --- | --- | --- | --- |
| E2: unsupported numbers | 50 companies, 4 sections each | 0.02% | 58.0% |
| E3: contradicted claims | 1,268 judged claims, 12 companies | 0.3% | 4.1% |

One hosted writer and one judge model were tested. A second model labelled 40 sampled claims and agreed with the judge on 85% of them (Cohen's kappa 0.57); this was not a human check. "Unsupported" includes correct numbers that are not in the ledger, so it is not an error rate.

The raw outputs of these runs are not in this repository. The committed `E2_E5_summary.md`, `ablation_results.csv` and `RUN.md` come from the **simulated client** (the default in `experiments/run_guard_ablation.py`) and are not the source of the figures above.

To run them with a real model (needs `OPENROUTER_API_KEY`, and `JUDGE_MODEL` for E3), with your own list of tickers:

```bash
cd backend
uv run python scripts/run_e2.py --tickers AAPL KO WMT --out data/experiments/e2_results_50.json
uv run python scripts/run_e3.py
```

`run_e2.py` stops at a cost cap of 0.10 USD unless `--max-cost` is raised.

### Re-running E1

```bash
cd backend
uv run python ../experiments/verify_reference_text.py
uv run python ../experiments/check_reference.py
```

`check_reference.py` rewrites `E1.md`, including the hand-added section on the rendered-filing check.

## Project layout

| Path | Content |
|---|---|
| `backend/src/fin_analyzer/edgar` | SEC client, XBRL facts, 10-K text, coverage list |
| `backend/src/fin_analyzer/analytics` | ratios, scores, flags, peers, trends, tone |
| `backend/src/fin_analyzer/insight` | ledger, prompts, writer, guard, judge, retrieval, chat |
| `backend/src/fin_analyzer/agent` | AI Analyst tool loop ([notes](backend/src/fin_analyzer/agent/README.md)) |
| `backend/src/fin_analyzer/ml` | earnings panel and model |
| `backend/src/fin_analyzer/market` | price history and CHS inputs |
| `backend/src/fin_analyzer/api` | FastAPI routes |
| `backend/src/fin_analyzer/storage` | SQLite cache |
| `backend/scripts` | data building, model training, experiment runners |
| `backend/resources` | concept map, coverage list, S&P 500 snapshots |
| `backend/models` | trained earnings model |
| `backend/tests` | backend tests and fixtures |
| `frontend/src` | React, TypeScript, Vite, Tailwind, Recharts |
| `experiments` | reference set, experiment code, results |
| `docs/superpowers/specs` | design notes for later features |

## Limitations

- Prices come from Yahoo Finance through `yfinance`, which is unofficial. If a refresh fails, an expired cached series is served.
- Coverage is limited to large U.S. non-financial companies.
- A verified mark means the number matches a ledger value or a cited passage. It does not show that the sentence around it is right.
- Some companies do not report every line item (for example operating income or gross profit); those values are left missing.
- The earnings panel has survivorship bias, so treat its accuracy as an upper bound. The gain over the majority rule is 4.5 points. The model is experimental.
- There is no authentication and CORS allows any origin. Run it locally; do not expose it to the internet as it is.
- The optional official Loughran-McDonald dictionary is not redistributed; the code falls back to a built-in word list.

## AI assistance

Generative AI tools (Claude Code) were used as a coding assistant, as disclosed in the project report. All design decisions, checks and reported results were verified by the author.

## Author

Hocine Ferhat, 2355468. Bahçeşehir University, December 2026.

## Data sources

SEC EDGAR (XBRL companyfacts and 10-K documents), Yahoo Finance, and an S&P 500 constituent snapshot. Scoring formulas come from their published papers (Altman, Piotroski, Beneish, Dechow, Campbell-Hilscher-Szilagyi).
