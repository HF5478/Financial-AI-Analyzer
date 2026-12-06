"""Synthetic, offline tests for ml/earnings_model.py."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fin_analyzer.ml.earnings_model import (
    EarningsModel,
    Winsorizer,
    baseline_scores,
    calibration_table,
    classification_metrics,
    cluster_bootstrap,
    feature_label,
    fit_hgb,
    fit_logreg,
    inner_time_split,
    permutation_importance_auc,
    walk_forward_gap,
    walk_forward_model,
)


def make_df(n_per_year: int = 120, years=range(2009, 2021), seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for fy in years:
        x1 = rng.normal(size=n_per_year)
        x2 = rng.normal(size=n_per_year)
        noise = rng.normal(size=n_per_year)
        y = (1.5 * x1 + 0.3 * noise > 0).astype(int)
        d = pd.DataFrame({
            "ticker": [f"T{i}" for i in range(n_per_year)], "fy": fy, "y": y,
            "x1": x1, "x2": x2, "x_empty": np.nan,
            "eps_up_prev": (x1 + rng.normal(size=n_per_year) > 0).astype(float),
            "ni_up_prev": np.nan, "score__piotroski_f": rng.integers(0, 10, n_per_year).astype(float),
        })
        d.loc[d.index[:10], "x2"] = np.nan
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


FEATS = ["x1", "x2", "x_empty"]


def test_walk_forward_gap_has_no_overlap():
    df = make_df()
    for T, tr, te in walk_forward_gap(df, range(2012, 2018), gap=2):
        assert df["fy"].iloc[tr].max() <= T - 2
        assert (df["fy"].iloc[te] == T).all()
    folds1 = walk_forward_gap(df, [2015], gap=1)
    assert df["fy"].iloc[folds1[0][1]].max() == 2014


def test_inner_split_is_time_ordered_with_gap():
    fy = np.repeat(np.arange(2009, 2016), 100)
    tr, va = inner_time_split(fy)
    assert fy[tr].max() < fy[va].min() - 1
    assert inner_time_split(np.repeat([2009, 2010], 5)) is None


@pytest.mark.parametrize("fitter", [fit_logreg, fit_hgb])
def test_models_learn_signal_and_survive_empty_and_missing(fitter):
    df = make_df()
    tr, te = df[df.fy <= 2017], df[df.fy >= 2019]
    m = fitter(tr, FEATS)
    p = m.predict_proba(te)
    assert p.shape == (len(te),) and np.all((p > 0) & (p < 1))
    assert classification_metrics(te["y"], p)["auc"] > 0.9
    p_nan = m.predict_proba(te.assign(x1=np.nan, x2=np.nan))
    assert np.all(np.isfinite(p_nan))


def test_drivers_top_feature_and_labels():
    df = make_df()
    for fitter in (fit_logreg, fit_hgb):
        m = fitter(df, FEATS)
        row = pd.DataFrame({"x1": [3.0], "x2": [0.0], "x_empty": [np.nan]})
        d = m.drivers(row, top=3)
        assert d and d[0]["feature"] == "x1" and d[0]["contribution"] > 0
        assert set(d[0]) == {"feature", "label", "contribution"}


def test_walk_forward_model_only_predicts_test_years_and_uses_past():
    df = make_df()
    p, models = walk_forward_model(df, FEATS, "logreg", [2015, 2016], gap=2)
    assert p[df.fy.isin([2015, 2016])].notna().all() and p[~df.fy.isin([2015, 2016])].isna().all()
    assert set(models) == {2015, 2016}


def test_baselines_use_training_data_only():
    df = make_df()
    df.loc[df.fy == 2015, "y"] = 1  # test-year labels must not leak into the majority rate
    b = baseline_scores(df, [2015], gap=2)
    train_rate = df.loc[df.fy <= 2013, "y"].mean()
    rows = df.fy == 2015
    assert np.allclose(b.loc[rows, "maj_score"], train_rate)
    assert (b.loc[rows, "maj_pred"] == float(train_rate >= 0.5)).all()
    assert (b.loc[rows, "last_pred"] == df.loc[rows, "eps_up_prev"]).all()
    f = df.loc[rows, "score__piotroski_f"]
    assert (b.loc[rows, "pio_pred"] == (f >= 5).astype(float)).all()
    assert b.loc[~rows, "maj_score"].isna().all()


def test_classification_metrics_known_values():
    m = classification_metrics(np.array([0, 0, 1, 1]), np.array([0.1, 0.4, 0.35, 0.8]))
    assert m["accuracy"] == 0.75 and m["auc"] == 0.75 and m["n"] == 4
    one = classification_metrics(np.array([1, 1]), np.array([0.9, 0.8]))
    assert np.isnan(one["auc"])


def test_cluster_bootstrap_ci_contains_point_and_diff():
    rng = np.random.default_rng(1)
    n = 600
    y = rng.integers(0, 2, n)
    good = np.clip(y * 0.6 + rng.normal(0.2, 0.2, n), 0.01, 0.99)
    rand = rng.random(n)
    groups = np.repeat(np.arange(100), 6)
    systems = {"good": (good, (good >= 0.5).astype(int)), "rand": (rand, (rand >= 0.5).astype(int))}
    out = cluster_bootstrap(y, groups, systems, n_boot=200, reference="rand")
    lo, hi = out["good"]["accuracy"]
    acc = float(((good >= 0.5).astype(int) == y).mean())
    assert lo <= acc <= hi
    assert out["good"]["auc_diff_vs_ref"][0] > 0


def test_permutation_importance_ranks_signal_first():
    df = make_df()
    _, models = walk_forward_model(df, FEATS, "hgb", [2016, 2017])
    imp = permutation_importance_auc(models, df, n_repeats=2)
    assert imp.index[0] == "x1" and imp["x1"] > imp["x_empty"]


def test_calibration_table_deciles():
    rng = np.random.default_rng(0)
    p = rng.random(1000)
    y = (rng.random(1000) < p).astype(int)
    t = calibration_table(y, p)
    assert len(t) == 10 and t["n"].sum() == 1000
    assert (t["observed"] - t["mean_pred"]).abs().max() < 0.15


def test_winsorizer_and_labels():
    w = Winsorizer(0.1).fit(np.arange(100.0).reshape(-1, 1))
    out = w.transform(np.array([[-1000.0], [50.0], [1e9], [np.nan]]))
    assert out[0, 0] > -1000 and out[2, 0] < 1e9 and out[1, 0] == 50 and np.isnan(out[3, 0])
    assert feature_label("ratio__net_margin") == "Net margin"
    assert feature_label("yoy__revenue").startswith("Revenue growth")
    assert feature_label("score__piotroski_f__roa") == "Piotroski F-score: ROA"
    assert isinstance(fit_logreg(make_df(), FEATS), EarningsModel)
