# Financial AI Analyzer — Design Document & Implementation Plan

**Full title:** Financial AI Analyzer: Grounded and Verified LLM Analysis of SEC Filings
**Author:** Hocine Ferhat — Artificial Intelligence Engineering (individual project)
**Course:** AIN 4311 Special Topics in Artificial Intelligence Engineering, 2026–27 Fall (Project 12)
**Status:** Design frozen at end of Week 5 (21 Oct 2026). Companion report: `Financial_AI_Analyzer_Report.docx` (Sections 1–4).
**Literature:** 22 papers in `../papers/` (PDF + Markdown each).

---

## 1. What we are building (one paragraph)

A local web application that takes a ticker of a non-financial S&P 500 company, pulls its annual 10-K financial data from SEC EDGAR (XBRL "company facts"), computes financial ratios, health scores, trends, red flags and peer percentiles **deterministically in Python**, and then asks an LLM (either a local model in LM Studio or a hosted model through OpenRouter) to **write** an analyst-style report from those pre-computed numbers. Every number the LLM writes is checked against the computed values by a deterministic **numeric grounding guard**, and the qualitative claims are checked by an **LLM-as-a-judge**. The result is shown in a React dashboard where each number in the AI text is marked as verified or unverified.

The course pipeline is kept, and our additions slot into it:

```
Financial filings → Data extraction → Ratio engine → AI insight generator → Investor dashboard
 (SEC EDGAR XBRL)   (concept mapping,   (+ health scores,   (+ fact ledger,            (React; verified-number
                     FY alignment)       trends, red flags,  numeric guard,            highlighting, panels for
                                         peer percentiles)   LLM judge, RAG*, tone*)   scores/peers/flags)
                                                                                       * = "Could" items
```

## 2. Goals, non-goals and scope priority (MoSCoW)

| Priority | Items |
|---|---|
| **Must** (= Week 8 MVP) | EDGAR ingestion + cache; XBRL concept mapping and fiscal-year alignment; ratio engine; fact ledger; LLM report from **both** backends (LM Studio local, OpenRouter); numeric grounding guard; FastAPI backend; React dashboard with report view and verified/unverified highlighting |
| **Should** | Health scores (Altman Z″, Piotroski F, Beneish M); multi-year trends + rule-based red flags; SIC-peer benchmarking; LLM-as-a-judge (runtime badge + evaluation tool) |
| **Could** | RAG citations from 10-K Item 1A (Risk Factors) and Item 7 (MD&A); Loughran–McDonald tone/sentiment + tone red flags; chat-style Q&A over the ledger; earnings-direction prediction (Kim et al. style) |
| **Won't** (this term) | PDF upload of arbitrary reports; financial-sector companies (SIC 6000–6799); quarterly 10-Q; cloud deployment / authentication; fine-tuning any model |

Report-writing rule agreed for the course report: **no numeric performance targets** anywhere. Requirements are functional or directional; measured values are only reported as results later.

## 3. Decision log (what was decided and why)

| # | Decision | Choice | Why (and rejected alternatives) |
|---|---|---|---|
| D1 | Filing source | **SEC EDGAR, 10-K, US-GAAP XBRL** | Free, no API key, machine-readable tagged financials give clean data **and** a ground truth. All core literature (FinanceBench, FinQA, Kim et al., VeriFin) uses US filings, so results are comparable. Rejected: KAP (Turkey) — PDF/HTML-heavy, little literature; arbitrary PDFs — fragile, no ground truth. |
| D2 | Company universe | S&P 500 constituents, **non-financial** (exclude SIC 6000–6799), fiscal years FY2019–FY2025 | Banks/insurers have no meaningful current ratio / Altman / Beneish. S&P 500 gives liquid, well-tagged filers. 7 years gives trends + 2-year comparisons for scores. |
| D3 | Where numbers come from | **Python computes all numbers; the LLM only writes** | Literature consistently shows LLMs fail at financial arithmetic and lookups (FinQA, FinanceBench, Kang & Liu). VeNRA and VeriFin show that grounding in deterministic facts drives hallucinations towards zero. Concept C2 in the report. |
| D4 | Fact access | **Raw `companyfacts` JSON** from `data.sec.gov` for numbers; **`edgartools`** for 10-K item text (Item 1A / Item 7) | Raw JSON is stable, fixture-testable and fully under our control (FY alignment rules are ours). edgartools gives reliable section splitting, which would be costly to write ourselves. |
| D5 | Fiscal-year alignment | Align facts by **period end date**; label each period with the fiscal year of the 10-K that reports it as its current period; use the **latest-filed** value (restated comparatives win) | In `companyfacts` the `fy` field is the filing's year, not the period's, so naïve grouping by `fy` mixes years. Latest-filed values keep multi-year series internally consistent. |
| D6 | Health score variant | **Altman Z″ (non-manufacturer, book-equity version)**, Piotroski F (9 signals), Beneish M (8 variables) | Original Altman Z needs market value of equity (price data we do not have). Z″ uses only statement data and is valid for non-manufacturers. |
| D7 | Peer group | Same **2-digit SIC** within the universe; widen to 1-digit SIC if fewer than 5 peers; percentile ranks per ratio | SIC is in EDGAR `submissions` JSON for free; GICS is proprietary. Precomputing ratios for the universe once (batch job) makes peer stats instant. |
| D8 | LLM backends | **LM Studio** (local, default model **Spark-X2.5-4B**, Q4_K_M ≈ 2.4 GiB) and **OpenRouter** (default **`deepseek/deepseek-v4.1-flash`**); model IDs are configuration | Both expose an **OpenAI-compatible** API → one client class, two base URLs. Machine is an Apple M1 with 8 GB RAM, so the local model must be ~4B at Q4. Spark-X2.5 needs an LM Studio runtime with llama.cpp ≥ b10828. |
| D9 | Prompt structure | **One LLM call per report section** with only that section's ledger slice | Keeps prompts short (fits a 4B model's effective context; context capped well below the 1M advertised), lets the UI stream sections progressively without a job queue, and isolates failures to one section. |
| D10 | Numeric guard | Deterministic: extract numbers → normalise units/scale → match against ledger with **rounding-aware tolerance** → mark **verified / unverified / ignored**. **No regeneration loop**; unverified numbers are highlighted, never blocking | Simple (~100 lines), testable, zero extra model calls. Regeneration was dropped: FinGround reports that regeneration without claim routing re-introduces hallucinations, and it adds latency and complexity. |
| D11 | Qualitative verification | **LLM-as-a-judge** per section, returning per-claim verdicts (supported / contradicted / not verifiable). Judge model is configurable and **not named in the report**; it is always the same model for both writers | Numbers are checked by code (VeriFin shows LLM judges accept many wrong numeric claims); the judge covers what code cannot — direction words ("improved"), causal statements, consistency with flags/excerpts. Same judge for both writers = fair comparison. If offline, the judge is skipped and the section is labelled "not judged". |
| D12 | Year-over-year deltas | Pre-computed and put in the ledger (value change, % change, percentage-point change) | Otherwise the LLM would compute differences itself, which is exactly the error class we are removing, and the guard would flag them. |
| D13 | Sentiment | **Loughran–McDonald** finance dictionary (word counts) on Item 7 and Item 1A → net tone, uncertainty share, YoY tone shift; feeds two red-flag rules (tone gap, tone shift) | Deterministic, no model, no training, finance-specific (general sentiment tools misclassify words like "liability", "tax"). FinBERT left as future work (would re-introduce PyTorch). Shares text fetching with RAG. |
| D14 | Retrieval (Could) | Section-aware chunking of Item 1A / Item 7, **fastembed** (ONNX) `BAAI/bge-small-en-v1.5`, NumPy cosine search, no vector DB | Small and local; avoids PyTorch (~2 GB) on an 8 GB machine. Retrieval only supplies *qualitative* context and citations — never numbers. |
| D15 | Stack | Python **3.14** + `uv`; httpx; pydantic v2; FastAPI; SQLite cache; `openai` SDK (as generic OpenAI-compatible client); React + Vite + TypeScript + Tailwind + Recharts | 3.14 is the newest stable line with broad wheel support (3.15.0 is installed but only weeks old; move once dependencies publish wheels). FastAPI + React chosen over Streamlit for a professional dashboard (user decision). |
| D16 | Deployment | Local only: two processes (uvicorn + Vite dev server / static build). No auth | Single-user academic prototype; avoids hosting cost and secrets exposure. |
| D17 | Repository | **Private** Git repository | Syllabus forbids uploading course materials to public GitHub. |
| D18 | Output framing | Every report carries a "not investment advice" disclaimer; the system never emits buy/sell recommendations | Ethical constraint; see report §1.2.3. |
| D19 | Report deliverable | Sections 1–4 of the course template, **no numeric targets** | User decision: unmet stated numbers would be penalised; directional hypotheses only. |

