"""Tests for GET /api/companies/{ticker}/models (cached trained-model signals).

Uses a temporary SQLite cache wired in through FastAPI's dependency override so the
real data/cache.sqlite is never touched.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fin_analyzer.api.main import app
from fin_analyzer.api.routes_models import ML_PREDICTIONS_CACHE_KEY
from fin_analyzer.config import Settings, get_settings
from fin_analyzer.storage.cache import Cache


def _payload() -> dict[str, Any]:
    return {
        "earnings": {
            "model_version": "earn-v1",
            "trained_at": "2026-11-30T10:00:00Z",
            "metrics": {"accuracy": 0.61, "auc": 0.66, "baseline_accuracy": 0.55},
            "by_ticker": {
                "AAPL": {
                    "fy": 2024,
                    "prob_up": 0.72,
                    "drivers": [
                        {"feature": "eps_growth", "label": "EPS growth", "contribution": 0.12},
                        {"feature": "roa", "label": "ROA", "contribution": -0.05},
                    ],
                }
            },
        },
    }


@pytest.fixture
def cache_path(tmp_path: Path) -> Path:
    return tmp_path / "cache.sqlite"


@pytest.fixture
def client(cache_path: Path) -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: Settings(cache_db=cache_path)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_settings, None)


def _write_payload(cache_path: Path, payload: Any) -> None:
    cache = Cache(cache_path)
    try:
        cache.put(ML_PREDICTIONS_CACHE_KEY, json.dumps(payload).encode("utf-8"), ttl_days=365)
    finally:
        cache.close()


def _write_raw(cache_path: Path, blob: bytes) -> None:
    cache = Cache(cache_path)
    try:
        cache.put(ML_PREDICTIONS_CACHE_KEY, blob, ttl_days=365)
    finally:
        cache.close()


def test_trained_ticker_returns_earnings_prediction(client: TestClient, cache_path: Path) -> None:
    _write_payload(cache_path, _payload())

    resp = client.get("/api/companies/AAPL/models")
    assert resp.status_code == 200
    data = resp.json()

    earnings = data["earnings"]
    assert earnings["model_version"] == "earn-v1"
    assert earnings["trained_at"] == "2026-11-30T10:00:00Z"
    assert earnings["metrics"]["auc"] == 0.66
    assert earnings["prediction"]["fy"] == 2024
    assert earnings["prediction"]["prob_up"] == 0.72
    assert earnings["prediction"]["drivers"][0] == {
        "feature": "eps_growth",
        "label": "EPS growth",
        "contribution": 0.12,
    }
    assert "ranking" not in data


def test_ticker_lookup_is_case_insensitive(client: TestClient, cache_path: Path) -> None:
    _write_payload(cache_path, _payload())
    resp = client.get("/api/companies/aapl/models")
    assert resp.status_code == 200
    assert resp.json()["earnings"]["prediction"]["prob_up"] == 0.72


def test_missing_table_returns_nulls(client: TestClient, cache_path: Path) -> None:
    resp = client.get("/api/companies/AAPL/models")
    assert resp.status_code == 200
    assert resp.json() == {"earnings": None}


def test_unparseable_cache_blob_returns_nulls(client: TestClient, cache_path: Path) -> None:
    _write_raw(cache_path, b"not json {{{")
    resp = client.get("/api/companies/AAPL/models")
    assert resp.status_code == 200
    assert resp.json() == {"earnings": None}


def test_non_object_payload_returns_nulls(client: TestClient, cache_path: Path) -> None:
    _write_payload(cache_path, [1, 2, 3])
    resp = client.get("/api/companies/AAPL/models")
    assert resp.status_code == 200
    assert resp.json() == {"earnings": None}


def test_missing_ticker_returns_model_summary_with_null_prediction(
    client: TestClient, cache_path: Path
) -> None:
    _write_payload(cache_path, _payload())
    resp = client.get("/api/companies/ZZZZ/models")
    assert resp.status_code == 200
    data = resp.json()
    assert data["earnings"]["model_version"] == "earn-v1"
    assert data["earnings"]["metrics"]["accuracy"] == 0.61
    assert data["earnings"]["prediction"] is None


def test_legacy_ranking_section_in_cache_is_ignored(client: TestClient, cache_path: Path) -> None:
    payload = _payload()
    payload["ranking"] = {"model_version": "rank-v1", "by_ticker": {"AAPL": {"percentile": 90.0}}}
    _write_payload(cache_path, payload)
    data = client.get("/api/companies/AAPL/models").json()
    assert data["earnings"]["prediction"]["prob_up"] == 0.72
    assert "ranking" not in data


def test_partial_metrics_and_malformed_entries_do_not_fail(
    client: TestClient, cache_path: Path
) -> None:
    payload = {
        "earnings": {
            "model_version": "earn-v1",
            "metrics": "not-a-dict",
            "by_ticker": {
                "AAPL": {
                    "prob_up": "NaN-ish",
                    "drivers": [{"feature": "roa"}, "garbage", {"contribution": 0.3}],
                },
                "MSFT": {"fy": 2024, "prob_up": 0.4, "drivers": None},
            },
        },
    }
    _write_payload(cache_path, payload)

    aapl = client.get("/api/companies/AAPL/models")
    assert aapl.status_code == 200
    aapl_data = aapl.json()
    assert aapl_data["earnings"]["metrics"] == {}
    assert aapl_data["earnings"]["prediction"] is None  # prob_up not numeric

    msft = client.get("/api/companies/MSFT/models").json()
    assert msft["earnings"]["prediction"] == {"fy": 2024, "prob_up": 0.4, "drivers": []}
    assert msft["earnings"]["model_version"] == "earn-v1"


def test_driver_label_falls_back_to_feature(client: TestClient, cache_path: Path) -> None:
    payload = _payload()
    payload["earnings"]["by_ticker"]["AAPL"]["drivers"] = [{"feature": "roa", "contribution": -0.2}]
    _write_payload(cache_path, payload)
    drivers = client.get("/api/companies/AAPL/models").json()["earnings"]["prediction"]["drivers"]
    assert drivers == [{"feature": "roa", "label": "roa", "contribution": -0.2}]
