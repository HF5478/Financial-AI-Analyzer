"""Trained-model signals for a single company (earnings outlook).

Predictions are written by the training scripts into the SQLite cache under
``ml_predictions_v1`` as JSON::

    {"earnings": {"model_version", "trained_at", "metrics", "by_ticker": {TICKER: {"fy", "prob_up", "drivers"}}}}

This route only serves cached values. It never 404s or 500s because the table or the
ticker is missing: absent data is reported as ``null``.
"""

from __future__ import annotations

import json
import math
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from fin_analyzer.config import Settings, get_settings
from fin_analyzer.storage.cache import Cache

router = APIRouter(prefix="/api", tags=["models"])

ML_PREDICTIONS_CACHE_KEY = "ml_predictions_v1"


class EarningsDriver(BaseModel):
    """One feature's signed contribution to the earnings-up probability."""

    feature: str
    label: str
    contribution: float | None = None


class EarningsPrediction(BaseModel):
    """Earnings-direction prediction for one ticker."""

    fy: int | None = None
    prob_up: float
    drivers: list[EarningsDriver] = Field(default_factory=list)


class EarningsModelResponse(BaseModel):
    """Earnings-direction model summary plus this ticker's prediction (if any)."""

    model_version: str | None = None
    trained_at: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    prediction: EarningsPrediction | None = None


class ModelsResponse(BaseModel):
    """Model signals for one company. A null section means that model is not trained."""

    earnings: EarningsModelResponse | None = None


def _as_float(value: Any) -> float | None:
    """Return a finite float for numeric input, otherwise None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _as_int(value: Any) -> int | None:
    """Return an int for integral numeric input, otherwise None."""
    f = _as_float(value)
    return int(f) if f is not None and f.is_integer() else None


def _as_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _as_metrics(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def load_ml_predictions(cache: Cache) -> dict[str, Any]:
    """Read the cached predictions payload. Returns {} when absent or unreadable."""
    blob = cache.get(ML_PREDICTIONS_CACHE_KEY)
    if not blob:
        return {}
    try:
        raw = json.loads(blob.decode("utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _lookup_entry(section: dict[str, Any], ticker: str) -> dict[str, Any] | None:
    """Find a by_ticker entry, matching the ticker case-insensitively."""
    by_ticker = section.get("by_ticker")
    if not isinstance(by_ticker, dict):
        return None
    clean = ticker.strip().upper()
    entry = by_ticker.get(clean)
    if entry is None:
        for key, value in by_ticker.items():
            if str(key).strip().upper() == clean:
                entry = value
                break
    return entry if isinstance(entry, dict) else None


def _earnings_prediction(entry: dict[str, Any] | None) -> EarningsPrediction | None:
    if entry is None:
        return None
    prob_up = _as_float(entry.get("prob_up"))
    if prob_up is None:
        return None
    drivers: list[EarningsDriver] = []
    raw_drivers = entry.get("drivers")
    for d in raw_drivers if isinstance(raw_drivers, list) else []:
        if not isinstance(d, dict):
            continue
        feature = _as_str(d.get("feature"))
        if feature is None:
            continue
        drivers.append(
            EarningsDriver(
                feature=feature,
                label=_as_str(d.get("label")) or feature,
                contribution=_as_float(d.get("contribution")),
            )
        )
    return EarningsPrediction(fy=_as_int(entry.get("fy")), prob_up=prob_up, drivers=drivers)


def build_models_response(payload: dict[str, Any], ticker: str) -> ModelsResponse:
    """Assemble the per-ticker response from the cached payload."""
    earnings: EarningsModelResponse | None = None
    raw_earnings = payload.get("earnings")
    if isinstance(raw_earnings, dict):
        earnings = EarningsModelResponse(
            model_version=_as_str(raw_earnings.get("model_version")),
            trained_at=_as_str(raw_earnings.get("trained_at")),
            metrics=_as_metrics(raw_earnings.get("metrics")),
            prediction=_earnings_prediction(_lookup_entry(raw_earnings, ticker)),
        )

    return ModelsResponse(earnings=earnings)


@router.get("/companies/{ticker}/models", response_model=ModelsResponse)
def get_company_models(
    ticker: str,
    settings: Settings = Depends(get_settings),
) -> ModelsResponse:
    """Return this ticker's model predictions and each model's summary metrics. Nulls when untrained."""
    cache = Cache(settings.cache_db)
    try:
        payload = load_ml_predictions(cache)
    finally:
        cache.close()
    return build_models_response(payload, ticker)