## 4. Architecture

### 4.1 Components and data flow

```mermaid
flowchart LR
  subgraph EXT[External services]
    SEC[(SEC EDGAR\ncompanyfacts, submissions,\n10-K documents)]
    OR[OpenRouter API]
    LMS[LM Studio\nlocal server]
  end
  subgraph SS1[SS1 · Financial Data & Analytics Engine]
    CL[SEC client\nrate-limited + SQLite cache] --> MAP[Concept mapping\n+ FY alignment]
    MAP --> RAT[Ratio engine]
    RAT --> SCO[Health scores]
    RAT --> TRD[Trends + red flags]
    RAT --> PEER[Peer percentiles]
    CL --> TXT[10-K Item 1A / 7 text*]
    TXT --> TONE[LM tone*]
  end
  subgraph SS2[SS2 · AI Insight Engine]
    LED[Fact ledger] --> PR[Section prompts]
    PR --> GW[LLM gateway]
    GW --> GUARD[Numeric guard]
    GUARD --> JUDGE[LLM judge]
    TXT --> RAG[Retriever*]
    RAG --> PR
  end
  subgraph SS3[SS3 · Web Application]
    API[FastAPI REST] --> UI[React dashboard]
  end
  SEC --> CL
  RAT & SCO & TRD & PEER & TONE --> LED
  GW <--> OR
  GW <--> LMS
  JUDGE <--> OR
  SS1 --> API
  SS2 --> API
```

### 4.2 Request lifecycle (one report section)

1. UI calls `GET /api/companies/{ticker}/financials` → SS1 returns aligned facts + ratios (from cache after first call).
2. UI calls `GET /api/companies/{ticker}/analysis?fy=` → scores, flags, peers (+ tone*).
3. For each section in `GET /api/report/sections`, UI calls `POST /api/companies/{ticker}/report/{section_id}` with `{fy, backend, judge}`.
4. SS2 builds the ledger, slices it for the section, builds the prompt, calls the writer model, runs the guard, optionally the judge, and returns `SectionReport`.
5. UI renders text with each number span coloured by guard status and shows judge verdict chips.

### 4.3 Key data structures

```python
@dataclass(frozen=True)
class FactValue:          # one aligned XBRL value
    item: str             # canonical item, e.g. "revenue"
    fiscal_year: int
    value: float
    unit: str             # "USD", "shares", "USD/shares"
    concept: str          # XBRL concept actually used, e.g. "us-gaap:Revenues"
    accession: str        # filing accession number (traceability)
    period_end: date

@dataclass(frozen=True)
class LedgerEntry:        # one number the LLM is allowed to use
    id: str               # "gross_margin.FY2024", "revenue.yoy_pct.FY2024"
    label: str            # "Gross margin"
    value: float
    unit: str             # "pct" | "pp" | "x" | "USD" | "score" | "count"
    period: str           # "FY2024"
    display: str          # canonical text the LLM must copy, e.g. "46.2%"
    source: str           # "xbrl:us-gaap:GrossProfit / us-gaap:Revenues"
```

### 4.4 Report sections (fixed)

`overview`, `profitability`, `liquidity`, `leverage`, `efficiency`, `cash_flow`, `health_scores`*, `peers`*, `red_flags`*, `risks`* (* = appears once the corresponding Should/Could feature exists; MVP has the first six).

## 5. Sub-system details

### 5.1 SS1 — Financial Data & Analytics Engine

**Canonical items and XBRL fallbacks** (first available concept wins; derived rule last):

