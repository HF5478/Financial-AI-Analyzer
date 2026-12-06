"""E2 pilot/full run: unsupported-number rate of the grounded writer (B1) vs the unconstrained baseline (B0).

B1 = ledger-grounded section writer (insight.writer.generate_section).
B0 = baseline prompt with raw statement values and no number rules; its numbers are then checked
against the SAME ledger slice with the same numeric guard, so both conditions share one yardstick.

Usage: python scripts/run_e2.py --tickers AAPL KO WMT --sections profitability liquidity \
           --backend openrouter --max-cost 0.10
Prices (USD per million tokens) default to the DeepSeek V4.1 Flash listing used in the report.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fin_analyzer.config import get_settings
from fin_analyzer.edgar.facts import fetch_company_facts
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import find_company, load_coverage_list
from fin_analyzer.edgar.facts import align_annual_facts
from fin_analyzer.analytics.ratios import compute_ratios
from fin_analyzer.insight.guard import verify_numbers
from fin_analyzer.insight.llm import get_writer
from fin_analyzer.insight.prompts import baseline_messages
from fin_analyzer.insight.sections import get_section
from fin_analyzer.insight.writer import build_company_ledger, generate_section
from fin_analyzer.storage.cache import Cache


def cost(usage: dict | None, p_in: float, p_out: float) -> float:
    if not usage:
        return 0.0
    return (usage.get("prompt_tokens", 0) * p_in + usage.get("completion_tokens", 0) * p_out) / 1e6


def account_usage(key: str) -> float:
    """Lifetime spend (USD) on the OpenRouter key; used as the real cost meter."""
    import httpx
    r = httpx.get("https://openrouter.ai/api/v1/auth/key", headers={"Authorization": f"Bearer {key}"}, timeout=20)
    return float(r.json()["data"]["usage"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", nargs="+", required=True)
    ap.add_argument("--sections", nargs="+", default=["profitability", "liquidity", "leverage", "cash_flow"])
    ap.add_argument("--backend", default="openrouter")
    ap.add_argument("--fy", type=int, default=None)
    ap.add_argument("--max-cost", type=float, default=0.10)
    ap.add_argument("--price-in", type=float, default=0.02)
    ap.add_argument("--price-out", type=float, default=0.38)
    ap.add_argument("--out", default="data/experiments/e2_results.json")
    args = ap.parse_args()

    cfg = get_settings()
    cl = load_coverage_list(Path(__file__).resolve().parents[1] / "resources" / "coverage_list.csv")
    client = get_writer(args.backend, cfg)
    cache = Cache(cfg.cache_db)
    sec = SecClient(user_agent=cfg.sec_user_agent, cache=cache)

    rows, spent, stop = [], 0.0, False
    usage0 = account_usage(cfg.openrouter_api_key) if args.backend == "openrouter" else 0.0
    for tk in args.tickers:
        if stop:
            break
        cand = [c for c in find_company(tk, cl) if c.ticker.upper() == tk.upper()]
        if not cand:
            print("skip unknown", tk)
            continue
        company = cand[0]
        facts = align_annual_facts(fetch_company_facts(sec, company.cik))
        fy = args.fy or max(y for y in facts if y - 1 in facts)
        ratios = compute_ratios(facts)
        ledger = build_company_ledger(company, fy, cfg, facts=facts, ratios=ratios)
        for sid in args.sections:
            if args.backend == "openrouter":
                spent = account_usage(cfg.openrouter_api_key) - usage0  # real spend, not an estimate
            if spent >= args.max_cost:
                print(f"cost cap {args.max_cost} reached, stopping")
                stop = True
                break
            section = get_section(sid)
            entries = ledger.slice(section.tags, fy)
            # B1: grounded
            t0 = time.time()
            b1 = generate_section(tk, fy, sid, backend=args.backend, company=company, ledger=ledger,
                                  client=client, settings=cfg, excerpts=[])
            # generate_section does not expose usage; estimate from lengths when absent
            # B0: unconstrained, raw values
            raw = {k: v for k, v in facts[fy].items()}
            msgs = baseline_messages(company, fy, section, raw)
            r0 = client.complete(msgs)
            g0 = verify_numbers(r0.text, entries)
            u0 = r0.usage or {}
            c0 = cost(u0, args.price_in, args.price_out)
            # B1 cost estimate: same order as B0 prompt (ledger is smaller) -> use chars/4
            est_in = sum(len(m["content"]) for m in
                         [{"content": e.display + e.label} for e in entries]) // 4 + 350
            est_out = len(b1.text) // 4
            c1 = (est_in * args.price_in + est_out * args.price_out) / 1e6
            if args.backend != "openrouter":
                spent += c0 + c1
            row = {
                "ticker": tk, "fy": fy, "section": sid, "model": b1.model,
                "B1_unsupported_rate": b1.unsupported_rate, "B1_mentions": len(b1.mentions),
                "B0_unsupported_rate": g0.unsupported_rate, "B0_mentions": len(g0.mentions),
                "B0_usage": u0, "B1_text": b1.text, "B0_text": r0.text,
                "est_cost_usd": round(c0 + c1, 6),
            }
            rows.append(row)
            print(f"{tk} {sid}: B1 {b1.unsupported_rate} ({len(b1.mentions)}) | "
                  f"B0 {g0.unsupported_rate} ({len(g0.mentions)}) | spent ~${spent:.4f}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"args": vars(args), "total_cost_usd": round(spent, 5), "rows": rows}, indent=2))
    print(f"wrote {args.out}; total cost ${spent:.4f}")


if __name__ == "__main__":
    main()
