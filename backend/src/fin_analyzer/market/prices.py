"""Daily price history (yfinance) with SQLite caching and an injectable fetcher.

Design
------
- ``PriceSeries`` holds ascending daily bars: split-adjusted ``close`` (not dividend
  adjusted), dividend+split adjusted ``adj_close`` (total return), and the ``splits`` seen.
- ``get_prices`` returns ``{ticker: PriceSeries | None}``. It never raises: network or parse
  failures yield ``None`` so callers can degrade to ``missing_input``.
- Results are cached per ticker under ``prices_v2:<YAHOO_SYMBOL>`` (TTL 1 day).
  Missing tickers are fetched in a single batch call (``yf.download`` with several tickers).
- All network access goes through a ``Fetcher`` callable. The default is looked up at call time
  from ``default_fetcher`` so tests can monkeypatch it; tests must never hit the network.
"""

from __future__ import annotations

import json
import logging
import math
import time
from bisect import bisect_right
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from fin_analyzer.storage.cache import Cache

logger = logging.getLogger(__name__)

PRICES_CACHE_PREFIX = "prices_v2:"  # v2: history from 2010-01-01 (v1 entries started 2018-01-01)
PRICES_TTL_DAYS = 1
# After a fetch where Yahoo returns nothing at all, skip Yahoo for this long and serve cached
# (possibly stale) prices instead, so a blocked/down source doesn't stall every request.
YAHOO_BACKOFF_SECONDS = 15 * 60
_backoff_until = 0.0


def reset_backoff() -> None:
    """Clear the Yahoo backoff window (used by tests)."""
    global _backoff_until
    _backoff_until = 0.0


def backoff_active() -> bool:
    return time.monotonic() < _backoff_until
INDEX_SYMBOL = "^GSPC"
DEFAULT_START = date(2010, 1, 1)


def to_yahoo_symbol(ticker: str) -> str:
    """Map an SEC-style ticker to Yahoo's symbol (BRK.B -> BRK-B). Index symbols pass through."""
    t = ticker.strip().upper()
    if t.startswith("^"):
        return t
    return t.replace(".", "-")


@dataclass(frozen=True)
class PriceSeries:
    """Ascending daily price bars for one symbol."""

    dates: tuple[date, ...]
    close: tuple[float, ...]  # split-adjusted only (what a trader saw, modulo later splits)
    adj_close: tuple[float, ...]  # split + dividend adjusted (total return)
    splits: tuple[tuple[date, float], ...] = field(default_factory=tuple)
    volume: tuple[float, ...] = field(default_factory=tuple)  # shares; empty when unknown

    def __len__(self) -> int:
        return len(self.dates)

    def _idx_on_or_before(self, d: date, max_gap_days: int) -> int | None:
        i = bisect_right(self.dates, d) - 1
        if i < 0 or (d - self.dates[i]).days > max_gap_days:
            return None
        return i

    def adj_on_or_before(self, d: date, max_gap_days: int = 7) -> float | None:
        i = self._idx_on_or_before(d, max_gap_days)
        return None if i is None else self.adj_close[i]

    def close_on_or_before(self, d: date, max_gap_days: int = 7) -> float | None:
        i = self._idx_on_or_before(d, max_gap_days)
        return None if i is None else self.close[i]

    def unadjusted_close_on_or_before(self, d: date, max_gap_days: int = 7) -> float | None:
        """Price as quoted on date ``d``: undo split adjustments for splits after ``d``."""
        i = self._idx_on_or_before(d, max_gap_days)
        if i is None:
            return None
        px = self.close[i]
        for sd, ratio in self.splits:
            if sd > self.dates[i] and ratio > 0:
                px *= ratio
        return px

    def first_date(self) -> date | None:
        return self.dates[0] if self.dates else None

    def to_json(self) -> bytes:
        payload = {
            "dates": [d.isoformat() for d in self.dates],
            "close": list(self.close),
            "adj_close": list(self.adj_close),
            "splits": [[d.isoformat(), r] for d, r in self.splits],
            "volume": list(self.volume),
        }
        return json.dumps(payload).encode("utf-8")

    @classmethod
    def from_json(cls, blob: bytes) -> PriceSeries:
        raw = json.loads(blob.decode("utf-8"))
        return cls(
            dates=tuple(date.fromisoformat(d) for d in raw["dates"]),
            close=tuple(float(x) for x in raw["close"]),
            adj_close=tuple(float(x) for x in raw["adj_close"]),
            splits=tuple((date.fromisoformat(d), float(r)) for d, r in raw.get("splits", [])),
            volume=tuple(float(x) for x in raw.get("volume", [])),
        )


# (yahoo_symbols, start, end) -> {yahoo_symbol: PriceSeries | None}
Fetcher = Callable[[Sequence[str], date, date], dict[str, "PriceSeries | None"]]