| Item | Concepts (in order) | Derivation fallback |
|---|---|---|
| revenue | `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `RevenueFromContractWithCustomerIncludingAssessedTax`, `SalesRevenueNet` | — |
| cost_of_revenue | `CostOfRevenue`, `CostOfGoodsAndServicesSold`, `CostOfGoodsSold` | — |
| gross_profit | `GrossProfit` | revenue − cost_of_revenue |
| operating_income | `OperatingIncomeLoss` | — |
| net_income | `NetIncomeLoss`, `ProfitLoss` | — |
| interest_expense | `InterestExpense`, `InterestExpenseNonoperating`, `InterestExpenseDebt` | — |
| sga | `SellingGeneralAndAdministrativeExpense` | — |
| d_and_a | `DepreciationDepletionAndAmortization`, `DepreciationAndAmortization`, `Depreciation` | — |
| total_assets | `Assets` | — |
| current_assets | `AssetsCurrent` | — |
| current_liabilities | `LiabilitiesCurrent` | — |
| total_liabilities | `Liabilities` | `LiabilitiesAndStockholdersEquity` − equity |
| equity | `StockholdersEquity`, `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` | — |
| retained_earnings | `RetainedEarningsAccumulatedDeficit` | — |
| cash | `CashAndCashEquivalentsAtCarryingValue`, `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents` | — |
| receivables | `AccountsReceivableNetCurrent` | — |
| inventory | `InventoryNet` | — |
| ppe_net | `PropertyPlantAndEquipmentNet` | — |
| long_term_debt | `LongTermDebtNoncurrent`, `LongTermDebt` | — |
| operating_cash_flow | `NetCashProvidedByUsedInOperatingActivities` | — |
| capex | `PaymentsToAcquirePropertyPlantAndEquipment` | — |
| shares_outstanding | `dei:EntityCommonStockSharesOutstanding`, `WeightedAverageNumberOfDilutedSharesOutstanding` | — |

Flow items require a duration of 350–380 days; stock items are instants at the fiscal-year end. Missing items yield `status="missing_input"` for any ratio that needs them — never a silent zero.

**Ratios (initial set):** gross margin, operating margin, net margin, ROA, ROE, current ratio, quick ratio, cash ratio, debt-to-equity, liabilities-to-assets, interest coverage, asset turnover, inventory turnover, receivables turnover (DSO), operating-cash-flow margin, free cash flow, FCF margin, cash conversion (OCF / net income), revenue growth, net-income growth.

**Health scores:**
- Altman Z″ = 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4, with X1 = working capital / TA, X2 = retained earnings / TA, X3 = EBIT / TA, X4 = book equity / total liabilities. Zones: safe > 2.60, grey 1.10–2.60, distress < 1.10.
- Piotroski F = sum of 9 binary signals (ROA > 0, CFO > 0, ΔROA > 0, CFO > NI, Δleverage < 0, Δcurrent ratio > 0, no share issuance, Δgross margin > 0, Δasset turnover > 0).
- Beneish M (8-variable) = −4.84 + 0.920·DSRI + 0.528·GMI + 0.404·AQI + 0.892·SGI + 0.115·DEPI − 0.172·SGAI + 4.679·TATA − 0.327·LVGI; flag when M > −1.78.
(These constants are published formula parameters, not project targets.)

**Red-flag rules (initial):** receivables growing faster than revenue; inventory growing faster than revenue; positive net income with negative operating cash flow; consecutive declines in gross margin; interest coverage deteriorating below 1.5×; Altman Z″ in distress zone; Beneish M above threshold; liabilities growing faster than assets. Could: tone gap (net tone above peer median while revenue growth and margin both fall) and tone shift (largest negative YoY tone change within the firm's own history). Every flag carries the ledger IDs that justify it.

### 5.2 SS2 — AI Insight Engine

**Writer prompt contract** (per section): system message sets role (financial analyst writing for retail investors / students), rules — *use only numbers from the provided list, copy them exactly as displayed, never compute new numbers, describe direction in words, no investment advice, 120–200 words*. User message: company name, fiscal year, section title, the ledger slice as `id | label | display | period` lines, plus (Could) up to k retrieved excerpts with IDs to cite as `[E1]`.

**Numeric guard algorithm:**
1. `extract_numbers(text)`: regex for optional sign/parentheses, optional `$`, digits with thousands separators and decimals, optional scale (`K`, `M`, `B`, `thousand`, `million`, `billion`, `trillion`) and unit (`%`, `x`/`×`, `pp`/`percentage points`, `bps`).
2. Classify as **ignored** when: a 4-digit integer 1990–2100 without unit (year), part of `FY2024`/`Q4`, ordinal, or a unitless integer ≤ 12 that matches no ledger entry.
3. Normalise to the ledger's base unit (percent value for `%`/`pp`, ratio for `x`, absolute USD for currency).
4. Match against ledger entries with compatible units comparing **absolute values** (direction is the judge's job), tolerance = half a unit of the last digit shown, times scale (e.g. "46%" matches 46.2; "$383.3 billion" matches 383,285,000,000).
5. Status per mention: verified (+ matched entry ID) / unverified / ignored. Section metric: **unsupported-number rate** = unverified / (verified + unverified).

**Judge contract:** input = section text + the same ledger slice + excerpts; output JSON `{"claims":[{"claim": str, "verdict": "supported"|"contradicted"|"not_verifiable", "evidence": [ledger or excerpt IDs]}]}`. Parse with pydantic; on parse failure retry once with a format reminder, then mark the section "judge failed" (never blocks).

### 5.3 SS3 — Web Application

**REST API**

| Method & path | Returns |
|---|---|
| `GET /api/health` | SEC reachability, LM Studio reachable, OpenRouter key configured, judge enabled |
| `GET /api/companies?query=` | matching universe companies (ticker, name, SIC, sector) |
| `GET /api/companies/{ticker}/financials` | aligned facts + ratios per fiscal year |
| `GET /api/companies/{ticker}/analysis?fy=` | scores, flags, peers (+ tone*) |
| `GET /api/report/sections` | section list (id, title, available) |
| `POST /api/companies/{ticker}/report/{section_id}` | `SectionReport` {text, mentions[], unsupported_rate, verdicts[]?, model, latency_s} |
| `POST /api/companies/{ticker}/chat`* | Could: grounded answer with the same guard |

**UI layout:** search bar → company page with header (name, ticker, SIC, FY selector, backend selector, disclaimer) and tabs: *Overview* (KPI cards + revenue/margin trend charts), *Ratios* (table + sparkline per ratio), *Health* (score gauges with components), *Peers* (percentile bars), *Red flags* (cards linking to evidence), *AI report* (sections streaming in one by one; numbers green = verified, amber = unverified; judge chips; citations*).

## 6. Evaluation plan (directional, no targets)

| ID | Question | Method | Reported as |
|---|---|---|---|
| E1 | Are extracted values and ratios correct? | Reference set: ~20 companies × key items read by hand from the 10-K HTML statements (independent of the XBRL pipeline); compare | Agreement rate, list of mismatches with causes |
| E2 | Does ledger grounding + guard reduce unsupported numbers? | Same companies × sections × 2 writers under **B0 unconstrained** (writer receives raw statement values, computes its own ratios) vs **B1 ledger-grounded** (ours). Guard checker used as the measuring instrument against the full ledger | Unsupported-number rate per condition and writer (H1: B1 lower than B0) |
| E3 | Are qualitative claims supported? | Judge verdicts on E2 outputs; plus a manual spot-check of a sample of verdicts by the author | Share of contradicted claims per condition (H2: lower in B1); judge–human agreement on the sample |
| E4 | Local vs hosted writer | E2/E3 split by backend; latency per section | Descriptive comparison |
| E5 | Non-LLM baseline | Rule/template report (Concept C3) rated with the same judge rubric | Descriptive comparison of insight quality |

## 7. Risks (summary; full table in report §2.6)

Schedule overrun (solo, 5 build weeks) → MoSCoW + MVP gate in Week 8 + Week 11 buffer. Inconsistent XBRL tagging → fallback chains + `missing_input` status + E1 check. Weak/slow local 4B model → per-section small prompts; OpenRouter for the demo. Guard false positives → flag-not-block + canonical display strings. Judge unreliability → judge only qualitative claims + manual spot-check. Users reading output as advice → disclaimers, no recommendations.

## 8. Timeline (Monday-start weeks; W1 = 21 Sep 2026)

| Week | Dates | Work | Milestone |
|---|---|---|---|
| W2 | 28 Sep – 4 Oct | Topic selection, need analysis, requirements | |
| W3 | 5 – 11 Oct | Literature search | |
| W4 | 12 – 18 Oct | Literature review, concepts | |
| W5 | 19 – 25 Oct | System design, this document, report §1–4 | **M1** report §1–4 |
| W6 | 26 Oct – 1 Nov | Tasks 1–4 (SS1 core) | |
| W7 | 2 – 8 Nov | Tasks 5–8 (SS2 core) | |
| W8 | 9 – 15 Nov | Tasks 9–11 (SS3) | **M2 MVP** (all Must items) |
| W9 | 16 – 22 Nov | Tasks 12–16 (Should items + reference set) | |
| W10 | 23 – 29 Nov | Tasks 17–19 (Could items, experiments), final report | **M3 final delivery** |
| W11 | 30 Nov – 6 Dec | Buffer, presentation preparation | **M4** presentation |

---

# Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Financial AI Analyzer described above, Must items by end of Week 8, Should/Could by end of Week 10.

**Architecture:** Python package `fin_analyzer` (SS1 analytics + SS2 insight) behind a FastAPI app; React/Vite SPA consumes the REST API. All numbers are produced by SS1; the LLM only writes; the guard and judge verify.

**Tech Stack:** Python 3.14, uv, httpx, pydantic v2 + pydantic-settings, PyYAML, FastAPI, uvicorn, openai (OpenAI-compatible client), edgartools (text sections), fastembed, numpy, pytest, respx (HTTP mocking); Node 22+, React, Vite, TypeScript, Tailwind CSS, Recharts, Vitest.

**Spec:** this document, Sections 1–7.

## Global Constraints

- Python `requires-python = ">=3.14"`; dependency manager `uv`; no PyTorch dependency.
- Every SEC request sends `User-Agent: "<name> <email>"` from `SEC_USER_AGENT`; at most 10 requests/second; all responses cached in SQLite.
- Universe = S&P 500 snapshot minus SIC 6000–6799; fiscal years FY2019–FY2025; form `10-K` only.
- The LLM never receives a task that requires arithmetic; all displayed numbers come from `LedgerEntry.display`.
- Writer backends: `local` → `LMSTUDIO_BASE_URL` (default `http://localhost:1234/v1`, model `WRITER_MODEL_LOCAL`, default `spark-x2.5-4b`); `openrouter` → `https://openrouter.ai/api/v1` (model `WRITER_MODEL_API`, default `deepseek/deepseek-v4.1-flash`). Judge model `JUDGE_MODEL` via OpenRouter.
- Missing data is explicit (`status="missing_input"`), never zero.
- Guard and judge never block a report; they annotate it.
- Every report view shows the disclaimer: "Educational analysis generated with AI assistance. Not investment advice."
- Repository is private.

