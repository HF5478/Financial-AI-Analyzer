"""Model-ready datasets and walk-forward splits built on the panel (ml/panel.py).

Earnings direction (model A)
    unit = company x FY t, y = 1 if EPS(t+1) > EPS(t) (net income fallback), features = panel
    features at t. Rows whose FY t+1 10-K does not exist yet are *live* rows (prediction only).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fin_analyzer.ml.panel import feature_columns

EARNINGS_META = ["ticker", "fy", "fy_end", "filed_date", "label_source"]


# ======================================================================= model A
@dataclass(frozen=True)
class EarningsDataset:
    features: list[str]
    labeled: pd.DataFrame  # meta + features + y (0/1), label_source in {"eps","ni"}
    live: pd.DataFrame  # latest unlabeled FY per ticker (no FY t+1 10-K yet); meta + features
    dropped: int  # rows with a next filing (or a gap) but no usable EPS/NI label

    @property
    def X(self) -> pd.DataFrame:
        return self.labeled[self.features]

    @property
    def y(self) -> pd.Series:
        return self.labeled["y"]


def _direction(cur: pd.Series, nxt: pd.Series) -> pd.Series:
    ok = cur.notna() & nxt.notna()
    out = pd.Series(np.nan, index=cur.index)
    out[ok] = (nxt[ok] > cur[ok]).astype(float)
    return out


def earnings_dataset(panel: pd.DataFrame) -> EarningsDataset:
    """Labeled rows for training/evaluation and live rows for prediction."""
    feats = feature_columns(panel)
    df = panel.copy()
    y_eps = _direction(df["lbl_eps_cur"], df["lbl_eps_next"])
    y_ni = _direction(df["lbl_ni_cur"], df["lbl_ni_next"])
    has_next = df["lbl_next_filed_date"].notna()
    df["y"] = y_eps.where(y_eps.notna(), y_ni)
    df["label_source"] = np.where(y_eps.notna(), "eps", np.where(y_ni.notna(), "ni", ""))
    df.loc[~has_next, ["y", "label_source"]] = [np.nan, ""]  # label requires the t+1 filing

    labeled_mask = has_next & df["y"].notna()
    last_fy = df.groupby("ticker")["fy"].transform("max")
    live_mask = ~has_next & (df["fy"] == last_fy)
    meta = EARNINGS_META
    labeled = df.loc[labeled_mask, meta + feats + ["y", "lbl_next_filed_date"]].copy()
    labeled["y"] = labeled["y"].astype(int)
    labeled = labeled.sort_values(["fy", "ticker"]).reset_index(drop=True)
    live = df.loc[live_mask, [c for c in meta if c != "label_source"] + feats].reset_index(drop=True)
    dropped = int((~labeled_mask & ~live_mask).sum())
    return EarningsDataset(feats, labeled, live, dropped)


def walk_forward_splits_earnings(
    labeled: pd.DataFrame, test_years: range | list[int] = range(2016, 2025)
) -> Iterator[tuple[int, np.ndarray, np.ndarray]]:
    """Yearly expanding window. For test FY T: train on FY <= T-1, test on FY == T.

    Yields (T, train_positions, test_positions) as positional indices into ``labeled``.
    Years with an empty train or test side are skipped.
    """
    fy = labeled["fy"].to_numpy()
    for T in test_years:
        train = np.flatnonzero(fy <= T - 1)
        test = np.flatnonzero(fy == T)
        if len(train) and len(test):
            yield T, train, test
