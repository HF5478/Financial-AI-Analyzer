import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Company:
    """Immutable representation of a tracked company in the coverage_list."""

    ticker: str
    cik: int
    name: str
    sic: int
    sic_description: str


def is_financial(sic: int) -> bool:
    """Return True if SIC code belongs to financial institutions (6000-6799)."""
    try:
        sic_val = int(sic)
    except (ValueError, TypeError):
        return False
    return 6000 <= sic_val <= 6799


def load_coverage_list(path: Path | str) -> list[Company]:
    """Read company records from CSV, excluding financial institutions."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"CoverageList file not found: {file_path}")

    companies: list[Company] = []
    with file_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row_idx, raw_row in enumerate(reader, start=1):
            if not raw_row:
                continue
            clean_row = {
                k.strip().lower(): (v.strip() if v is not None else "")
                for k, v in raw_row.items()
                if k is not None
            }
            ticker = clean_row.get("ticker", "").upper()
            if not ticker:
                continue
            try:
                cik = int(clean_row["cik"])
                sic = int(clean_row["sic"])
            except (KeyError, ValueError) as err:
                raise ValueError(f"Malformed row {row_idx} in {file_path}: {raw_row}") from err

            name = clean_row.get("name", "")
            sic_desc = clean_row.get("sic_description") or clean_row.get("sicdescription") or ""

            if is_financial(sic):
                continue

            companies.append(
                Company(
                    ticker=ticker,
                    cik=cik,
                    name=name,
                    sic=sic,
                    sic_description=sic_desc,
                )
            )

    return companies


def find_company(query: str, coverage_list: list[Company]) -> list[Company]:
    """Search coverage_list by ticker or name with 5-tier ranking.

    Ranking requirement:
    1. Exact ticker match (case-insensitive)
    2. Ticker prefix match
    3. Ticker substring match
    4. Name prefix match
    5. Name substring match
    """
    if not query or not query.strip():
        return []

    q = query.strip().lower()

    exact_ticker: list[Company] = []
    prefix_ticker: list[Company] = []
    sub_ticker: list[Company] = []
    prefix_name: list[Company] = []
    sub_name: list[Company] = []

    for company in coverage_list:
        t = company.ticker.lower()
        n = company.name.lower()

        if t == q:
            exact_ticker.append(company)
        elif t.startswith(q):
            prefix_ticker.append(company)
        elif q in t:
            sub_ticker.append(company)
        elif n.startswith(q):
            prefix_name.append(company)
        elif q in n:
            sub_name.append(company)

    return exact_ticker + prefix_ticker + sub_ticker + prefix_name + sub_name