## Review Focus

- Company whose 10-K uses a revenue concept not in the fallback list → ratios show "missing input", report section still renders. Test: `test_ratio_missing_revenue_is_missing_not_zero` (Task 4).
- Fiscal years ending in January/February (retailers) → labelled with the company's own fiscal year, no duplicated or skipped year. Test: `test_fiscal_year_alignment_january_year_end` (Task 3).
- LLM writes "$1.2 billion" where the ledger has 1,213,000,000 → verified, not flagged; writes "12.5%" where ledger has 12.46 → verified. Test: `test_guard_rounding_and_scale_tolerance` (Task 7).
- LM Studio not running / OpenRouter key missing → API returns a clear 503 with the backend name; UI shows it and offers the other backend. Test: `test_report_backend_unavailable_returns_503` (Task 9).
- Negative values and losses written in words ("a loss of $45 million" vs ledger −45,000,000) → verified by absolute-value match. Test: `test_guard_matches_absolute_value_of_losses` (Task 7).

## Repository layout

```
financial-ai-analyzer/
├── backend/
│   ├── pyproject.toml
│   ├── .env.example
│   ├── resources/  concept_map.yaml · sp500_snapshot_2026-10.csv · lm_dictionary/ (local only, not committed)
│   ├── src/fin_analyzer/
│   │   ├── config.py
│   │   ├── storage/cache.py
│   │   ├── edgar/      http.py · universe.py · facts.py · filing_text.py
│   │   ├── analytics/  ratios.py · scores.py · trends.py · flags.py · peers.py · sentiment.py
│   │   ├── insight/    ledger.py · sections.py · prompts.py · llm.py · guard.py · judge.py · retrieval.py · writer.py
│   │   └── api/        main.py · schemas.py · routes_companies.py · routes_report.py
│   ├── scripts/        build_universe.py · build_peer_table.py
│   └── tests/          fixtures/ (trimmed companyfacts JSON for 3 companies) + test_*.py
├── frontend/           Vite React TS app (src/api.ts, pages/, components/)
├── experiments/        reference_set.csv · check_reference.py · run_guard_ablation.py · results/
└── docs/               design doc copy, report figures
```

