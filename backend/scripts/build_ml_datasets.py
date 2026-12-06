#!/usr/bin/env python3
"""Build the ML panel and the earnings-direction dataset from the cache.

Writes backend/data/ml/{panel,earnings,earnings_live}.csv and prints a summary.
Facts come only from the SQLite cache; prices come from the price cache (missing symbols are
fetched through market/prices.get_prices, which needs the network only for those).
"""

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from fin_analyzer.config import get_settings
from fin_analyzer.ml.datasets import earnings_dataset
from fin_analyzer.ml.panel import build_panel, feature_columns
from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "ml"


def _missing_table(df: pd.DataFrame, cols: list[str], top: int = 12) -> str:
    miss = df[cols].isna().mean().sort_values(ascending=False).head(top)
    return "\n".join(f"    {k:<48s} {v:6.1%}" for k, v in miss.items())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache-db", default=None)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--tickers", nargs="*", default=None)
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cache = Cache(args.cache_db or get_settings().cache_db)
    try:
        skipped: list[str] = []
        panel = build_panel(cache, args.tickers, skipped=skipped)
        feats = feature_columns(panel)
        panel.to_csv(out / "panel.csv", index=False)
        print(f"PANEL: {len(panel)} rows, {panel.ticker.nunique()} tickers, {len(feats)} features, "
              f"FY {panel.fy.min()}..{panel.fy.max()}; skipped (no cached facts): {skipped or 'none'}")
        print("  rows per FY:", panel.fy.value_counts().sort_index().to_dict())
        print(f"  eps_diluted missing: {panel.eps_diluted.isna().mean():.1%}; "
              f"basic-EPS fallback used: {int(panel.eps_is_basic.sum())}")
        print("  top missing features:\n" + _missing_table(panel, feats))

        ed = earnings_dataset(panel)
        ed.labeled.to_csv(out / "earnings.csv", index=False)
        ed.live.to_csv(out / "earnings_live.csv", index=False)
        lab = ed.labeled
        print(f"\nEARNINGS: labeled={len(lab)} live={len(ed.live)} dropped(no label)={ed.dropped}")
        print(f"  label balance: P(up)={lab.y.mean():.3f}; label_source={lab.label_source.value_counts().to_dict()}")
        print("  labeled rows per FY (P(up)):",
              {int(k): f"{int(n)} ({m:.2f})" for k, (n, m) in
               lab.groupby("fy").y.agg(["size", "mean"]).iterrows()})
        print("  top missing features (labeled):\n" + _missing_table(lab, ed.features))

        print(f"\nWrote CSVs to {out}")
        return 0
    finally:
        cache.close()


if __name__ == "__main__":
    sys.exit(main())
