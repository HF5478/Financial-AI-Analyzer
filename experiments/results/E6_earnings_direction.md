# E6 - Earnings direction (Model A): trained models vs baselines vs LLM

Generated 2026-12-01T09:44:48Z by `backend/scripts/train_earnings_model.py` (model version `earnings-v1-hgb-2026-12-01`). All numbers are out-of-sample walk-forward results.

## Setup

- Unit: company x fiscal year t. Label y=1 if diluted EPS(t+1) > EPS(t) (net income fallback if EPS is missing). Features come from the 10-K for FY t only (21 ratios, Altman/Piotroski/Beneish/Dechow scores, YoY changes, EPS/NI direction last year, size). `lbl_*` columns are never features.
- Data: 5413 labeled rows (FY2009-2025), 399 tickers, base rate P(up) = 65.4% but unstable by year (see per-year table). FY2025 labels are incomplete, so test years are 2016-2024 (3270 test rows in the primary run).
- Walk-forward: for each test year T in 2016..2024 the models train on FY <= T-2 (primary). The T-1 cutoff is reported as a sensitivity row.
- Models: (1) logistic regression: 1%/99% winsorise, median impute + missing-value indicators, standardise, L2, C chosen per fold from {0.003..1} by log loss on an inner time-ordered validation (last 2 training FYs, 1-year gap); (2) sklearn HistGradientBoostingClassifier (native NaN, depth 3, lr 0.05, min leaf 30, L2 1.0), number of trees (<=300) chosen per fold by early stopping on the same kind of inner time-ordered holdout, then refit on all training rows. Hard predictions use P(up) >= 0.5.
- Baselines (all use training data or t-information only): majority class of the training years; 'same as last year' = predict up iff EPS(t) > EPS(t-1) (known at filing, net-income fallback, then training majority); Piotroski F >= 5 (missing F -> training majority class; 41.9% of test rows have no F-score). Best simple baseline by pooled accuracy: **Majority class (train)**.
- Feature sets: main model excludes `chs__prob` and `tone__net_tone` (only exist from FY2022, ~78% missing, so they are empty in every fold up to T=2024 except the last two and would add pure missing-indicator noise). The 'with sparse features' variant includes them. Beneish features (73% missing) stay in; imputation plus indicators handle them.

## Leakage controls

- Point-in-time: a row is built only from facts filed on/before its 10-K date; the label uses the t+1 10-K.
- Training cutoff T-2 (primary): FY T-1 labels depend on the FY T 10-K, filed (early in year T+1) around the same time as the test rows' own 10-Ks, so FY T-1 rows are excluded from training. The sensitivity row uses FY <= T-1 to show how much that matters.
- Hyperparameters (C, tree count) are chosen only inside the training window with a time-ordered inner split. Baseline majority rates and the Piotroski fill are computed from training data per fold.
- Model choice for the final fit (best pooled AUC among the two pre-declared models) uses the same test years, a mild selection effect among two candidates.
- Random splits are never used; imputer, scaler and winsoriser are fit on the training fold only.

## Pooled results, 2016-2024 (primary: train FY <= T-2)

| System | Accuracy | 95% CI | Bal. acc. | AUC | 95% CI | F1 | Brier |
|---|---|---|---|---|---|---|---|
| Logistic regression | 66.0% | [64.2%, 67.6%] | 56.5% | 0.646 | [0.625, 0.666] | 0.773 | 0.216 |
| Gradient boosting (HGB) | 68.1% | [66.4%, 69.7%] | 58.8% | 0.658 | [0.639, 0.678] | 0.787 | 0.212 |
| Majority class (train) | 63.6% | [61.9%, 65.3%] | 50.0% | 0.508 | [0.488, 0.525] | 0.778 | 0.232 |
| Same as last year (EPS_t > EPS_t-1) | 49.7% | [47.7%, 51.6%] | 45.3% | 0.450 | [0.434, 0.467] | 0.608 | n/a |
| Piotroski F >= 5 | 61.3% | [59.6%, 63.1%] | 49.6% | 0.481 | [0.463, 0.499] | 0.753 | n/a |
| Accruals only (single feature, -accruals/assets) | – | – | – | 0.620 | – | – | – |