### Task 1: Project scaffold, settings, cache and SEC client (W6)

**Files:** Create `backend/pyproject.toml`, `backend/.env.example`, `src/fin_analyzer/config.py`, `src/fin_analyzer/storage/cache.py`, `src/fin_analyzer/edgar/http.py`; Test `tests/test_http.py`, `tests/test_cache.py`.

**Interfaces — Produces:**
- `Settings` (pydantic-settings, env-prefixed): `sec_user_agent: str`, `cache_db: Path = Path("data/cache.sqlite")`, `lmstudio_base_url: str`, `writer_model_local: str`, `openrouter_api_key: str | None`, `writer_model_api: str`, `judge_model: str | None`, `judge_enabled: bool = True`; `get_settings() -> Settings` (cached).
- `Cache(db_path: Path)`: `get(key: str) -> bytes | None`, `put(key: str, data: bytes, ttl_days: int) -> None`.
- `SecClient(user_agent: str, cache: Cache, max_rps: float = 10.0)`: `get_json(url: str, ttl_days: int = 7) -> dict`.

- [x] **Step 1: Write failing tests** — `test_cache_roundtrip` (put then get returns same bytes); `test_cache_expired_returns_none` (ttl 0 → None); `test_sec_client_sends_user_agent` (respx asserts header equals configured UA); `test_sec_client_uses_cache` (second call makes no HTTP request); `test_sec_client_rate_limit` (11 uncached calls take ≥ 1.0 s with `max_rps=10`).
- [x] **Step 2: Run** `uv run pytest tests/test_cache.py tests/test_http.py -v` → FAIL (import errors).
- [x] **Step 3: Implement** the three units. Cache table `cache(key TEXT PRIMARY KEY, data BLOB, expires_at REAL)`. Rate limit by minimum interval between requests. Retry 429/503 up to 3 times with exponential backoff.
- [x] **Step 4: Run tests** → PASS.
- [x] **Step 5: Commit** `feat: settings, sqlite cache and rate-limited SEC client`.

### Task 2: Company universe (W6)

**Files:** Create `edgar/universe.py`, `scripts/build_universe.py`, `resources/sp500_snapshot_2026-10.csv`; Test `tests/test_universe.py`.

**Interfaces — Consumes:** `SecClient.get_json`. **Produces:** `Company(ticker: str, cik: int, name: str, sic: int, sic_description: str)`; `is_financial(sic: int) -> bool`; `load_universe(path: Path) -> list[Company]` (financials already removed); `find_company(query: str, universe: list[Company]) -> list[Company]` (ticker prefix or name substring, case-insensitive).

- [x] **Step 1: Failing tests** — `test_is_financial_bounds` (6000 and 6799 → True; 5999 and 6800 → False); `test_load_universe_excludes_financials` (fixture CSV with one bank → absent); `test_find_company_by_ticker_and_name` ("aap" → AAPL first; "micro" → MSFT).
- [x] **Step 2: Run** → FAIL.
- [x] **Step 3: Implement.** `build_universe.py` reads the S&P 500 snapshot (ticker list, dated), maps ticker→CIK via `https://www.sec.gov/files/company_tickers.json`, fetches SIC from `https://data.sec.gov/submissions/CIK##########.json`, writes `resources/universe.csv`.
- [x] **Step 4: Run tests** → PASS; run the script once and commit the generated CSV.
- [x] **Step 5: Commit** `feat: S&P 500 non-financial universe`.

### Task 3: Concept mapping and fiscal-year alignment (W6)

**Files:** Create `resources/concept_map.yaml` (table in §5.1), `edgar/facts.py`; Test `tests/test_facts.py` with fixtures `tests/fixtures/{AAPL,WMT,MSFT}_companyfacts.json` (trimmed real responses).

**Interfaces — Produces:** `FactValue` (§4.3); `AnnualFacts = dict[int, dict[str, FactValue]]`; `fetch_company_facts(client: SecClient, cik: int) -> dict`; `align_annual_facts(companyfacts: dict, concept_map: dict, years: range = range(2019, 2026)) -> AnnualFacts`.

- [x] **Step 1: Failing tests** — `test_revenue_fallback_concept` (company tagging only `RevenueFromContractWithCustomerExcludingAssessedTax` → `revenue` present, `concept` records that tag); `test_flow_item_requires_annual_duration` (quarterly duration facts ignored); `test_latest_filed_value_wins` (restated comparative replaces original); `test_fiscal_year_alignment_january_year_end` (WMT period ending 2025-01-31 labelled FY2025, consecutive years without gaps); `test_gross_profit_derived_when_untagged`.
- [x] **Step 2: Run** → FAIL.
- [x] **Step 3: Implement** per D5: for each 10-K accession, current period end = max `end` among its `fp == "FY"` facts; label = that filing's `fy`; build `period_end → fiscal_year` map, then assign every annual fact by its `end`.
- [x] **Step 4: Run tests** → PASS.
- [x] **Step 5: Commit** `feat: XBRL concept mapping and fiscal-year alignment`.

### Task 4: Ratio engine (W6)

**Files:** Create `analytics/ratios.py`, `analytics/trends.py`; Test `tests/test_ratios.py`.

**Interfaces — Consumes:** `AnnualFacts`. **Produces:** `RatioValue(value: float | None, unit: Literal["pct","x","USD","days"], status: Literal["ok","missing_input","undefined"], inputs: dict[str, float])`; `RATIO_DEFS: dict[str, RatioDef]` (§5.1 list); `compute_ratios(facts: AnnualFacts) -> dict[int, dict[str, RatioValue]]`; `yoy(series: dict[int, float | None]) -> dict[int, dict[str, float | None]]` with keys `abs_change`, `pct_change`, `pp_change` (for pct-unit series).

