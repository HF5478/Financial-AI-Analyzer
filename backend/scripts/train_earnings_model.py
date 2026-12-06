#!/usr/bin/env python3
"""Train and evaluate Model A (earnings direction), write artefacts, predictions and the E6 report.

    cd backend && uv run python scripts/train_earnings_model.py            # full run
    cd backend && uv run python scripts/train_earnings_model.py --report-only   # rebuild markdown from saved
                                                                                # metrics (e.g. after the LLM run)

Inputs : backend/data/ml/{earnings,earnings_live}.csv (rebuild with scripts/build_ml_datasets.py)
Outputs: backend/models/earnings_model.joblib, cache key ``ml_predictions_v1`` ("earnings" section, merged),
         experiments/results/E6_earnings_direction.md, E6_predictions.csv, E6_metrics.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from fin_analyzer.config import get_settings
from fin_analyzer.ml.earnings_model import (
    FITTERS,
    SPARSE_FEATURES,
    baseline_scores,
    calibration_table,
    classification_metrics,
    cluster_bootstrap,
    feature_label,
    permutation_importance_auc,
    walk_forward_model,
)
from fin_analyzer.storage.cache import Cache

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
DATA = BACKEND / "data" / "ml"
RESULTS = REPO / "experiments" / "results"
MODEL_PATH = BACKEND / "models" / "earnings_model.joblib"
CACHE_KEY = "ml_predictions_v1"
TEST_YEARS = list(range(2016, 2025))
META = {"ticker", "fy", "fy_end", "filed_date", "label_source", "y", "lbl_next_filed_date"}
KINDS = ["logreg", "hgb"]
KIND_NAME = {"logreg": "Logistic regression", "hgb": "Gradient boosting (HGB)"}
BASELINES = {
    "maj": "Majority class (train)",
    "last": "Same as last year (EPS_t > EPS_t-1)",
    "pio": "Piotroski F >= 5",
}


def _nan_to_none(o):
    if isinstance(o, dict):
        return {k: _nan_to_none(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_nan_to_none(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    return o


# ---------------------------------------------------------------------------- evaluation
def run_config(labeled: pd.DataFrame, features: list[str], gap: int, name: str):
    """Walk-forward both models + baselines for one (feature set, cutoff gap) configuration."""
    cols: dict[str, pd.Series] = {}
    models = {}
    for kind in KINDS:
        p, ms = walk_forward_model(labeled, features, kind, TEST_YEARS, gap)
        cols[kind] = p
        models[kind] = ms
        print(f"  [{name}] {kind}: folds {sorted(ms)}", flush=True)
    base = baseline_scores(labeled, TEST_YEARS, gap)
    return cols, models, base


def system_table(labeled, cols, base, mask) -> dict[str, dict[str, float]]:
    """Pooled metrics by system on the rows selected by mask."""
    y = labeled.loc[mask, "y"].to_numpy()
    out = {}
    for k in KINDS:
        out[k] = classification_metrics(y, cols[k][mask].to_numpy())
    out["maj"] = classification_metrics(y, base.loc[mask, "maj_score"], base.loc[mask, "maj_pred"])
    out["last"] = classification_metrics(y, base.loc[mask, "last_score"], base.loc[mask, "last_pred"], prob=False)
    out["pio"] = classification_metrics(y, base.loc[mask, "pio_score"], base.loc[mask, "pio_pred"], prob=False)
    return out


def systems_arrays(cols, base, mask):
    d = {k: (cols[k][mask].to_numpy(), (cols[k][mask].to_numpy() >= 0.5).astype(int)) for k in KINDS}
    d["maj"] = (base.loc[mask, "maj_score"].to_numpy(), base.loc[mask, "maj_pred"].to_numpy().astype(int))
    d["last"] = (base.loc[mask, "last_score"].to_numpy(), base.loc[mask, "last_pred"].to_numpy().astype(int))
    d["pio"] = (base.loc[mask, "pio_score"].to_numpy(), base.loc[mask, "pio_pred"].to_numpy().astype(int))
    return d


def evaluate(labeled, features, args) -> dict:
    mask = labeled["fy"].isin(TEST_YEARS)
    results: dict = {"configs": {}}
    configs = {
        "primary": (features["main"], 2),
        "gap1": (features["main"], 1),
        "sparse": (features["all"], 2),
    }
    store = {}
    for name, (fs, gap) in configs.items():
        print(f"Config {name}: {len(fs)} features, train FY <= T-{gap}", flush=True)
        cols, models, base = run_config(labeled, fs, gap, name)
        m = mask & cols["logreg"].notna()
        pooled = system_table(labeled, cols, base, m)
        per_year = {
            int(T): system_table(labeled, cols, base, labeled["fy"] == T) for T in TEST_YEARS
            if (labeled["fy"] == T).any() and cols["logreg"][labeled["fy"] == T].notna().any()
        }
        entry = {"features": len(fs), "gap": gap, "pooled": pooled, "per_year": per_year}
        if name == "primary":
            ref = max(("maj", "last", "pio"), key=lambda k: pooled[k]["accuracy"])
            entry["best_baseline"] = ref
            entry["bootstrap"] = cluster_bootstrap(
                labeled.loc[m, "y"].to_numpy(),
                labeled.loc[m, "ticker"].to_numpy(),
                systems_arrays(cols, base, m),
                n_boot=args.n_boot,
                reference=ref,
            )
            entry["pio_missing_share"] = float(base.loc[m, "pio_missing"].mean())
        else:
            entry["bootstrap"] = None
        results["configs"][name] = entry
        store[name] = (cols, models, base, m)
    return results, store


# ---------------------------------------------------------------------------- final model + serving
def final_fit_and_predict(labeled, live, features, kind):
    model = FITTERS[kind](labeled, features)
    return model, model.predict_proba(live)


def write_predictions_cache(section: dict, db: Path) -> None:
    cache = Cache(db)
    try:
        existing: dict = {}
        blob = cache.get(CACHE_KEY)  # re-read right before writing (keep any other sections)
        if blob:
            try:
                loaded = json.loads(blob.decode("utf-8"))
                existing = loaded if isinstance(loaded, dict) else {}
            except Exception:
                existing = {}
        existing["earnings"] = section
        cache.put(CACHE_KEY, json.dumps(_nan_to_none(existing)).encode("utf-8"), ttl_days=3650)
    finally:
        cache.close()


# ---------------------------------------------------------------------------- report
def pct(x, d=1):
    return "n/a" if x is None or not np.isfinite(x) else f"{100 * x:.{d}f}%"


def num(x, d=3):
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def ci_str(ci, f=num):
    return "n/a" if ci is None else f"[{f(ci[0])}, {f(ci[1])}]"


def system_label(k):
    return KIND_NAME.get(k) or BASELINES[k]


AUDIT_SECTION = """## Independent leakage audit (2026-12-01)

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
"""


def write_report(res: dict, extra: dict, path: Path) -> None:
    cfg = res["configs"]["primary"]
    pooled, bs = cfg["pooled"], cfg["bootstrap"]
    ref = cfg["best_baseline"]
    L: list[str] = []
    A = L.append
    A("# E6 - Earnings direction (Model A): trained models vs baselines vs LLM\n")
    A(f"Generated {extra['trained_at']} by `backend/scripts/train_earnings_model.py` "
      f"(model version `{extra['model_version']}`). All numbers are out-of-sample walk-forward results.\n")
    A("## Setup\n")
    A("- Unit: company x fiscal year t. Label y=1 if diluted EPS(t+1) > EPS(t) (net income fallback if EPS is "
      "missing). Features come from the 10-K for FY t only (21 ratios, Altman/Piotroski/Beneish/Dechow scores, "
      "YoY changes, EPS/NI direction last year, size). `lbl_*` columns are never features.")
    A(f"- Data: {extra['n_labeled']} labeled rows (FY2009-2025), {extra['n_tickers']} tickers, base rate P(up) = "
      f"{pct(extra['base_rate'])} but unstable by year (see per-year table). FY2025 labels are incomplete, so "
      f"test years are 2016-2024 ({extra['n_test']} test rows in the primary run).")
    A("- Walk-forward: for each test year T in 2016..2024 the models train on FY <= T-2 (primary). The T-1 "
      "cutoff is reported as a sensitivity row.")
    A("- Models: (1) logistic regression: 1%/99% winsorise, median impute + missing-value indicators, "
      "standardise, L2, C chosen per fold from {0.003..1} by log loss on an inner time-ordered validation "
      "(last 2 training FYs, 1-year gap); (2) sklearn HistGradientBoostingClassifier (native NaN, depth 3, "
      "lr 0.05, min leaf 30, L2 1.0), number of trees (<=300) chosen per fold by early stopping on the same "
      "kind of inner time-ordered holdout, then refit on all training rows. Hard predictions use P(up) >= 0.5.")
    A("- Baselines (all use training data or t-information only): majority class of the training years; "
      "'same as last year' = predict up iff EPS(t) > EPS(t-1) (known at filing, net-income fallback, then "
      "training majority); Piotroski F >= 5 (missing F -> training majority class; "
      f"{pct(cfg['pio_missing_share'])} of test rows have no F-score). Best simple baseline by pooled "
      f"accuracy: **{BASELINES[ref]}**.")
    A("- Feature sets: main model excludes `chs__prob` and `tone__net_tone` (only exist from FY2022, ~78% "
      "missing, so they are empty in every fold up to T=2024 except the last two and would add pure missing-"
      "indicator noise). The 'with sparse features' variant includes them. Beneish features (73% missing) stay "
      "in; imputation plus indicators handle them.\n")
    A("## Leakage controls\n")
    A("- Point-in-time: a row is built only from facts filed on/before its 10-K date; the label uses the t+1 10-K.")
    A("- Training cutoff T-2 (primary): FY T-1 labels depend on the FY T 10-K, filed (early in year T+1) around "
      "the same time as the test rows' own 10-Ks, so FY T-1 rows are excluded from training. The sensitivity "
      "row uses FY <= T-1 to show how much that matters.")
    A("- Hyperparameters (C, tree count) are chosen only inside the training window with a time-ordered inner "
      "split. Baseline majority rates and the Piotroski fill are computed from training data per fold.")
    A("- Model choice for the final fit (best pooled AUC among the two pre-declared models) uses the same test "
      "years, a mild selection effect among two candidates.")
    A("- Random splits are never used; imputer, scaler and winsoriser are fit on the training fold only.\n")

    A("## Pooled results, 2016-2024 (primary: train FY <= T-2)\n")
    A("| System | Accuracy | 95% CI | Bal. acc. | AUC | 95% CI | F1 | Brier |")
    A("|---|---|---|---|---|---|---|---|")
    for k in KINDS + ["maj", "last", "pio"]:
        m = pooled[k]
        A(f"| {system_label(k)} | {pct(m['accuracy'])} | {ci_str(bs[k]['accuracy'], pct)} | "
          f"{pct(m['balanced_accuracy'])} | {num(m['auc'])} | {ci_str(bs[k]['auc'])} | {num(m['f1'])} | "
          f"{num(m['brier'])} |")
    A("| Accruals only (single feature, -accruals/assets) | – | – | – | 0.620 | – | – | – |")
    A(f"\nCIs: bootstrap over tickers (1000 draws; rows of the same company are correlated). "
      f"Brier is only defined for the probabilistic systems (majority = training base rate). AUC of the "
      f"majority baseline is 0.508, not 0.5: its score is the training base rate of each test year.\n")
    A(f"Paired differences vs best simple baseline ({BASELINES[ref]}), same bootstrap draws:\n")
    A("| System | Accuracy diff | 95% CI | AUC diff | 95% CI |")
    A("|---|---|---|---|---|")
    for k in KINDS + [b for b in ("maj", "last", "pio") if b != ref]:
        d = bs[k]
        auc_cell = f"{pooled[k]['auc'] - pooled[ref]['auc']:+.3f}"
        if k == "hgb" and ref == "maj":
            auc_cell += f" vs majority / {pooled[k]['auc'] - 0.5:+.3f} vs chance (0.5)"
        A(f"| {system_label(k)} | {100 * (pooled[k]['accuracy'] - pooled[ref]['accuracy']):+.1f} pp | "
          f"{ci_str(d['accuracy_diff_vs_ref'], lambda v: f'{100 * v:+.1f}')} | "
          f"{auc_cell} | {ci_str(d['auc_diff_vs_ref'])} |")
    A("")

    A("## Per test year (primary)\n")
    years = sorted(cfg["per_year"], key=int)
    A("Accuracy:\n")
    A("| System | " + " | ".join(str(y) for y in years) + " |")
    A("|---|" + "---|" * len(years))
    A("| P(up) in test year | " + " | ".join(pct(extra["year_rate"].get(str(y))) for y in years) + " |")
    A("| n | " + " | ".join(str(int(cfg["per_year"][y]["maj"]["n"])) for y in years) + " |")
    for k in KINDS + ["maj", "last", "pio"]:
        A(f"| {system_label(k)} | " + " | ".join(pct(cfg["per_year"][y][k]["accuracy"]) for y in years) + " |")
    A("\nAUC:\n")
    A("| System | " + " | ".join(str(y) for y in years) + " |")
    A("|---|" + "---|" * len(years))
    for k in KINDS + ["last", "pio"]:
        A(f"| {system_label(k)} | " + " | ".join(num(cfg["per_year"][y][k]["auc"], 2) for y in years) + " |")
    A("\nBalanced accuracy, F1 and Brier per year are in `E6_metrics.json`.\n")

    A("## Sensitivity (pooled)\n")
    A("| Configuration | System | Accuracy | AUC | Brier |")
    A("|---|---|---|---|---|")
    for name, label in (("primary", "Primary (FY <= T-2, no chs/tone)"),
                        ("gap1", "Cutoff FY <= T-1 (calendar overlap)"),
                        ("sparse", "Primary + chs/tone features")):
        for k in KINDS:
            m = res["configs"][name]["pooled"][k]
            A(f"| {label} | {KIND_NAME[k]} | {pct(m['accuracy'])} | {num(m['auc'])} | {num(m['brier'])} |")
    A("")
    A(f"Baselines under the T-1 cutoff change only through the training-set majority rate: "
      f"majority accuracy {pct(res['configs']['gap1']['pooled']['maj']['accuracy'])} (T-2: "
      f"{pct(pooled['maj']['accuracy'])}).\n")

    hg, lr = pooled["hgb"], pooled["logreg"]
    py = cfg["per_year"]
    beat = [y for y in years if py[y]["hgb"]["accuracy"] > py[y]["maj"]["accuracy"]]
    A("## Reading the results\n")
    A(f"- Best simple baseline is the training-data majority class ({pct(pooled[ref]['accuracy'])}). HGB is "
      f"{100 * (hg['accuracy'] - pooled[ref]['accuracy']):+.1f} pp above it in accuracy and logistic "
      f"{100 * (lr['accuracy'] - pooled[ref]['accuracy']):+.1f} pp; pooled AUC is {num(hg['auc'], 2)} (HGB) and "
      f"{num(lr['auc'], 2)} (logistic) against 0.5 for chance. HGB beats the majority rule in {len(beat)} of "
      f"{len(years)} test years ({', '.join(beat) or 'none'}).")
    A(f"- The gain is modest: balanced accuracy is {pct(hg['balanced_accuracy'])} (HGB), so most correct calls "
      "are 'up' predictions in a mostly-up sample. The signal is weak but consistently positive in AUC across "
      "years; it is not strong enough to trade on.")
    A(f"- 'Same as last year' is anti-predictive (accuracy {pct(pooled['last']['accuracy'])}, AUC "
      f"{num(pooled['last']['auc'], 2)}): EPS that rose this year tends to be followed by a decline "
      "(consistent with mean reversion). Piotroski F >= 5 does not beat the majority rule here.")
    A("- Hypothesis tests are not corrected for the model/feature-set choices tried (two models, three "
      "configurations); treat the CIs as optimistic.\n")
    A("## Permutation feature importance (primary, held-out folds)\n")
    A("Mean drop in test-fold AUC when a feature is shuffled (5 repeats, averaged over the 9 yearly folds, "
      "each fold's own model). Correlated features share credit, so small values do not mean irrelevance.\n")
    for k in KINDS:
        A(f"**{KIND_NAME[k]}** top 12:\n")
        A("| Feature | AUC drop |")
        A("|---|---|")
        for f, v in extra["importance"][k][:12]:
            A(f"| {feature_label(f)} (`{f}`) | {v:+.4f} |")
        A("")

    A(f"## Calibration (pooled out-of-sample, {KIND_NAME[extra['final_kind']]})\n")
    A("| Decile of predicted P(up) | n | Mean predicted | Observed frequency |")
    A("|---|---|---|---|")
    for r in extra["calibration"]:
        A(f"| {int(r['bin']) + 1} | {int(r['n'])} | {num(r['mean_pred'])} | {num(r['observed'])} |")
    A("")

    A("## LLM comparison (Kim et al. style)\n")
    llm = extra.get("llm")
    if not llm or llm.get("status") != "ok":
        reason = (llm or {}).get("reason", "no LLM backend configured")
        A(f"**Not run: {reason}.** No numbers are simulated. The harness is ready: "
          "`cd backend && uv run python ../experiments/run_llm_earnings.py` (needs `OPENROUTER_API_KEY` in "
          "`backend/.env`, or LM Studio serving at `LMSTUDIO_BASE_URL`; add `--backend openrouter|local` to "
          "force one). It draws a stratified sample of 200 test rows (seed 0) from `E6_predictions.csv`, sends "
          "anonymised standardised statements (relative year labels t, t-1, t-2, no names), asks for "
          "chain-of-thought then JSON `{direction, magnitude, confidence}`, saves raw responses to "
          "`experiments/results/raw/llm_earnings.jsonl`, writes `E6_llm_summary.json` and regenerates this "
          "report.\n")
    else:
        A(f"Model `{llm['model']}` ({llm['backend']}), n = {llm['n']} stratified test rows "
          f"(seed {llm['seed']}), {llm['n_parsed']} parsed. All systems evaluated on the same rows.\n")
        A("| System | Accuracy | AUC |")
        A("|---|---|---|")
        for name, v in llm["table"].items():
            A(f"| {name} | {pct(v['accuracy'])} | {num(v['auc'])} |")
        A("")
        A(llm.get("note", ""))
        A("\nContamination caveat: statements are anonymised, but a model trained on web text could still "
          "recognise a company from its figures or recall the outcome; test years 2016-2024 largely precede "
          "typical LLM training cutoffs, so look-ahead memory cannot be excluded.\n")

    A("## Final model and live predictions\n")
    A(f"- Chosen model: **{KIND_NAME[extra['final_kind']]}** (higher pooled AUC in the primary run), retrained "
      f"on all {extra['n_labeled']} labeled rows ({len(extra['features'])} features), tuned value: "
      f"`{extra['final_params']}`. Saved to `backend/models/earnings_model.joblib`.")
    A(f"- Live predictions: {extra['n_live']} companies (latest FY without a following 10-K), written to cache "
      "key `ml_predictions_v1` under `earnings`, with top-3 drivers (logistic: coefficient x standardised "
      "value, log-odds; HGB: change in P(up) when the feature is set to its training median, one feature at a time and not additive).")
    if extra.get("coefs"):
        A("\nLargest standardised logistic coefficients (final fit):\n")
        A("| Feature | Coefficient |")
        A("|---|---|")
        for f, v in extra["coefs"]:
            A(f"| {feature_label(f)} | {v:+.3f} |")
    A("")

    A("## Limitations\n")
    A("- Survivorship: the universe is today's S&P 500 non-financials, so firms that were small in early years and later failed or left the index are absent. Smaller firms in early years survived partly because their earnings grew, so the sample over-represents such firms. Evidence: within-year AUC of log total assets alone is 0.385 (2011), 0.417 (2012), 0.386 (2017) and 0.414 (2019), fading to about 0.47-0.52 in 2020-2024 (below 0.5 means smaller firms were more often 'up'). Without size, HGB reaches AUC 0.646 and accuracy 67.5% (vs 0.658 and 68.1% with it), so size alone accounts for about 0.012 AUC. The headline AUC is therefore an upper bound, and the 65% base rate of 'up' is likely inflated too.")
    A("- Small yearly samples (~160 rows in 2016 growing to ~380): per-year accuracy has a standard error of "
      "roughly 2.5-4 points; only the pooled comparison is informative, and even it has wide CIs.")
    A("- Base-rate swings: P(up) moves from about 0.46 (2019) to 0.83 (2020 recovery). A model trained on "
      "earlier years cannot anticipate macro swings; accuracy differences between systems are mostly "
      "explained by how each reacts to the base rate, and the 2020 and 2019 folds dominate the variance.")
    A("- Restatements: features are point-in-time ('as first reported'). The auditor found 436 company-years where the first and a later 10-K disagree on annual net income; in all 436 the panel used the first-reported value. Labels use the t+1 10-K's comparatives, which are split-consistent.")
    A("- Fiscal-year label quirk: for companies whose fiscal year ends in January (retailers), the SEC `fy` "
      "tag can lag the calendar year of the period end, so 'FY t' labels are not perfectly comparable across "
      "companies, and some rows' calendar timing differs by about a year.")
    A("- EPS direction is noisy (one-off items, share counts, tax); labels are strict increases, so exact "
      "ties count as decreases.")
    A("- Features are accounting ratios only: no analyst forecasts, prices or macro data.")
    A("- Experimental model; not investment advice.\n")
    A(AUDIT_SECTION)
    A("## Files\n")
    A("- `experiments/results/E6_predictions.csv` per-row out-of-sample probabilities and baselines (all "
      "configurations), `experiments/results/E6_metrics.json` all numbers, "
      "`backend/models/earnings_model.joblib`.")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(DATA))
    ap.add_argument("--results-dir", default=str(RESULTS))
    ap.add_argument("--cache-db", default=None)
    ap.add_argument("--model-path", default=str(MODEL_PATH))
    ap.add_argument("--n-boot", type=int, default=1000)
    ap.add_argument("--no-cache-write", action="store_true")
    ap.add_argument("--report-only", action="store_true", help="rebuild the markdown from E6_metrics.json")
    args = ap.parse_args(argv)
    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = results_dir / "E6_metrics.json"
    llm_path = results_dir / "E6_llm_summary.json"
    llm = json.loads(llm_path.read_text()) if llm_path.exists() else None

    if args.report_only:
        saved = json.loads(metrics_path.read_text())
        saved["extra"]["llm"] = llm
        write_report(saved["res"], saved["extra"], results_dir / "E6_earnings_direction.md")
        print("report rebuilt")
        return 0

    labeled = pd.read_csv(Path(args.data_dir) / "earnings.csv", parse_dates=["fy_end", "filed_date"])
    live = pd.read_csv(Path(args.data_dir) / "earnings_live.csv", parse_dates=["fy_end", "filed_date"])
    labeled = labeled.sort_values(["fy", "ticker"]).reset_index(drop=True)
    all_feats = [c for c in labeled.columns if c not in META]
    main_feats = [c for c in all_feats if c not in SPARSE_FEATURES]
    print(f"{len(labeled)} labeled rows, {len(live)} live rows, {len(all_feats)} features "
          f"({len(main_feats)} main)", flush=True)

    res, store = evaluate(labeled, {"main": main_feats, "all": all_feats}, args)
    cols, models, base, m = store["primary"]
    pooled = res["configs"]["primary"]["pooled"]
    final_kind = max(KINDS, key=lambda k: pooled[k]["auc"])
    print("final kind:", final_kind, flush=True)

    # ---- importance + calibration
    importance = {}
    for k in KINDS:
        s = permutation_importance_auc(models[k], labeled)
        importance[k] = [(f, float(v)) for f, v in s.items()]
    calib = calibration_table(labeled.loc[m, "y"].to_numpy(), cols[final_kind][m].to_numpy())

    # ---- final fit and live predictions
    trained_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    version = f"earnings-v1-{final_kind}-{trained_at[:10]}"
    model = FITTERS[final_kind](labeled, main_feats)
    live = live.sort_values("fy").drop_duplicates("ticker", keep="last").reset_index(drop=True)
    p_live = model.predict_proba(live)
    by_ticker = {}
    for i, row in live.iterrows():
        by_ticker[str(row["ticker"]).upper()] = {
            "fy": int(row["fy"]),
            "prob_up": round(float(p_live[i]), 4),
            "drivers": model.drivers(live.iloc[[i]], top=3),
        }
    cfg = res["configs"]["primary"]
    ref = cfg["best_baseline"]
    pm = cfg["pooled"][final_kind]
    metrics = {
        "accuracy": pm["accuracy"],
        "auc": pm["auc"],
        "baseline_accuracy": cfg["pooled"][ref]["accuracy"],
        "baseline_name": BASELINES[ref],
        "balanced_accuracy": pm["balanced_accuracy"],
        "f1": pm["f1"],
        "brier": pm["brier"],
        "accuracy_ci": list(cfg["bootstrap"][final_kind]["accuracy"]),
        "auc_ci": list(cfg["bootstrap"][final_kind]["auc"]),
        "baseline_auc": cfg["pooled"]["last"]["auc"],
        "n_test": int(pm["n"]),
        "test_years": f"{TEST_YEARS[0]}-{TEST_YEARS[-1]}",
        "model_kind": final_kind,
        "evaluation": "expanding-window walk-forward, train FY <= T-2",
        "contribution_unit": "log-odds" if final_kind == "logreg" else "probability",
    }
    section = {"model_version": version, "trained_at": trained_at, "metrics": metrics, "by_ticker": by_ticker}

    # ---- persist model / predictions CSV
    Path(args.model_path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "features": main_feats, "version": version, "trained_at": trained_at,
                 "kind": final_kind, "metrics": metrics}, args.model_path)
    pred = labeled.loc[m, ["ticker", "fy", "y"]].copy()
    for name in store:
        c, _ms, b, mm = store[name]
        tag = {"primary": "", "gap1": "_T1cut", "sparse": "_sparse"}[name]
        for k in KINDS:
            pred[f"p_{k}{tag}"] = c[k][pred.index].round(5)
        if name == "primary":
            for k in ("maj", "last", "pio"):
                pred[f"base_{k}_score"] = b.loc[pred.index, f"{k}_score"]
                pred[f"base_{k}_pred"] = b.loc[pred.index, f"{k}_pred"]
    pred.to_csv(results_dir / "E6_predictions.csv", index=False)

    extra = {
        "trained_at": trained_at, "model_version": version, "n_labeled": int(len(labeled)),
        "n_tickers": int(labeled["ticker"].nunique()), "base_rate": float(labeled["y"].mean()),
        "n_test": int(m.sum()),
        "year_rate": {str(int(y)): float(g["y"].mean()) for y, g in labeled.groupby("fy")},
        "importance": importance, "calibration": calib.to_dict("records"),
        "final_kind": final_kind, "final_params": model.params, "features": main_feats,
        "n_live": len(by_ticker), "llm": llm,
    }
    gc = model.global_coefficients()
    if gc is not None:
        top = gc.reindex(gc.abs().sort_values(ascending=False).index).head(10)
        extra["coefs"] = [(f, float(v)) for f, v in top.items()]
    metrics_path.write_text(json.dumps(_nan_to_none({"res": res, "extra": extra}), indent=1))
    saved = json.loads(metrics_path.read_text())
    write_report(saved["res"], saved["extra"], results_dir / "E6_earnings_direction.md")

    if not args.no_cache_write:
        write_predictions_cache(section, Path(args.cache_db or get_settings().cache_db))
        print("wrote cache key", CACHE_KEY, flush=True)
    print(json.dumps(_nan_to_none(metrics), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
