# Trained models: earnings direction (A) + return ranking (C, dropped)

> **Decision 2026-12-01: Model C dropped from final project (weak, not significant: holdout IC +0.018 t 0.47); code and results preserved in the backup zip.** Only Model A (earnings direction) ships. Model C sections below are kept as design history and are marked DROPPED.

Date: 2026-12-01. Status: approved by user (chose A + C; asked for full orchestration).

## Intent
Add the project's first trained models, as (1) report material with honest, leakage-free walk-forward evaluation and
(2) app features. Model A follows Kim et al. ("Financial Statement Analysis with LLMs", in ../papers/) and includes a
trained-model vs LLM comparison. Model C is a cross-sectional stock ranking model, reported honestly even if weak.

## Goals / non-goals / anti-goals
- Goals: reproducible scripts, walk-forward (time-ordered) evaluation against simple baselines, saved models,
  precomputed predictions served by the API, a UI card with a disclaimer (originally two; Model C dropped), results markdown for the report.
- Non-goals: deep learning, Colab/GPU (data is ~5–11k tabular rows), live retraining in the app, trading backtests
  with costs.
- Anti-goals (failure even if it "works"): any look-ahead leakage (using a 10-K before its filing date, labels from the
  future in training, random train/test splits); inflated claims; simulated results presented as real.

## Data available (all already cached in backend/data/cache.sqlite unless noted)
- XBRL companyfacts for ~403 of 405 coverage companies (annual facts; history typically back to ~2009).
  Each 10-K fact carries `filed` and `end` dates -> use `filed` as the point-in-time availability date.
- Existing analytics: analytics/ratios.py (21 ratios), analytics/scores.py (Altman Z'', Piotroski F, Beneish M,
  Dechow F via compute_scores), analytics/trends.py, tone table `tone_table_v1` (FY2022–2025 only),
  CHS table `chs_table_v1` (FY2022–2025), peer groups (analytics/peers.py).
- Prices: market/prices.py `get_prices` (yfinance, cached `prices_v1:<symbol>`, from 2018-01-01) + ^GSPC.
- Coverage: backend/resources/coverage_list.csv (405 current S&P 500 non-financials -> survivorship bias; must be
  stated in results).

## Shared feature pipeline (package backend/src/fin_analyzer/ml/)
- `ml/panel.py`: builds a company-fiscal-year panel: ticker, cik, sic, fy, fy_end, filed_date (10-K filing date),
  all 21 ratios, the 5 scores (+ their key components), YoY changes of key items (revenue, NI, OCF, margins),
  log total assets, tone features where present (NaN otherwise), plus `eps_diluted` and `net_income`.
  Missing values stay NaN (models must handle them). Cached as parquet/csv under backend/data/ml/ (gitignored).
- Point-in-time rule: a row for FY t is only usable for predictions made on/after `filed_date`.

## Model A — earnings direction
- Unit: company × FY t. Label y=1 if EPS_diluted(t+1) > EPS_diluted(t) (fallback net income if EPS missing; record
  which). Rows with t+1 unavailable are unlabeled (used only for live prediction).
- Features: panel features at t (and t-1 changes). No information dated after filed_date(t).
- Models: logistic regression (standardised, median-imputed + missing indicators) and sklearn
  HistGradientBoostingClassifier. Baselines: majority class, "same direction as last year", Piotroski F >= 5.
- Evaluation: expanding-window walk-forward; for each test FY T in 2016..2024, train on FY <= T-1 (labels known by
  then). Metrics per year and pooled: accuracy, balanced accuracy, AUC, F1, Brier. Feature importance
  (permutation) for the final model.
- LLM comparison (Kim et al. style): harness that sends anonymised, standardised statements (no ticker/name/years;
  relative year labels t, t-1) for a stratified sample (e.g. 200 test rows) to the app's LLM client
  (insight/llm.py, OpenRouter or LM Studio), chain-of-thought prompt, parse up/down + confidence. Run only if a
  backend is configured; never simulate. Report contamination caveat.
- Live output: probability EPS increases next year for each company's latest FY, top 3 drivers (logistic
  contributions or SHAP-like per-feature deltas).

## Model C — return ranking (DROPPED, see decision above)
- Unit: company × formation date d (calendar quarter ends, from 2019-03-31 so 12-month momentum exists, through the
  last quarter with a full next quarter of prices).
- Features at d: latest panel row with filed_date <= d (point-in-time), plus price features from prices up to d:
  momentum 12-1 month, 1-month reversal, 3-month volatility, log market cap, book-to-market, CHS components if
  available. Cross-sectionally rank-normalise features per date.
- Label: next-quarter excess return vs ^GSPC (d -> next quarter end); model target = cross-sectional rank (0..1).
- Models: Ridge on ranked features, HistGradientBoostingRegressor. Baselines: momentum-only rank, random.
- Evaluation: walk-forward by quarter (train on dates whose label period ended before d). Metrics: mean Spearman rank
  IC, IC std and t-stat, hit rate (IC>0), top-minus-bottom quintile mean excess return, cumulative long-short curve.
  State survivorship bias and no transaction costs.
- Live output: latest-quarter score -> percentile among coverage + quintile.

## Artefacts and serving
- Scripts: backend/scripts/train_earnings_model.py, [Model C script removed] (build data, evaluate,
  fit final model, write predictions). Models saved with joblib to backend/models/ (small; keep).
- Predictions stored in the SQLite cache: key `ml_predictions_v1` = JSON
  `{"earnings": {"model_version", "trained_at", "metrics": {...summary...}, "by_ticker": {TICKER: {"fy", "prob_up",
  "drivers": [{"feature", "label", "contribution"}]}}}}` (a Model C `"ranking"` section was originally planned; dropped).
- API: GET /api/companies/{ticker}/models -> that ticker's entries + each model's summary metrics; 404-free (nulls
  when missing).
- UI: new "Models" tab on the Company page with one card: "Earnings outlook" (probability, drivers, test accuracy/AUC
  vs baseline) with a disclaimer
  ("Experimental model; not investment advice") and a "how evaluated" line.
- Results for the report: experiments/results/E6_earnings_direction.md (tables + honest discussion; the planned Model C report was dropped), raw per-row predictions as CSV beside them.

## Builder calls (made by Claude, correctable)
- sklearn only (no lightgbm/torch) to keep dependencies light; laptop compute.
- EPS diluted as target (Kim et al.), NI fallback.
- Test years 2016–2024 for A (quarterly 2019Q1+ for C, dropped).