- [x] **Step 1: Failing tests** — `test_gross_margin_value` (rev 100, GP 40 → 40.0 pct); `test_current_ratio_value`; `test_ratio_missing_revenue_is_missing_not_zero`; `test_division_by_zero_is_undefined` (equity 0 → D/E `undefined`); `test_yoy_pct_and_pp_change` (margin 40→42 → pp_change 2.0, pct_change 5.0); `test_ratios_on_fixture_apple_fy2024` (gross margin equals hand-computed value from fixture to 1e-9).
- [x] **Step 2–4:** Run → FAIL; implement; run → PASS.
- [x] **Step 5: Commit** `feat: ratio engine and YoY trends`.

### Task 5: Fact ledger and canonical formatting (W7)

**Files:** Create `insight/ledger.py`, `insight/sections.py`; Test `tests/test_ledger.py`.

**Interfaces — Consumes:** `AnnualFacts`, ratios, `yoy`. **Produces:** `LedgerEntry` (§4.3); `format_value(value: float, unit: str) -> str` (pct → 1 decimal + "%"; pp → 1 decimal + " pp"; x → 2 decimals + "x"; USD → scaled to K/M/B/T with 1 decimal, e.g. "$383.3 billion"; score → 2 decimals; count → integer); `Ledger(entries: list[LedgerEntry])` with `slice(tags: set[str], fy: int) -> list[LedgerEntry]`; `build_ledger(company: Company, facts, ratios, fy: int, extras: dict | None = None) -> Ledger` (extras = scores/peers/flags/tone later); `Section(id: str, title: str, tags: set[str], guidance: str)` and `SECTIONS: list[Section]`.

- [x] **Step 1: Failing tests** — `test_format_usd_billions` (383_285_000_000 → "$383.3 billion"); `test_format_pct_and_pp`; `test_format_negative_usd` (−45_000_000 → "−$45.0 million"); `test_ledger_contains_current_and_prior_year_and_yoy`; `test_slice_only_section_tags`; `test_ledger_ids_unique`.
- [x] **Step 2–4:** Run → FAIL; implement; run → PASS.
- [x] **Step 5: Commit** `feat: fact ledger with canonical display strings`.

### Task 6: LLM gateway (LM Studio + OpenRouter) (W7)

**Files:** Create `insight/llm.py`; Test `tests/test_llm.py`.

**Interfaces — Produces:** `BackendUnavailable(Exception)` with `.backend: str`; `LLMClient(base_url: str, api_key: str, model: str, timeout_s: float)` with `complete(messages: list[dict], temperature: float = 0.2, max_tokens: int = 600, json_mode: bool = False) -> LLMResult(text: str, model: str, latency_s: float, usage: dict | None)`; `get_writer(backend: Literal["local","openrouter"], settings: Settings) -> LLMClient`; `get_judge(settings: Settings) -> LLMClient | None`; `ping(client: LLMClient) -> bool`.

- [x] **Step 1: Failing tests** (respx-mocked `/chat/completions`) — `test_local_uses_lmstudio_base_url`; `test_openrouter_sends_bearer_key`; `test_connection_error_raises_backend_unavailable`; `test_get_judge_none_when_disabled_or_no_key`.
- [x] **Step 2–4:** Run → FAIL; implement with the `openai` SDK (`OpenAI(base_url=..., api_key=...)`; LM Studio accepts any key string, use `"lm-studio"`); run → PASS.
- [x] **Step 5: Manual check:** with LM Studio running Spark-X2.5-4B and a real OpenRouter key, `uv run python -m fin_analyzer.insight.llm --smoke` prints one short completion from each backend.
- [x] **Step 6: Commit** `feat: OpenAI-compatible gateway for LM Studio and OpenRouter`.

### Task 7: Numeric grounding guard (W7)

**Files:** Create `insight/guard.py`; Test `tests/test_guard.py`.

**Interfaces — Consumes:** `LedgerEntry`. **Produces:** `NumberMention(text: str, start: int, end: int, value: float, unit: Literal["pct","pp","x","USD","plain"], decimals: int)`; `extract_numbers(text: str) -> list[NumberMention]`; `CheckedMention(mention: NumberMention, status: Literal["verified","unverified","ignored"], entry_id: str | None)`; `GuardResult(mentions: list[CheckedMention], unsupported_rate: float | None)`; `verify_numbers(text: str, entries: list[LedgerEntry]) -> GuardResult`.

- [x] **Step 1: Failing tests** — `test_extract_currency_with_scale` ("$383.3 billion" → value 383.3e9, unit USD, decimals 1); `test_extract_percent_and_pp`; `test_extract_parentheses_negative` ("(45.0) million" → −45e6); `test_years_and_fiscal_labels_ignored` ("in FY2024 and 2023" → all ignored); `test_guard_rounding_and_scale_tolerance` ("12.5%" vs 12.46 → verified; "$1.2 billion" vs 1_213_000_000 → verified; "12.7%" vs 12.46 → unverified); `test_guard_matches_absolute_value_of_losses`; `test_unit_mismatch_not_verified` ("1.45%" vs entry 1.45 x → unverified); `test_unsupported_rate_none_when_no_checkable_numbers`.
- [x] **Step 2–4:** Run → FAIL; implement per §5.2 algorithm; run → PASS.
- [x] **Step 5: Commit** `feat: deterministic numeric grounding guard`.

### Task 8: Prompts and section writer (W7)

**Files:** Create `insight/prompts.py`, `insight/writer.py`; Test `tests/test_writer.py`.

**Interfaces — Consumes:** `Ledger`, `SECTIONS`, `get_writer`, `verify_numbers`. **Produces:** `writer_messages(company: Company, fy: int, section: Section, entries: list[LedgerEntry], excerpts: list[Excerpt] | None = None) -> list[dict]`; `baseline_messages(company: Company, fy: int, section: Section, raw_facts: dict[str, FactValue]) -> list[dict]` (experiment B0); `SectionReport(section_id: str, text: str, guard: GuardResult, verdicts: list[JudgeVerdict] | None, model: str, latency_s: float, judged: bool)`; `generate_section(ticker: str, fy: int, section_id: str, backend: str, judge: bool) -> SectionReport`.

