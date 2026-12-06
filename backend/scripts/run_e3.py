"""E3: share of contradicted qualitative claims, grounded (B1) vs unconstrained (B0) text from E2.

Reads data/experiments/e2_results_50.json, judges each text with the configured LLM judge against the
same ledger slice, and writes verdict counts plus a random sample of claims for manual labelling.
Usage: python scripts/run_e3.py --companies 12
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import fin_analyzer.insight.writer as writer_mod
from fin_analyzer.config import get_settings
from fin_analyzer.edgar.coverage_list import find_company, load_coverage_list
from fin_analyzer.edgar.facts import align_annual_facts, fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.insight.judge import judge_section
from fin_analyzer.insight.llm import get_judge
from fin_analyzer.insight.sections import get_section
from fin_analyzer.storage.cache import Cache

# CHS needs live Yahoo prices and is irrelevant for the judged sections; skip it for speed.
def _no_chs(*a, **k):
    raise RuntimeError("CHS skipped in E3")
writer_mod.compute_chs_for_company = _no_chs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--companies", type=int, default=12)
    ap.add_argument("--src", default="data/experiments/e2_results_50.json")
    ap.add_argument("--out", default="data/experiments/e3_results.json")
    args = ap.parse_args()

    cfg = get_settings()
    judge = get_judge(cfg)
    if judge is None:
        raise SystemExit("judge not configured")
    rows = json.loads(Path(args.src).read_text())["rows"]
    tickers = list(dict.fromkeys(r["ticker"] for r in rows))[: args.companies]
    cl = load_coverage_list(ROOT / "resources" / "coverage_list.csv")
    cache = Cache(cfg.cache_db)
    sec = SecClient(user_agent=cfg.sec_user_agent, cache=cache)

    counts = {"B1": Counter(), "B0": Counter()}
    failed = Counter()
    claims = []
    lat = []
    for tk in tickers:
        company = [c for c in find_company(tk, cl) if c.ticker.upper() == tk.upper()][0]
        facts = align_annual_facts(fetch_company_facts(sec, company.cik))
        fy = next(r["fy"] for r in rows if r["ticker"] == tk)
        ledger = writer_mod.build_company_ledger(company, fy, cfg, facts=facts, ratios=compute_ratios(facts))
        for r in (x for x in rows if x["ticker"] == tk):
            entries = ledger.slice(get_section(r["section"]).tags, fy)
            for cond in ("B1", "B0"):
                t0 = time.time()
                try:
                    verdicts = judge_section(judge, r[f"{cond}_text"], entries, excerpts=None)
                except Exception as exc:  # judge failure is counted, not hidden
                    failed[cond] += 1
                    print(f"{tk} {r['section']} {cond}: judge failed ({type(exc).__name__})", flush=True)
                    continue
                lat.append(time.time() - t0)
                for v in verdicts:
                    counts[cond][v.verdict] += 1
                    claims.append({"ticker": tk, "section": r["section"], "cond": cond, "claim": v.claim,
                                   "verdict": v.verdict, "evidence": v.evidence})
        print(tk, {c: dict(counts[c]) for c in counts}, flush=True)

    sample = random.Random(7).sample(claims, min(40, len(claims)))
    out = {"companies": tickers, "judge_model": judge.model, "verdict_counts": {c: dict(counts[c]) for c in counts},
           "judge_failures": dict(failed), "mean_judge_latency_s": round(sum(lat) / max(len(lat), 1), 2),
           "sample_for_manual_labels": sample}
    Path(args.out).write_text(json.dumps(out, indent=2))
    print("wrote", args.out, flush=True)


if __name__ == "__main__":
    main()
