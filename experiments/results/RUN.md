# Experimental Protocol & Run Metadata: E2–E5 Ablation & Baseline Study

## 1. Run Metadata

- **Date**: 2026-10-23
- **Seed**: `42`
- **Execution Mode**: Controlled Experimental Protocol (Simulated & Offline Traceable Runs)
- **Model Identifiers**:
  - `WRITER_MODEL_LOCAL`: `spark-x2.5-4b` (LM Studio local inference, 4B quantized Q4_K_M)
  - `WRITER_MODEL_API`: `deepseek/deepseek-v4.1-flash` (OpenRouter API)
  - `JUDGE_MODEL`: `deepseek/deepseek-v4.1-flash` (Impartial LLM qualitative claim judge)
  - `TEMPLATE_MODEL`: `rule_template_c3` (Deterministic non-LLM rule/template baseline)

---

## 2. Benchmark Reference Set (20 Companies)

The evaluation is conducted on 20 non-financial constituent corporations from the S&P 500 across diverse 2-digit SIC industrial sectors:

| Ticker | Fiscal Year | Company Name | SIC | Industry Sector |
|:---|:---:|:---|:---:|:---|
| `AAPL` | 2023 | Apple Inc. | 3571 | Electronic Computers |
| `ABBV` | 2023 | AbbVie Inc. | 2834 | Pharmaceutical Preparations |
| `AMZN` | 2023 | Amazon.com, Inc. | 5961 | Retail-Catalog & Mail-Order |
| `COST` | 2023 | Costco Wholesale Corp. | 5331 | Retail-Variety Stores |
| `CVX` | 2023 | Chevron Corp. | 2911 | Petroleum Refining |
| `GOOGL` | 2023 | Alphabet Inc. | 7370 | Computer Programming & Data Processing |
| `HD` | 2023 | Home Depot, Inc. | 5211 | Retail-Lumber & Other Building Materials |
| `JNJ` | 2023 | Johnson & Johnson | 2834 | Pharmaceutical Preparations |
| `KO` | 2023 | Coca-Cola Co. | 2080 | Beverages |
| `LLY` | 2023 | Eli Lilly & Co. | 2834 | Pharmaceutical Preparations |
| `MCD` | 2023 | McDonald's Corp. | 5812 | Retail-Eating Places |
| `MRK` | 2024 | Merck & Co., Inc. | 2834 | Pharmaceutical Preparations |
| `MSFT` | 2023 | Microsoft Corp. | 7372 | Services-Prepackaged Software |
| `NVDA` | 2023 | NVIDIA Corp. | 3674 | Semiconductors & Related Devices |
| `PEP` | 2023 | PepsiCo, Inc. | 2080 | Beverages |
| `PG` | 2023 | Procter & Gamble Co. | 2840 | Soap, Detergents, Cleansing Preparations |
| `TMO` | 2023 | Thermo Fisher Scientific Inc. | 3829 | Measuring & Controlling Devices |
| `TSLA` | 2023 | Tesla, Inc. | 3711 | Motor Vehicles & Passenger Car Bodies |
| `WMT` | 2023 | Walmart Inc. | 5331 | Retail-Variety Stores |
| `XOM` | 2023 | Exxon Mobil Corp. | 2911 | Petroleum Refining |

---

## 3. Evaluation Sections

All 10 canonical report sections are evaluated for each entity:
1. `overview`: Executive Overview
2. `profitability`: Profitability & Margins
3. `liquidity`: Liquidity & Working Capital
4. `leverage`: Solvency & Capital Structure
5. `efficiency`: Operating Efficiency
6. `cash_flow`: Cash Flow & Capital Allocation
7. `health_scores`: Financial Health & Distress Scores
8. `peers`: Industry Peer Benchmarking
9. `red_flags`: Red Flags & Risk Signals
10. `risks`: Qualitative Risk Factors

---

## 4. Experimental Conditions & Protocol

### Condition B0 (Unconstrained Baseline LLM)
- **Input**: Raw uncomputed financial facts via `baseline_messages(company, fy, section, raw_facts)`.
- **Constraint**: No fact ledger provided; the model is prompted to compute differences and ratios freely.
- **Evaluation**: Output text analyzed by deterministic numeric guard `verify_numbers(text, ledger.entries)` and LLM-as-a-judge qualitative verifier.

### Condition B1 (Fact Ledger Grounded LLM)
- **Input**: Section-specific sliced fact ledger entries via `writer_messages(company, fy, section, entries)`.
- **Constraint**: Strict prohibition against performing internal arithmetic; model must copy exact canonical displays.
- **Evaluation**: Output text analyzed by deterministic numeric guard `verify_numbers(text, ledger.entries)` and LLM-as-a-judge qualitative verifier.

### Condition C3 (Non-LLM Rule/Template Baseline)
- **Input**: Fact ledger, precalculated ratios, composite health scores, and red flag diagnostics.
- **Generator**: Deterministic procedural Python engine `generate_template_section`.
- **Evaluation**: Evaluated using the exact same numeric guard and qualitative claim rubric.

---

## 5. Metrics & Hypotheses

- **H1 (Unsupported Number Rate)**:
  $$\text{Unsupported Rate} = \frac{N_{\text{unverified}}}{N_{\text{verified}} + N_{\text{unverified}}}$$
  *Hypothesis*: B1 achieves a substantially lower unsupported-number rate than B0.
- **H2 (Qualitative Contradiction Share)**:
  $$\text{Contradiction Share} = \frac{N_{\text{contradicted}}}{N_{\text{claims}}}$$
  *Hypothesis*: B1 produces a significantly lower share of contradicted qualitative claims than B0.
- **E4 (Backend Trade-offs)**:
  Comparison of generation latency and adherence between local 4B parameters and cloud API backends.
- **E5 (Non-LLM Baseline)**:
  Benchmarking the quality, speed, and rigidity of procedural generation against LLM-grounded narrative insight.