CIs: bootstrap over tickers (1000 draws; rows of the same company are correlated). Brier is only defined for the probabilistic systems (majority = training base rate). AUC of the majority baseline is 0.508, not 0.5: its score is the training base rate of each test year.

Paired differences vs best simple baseline (Majority class (train)), same bootstrap draws:

| System | Accuracy diff | 95% CI | AUC diff | 95% CI |
|---|---|---|---|---|
| Logistic regression | +2.4 pp | [+1.1, +3.5] | +0.138 | [0.113, 0.165] |
| Gradient boosting (HGB) | +4.5 pp | [+3.2, +5.7] | +0.150 vs majority / +0.158 vs chance (0.5) | [0.127, 0.177] |
| Same as last year (EPS_t > EPS_t-1) | -13.9 pp | [-15.6, -12.3] | -0.058 | [-0.082, -0.033] |
| Piotroski F >= 5 | -2.3 pp | [-3.1, -1.5] | -0.027 | [-0.051, -0.001] |

## Per test year (primary)

Accuracy:

| System | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|
| P(up) in test year | 65.2% | 69.7% | 61.3% | 46.5% | 83.0% | 59.7% | 63.3% | 63.5% | 60.4% |
| n | 345 | 350 | 354 | 357 | 364 | 362 | 376 | 378 | 384 |
| Logistic regression | 64.1% | 71.7% | 65.0% | 52.4% | 77.7% | 63.8% | 69.1% | 65.3% | 64.3% |
| Gradient boosting (HGB) | 67.8% | 75.4% | 65.0% | 51.8% | 81.6% | 66.3% | 67.8% | 72.2% | 64.6% |
| Majority class (train) | 65.2% | 69.7% | 61.3% | 46.5% | 83.0% | 59.7% | 63.3% | 63.5% | 60.4% |
| Same as last year (EPS_t > EPS_t-1) | 50.1% | 44.3% | 50.3% | 50.7% | 43.4% | 52.2% | 48.7% | 52.9% | 53.9% |
| Piotroski F >= 5 | 63.2% | 66.6% | 61.0% | 47.9% | 75.3% | 59.7% | 58.8% | 62.2% | 57.6% |

AUC:

| System | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|
| Logistic regression | 0.59 | 0.75 | 0.67 | 0.60 | 0.66 | 0.65 | 0.69 | 0.65 | 0.60 |
| Gradient boosting (HGB) | 0.56 | 0.76 | 0.70 | 0.59 | 0.70 | 0.65 | 0.69 | 0.71 | 0.62 |
| Same as last year (EPS_t > EPS_t-1) | 0.44 | 0.36 | 0.46 | 0.51 | 0.40 | 0.45 | 0.45 | 0.49 | 0.51 |
| Piotroski F >= 5 | 0.47 | 0.48 | 0.49 | 0.53 | 0.41 | 0.50 | 0.45 | 0.54 | 0.48 |

Balanced accuracy, F1 and Brier per year are in `E6_metrics.json`.

## Sensitivity (pooled)

| Configuration | System | Accuracy | AUC | Brier |
|---|---|---|---|---|
| Primary (FY <= T-2, no chs/tone) | Logistic regression | 66.0% | 0.646 | 0.216 |
| Primary (FY <= T-2, no chs/tone) | Gradient boosting (HGB) | 68.1% | 0.658 | 0.212 |
| Cutoff FY <= T-1 (calendar overlap) | Logistic regression | 66.3% | 0.644 | 0.216 |
| Cutoff FY <= T-1 (calendar overlap) | Gradient boosting (HGB) | 67.8% | 0.664 | 0.211 |
| Primary + chs/tone features | Logistic regression | 65.9% | 0.644 | 0.217 |
| Primary + chs/tone features | Gradient boosting (HGB) | 68.0% | 0.658 | 0.212 |