def _clean(x: object) -> float | None:
    try:
        f = float(x)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def yfinance_fetcher(
    symbols: Sequence[str], start: date, end: date
) -> dict[str, PriceSeries | None]:
    """Default network fetcher using yfinance. Returns None per symbol on any failure."""
    out: dict[str, PriceSeries | None] = {s: None for s in symbols}
    if not symbols:
        return out
    try:
        import yfinance as yf  # imported lazily so importing this module never needs the network

        df = yf.download(
            list(symbols),
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            auto_adjust=False,
            actions=True,
            group_by="ticker",
            progress=False,
            threads=True,
        )
    except Exception as exc:  # network down, Yahoo rate limit, parsing...
        logger.warning("yfinance download failed: %s", exc)
        return out

    for sym in symbols:
        try:
            sub = df[sym] if len(symbols) > 1 or sym in getattr(df.columns, "levels", [[]])[0] else df
            sub = sub.dropna(subset=["Close"])
            if sub.empty:
                continue
            dates = tuple(ts.date() for ts in sub.index.to_pydatetime())
            close = tuple(float(v) for v in sub["Close"])
            adj = tuple(float(v) for v in sub["Adj Close"]) if "Adj Close" in sub else close
            splits: tuple[tuple[date, float], ...] = ()
            if "Stock Splits" in sub:
                splits = tuple(
                    (ts.date(), float(v))
                    for ts, v in zip(sub.index.to_pydatetime(), sub["Stock Splits"])
                    if _clean(v) and float(v) > 0
                )
            volume: tuple[float, ...] = ()
            if "Volume" in sub:
                volume = tuple(_clean(v) or 0.0 for v in sub["Volume"])
            out[sym] = PriceSeries(
                dates=dates, close=close, adj_close=adj, splits=splits, volume=volume
            )
        except Exception as exc:
            logger.warning("Could not parse yfinance data for %s: %s", sym, exc)
    return out


# Looked up at call time so tests can monkeypatch ``prices.default_fetcher``.
default_fetcher: Fetcher = yfinance_fetcher


def get_prices(
    tickers: Iterable[str],
    cache: Cache | None = None,
    fetcher: Fetcher | None = None,
    start: date = DEFAULT_START,
    end: date | None = None,
    ttl_days: int = PRICES_TTL_DAYS,
) -> dict[str, PriceSeries | None]:
    """Return price history keyed by the *input* ticker (original spelling, upper-cased).

    Fresh cached tickers are served from SQLite; the rest are fetched in one batch and cached.
    If a refresh fails, an expired cached series is served instead (stale beats nothing).
    Failures with no cached copy are ``None`` and are not cached.
    """
    end = end or date.today()
    mapping = {t.strip().upper(): to_yahoo_symbol(t) for t in tickers}
    result: dict[str, PriceSeries | None] = {}
    missing: dict[str, str] = {}
    stale: dict[str, PriceSeries] = {}

    for orig, sym in mapping.items():
        series: PriceSeries | None = None
        if cache is not None:
            try:
                blob, expired = cache.get_with_expiry(PRICES_CACHE_PREFIX + sym)
                if blob:
                    cached = PriceSeries.from_json(blob)
                    if expired:
                        stale[orig] = cached
                    else:
                        series = cached
            except Exception as exc:
                logger.warning("Ignoring unreadable price cache for %s: %s", sym, exc)
        if series is None:
            missing[orig] = sym
        result[orig] = series

    if missing:
        global _backoff_until
        use_default = fetcher is None
        fn = fetcher if fetcher is not None else default_fetcher
        if use_default and backoff_active():
            logger.info("Yahoo backoff active; serving cached prices for %d symbols", len(missing))
            fetched = {}
        else:
            try:
                fetched = fn(sorted(set(missing.values())), start, end)
            except Exception as exc:
                logger.warning("Price fetcher failed: %s", exc)
                fetched = {}
            if use_default:
                got_any = any(v is not None and len(v) > 0 for v in fetched.values())
                if got_any:
                    _backoff_until = 0.0
                else:
                    _backoff_until = time.monotonic() + YAHOO_BACKOFF_SECONDS
                    logger.warning("Yahoo returned no data; skipping it for %d s", YAHOO_BACKOFF_SECONDS)
        for orig, sym in missing.items():
            series = fetched.get(sym)
            if series is not None and len(series) > 0:
                result[orig] = series
                if cache is not None:
                    try:
                        cache.put(PRICES_CACHE_PREFIX + sym, series.to_json(), ttl_days=ttl_days)
                    except Exception as exc:
                        logger.warning("Could not cache prices for %s: %s", sym, exc)
            elif orig in stale:
                logger.warning("Price refresh failed for %s; serving stale cached series", sym)
                result[orig] = stale[orig]
            else:
                result[orig] = None
    return result
