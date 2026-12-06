"""Synthetic (offline) tests for the ML data layer: PIT correctness, labels, splits."""

from __future__ import annotations


import numpy as np
import pandas as pd
import pytest

from fin_analyzer.edgar.coverage_list import Company
from fin_analyzer.ml.datasets import (
    earnings_dataset,
    walk_forward_splits_earnings,
)
from fin_analyzer.ml.panel import company_rows, feature_columns


# ------------------------------------------------------------------ synthetic companyfacts
def _flow(concept: str, unit: str, vals: dict[int, float], filings: dict[int, str], restate=None):
    """10-K facts: filing for FY y reports y and y-1 (y-1 possibly restated)."""
    facts = []
    for y, filed in filings.items():
        for yy in (y, y - 1):
            if yy not in vals:
                continue
            v = vals[yy]
            if restate and (y, yy) in restate:
                v = restate[(y, yy)]
            facts.append({
                "start": f"{yy}-01-01", "end": f"{yy}-12-31", "val": v, "accn": f"acc-{y}",
                "fy": y, "fp": "FY", "form": "10-K", "filed": filed,
            })
    return {concept: {"units": {unit: facts}}}


def _stock(concept: str, unit: str, vals: dict[int, float], filings: dict[int, str]):
    facts = []
    for y, filed in filings.items():
        for yy in (y, y - 1):
            if yy in vals:
                facts.append({
                    "end": f"{yy}-12-31", "val": vals[yy], "accn": f"acc-{y}", "fy": y,
                    "fp": "FY", "form": "10-K", "filed": filed,
                })
    return {concept: {"units": {unit: facts}}}


FILED = {2018: "2019-02-20", 2019: "2020-02-20", 2020: "2021-02-20", 2021: "2022-02-20"}
EPS = {2017: 1.0, 2018: 2.0, 2019: 1.5, 2020: 1.5, 2021: 3.0}
NI = {y: v * 100 for y, v in EPS.items()}


def make_raw(restate_ni=None, eps=None, filed=None):
    filed = filed or FILED
    g: dict = {}
    g.update(_flow("EarningsPerShareDiluted", "USD/shares", eps or EPS, filed))
    g.update(_flow("NetIncomeLoss", "USD", NI, filed, restate=restate_ni))
    g.update(_flow("Revenues", "USD", {y: 1000.0 + 10 * y for y in EPS}, filed))
    g.update(_stock("Assets", "USD", {y: 5000.0 + y for y in EPS}, filed))
    g.update(_stock("StockholdersEquity", "USD", {y: 2000.0 for y in EPS}, filed))
    g.update(_stock("CommonStockSharesOutstanding", "shares", {y: 100.0 for y in EPS}, filed))
    return {"facts": {"us-gaap": g}}


COMPANY = Company(ticker="TST", cik=1, name="Test", sic=3571, sic_description="x")


def rows_df(raw=None) -> pd.DataFrame:
    df = pd.DataFrame(company_rows(COMPANY, raw or make_raw()))
    for c in ("fy_end", "filed_date", "lbl_next_filed_date"):
        df[c] = pd.to_datetime(df[c])
    return df


# ------------------------------------------------------------------ panel
def test_panel_filed_date_and_eps():
    df = rows_df().set_index("fy")
    assert df.loc[2018, "filed_date"] == pd.Timestamp("2019-02-20")
    assert df.loc[2018, "fy_end"] == pd.Timestamp("2018-12-31")
    assert df.loc[2019, "eps_diluted"] == 1.5
    assert (df.filed_date > df.fy_end).all()


def test_panel_is_point_in_time_no_restated_values():
    # FY2019 10-K restates FY2018 net income; the FY2018 row must keep the original figure.
    raw = make_raw(restate_ni={(2019, 2018): 9999.0})
    df = rows_df(raw).set_index("fy")
    assert df.loc[2018, "net_income"] == NI[2018]
    # ... while the label (as seen in the FY2019 10-K) uses the restated comparative
    assert df.loc[2018, "lbl_ni_cur"] == 9999.0


def test_panel_labels_need_next_filing():
    df = rows_df().set_index("fy")
    assert df.loc[2018, "lbl_eps_cur"] == 2.0 and df.loc[2018, "lbl_eps_next"] == 1.5
    assert np.isnan(df.loc[2021, "lbl_eps_next"])
    assert pd.isna(df.loc[2021, "lbl_next_filed_date"])
    assert df.loc[2018, "lbl_next_filed_date"] == df.loc[2019, "filed_date"]


def test_labels_never_in_features():
    df = rows_df()
    assert not [c for c in feature_columns(df) if c.startswith("lbl_")]
    assert "eps_diluted" not in feature_columns(df)


# ------------------------------------------------------------------ earnings dataset
def test_earnings_labels_and_live_rows():
    ed = earnings_dataset(rows_df())
    lab = ed.labeled.set_index("fy")
    assert lab.loc[2018, "y"] == 0  # 1.5 < 2.0
    assert lab.loc[2019, "y"] == 0  # 1.5 == 1.5 is not an increase
    assert lab.loc[2020, "y"] == 1  # 3.0 > 1.5
    assert set(lab.label_source) == {"eps"}
    assert list(ed.live.fy) == [2021]  # latest FY, no t+1 filing
    assert 2021 not in set(ed.labeled.fy)


def test_earnings_ni_fallback_when_eps_missing():
    raw = make_raw()
    del raw["facts"]["us-gaap"]["EarningsPerShareDiluted"]
    ed = earnings_dataset(rows_df(raw))
    assert set(ed.labeled.label_source) == {"ni"}
    assert ed.labeled.set_index("fy").loc[2020, "y"] == 1


def test_earnings_walk_forward_no_leakage():
    n = 60
    lab = pd.DataFrame({"fy": np.repeat(np.arange(2010, 2025), 4)[:n], "ticker": "x"})
    seen = []
    for T, tr, te in walk_forward_splits_earnings(lab, range(2012, 2025)):
        assert lab.fy.to_numpy()[tr].max() <= T - 1
        assert (lab.fy.to_numpy()[te] == T).all()
        assert set(tr).isdisjoint(te)
        seen.append(T)
    assert seen and seen == sorted(seen)