Baselines under the T-1 cutoff change only through the training-set majority rate: majority accuracy 63.6% (T-2: 63.6%).

## Reading the results

- Best simple baseline is the training-data majority class (63.6%). HGB is +4.5 pp above it in accuracy and logistic +2.4 pp; pooled AUC is 0.66 (HGB) and 0.65 (logistic) against 0.5 for chance. HGB beats the majority rule in 8 of 9 test years (2016, 2017, 2018, 2019, 2021, 2022, 2023, 2024).
- The gain is modest: balanced accuracy is 58.8% (HGB), so most correct calls are 'up' predictions in a mostly-up sample. The signal is weak but consistently positive in AUC across years; it is not strong enough to trade on.
- 'Same as last year' is anti-predictive (accuracy 49.7%, AUC 0.45): EPS that rose this year tends to be followed by a decline (consistent with mean reversion). Piotroski F >= 5 does not beat the majority rule here.
- Hypothesis tests are not corrected for the model/feature-set choices tried (two models, three configurations); treat the CIs as optimistic.

## Permutation feature importance (primary, held-out folds)

Mean drop in test-fold AUC when a feature is shuffled (5 repeats, averaged over the 9 yearly folds, each fold's own model). Correlated features share credit, so small values do not mean irrelevance.

**Logistic regression** top 12:

| Feature | AUC drop |
|---|---|
| Company size (log total assets) (`log_total_assets`) | +0.0136 |
| Accruals / assets (`accruals_to_assets`) | +0.0125 |
| Net margin change (pp) (`pp__net_margin`) | +0.0113 |
| Net margin (`ratio__net_margin`) | +0.0112 |
| Revenue growth (prior year) (`yoy_prev__revenue`) | +0.0097 |
| Altman Z'' score: X3 (`score__altman_z2__X3`) | +0.0069 |
| Dechow F-score: CH REC (`score__dechow_f__CH_REC`) | +0.0045 |
| Net income / assets (`ni_to_assets`) | +0.0044 |
| Piotroski F-score: accrual (`score__piotroski_f__accrual`) | +0.0043 |
| ROA (`ratio__roa`) | +0.0041 |
| Net income growth (prior year) (`yoy_prev__net_income`) | +0.0039 |
| FCF margin (`ratio__fcf_margin`) | +0.0037 |

**Gradient boosting (HGB)** top 12:

| Feature | AUC drop |
|---|---|
| Accruals / assets (`accruals_to_assets`) | +0.0198 |
| Net margin change (pp) (`pp__net_margin`) | +0.0150 |
| Company size (log total assets) (`log_total_assets`) | +0.0150 |
| EPS change last year (scaled) (`eps_chg_scaled`) | +0.0142 |
| Net margin (`ratio__net_margin`) | +0.0072 |
| Net income growth (prior year) (`yoy_prev__net_income`) | +0.0063 |
| Revenue growth (prior year) (`yoy_prev__revenue`) | +0.0060 |
| Operating income growth (YoY) (`yoy__operating_income`) | +0.0059 |
| ROE (`ratio__roe`) | +0.0059 |
| Revenue growth (`ratio__revenue_growth`) | +0.0057 |
| Dechow F-score: RSST ACC (`score__dechow_f__RSST_ACC`) | +0.0053 |
| Net income growth (`ratio__net_income_growth`) | +0.0048 |

## Calibration (pooled out-of-sample, Gradient boosting (HGB))

| Decile of predicted P(up) | n | Mean predicted | Observed frequency |
|---|---|---|---|
| 1 | 327 | 0.359 | 0.309 |
| 2 | 327 | 0.511 | 0.523 |
| 3 | 327 | 0.573 | 0.578 |
| 4 | 327 | 0.616 | 0.606 |
| 5 | 327 | 0.649 | 0.670 |
| 6 | 327 | 0.678 | 0.697 |
| 7 | 327 | 0.706 | 0.667 |
| 8 | 327 | 0.735 | 0.731 |
| 9 | 327 | 0.768 | 0.777 |
| 10 | 327 | 0.836 | 0.804 |

## LLM comparison (Kim et al. style)

**Not run: no LLM backend configured (openrouter: OpenRouter API key not configured; LM Studio not reachable at http://localhost:1234/v1).** No numbers are simulated. The harness is ready: `cd backend && uv run python ../experiments/run_llm_earnings.py` (needs `OPENROUTER_API_KEY` in `backend/.env`, or LM Studio serving at `LMSTUDIO_BASE_URL`; add `--backend openrouter|local` to force one). It draws a stratified sample of 200 test rows (seed 0) from `E6_predictions.csv`, sends anonymised standardised statements (relative year labels t, t-1, t-2, no names), asks for chain-of-thought then JSON `{direction, magnitude, confidence}`, saves raw responses to `experiments/results/raw/llm_earnings.jsonl`, writes `E6_llm_summary.json` and regenerates this report.

## Final model and live predictions

- Chosen model: **Gradient boosting (HGB)** (higher pooled AUC in the primary run), retrained on all 5413 labeled rows (75 features), tuned value: `{'n_iter': 111}`. Saved to `backend/models/earnings_model.joblib`.
- Live predictions: 402 companies (latest FY without a following 10-K), written to cache key `ml_predictions_v1` under `earnings`, with top-3 drivers (logistic: coefficient x standardised value, log-odds; HGB: change in P(up) when the feature is set to its training median, one feature at a time and not additive).

## Limitations

- Survivorship: the universe is today's S&P 500 non-financials, so firms that were small in early years and later failed or left the index are absent. Smaller firms in early years survived partly because their earnings grew, so the sample over-represents such firms. Evidence: within-year AUC of log total assets alone is 0.385 (2011), 0.417 (2012), 0.386 (2017) and 0.414 (2019), fading to about 0.47-0.52 in 2020-2024 (below 0.5 means smaller firms were more often 'up'). Without size, HGB reaches AUC 0.646 and accuracy 67.5% (vs 0.658 and 68.1% with it), so size alone accounts for about 0.012 AUC. The headline AUC is therefore an upper bound, and the 65% base rate of 'up' is likely inflated too.
- Small yearly samples (~160 rows in 2016 growing to ~380): per-year accuracy has a standard error of roughly 2.5-4 points; only the pooled comparison is informative, and even it has wide CIs.
- Base-rate swings: P(up) moves from about 0.46 (2019) to 0.83 (2020 recovery). A model trained on earlier years cannot anticipate macro swings; accuracy differences between systems are mostly explained by how each reacts to the base rate, and the 2020 and 2019 folds dominate the variance.
- Restatements: features are point-in-time ('as first reported'). The auditor found 436 company-years where the first and a later 10-K disagree on annual net income; in all 436 the panel used the first-reported value. Labels use the t+1 10-K's comparatives, which are split-consistent.
- Fiscal-year label quirk: for companies whose fiscal year ends in January (retailers), the SEC `fy` tag can lag the calendar year of the period end, so 'FY t' labels are not perfectly comparable across companies, and some rows' calendar timing differs by about a year.
- EPS direction is noisy (one-off items, share counts, tax); labels are strict increases, so exact ties count as decreases.
- Features are accounting ratios only: no analyst forecasts, prices or macro data.
- Experimental model; not investment advice.

## Independent leakage audit (2026-12-01)

An independent audit re-checked the leakage controls and the statistics in this report. Its figures are reported as verified by the auditor. Items 1, 2 and 9 correct or replace earlier text; the others add checks that the original run did not include.

1. **Survivorship (major).** The universe is today's S&P 500 non-financials, so the sample is conditioned on survival. The within-year size evidence and the upper-bound reading are given under Limitations. Without size, HGB reaches AUC 0.646 and accuracy 67.5%, so size accounts for about 0.012 AUC of the headline 0.658. The 65% base rate of "up" is likely inflated for the same reason.

2. **Restatements (corrected).** The Limitations entry that said restated figures may be included was wrong. Features are point-in-time ("as first reported"). The auditor checked 436 company-years where the first and a later 10-K disagree on annual net income; in all 436 the panel used the first-reported value. Labels use the t+1 10-K's comparatives, which are split-consistent.

3. **Uncertainty (two-way bootstrap over year and ticker).** HGB minus majority accuracy: 95% CI [+1.9, +6.7] pp (the ticker-only interval in the table above is [+3.2, +5.7] pp). Pooled HGB AUC: 95% CI [0.604, 0.703] (ticker-only: [0.639, 0.678]). Per-year accuracy gain over the majority rule, 2016 to 2024: +2.6, +5.7, +3.7, +5.3, -1.4, +6.6, +4.5, +8.7 and +4.2 pp (paired t-test p = 0.0015). Within-year AUC is above 0.5 in all 9 test years, ranging from 0.564 to 0.761 (mean 0.664).

4. **Majority baseline AUC (corrected).** The majority baseline uses the per-year training rate as its score, so its AUC is 0.508 rather than 0.5. The HGB AUC difference is therefore +0.150 against the majority baseline and +0.158 against chance (0.5). The paired-difference table shows both.

5. **Source of the signal.** A single feature, minus accruals/assets, reaches pooled AUC 0.620; it is added to the comparison table as an accruals-only row (the audit reports AUC only, hence the dashes). A five-feature logistic model (accruals, change in net margin, net margin, size, change in EPS) reaches AUC 0.638 and accuracy 64.8%. Most of the signal is therefore the known accruals and margin mean-reversion effect. The full HGB adds about 0.02 AUC over the five-feature logistic model (0.658 vs 0.638).

6. **Selection effects.** The final model was chosen between two pre-declared candidates by pooled test AUC, a gap of 0.012. HGB hyperparameters were fixed constants: depth 3, learning rate 0.05, minimum samples per leaf 30, L2 1.0. Only the tree count (at most 300) was tuned per fold, on an inner time-ordered split. Estimated selection inflation is at most about 0.01 AUC.

7. **Shuffle test.** Labels were permuted within each year and the full walk-forward was re-run with three seeds. HGB AUC was 0.518, 0.520 and 0.507, and accuracy equalled the majority rate. The pipeline does not manufacture signal from noise.

8. **Calendar overlap.** The latest training label date is about 7 weeks later than the earliest test filing date. About 2% of test rows are affected. The T-1 cutoff sensitivity run moves HGB AUC from 0.658 to 0.664 and accuracy from 68.1% to 67.8%; the effect is negligible.

9. **Live predictions (corrected).** The HGB drivers are the change in P(up) when a feature is set to its training median. These changes are one feature at a time and are not additive, so they should not be summed. One live row is stale: AMD uses FY2024 because its FY2025 10-K is not in the cache.

10. **Minor items.**
   - `eps_is_basic` is included as a feature by mistake. It is 1 for about 0.04% of rows, so the effect is harmless.
   - 56 rows (about 1%) were dropped for missing t+1 EPS or net income.
   - Exact EPS ties are counted as "down" (15 rows).
   - Firms with January or February fiscal year-ends have inconsistent FY tags (about 330 rows). Labels are unaffected.

**Verdict.** The gain is real in the leakage sense: features are point-in-time, hyperparameters are chosen inside the training window, and shuffled labels give chance-level results. It is robust to clustering by year and by ticker. It is modest, and partly explained by the known accruals and margin mean-reversion effect; the full model adds about 0.02 AUC over a five-feature logistic model. The headline AUC is an upper bound because of survivorship, and the base rate of "up" may be inflated for the same reason.

## Files

- `experiments/results/E6_predictions.csv` per-row out-of-sample probabilities and baselines (all configurations), `experiments/results/E6_metrics.json` all numbers, `backend/models/earnings_model.joblib`.
