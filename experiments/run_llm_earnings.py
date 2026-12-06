#!/usr/bin/env python3
"""E6 LLM comparison (Kim et al. style): can an LLM predict EPS direction from anonymised statements?

Single command (from the repo root or backend/):

    cd backend && uv run python ../experiments/run_llm_earnings.py [--backend auto|openrouter|local] [--n 200]

* Backend detection (insight/llm.py): OPENROUTER_API_KEY in backend/.env -> OpenRouter; otherwise LM Studio at
  LMSTUDIO_BASE_URL if reachable. If neither is available the script writes
  experiments/results/E6_llm_summary.json with status "not_run" and exits 0. Nothing is simulated.
* Sample: stratified by (test year, label), fixed seed, drawn from experiments/results/E6_predictions.csv, so the
  trained models and baselines are scored on exactly the same rows.
* Prompt: anonymised, standardised statements for t, t-1, t-2 (no ticker/name/calendar years), chain-of-thought,
  then final JSON {"direction": "increase"|"decrease", "magnitude": "small|moderate|large", "confidence": 0-1}.
* Raw responses are appended to experiments/results/raw/llm_earnings.jsonl (resumable: finished rows are skipped).
* After a run the E6 markdown report is regenerated (scripts/train_earnings_model.py --report-only).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND / "src"))
RESULTS = REPO / "experiments" / "results"

# raw level items are shown as multiples of total assets(t); ratios are shown as reported
LEVELS = [("revenue", "Revenue / total assets(t)"), ("net_income", "Net income / total assets(t)"),
          ("equity", "Equity / total assets(t)")]
RATIOS = [("ratio__gross_margin", "Gross margin %"), ("ratio__operating_margin", "Operating margin %"),
          ("ratio__net_margin", "Net margin %"), ("ratio__roa", "ROA %"), ("ratio__roe", "ROE %"),
          ("ratio__current_ratio", "Current ratio"), ("ratio__debt_to_equity", "Debt / equity"),
          ("ratio__operating_cash_flow_margin", "Operating cash flow margin %"),
          ("ratio__asset_turnover", "Asset turnover")]
LABELS = ["t", "t-1", "t-2"]

SYSTEM = (
    "You are a financial analyst. You are given anonymised, standardised financial statement data for one "
    "company over three consecutive fiscal years (t is the most recent). Years and company identity are "
    "hidden on purpose. Predict whether diluted EPS in year t+1 will be higher or lower than in year t. "
    "First reason step by step: trends in profitability, growth, efficiency, leverage, cash-flow quality, "
    "and how likely the latest EPS is to persist or mean-revert. Then finish with ONE line of JSON and "
    'nothing after it: {"direction": "increase" or "decrease", "magnitude": "small" or "moderate" or '
    '"large", "confidence": number between 0 and 1}.'
)


def _fmt(v: float | None, d: int = 3) -> str:
    return "n/a" if v is None or not np.isfinite(v) else f"{v:.{d}f}"


def build_prompt(panel: pd.DataFrame, ticker: str, fy: int) -> str:
    """Anonymised statement table for (ticker, fy t), t-1, t-2. Uses only data filed up to t."""
    g = panel[panel["ticker"] == ticker].set_index("fy")
    rows = [g.loc[fy - k] if (fy - k) in g.index else None for k in range(3)]
    ta = rows[0]["total_assets"] if rows[0] is not None else float("nan")
    lines = ["| Item | " + " | ".join(LABELS) + " |", "|---|---|---|---|"]
    for col, name in LEVELS:
        vals = [None if r is None else r[col] / ta for r in rows]
        lines.append(f"| {name} | " + " | ".join(_fmt(v) for v in vals) + " |")
    ta_rel = [None if r is None else r["total_assets"] / ta for r in rows]
    lines.append("| Total assets (t = 1.000) | " + " | ".join(_fmt(v) for v in ta_rel) + " |")
    lines.append("| Diluted EPS | " + " | ".join(_fmt(None if r is None else r["eps_diluted"], 2) for r in rows) + " |")
    for col, name in RATIOS:
        lines.append(f"| {name} | " + " | ".join(_fmt(None if r is None else r[col], 2) for r in rows) + " |")
    return "\n".join(lines) + "\n\nWill diluted EPS in year t+1 be higher than in year t?"


_JSON = re.compile(r"\{[^{}]*\"direction\"[^{}]*\}", re.S)


def parse_response(text: str) -> dict | None:
    """Extract the last JSON object with a direction; confidence clipped to [0, 1]."""
    for m in reversed(list(_JSON.finditer(text or ""))):
        try:
            d = json.loads(m.group(0))
        except Exception:
            continue
        direction = str(d.get("direction", "")).strip().lower()
        if direction not in ("increase", "decrease"):
            continue
        try:
            conf = min(1.0, max(0.0, float(d.get("confidence", 0.5))))
        except (TypeError, ValueError):
            conf = 0.5
        return {"direction": direction, "magnitude": d.get("magnitude"), "confidence": conf}
    return None


def stratified_sample(pred: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    """Proportional sample by (fy, y) with a fixed seed (largest-remainder allocation)."""
    rng = np.random.default_rng(seed)
    groups = {k: g for k, g in pred.groupby(["fy", "y"])}
    exact = {k: n * len(g) / len(pred) for k, g in groups.items()}
    alloc = {k: int(math.floor(v)) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: exact[k] - alloc[k], reverse=True)[: n - sum(alloc.values())]:
        alloc[k] += 1
    parts = [g.iloc[rng.permutation(len(g))[: min(alloc[k], len(g))]] for k, g in groups.items() if alloc[k]]
    return pd.concat(parts).sort_values(["fy", "ticker"]).reset_index(drop=True)


def detect_client(backend: str):
    """Return (client, backend_name) or (None, reason)."""
    from fin_analyzer.config import Settings
    from fin_analyzer.insight.llm import BackendUnavailable, get_writer

    s = Settings(_env_file=BACKEND / ".env")
    order = ["openrouter", "local"] if backend == "auto" else [backend]
    reasons = []
    for b in order:
        try:
            c = get_writer(b, s)  # type: ignore[arg-type]
        except BackendUnavailable as e:
            reasons.append(str(e))
            continue
        if b == "local" and not c.ping():
            reasons.append(f"LM Studio not reachable at {s.lmstudio_base_url}")
            continue
        return c, b
    return None, "; ".join(reasons) or "no backend"


def summarise(sample: pd.DataFrame, parsed: dict[tuple[str, int], dict], model: str, backend: str, seed: int) -> dict:
    from sklearn.metrics import accuracy_score, roc_auc_score

    ok = sample[[(t, f) in parsed for t, f in zip(sample["ticker"], sample["fy"], strict=True)]].copy()
    ok["llm_pred"] = [int(parsed[(t, f)]["direction"] == "increase") for t, f in zip(ok["ticker"], ok["fy"], strict=True)]
    ok["llm_score"] = [
        0.5 + (0.5 if parsed[(t, f)]["direction"] == "increase" else -0.5) * parsed[(t, f)]["confidence"]
        for t, f in zip(ok["ticker"], ok["fy"], strict=True)
    ]
    y = ok["y"].to_numpy()
    table = {}

    def row(name, score, pred):
        table[name] = {"accuracy": float(accuracy_score(y, pred)),
                       "auc": float(roc_auc_score(y, score)) if len(np.unique(y)) > 1 else float("nan")}

    row(f"LLM ({model})", ok["llm_score"], ok["llm_pred"])
    for col, name in (("p_logreg", "Logistic regression"), ("p_hgb", "Gradient boosting (HGB)")):
        row(name, ok[col], (ok[col] >= 0.5).astype(int))
    row("Majority class", ok["base_maj_score"], ok["base_maj_pred"])
    row("Same as last year", ok["base_last_score"], ok["base_last_pred"])
    row("Piotroski F >= 5", ok["base_pio_score"], ok["base_pio_pred"])
    return {"status": "ok", "model": model, "backend": backend, "n": int(len(sample)), "n_parsed": int(len(ok)),
            "seed": seed, "table": table,
            "note": f"{len(sample) - len(ok)} responses could not be parsed and are excluded from every row. "
                    "With n of this size the standard error of an accuracy is about 3.5 points."}


def write_summary(summary: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "E6_llm_summary.json").write_text(json.dumps(summary, indent=1))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", choices=["auto", "openrouter", "local"], default="auto")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--no-report", action="store_true")
    args = ap.parse_args(argv)

    client, info = detect_client(args.backend)
    if client is None:
        write_summary({"status": "not_run", "reason": f"no LLM backend configured ({info})"})
        print(f"not run: no LLM backend configured ({info})")
        if not args.no_report:
            subprocess.run([sys.executable, str(BACKEND / "scripts" / "train_earnings_model.py"), "--report-only"],
                           cwd=BACKEND, check=False)
        return 0

    pred = pd.read_csv(RESULTS / "E6_predictions.csv")
    panel = pd.read_csv(BACKEND / "data" / "ml" / "panel.csv")
    sample = stratified_sample(pred, args.n, args.seed)
    raw_path = RESULTS / "raw" / "llm_earnings.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    done: dict[tuple[str, int], dict] = {}
    if raw_path.exists():
        for line in raw_path.read_text().splitlines():
            r = json.loads(line)
            if r.get("model") == client.model and r.get("seed") == args.seed:
                done[(r["ticker"], r["fy"])] = r
    with raw_path.open("a") as fh:
        for i, r in sample.iterrows():
            key = (r["ticker"], int(r["fy"]))
            if key in done:
                continue
            prompt = build_prompt(panel, r["ticker"], int(r["fy"]))
            try:
                res = client.complete([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                                      temperature=0.0, max_tokens=args.max_tokens)
                text, err = res.text, None
            except Exception as e:  # keep going; unparsed rows are reported
                text, err = "", str(e)
            rec = {"ticker": key[0], "fy": key[1], "y": int(r["y"]), "model": client.model, "seed": args.seed,
                   "prompt": prompt, "response": text, "error": err, "parsed": parse_response(text)}
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            done[key] = rec
            print(f"[{i + 1}/{len(sample)}] {key} -> {rec['parsed']}", flush=True)
    parsed = {k: v["parsed"] for k, v in done.items() if v.get("parsed")}
    summary = summarise(sample, parsed, client.model, info, args.seed)
    write_summary(summary)
    print(json.dumps(summary["table"], indent=1))
    if not args.no_report:
        subprocess.run([sys.executable, str(BACKEND / "scripts" / "train_earnings_model.py"), "--report-only"],
                       cwd=BACKEND, check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