- [x] **Step 1: Failing tests** (fake `LLMClient` returning canned text) — `test_prompt_lists_every_slice_entry_display`; `test_prompt_forbids_computation_and_advice` (system message contains both rules); `test_generate_section_attaches_guard_result`; `test_generate_section_unknown_section_raises_keyerror`.
- [x] **Step 2–4:** Run → FAIL; implement; run → PASS.
- [x] **Step 5: Manual check:** generate `profitability` for AAPL FY2024 with both backends; read output; record in `experiments/notes.md` any guard false positives and fix normalisation with a new test if needed.
- [x] **Step 6: Commit** `feat: per-section grounded report writer`.

### Task 9: FastAPI backend (W8)

**Files:** Create `api/main.py`, `api/schemas.py`, `api/routes_companies.py`, `api/routes_report.py`; Test `tests/test_api.py` (FastAPI `TestClient`, SS1/SS2 functions monkeypatched).

**Interfaces — Produces:** the endpoints in §5.3; pydantic response models mirroring `Company`, ratios, `SectionReport`. CORS allows the Vite dev origin.

- [x] **Step 1: Failing tests** — `test_health_reports_backends`; `test_search_companies`; `test_financials_shape` (years sorted, ratio status present); `test_unknown_ticker_404`; `test_report_section_returns_mentions_with_spans`; `test_report_backend_unavailable_returns_503`.
- [x] **Step 2–4:** Run → FAIL; implement; run → PASS.
- [x] **Step 5: Commit** `feat: REST API`.

### Task 10: React dashboard shell (W8)

**Files:** Create `frontend/` (Vite React TS + Tailwind + Recharts), `src/api.ts`, `src/pages/Search.tsx`, `src/pages/Company.tsx`, `src/components/{KpiCards,TrendChart,RatioTable,BackendSelector,Disclaimer}.tsx`; Test `src/components/RatioTable.test.tsx`.

**Interfaces — Consumes:** REST API. **Produces:** typed `api.ts` functions `searchCompanies(q)`, `getFinancials(ticker)`, `getAnalysis(ticker, fy)`, `getSections()`, `generateSection(ticker, sectionId, body)`.

- [x] **Step 1: Failing test** — `RatioTable renders "missing input" badge for status missing_input`.
- [x] **Step 2–4:** `npm run test` → FAIL; implement pages/components; → PASS.
- [x] **Step 5: Manual check:** `npm run dev` + `uv run uvicorn fin_analyzer.api.main:app` → search "AAPL" → company page shows KPI cards and a revenue/margin chart for FY2019–FY2025.
- [x] **Step 6: Commit** `feat: dashboard shell`.

### Task 11: AI report view with verification highlighting (W8) — **MVP gate**

**Files:** Create `src/components/{ReportView,VerifiedText}.tsx`; Test `src/components/VerifiedText.test.tsx`.

**Interfaces — Consumes:** `SectionReport` JSON (mentions with `start`, `end`, `status`, `entry_id`).

- [x] **Step 1: Failing tests** — `VerifiedText wraps verified spans with data-status="verified"`; `unverified spans get data-status="unverified" and a tooltip "Not found in computed data"`; `ignored spans are plain text`.
- [x] **Step 2–4:** → FAIL; implement (sections requested sequentially, each rendered as it arrives; backend selector local/OpenRouter; disclaimer always visible); → PASS.
- [x] **Step 5: MVP demo check:** full report for 3 companies with both backends; screenshot into `docs/`.
- [x] **Step 6: Commit** `feat: AI report view with verified numbers (MVP)`.

### Task 12: Health scores (W9)

**Files:** Create `analytics/scores.py`; Test `tests/test_scores.py`.
**Produces:** `ScoreResult(name: str, value: float | None, label: str | None, components: dict[str, float | None], status: str)`; `altman_z2(facts: AnnualFacts, fy: int)`, `piotroski_f(facts, fy)`, `beneish_m(facts, fy)` → `ScoreResult`.

- [x] **Step 1: Failing tests** — `test_altman_z2_formula_and_zones` (hand-made inputs → expected value; 2.61 → "safe", 1.0 → "distress"); `test_piotroski_counts_nine_signals` (all-good fixture → 9); `test_piotroski_needs_prior_year` (first year → status `missing_input`); `test_beneish_formula` (all indices 1, TATA 0 → −4.84+0.920+0.528+0.404+0.892+0.115−0.172−0.327 = −2.48); `test_beneish_flag_above_threshold`.
- [x] **Step 2–4:** → FAIL; implement; → PASS. Add scores to ledger `extras` and `health_scores` section; add Health tab in UI.
- [x] **Step 5: Commit** `feat: Altman Z'', Piotroski F, Beneish M`.

### Task 13: Red flags (W9)

**Files:** Create `analytics/flags.py`; Test `tests/test_flags.py`.
**Produces:** `RedFlag(id: str, severity: Literal["info","warning","high"], title: str, evidence_ids: list[str])`; `detect_flags(facts, ratios, scores, fy: int, tone: ToneResult | None = None) -> list[RedFlag]` implementing the §5.1 rules.

- [x] **Step 1: Failing tests** — one test per rule with a minimal fixture that triggers it and one that does not, e.g. `test_receivables_outpace_revenue_flag`, `test_positive_ni_negative_ocf_flag`, `test_no_flags_on_healthy_fixture`; `test_flag_evidence_ids_exist_in_ledger`.
- [x] **Step 2–4:** → FAIL; implement; → PASS. Add `red_flags` section + Red flags tab.
- [x] **Step 5: Commit** `feat: rule-based red flags`.

### Task 14: Peer benchmarking (W9)

**Files:** Create `analytics/peers.py`, `scripts/build_peer_table.py`; Test `tests/test_peers.py`.
**Produces:** `peer_group(company: Company, universe: list[Company], min_peers: int = 5) -> list[Company]`; `PeerStat(value: float | None, peer_median: float | None, percentile: float | None, n: int)`; `peer_stats(ticker: str, fy: int, table: PeerTable) -> dict[str, PeerStat]`; `PeerTable.load(cache: Cache)`.

