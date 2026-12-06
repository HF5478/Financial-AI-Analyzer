"""E1 reference check against the rendered 10-K documents (independent of XBRL).

A reference value counts as verified when its printed form (in millions or thousands, with
commas) appears in the 10-K text for FY t or FY t+1 within 400 characters after the row label
of its item. Values that a company never prints (derived subtotals) stay unverified here.

Usage: cd backend && uv run python ../experiments/verify_reference_text.py
Writes experiments/results/E1_text_verification.json.
"""
import csv, json, re
from pathlib import Path
from fin_analyzer.config import get_settings
from fin_analyzer.storage.cache import Cache
from fin_analyzer.edgar.http import SecClient
from fin_analyzer.edgar.coverage_list import load_coverage_list
from fin_analyzer.edgar import filing_text as ft

LABEL = {
 "revenue": r"revenues?|net sales|total net sales|sales|net revenues",
 "net_income": r"net (income|earnings)",
 "total_assets": r"total assets",
 "equity": r"(total )?(stockholders|shareholders|shareowners|share owners)['’]? equity|total equity",
 "operating_cash_flow": r"(provided by|from) operating activities|operating activities",
 "operating_income": r"operating income|income from operations|operating profit",
 "gross_profit": r"gross (profit|margin)",
 "total_liabilities": r"total liabilities",
}
root = Path(__file__).resolve().parent.parent
rows = list(csv.DictReader(open(root / "experiments/reference_set.csv")))
OUT = root / "experiments/results/E1_text_verification.json"
cfg = get_settings(); cache = Cache(cfg.cache_db); client = SecClient(user_agent=cfg.sec_user_agent, cache=cache)
cov = {c.ticker: c for c in load_coverage_list(root / "backend/resources/coverage_list.csv")}
docs = {}
def text_for(tk, fy):
    if (tk, fy) not in docs:
        hit = ft.find_10k(client, cov[tk].cik, fy)
        if hit is None: docs[(tk, fy)] = ""
        else:
            acc, doc = hit
            url = ft.ARCHIVE_URL.format(cik=cov[tk].cik, accession=acc.replace("-", ""), document=doc)
            docs[(tk, fy)] = re.sub(r"\s+", " ", ft.html_to_text(ft._download_html(client, url))).lower()
    return docs[(tk, fy)]
def forms(v):
    v = abs(v); s = set()
    for d in (1e6, 1e3):
        x = v / d; s.add(f"{round(x):,}"); s.add(f"{x:,.1f}")
    return s
out = []
for r in rows:
    tk, fy, v, item = r["ticker"], int(r["fy"]), float(r["value_usd"]), r["item"]
    hit = None
    for y in (fy, fy + 1):
        t = text_for(tk, y)
        for f in forms(v):
            for m in re.finditer(r"(?<![\d,.])" + re.escape(f) + r"(?![\d,]|\.\d)", t):
                if re.search(LABEL[item], t[max(0, m.start() - 400):m.start()]):
                    hit = y; break
            if hit: break
        if hit: break
    out.append({**r, "verified_fy": hit})
json.dump(out, open(OUT, "w"), indent=1)
print("verified", sum(1 for o in out if o["verified_fy"]), "of", len(out))
for o in out:
    if not o["verified_fy"]: print(" ", o["ticker"], o["fy"], o["item"], o["value_usd"])
