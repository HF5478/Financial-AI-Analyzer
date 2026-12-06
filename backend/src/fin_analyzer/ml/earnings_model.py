"""Model A: earnings-direction classifier (training, walk-forward evaluation, drivers).

Point-in-time discipline lives in ``ml/datasets.py`` (``lbl_*`` columns never become features). This
module adds the models, the walk-forward loop with a label-availability gap, baselines, metrics,
cluster bootstrap and permutation importance. Everything is pure numpy/pandas/sklearn and offline.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    log_loss,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SPARSE_FEATURES = ["chs__prob", "tone__net_tone"]  # FY2022+ only (~78% missing)
C_GRID = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
HGB_PARAMS: dict[str, Any] = dict(
    learning_rate=0.05, max_depth=3, min_samples_leaf=30, l2_regularization=1.0, random_state=0
)
HGB_MAX_ITER = 300
MIN_INNER_TRAIN = 150
MIN_INNER_VAL = 50


# ------------------------------------------------------------------ preprocessing
class Winsorizer(BaseEstimator, TransformerMixin):
    """Clip each column to its training [q, 1-q] quantiles (NaN-aware). Tames ratio outliers."""

    def __init__(self, q: float = 0.01) -> None:
        self.q = q

    def fit(self, X, y=None):  # noqa: N803
        a = np.asarray(X, dtype=float)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            self.lo_ = np.nanquantile(a, self.q, axis=0)
            self.hi_ = np.nanquantile(a, 1 - self.q, axis=0)
        return self

    def transform(self, X):  # noqa: N803
        a = np.asarray(X, dtype=float)
        lo = np.where(np.isnan(self.lo_), -np.inf, self.lo_)
        hi = np.where(np.isnan(self.hi_), np.inf, self.hi_)
        return np.where(np.isnan(a), a, np.clip(a, lo, hi))


class NonEmptyColumns(BaseEstimator, TransformerMixin):
    """Replace +-inf by NaN and drop columns that are entirely NaN in the training fold
    (HistGradientBoosting cannot bin them)."""

    def fit(self, X, y=None):  # noqa: N803
        a = np.asarray(X, dtype=float)
        self.keep_ = np.isfinite(a).any(axis=0)
        return self

    def transform(self, X):  # noqa: N803
        a = np.asarray(X, dtype=float)
        a = np.where(np.isinf(a), np.nan, a)
        return a[:, self.keep_]


def _hgb_pipeline(n_iter: int) -> Pipeline:
    return Pipeline(
        [
            ("cols", NonEmptyColumns()),
            ("clf", HistGradientBoostingClassifier(max_iter=n_iter, early_stopping=False, **HGB_PARAMS)),
        ]
    )


def _logreg_pipeline(C: float) -> Pipeline:
    return Pipeline(
        [
            ("winsor", Winsorizer(0.01)),
            ("impute", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(C=C, max_iter=2000)),
        ]
    )


def inner_time_split(fy: np.ndarray, val_years: int = 2, gap: int = 1) -> tuple[np.ndarray, np.ndarray] | None:
    """Time-ordered inner split: validate on the last ``val_years`` FYs, train on FYs at least
    ``gap`` years before them. Returns positional (train, val) or None if either side is too small."""
    last = int(np.max(fy))
    val = np.flatnonzero(fy > last - val_years)
    tr = np.flatnonzero(fy <= last - val_years - gap)
    if len(tr) < MIN_INNER_TRAIN or len(val) < MIN_INNER_VAL:
        return None
    return tr, val


def _clip_p(p: np.ndarray) -> np.ndarray:
    return np.clip(p, 1e-6, 1 - 1e-6)


# ------------------------------------------------------------------ fitted model
@dataclass
class EarningsModel:
    kind: str  # "logreg" | "hgb"
    features: list[str]
    estimator: Any
    medians: dict[str, float]
    params: dict[str, Any] = field(default_factory=dict)

    def _X(self, df: pd.DataFrame) -> pd.DataFrame:  # noqa: N802
        return df[self.features].astype(float)

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        return self.estimator.predict_proba(self._X(df))[:, 1]

    def drivers(self, row: pd.DataFrame, top: int = 3) -> list[dict[str, Any]]:
        """Top drivers for a one-row frame. Logistic: coefficient x standardised value (log-odds,
        missing-indicator effect folded into the feature). HGB: change in P(up) when the feature
        is replaced by its training median (probability units)."""
        X = self._X(row)
        if self.kind == "logreg":
            contrib = self._logreg_contrib(X)
        else:
            base = float(self.estimator.predict_proba(X)[0, 1])
            contrib = {}
            for f in self.features:
                if np.isnan(X[f].iloc[0]) and np.isnan(self.medians.get(f, np.nan)):
                    continue
                X2 = X.copy()
                X2[f] = self.medians.get(f, np.nan)
                contrib[f] = base - float(self.estimator.predict_proba(X2)[0, 1])
        ranked = sorted(contrib.items(), key=lambda kv: -abs(kv[1]))[:top]
        return [
            {"feature": f, "label": feature_label(f), "contribution": round(float(c), 4)}
            for f, c in ranked
            if np.isfinite(c) and c != 0
        ]

    def _logreg_contrib(self, X: pd.DataFrame) -> dict[str, float]:  # noqa: N803
        p = self.estimator
        a = p.named_steps["winsor"].transform(X.to_numpy())
        imp = p.named_steps["impute"]
        z = p.named_steps["scale"].transform(imp.transform(a))[0]
        coef = p.named_steps["clf"].coef_[0]
        n = len(self.features)
        out = {f: float(coef[i] * z[i]) for i, f in enumerate(self.features)}
        ind = getattr(imp, "indicator_", None)
        if ind is not None:
            for k, col in enumerate(ind.features_):
                out[self.features[int(col)]] += float(coef[n + k] * z[n + k])
        return out

    def global_coefficients(self) -> pd.Series | None:
        if self.kind != "logreg":
            return None
        coef = self.estimator.named_steps["clf"].coef_[0]
        return pd.Series(coef[: len(self.features)], index=self.features)


# ------------------------------------------------------------------ fitting
def fit_logreg(df: pd.DataFrame, features: list[str], C: float | None = None) -> EarningsModel:
    """Fit standardised logistic regression; C chosen by inner time-ordered validation log loss
    (last 2 training FYs, 1-year gap) unless given."""
    X, y, fy = df[features].astype(float), df["y"].to_numpy(), df["fy"].to_numpy()
    if C is None:
        C = 0.1
        sp = inner_time_split(fy)
        if sp is not None and len(np.unique(y[sp[0]])) == 2:
            tr, va = sp
            best = np.inf
            for c in C_GRID:
                m = _logreg_pipeline(c).fit(X.iloc[tr], y[tr])
                ll = log_loss(y[va], _clip_p(m.predict_proba(X.iloc[va])[:, 1]), labels=[0, 1])
                if ll < best:
                    best, C = ll, c
    est = _logreg_pipeline(C).fit(X, y)
    return EarningsModel("logreg", features, est, X.median().to_dict(), {"C": C})


def fit_hgb(df: pd.DataFrame, features: list[str], n_iter: int | None = None) -> EarningsModel:
    """HistGradientBoosting (native NaN). Number of trees picked by early stopping on an inner
    time-ordered holdout (last 2 training FYs, 1-year gap), then refit on all training rows."""
    X, y, fy = df[features].astype(float), df["y"].to_numpy(), df["fy"].to_numpy()
    if n_iter is None:
        n_iter = 100
        sp = inner_time_split(fy)
        if sp is not None and len(np.unique(y[sp[0]])) == 2:
            tr, va = sp
            m = _hgb_pipeline(HGB_MAX_ITER).fit(X.iloc[tr], y[tr])
            Xv = m.named_steps["cols"].transform(X.iloc[va])
            losses = [
                log_loss(y[va], _clip_p(p[:, 1]), labels=[0, 1])
                for p in m.named_steps["clf"].staged_predict_proba(Xv)
            ]
            n_iter = int(np.argmin(losses)) + 1
            n_iter = max(n_iter, 10)
    est = _hgb_pipeline(n_iter).fit(X, y)
    return EarningsModel("hgb", features, est, X.median().to_dict(), {"n_iter": n_iter})


FITTERS = {"logreg": fit_logreg, "hgb": fit_hgb}


# ------------------------------------------------------------------ walk-forward
def walk_forward_gap(
    labeled: pd.DataFrame, test_years: range | list[int], gap: int = 2
) -> list[tuple[int, np.ndarray, np.ndarray]]:
    """Expanding window: test FY T, train FY <= T-gap. gap=2 removes the calendar overlap where FY T-1
    labels depend on FY T 10-Ks filed after some test rows; gap=1 is the naive variant."""
    fy = labeled["fy"].to_numpy()
    out = []
    for T in test_years:
        tr, te = np.flatnonzero(fy <= T - gap), np.flatnonzero(fy == T)
        if len(tr) and len(te):
            out.append((T, tr, te))
    return out


def walk_forward_model(
    labeled: pd.DataFrame,
    features: list[str],
    kind: str,
    test_years: range | list[int],
    gap: int = 2,
) -> tuple[pd.Series, dict[int, EarningsModel]]:
    """Out-of-sample P(up) per labeled row (NaN outside test years) plus the per-year fitted models."""
    p = pd.Series(np.nan, index=labeled.index)
    models: dict[int, EarningsModel] = {}
    for T, tr, te in walk_forward_gap(labeled, test_years, gap):
        m = FITTERS[kind](labeled.iloc[tr], features)
        p.iloc[te] = m.predict_proba(labeled.iloc[te])
        models[T] = m
    return p, models


# ------------------------------------------------------------------ baselines
def baseline_scores(labeled: pd.DataFrame, test_years: range | list[int], gap: int = 2) -> pd.DataFrame:
    """Baseline (score, hard prediction) per test row; training-only quantities from FY <= T-gap.

    - majority: score = training P(up); predict the training majority class.
    - last_year: EPS(t) > EPS(t-1) (known at filed_date(t)); NI fallback, then training majority.
    - piotroski: F >= 5; score = F (missing F -> training majority class / training median F).
    """
    out = pd.DataFrame(index=labeled.index, columns=[
        "maj_score", "maj_pred", "last_score", "last_pred", "pio_score", "pio_pred", "pio_missing"
    ], dtype=float)
    for _T, tr, te in walk_forward_gap(labeled, test_years, gap):
        train, test = labeled.iloc[tr], labeled.iloc[te]
        rate = float(train["y"].mean())
        maj = float(rate >= 0.5)
        out.iloc[te, out.columns.get_loc("maj_score")] = rate
        out.iloc[te, out.columns.get_loc("maj_pred")] = maj
        last = test["eps_up_prev"].where(test["eps_up_prev"].notna(), test["ni_up_prev"])
        out.iloc[te, out.columns.get_loc("last_score")] = last.fillna(rate).to_numpy()
        out.iloc[te, out.columns.get_loc("last_pred")] = last.fillna(maj).to_numpy()
        f = test["score__piotroski_f"]
        out.iloc[te, out.columns.get_loc("pio_score")] = f.fillna(float(train["score__piotroski_f"].median())).to_numpy()
        out.iloc[te, out.columns.get_loc("pio_pred")] = (f >= 5).astype(float).where(f.notna(), maj).to_numpy()
        out.iloc[te, out.columns.get_loc("pio_missing")] = f.isna().astype(float).to_numpy()
    return out


# ------------------------------------------------------------------ metrics
def classification_metrics(
    y: np.ndarray, score: np.ndarray, pred: np.ndarray | None = None, prob: bool = True
) -> dict[str, float]:
    """accuracy, balanced accuracy, AUC, F1, Brier (Brier only when ``score`` is a probability)."""
    y = np.asarray(y).astype(int)
    score = np.asarray(score, dtype=float)
    pred = (score >= 0.5).astype(int) if pred is None else np.asarray(pred).astype(int)
    one_class = len(np.unique(y)) < 2
    return {
        "n": int(len(y)),
        "accuracy": float(accuracy_score(y, pred)),
        "balanced_accuracy": float("nan") if one_class else float(balanced_accuracy_score(y, pred)),
        "auc": float("nan") if one_class else float(roc_auc_score(y, score)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "brier": float(brier_score_loss(y, _clip_p(score))) if prob else float("nan"),
    }


def cluster_bootstrap(
    y: np.ndarray,
    groups: np.ndarray,
    systems: dict[str, tuple[np.ndarray, np.ndarray]],
    n_boot: int = 1000,
    seed: int = 0,
    reference: str | None = None,
) -> dict[str, dict[str, tuple[float, float]]]:
    """Ticker-cluster bootstrap (same draws for every system, so differences are paired).

    ``systems`` maps name -> (score, hard_pred). Returns 95% CIs for accuracy and AUC per system
    and, if ``reference`` is given, for the (system - reference) differences.
    """
    y = np.asarray(y).astype(int)
    codes, uniq = pd.factorize(groups)
    rng = np.random.default_rng(seed)
    k = len(uniq)
    acc: dict[str, list[float]] = {s: [] for s in systems}
    auc: dict[str, list[float]] = {s: [] for s in systems}
    for _ in range(n_boot):
        w = np.bincount(rng.integers(0, k, k), minlength=k)[codes].astype(float)
        if w.sum() == 0:
            continue
        pos = w[y == 1].sum() > 0 and w[y == 0].sum() > 0
        for s, (score, pred) in systems.items():
            acc[s].append(float(np.sum(w * (pred == y)) / w.sum()))
            auc[s].append(float(roc_auc_score(y, score, sample_weight=w)) if pos else np.nan)

    def ci(v: list[float]) -> tuple[float, float]:
        a = np.asarray(v, dtype=float)
        a = a[~np.isnan(a)]
        return (float(np.quantile(a, 0.025)), float(np.quantile(a, 0.975))) if len(a) else (np.nan, np.nan)

    out: dict[str, dict[str, tuple[float, float]]] = {
        s: {"accuracy": ci(acc[s]), "auc": ci(auc[s])} for s in systems
    }
    if reference is not None:
        for s in systems:
            if s == reference:
                continue
            out[s]["accuracy_diff_vs_ref"] = ci(list(np.array(acc[s]) - np.array(acc[reference])))
            out[s]["auc_diff_vs_ref"] = ci(list(np.array(auc[s]) - np.array(auc[reference])))
    return out


def permutation_importance_auc(
    models: dict[int, EarningsModel],
    labeled: pd.DataFrame,
    n_repeats: int = 5,
    seed: int = 0,
) -> pd.Series:
    """Mean drop in test-fold AUC when one feature is shuffled, averaged over walk-forward folds
    (each fold's model on its own held-out year). Larger = more important."""
    rng = np.random.default_rng(seed)
    feats = next(iter(models.values())).features
    drops = {f: [] for f in feats}
    for T, m in models.items():
        test = labeled[labeled["fy"] == T]
        y = test["y"].to_numpy()
        if len(np.unique(y)) < 2:
            continue
        base = roc_auc_score(y, m.predict_proba(test))
        for f in feats:
            ds = []
            for _ in range(n_repeats):
                t2 = test.copy()
                t2[f] = rng.permutation(t2[f].to_numpy())
                ds.append(base - roc_auc_score(y, m.predict_proba(t2)))
            drops[f].append(float(np.mean(ds)))
    return pd.Series({f: float(np.mean(v)) if v else np.nan for f, v in drops.items()}).sort_values(ascending=False)


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Decile calibration: rows of (bin, n, mean predicted, observed frequency)."""
    d = pd.DataFrame({"y": y, "p": p})
    d["bin"] = pd.qcut(d["p"].rank(method="first"), bins, labels=False)
    g = d.groupby("bin").agg(n=("y", "size"), mean_pred=("p", "mean"), observed=("y", "mean"))
    return g.reset_index()


# ------------------------------------------------------------------ labels
_SPECIAL = {
    "log_total_assets": "Company size (log total assets)",
    "eps_up_prev": "EPS rose last year",
    "eps_up_prev2": "EPS rose two years ago",
    "ni_up_prev": "Net income rose last year",
    "eps_chg_scaled": "EPS change last year (scaled)",
    "ni_to_assets": "Net income / assets",
    "accruals_to_assets": "Accruals / assets",
    "score__altman_z2": "Altman Z'' score",
    "score__piotroski_f": "Piotroski F-score",
    "score__beneish_m": "Beneish M-score",
    "score__dechow_f": "Dechow F-score",
    "tone__net_tone": "10-K net tone",
    "chs__prob": "Distress probability (CHS)",
}


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:] if t and not t[:2].isupper() else t


_ACRONYMS = {"roa": "ROA", "roe": "ROE", "fcf": "FCF", "dso": "DSO", "ocf": "OCF", "eps": "EPS"}


def feature_label(name: str) -> str:
    """Human-readable feature name."""
    if name in _SPECIAL:
        return _SPECIAL[name]

    def words(s: str) -> str:
        t = re.sub(r"\s+", " ", s.replace("_", " ")).strip()
        return " ".join(_ACRONYMS.get(w.lower(), w) for w in t.split(" "))

    if name.startswith("ratio__"):
        return _cap(words(name[7:]))
    if name.startswith("yoy_prev__"):
        return f"{_cap(words(name[10:]))} growth (prior year)"
    if name.startswith("yoy__"):
        return f"{_cap(words(name[5:]))} growth (YoY)"
    if name.startswith("pp__"):
        return f"{_cap(words(name[4:]))} change (pp)"
    if name.startswith("score__"):
        base, _, comp = name[7:].partition("__")
        parent = _SPECIAL.get(f"score__{base}", words(base))
        return f"{parent}: {words(comp)}" if comp else parent
    return _cap(words(name))