- [x] **Step 1: Failing tests** — `test_peer_group_two_digit_sic`; `test_peer_group_widens_to_one_digit`; `test_percentile_rank_ties`; `test_missing_peer_values_excluded_from_n`.
- [x] **Step 2–4:** → FAIL; implement; run `build_peer_table.py` (stores ratios for all universe companies, all years); → PASS. Add `peers` section + Peers tab.
- [x] **Step 5: Commit** `feat: SIC peer percentiles`.

### Task 15: LLM-as-a-judge (W9)

**Files:** Create `insight/judge.py`; Test `tests/test_judge.py`.
**Produces:** `JudgeVerdict(claim: str, verdict: Literal["supported","contradicted","not_verifiable"], evidence: list[str])`; `judge_messages(section_text: str, entries: list[LedgerEntry], excerpts: list[Excerpt] | None) -> list[dict]`; `judge_section(client: LLMClient, section_text: str, entries, excerpts=None) -> list[JudgeVerdict]`.

- [x] **Step 1: Failing tests** (fake client) — `test_parses_valid_json_verdicts`; `test_retries_once_on_invalid_json_then_raises_judgefailed`; `test_unknown_verdict_value_rejected`.
- [x] **Step 2–4:** → FAIL; implement; wire into `generate_section` (`judged=False` when judge unavailable); UI verdict chips; → PASS.
- [x] **Step 5: Commit** `feat: LLM-as-a-judge for qualitative claims`.

### Task 16: Reference set and data-accuracy check (W9) — evaluation E1

**Files:** Create `experiments/reference_set.csv` (columns: ticker, fy, item, value_usd, source_page_note), `experiments/check_reference.py`; Test `tests/test_check_reference.py`.
**Produces:** `compare(reference: list[RefRow], facts_by_ticker: dict[str, AnnualFacts]) -> list[RefResult(row, pipeline_value, rel_error, match: bool)]` with match = relative error ≤ 0.5% (rounding in printed statements).

- [x] **Step 1: Failing test** — `test_compare_flags_mismatch_and_missing`.
- [x] **Step 2–4:** → FAIL; implement; → PASS.
- [x] **Step 5:** Fill the CSV by hand from the 10-K HTML income statement / balance sheet / cash-flow statement for ~20 companies (diverse SIC); run the script; write mismatches + causes into `experiments/results/E1.md`; fix mappings where a cause is a missing fallback (with a new Task 3 test).
- [x] **Step 6: Commit** `eval: reference-set data accuracy check`.

### Task 17 (Could): 10-K text, retrieval and citations (W10)

**Files:** Create `edgar/filing_text.py`, `insight/retrieval.py`; Test `tests/test_retrieval.py`.
**Produces:** `get_10k_sections(ticker: str, fy: int) -> dict[Literal["1A","7"], str]` (edgartools `Company(ticker).get_filings(form="10-K")` → `filing.obj()` → `.risk_factors`, `.management_discussion`; cached); `Excerpt(id: str, item: str, text: str)`; `chunk(text: str, item: str, max_words: int = 180) -> list[Excerpt]`; `ExcerptIndex.build(excerpts)` and `.search(query: str, k: int = 4) -> list[Excerpt]` (fastembed `BAAI/bge-small-en-v1.5`, cosine on normalised NumPy matrix).

- [ ] **Step 1: Failing tests** — `test_chunk_respects_paragraphs_and_max_words`; `test_search_returns_most_similar_first` (tiny synthetic corpus); `test_excerpt_ids_stable`.
- [ ] **Step 2–4:** → FAIL; implement; add `risks` section with `[E#]` citations rendered as expandable quotes; → PASS.
- [ ] **Step 5: Commit** `feat: cited 10-K excerpts (RAG)`.

### Task 18 (Could): Loughran–McDonald tone (W10)

**Files:** Create `analytics/sentiment.py`; Test `tests/test_sentiment.py`.
**Produces:** `ToneResult(positive: int, negative: int, uncertainty: int, words: int, net_tone: float | None, uncertainty_share: float | None)`; `load_lm_dictionary(path: Path) -> LMDictionary`; `tone(text: str, d: LMDictionary) -> ToneResult` with net_tone = (pos − neg) / (pos + neg).

- [ ] **Step 1: Failing tests** — `test_tone_counts_case_insensitive`; `test_liability_is_not_negative` (finance dictionary property); `test_net_tone_none_when_no_sentiment_words`.
- [ ] **Step 2–4:** → FAIL; implement; add tone entries to ledger, tone-gap / tone-shift rules to Task 13 (with tests), Tone panel in UI; → PASS.
- [ ] **Step 5: Commit** `feat: Loughran–McDonald tone and tone flags`.

### Task 19: Experiments E2–E5 (W10)

**Files:** Create `experiments/run_guard_ablation.py`, `experiments/template_report.py` (Concept C3 baseline), `experiments/results/`.
**Produces:** CSV per run (`company, fy, section, condition{B0,B1,C3}, backend, unsupported_rate, n_verified, n_unverified, n_contradicted, n_claims, latency_s, model`), and `summarise.py` producing the tables for report §9.

- [ ] **Step 1:** Fix the company list (same ~20 as E1) and seed; record model IDs and dates in `results/RUN.md`.
- [ ] **Step 2:** Run B0 and B1 for both backends; run judge on all outputs; run C3.
- [ ] **Step 3:** Manually label a random sample of judge verdicts; compute agreement.
- [ ] **Step 4:** `summarise.py` → tables; commit raw CSVs (traceability per template §12).
- [ ] **Step 5: Commit** `eval: guard ablation, judge and baseline experiments`.

### Optional Could items (only if Tasks 1–19 are done before W10 ends)

- **Chat Q&A:** `POST /chat` answering from ledger + excerpts with the same guard; reuses `writer_messages` with a question instead of a section.
- **Earnings-direction prediction:** anonymised standardized statements (Kim et al.) → LLM predicts next-year EPS direction for historical years; reported descriptively with a note on training-data contamination.

## Self-review notes

- Spec coverage: every Must/Should/Could item in §2 maps to Tasks 1–19 (+ optional items). Evaluation E1 → Task 16; E2–E5 → Task 19.
- Types used across tasks (`AnnualFacts`, `LedgerEntry`, `GuardResult`, `SectionReport`, `JudgeVerdict`, `Excerpt`, `ToneResult`) are defined once, in the task that produces them.
- Review Focus items each have a named test in their owning task.
