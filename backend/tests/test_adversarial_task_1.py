"""
Adversarial and boundary test suite for Task 1:
- Settings (fin_analyzer.config)
- Cache (fin_analyzer.storage.cache)
- SecClient (fin_analyzer.edgar.http)

Focuses on edge cases, boundary limits, fuzzing keys, retry exhaustion/recovery,
malformed payloads, rate limiter bypass, and directory creation.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import respx

try:
    from fin_analyzer.config import Settings, get_settings
except ImportError:
    Settings = None  # type: ignore
    get_settings = None  # type: ignore

try:
    from fin_analyzer.storage.cache import Cache
except ImportError:
    Cache = None  # type: ignore

try:
    from fin_analyzer.edgar.http import SecClient
except ImportError:
    SecClient = None  # type: ignore


def _get_settings():
    from fin_analyzer.config import get_settings as _gs
    return _gs()


def _make_cache(*args, **kwargs):
    from fin_analyzer.storage.cache import Cache as _C
    return _C(*args, **kwargs)


def _make_sec_client(*args, **kwargs):
    from fin_analyzer.edgar.http import SecClient as _SC
    return _SC(*args, **kwargs)



# ============================================================================
# 1. Settings Adversarial & Edge Cases
# ============================================================================


class TestSettingsAdversarial:
    def test_get_settings_is_cached_singleton(self):
        """Verify get_settings returns the same cached instance across invocations."""
        from fin_analyzer.config import get_settings
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2, "get_settings() must return a cached singleton instance"

    def test_settings_env_var_override(self, monkeypatch):
        """Verify environment variable overrides are honored."""
        from fin_analyzer.config import get_settings
        if hasattr(get_settings, "cache_clear"):
            get_settings.cache_clear()

        monkeypatch.setenv("SEC_USER_AGENT", "AdversarialTester/1.0 (test@example.com)")
        monkeypatch.setenv("CACHE_DB", "custom/deep/path/cache.sqlite")
        monkeypatch.setenv("LMSTUDIO_BASE_URL", "http://127.0.0.1:9999/v1")
        monkeypatch.setenv("WRITER_MODEL_LOCAL", "custom-model-local")
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-12345")
        monkeypatch.setenv("WRITER_MODEL_API", "deepseek/custom-api-model")
        monkeypatch.setenv("JUDGE_MODEL", "meta-llama/judge-70b")
        monkeypatch.setenv("JUDGE_ENABLED", "false")

        settings = get_settings()
        try:
            assert settings.sec_user_agent == "AdversarialTester/1.0 (test@example.com)"
            assert settings.cache_db == Path("custom/deep/path/cache.sqlite")
            assert settings.lmstudio_base_url == "http://127.0.0.1:9999/v1"
            assert settings.writer_model_local == "custom-model-local"
            assert settings.openrouter_api_key == "sk-or-test-key-12345"
            assert settings.writer_model_api == "deepseek/custom-api-model"
            assert settings.judge_model == "meta-llama/judge-70b"
            assert settings.judge_enabled is False
        finally:
            if hasattr(get_settings, "cache_clear"):
                get_settings.cache_clear()

    def test_settings_defaults_when_empty_env(self, monkeypatch):
        """Verify sensible defaults are maintained when optional env vars are omitted."""
        from fin_analyzer.config import get_settings
        if hasattr(get_settings, "cache_clear"):
            get_settings.cache_clear()

        monkeypatch.setenv("SEC_USER_AGENT", "DefaultTester/1.0 (default@example.com)")
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        monkeypatch.delenv("JUDGE_MODEL", raising=False)

        settings = get_settings()
        try:
            assert settings.judge_enabled is True
            assert settings.openrouter_api_key is None
            assert settings.judge_model is None
            assert str(settings.cache_db).endswith("cache.sqlite")
        finally:
            if hasattr(get_settings, "cache_clear"):
                get_settings.cache_clear()


# ============================================================================
# 2. Cache Boundary & Fuzzing Tests
# ============================================================================


class TestCacheAdversarial:
    def test_nested_parent_directory_creation(self, tmp_path):
        """Verify Cache creates all missing parent directories automatically."""
        nested_dir = tmp_path / "deep" / "nested" / "subdir" / "level"
        db_path = nested_dir / "cache.sqlite"
        assert not nested_dir.exists()

        cache = _make_cache(db_path=db_path)
        assert db_path.exists()
        assert nested_dir.is_dir()

        # Check basic operation works in newly created nested path
        cache.put("nested_test", b"payload", ttl_days=1)
        assert cache.get("nested_test") == b"payload"

    def test_cache_ttl_zero_expires_immediately(self, tmp_path):
        """Verify ttl_days=0 expires immediately and returns None."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        cache.put("key_ttl_0", b"temporary_data", ttl_days=0)
        assert cache.get("key_ttl_0") is None

    def test_cache_negative_ttl_expires_in_past(self, tmp_path):
        """Verify negative ttl_days expires in the past and returns None."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        cache.put("key_negative_ttl", b"historic_data", ttl_days=-5)
        assert cache.get("key_negative_ttl") is None

    def test_cache_fractional_ttl(self, tmp_path):
        """Verify fractional ttl_days works correctly without rounding errors."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        # 1 day / 86400 = 1 second
        cache.put("key_fractional", b"one_second_data", ttl_days=1.0 / 86400)
        assert cache.get("key_fractional") == b"one_second_data"

    def test_cache_overwrite_updates_data_and_expiration(self, tmp_path):
        """Verify putting the same key overwrites previous data and updates expiration."""
        cache = _make_cache(tmp_path / "cache.sqlite")

        # First write: expired immediately
        cache.put("shared_key", b"initial_data", ttl_days=0)
        assert cache.get("shared_key") is None

        # Overwrite with valid TTL
        cache.put("shared_key", b"fresh_data", ttl_days=1)
        assert cache.get("shared_key") == b"fresh_data"

        # Overwrite again with different data
        cache.put("shared_key", b"final_data", ttl_days=2)
        assert cache.get("shared_key") == b"final_data"

    def test_cache_expired_rows_do_not_resurrect(self, tmp_path):
        """Verify repeatedly getting an expired row returns None consistently without resurrecting."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        cache.put("flaky_key", b"ghost_data", ttl_days=0)
        for _ in range(5):
            assert cache.get("flaky_key") is None

    def test_cache_large_binary_blob_exceeding_1mb(self, tmp_path):
        """Verify storing and retrieving large binary blobs (>2MB) without corruption."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        large_blob = os.urandom(2 * 1024 * 1024 + 128)  # ~2.0001 MB
        cache.put("large_blob_key", large_blob, ttl_days=1)

        retrieved = cache.get("large_blob_key")
        assert retrieved is not None
        assert len(retrieved) == len(large_blob)
        assert retrieved == large_blob

    @pytest.mark.parametrize(
        "special_key",
        [
            "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json?param=1&foo=bar#section",
            "emoji:🚀:financial:📊:2026",
            "unicode:日本語:한국어:العربية:русский",
            "special:symbols:!@#$%^&*()_+-=[]{}|;':\",./<>?`~",
            "sql_injection:'; DROP TABLE cache; --",
            "sql_injection_or:' OR '1'='1",
            "newlines:\n\r\t and spaces",
            "colons:and:slashes///and\\backslashes",
        ],
    )
    def test_cache_special_keys_fuzzing(self, tmp_path, special_key):
        """Verify cache handles arbitrary URL paths, SQL injection strings, unicode, and symbols."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        test_payload = f"payload_for_{special_key}".encode("utf-8")
        cache.put(special_key, test_payload, ttl_days=1)
        assert cache.get(special_key) == test_payload

    def test_cache_null_byte_in_key(self, tmp_path):
        """Verify handling of keys containing null bytes (either safely stored or raising ValueError)."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        try:
            cache.put("null\x00byte\x00key", b"null_val", ttl_days=1)
            assert cache.get("null\x00byte\x00key") == b"null_val"
        except ValueError:
            # Python's sqlite3 driver may reject C-string null characters in string bindings
            pass

    def test_cache_isolation_between_keys(self, tmp_path):
        """Verify modifying one key never impacts other keys."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        cache.put("key_a", b"alpha", ttl_days=1)
        cache.put("key_b", b"beta", ttl_days=1)

        cache.put("key_a", b"alpha_updated", ttl_days=1)
        assert cache.get("key_a") == b"alpha_updated"
        assert cache.get("key_b") == b"beta"


# ============================================================================
# 3. SecClient Resiliency, HTTP Retries, Rate Limiting, and Error Handling
# ============================================================================


class TestSecClientAdversarial:
    @respx.mock
    def test_sec_client_user_agent_header_present(self, tmp_path):
        """Verify user-agent header is strictly transmitted on every request."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        ua = "TestAnalyzer/1.0 (audit@example.com)"
        client = _make_sec_client(user_agent=ua, cache=cache, max_rps=100.0)

        url = "https://data.sec.gov/submissions/CIK0000320193.json"
        route = respx.get(url).respond(status_code=200, json={"cik": "0000320193"})

        resp = client.get_json(url)
        assert resp == {"cik": "0000320193"}
        assert route.called
        assert route.calls.last.request.headers.get("user-agent") == ua

    @respx.mock
    def test_cache_hit_bypasses_rate_limiter(self, tmp_path):
        """Verify cached responses return immediately without rate limiter latency."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        # Low max_rps = 1.0 would normally enforce 1.0 second per request
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1.0)

        url = "https://data.sec.gov/api/cached.json"
        respx.get(url).respond(status_code=200, json={"data": "cached_val"})

        # First request populates cache
        t0 = time.monotonic()
        r1 = client.get_json(url)
        assert r1 == {"data": "cached_val"}

        # 5 consecutive hits must return in < 0.15 seconds, bypassing the 1.0s/req rate limiter
        t1 = time.monotonic()
        for _ in range(5):
            assert client.get_json(url) == {"data": "cached_val"}
        t2 = time.monotonic()

        assert t2 - t1 < 0.15, f"Cache hits must bypass rate limiter; took {t2 - t1:.4f}s"

    @respx.mock
    def test_http_retry_exhaustion_503(self, tmp_path):
        """Verify 503 triggers up to 3 retries (4 total requests) and raises HTTPStatusError."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/unavailable.json"

        route = respx.get(url).respond(status_code=503, text="Service Unavailable")

        fake_time = [1000.0]
        sleep_calls: list[float] = []

        def fake_sleep(s):
            sleep_calls.append(s)
            fake_time[0] += s

        with patch("time.monotonic", side_effect=lambda: fake_time[0]), patch(
            "time.sleep", side_effect=fake_sleep
        ):
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                client.get_json(url)

        assert exc_info.value.response.status_code == 503
        # 1 initial request + 3 retries = 4 attempts total
        assert route.call_count == 4
        # Sleep called 3 times between the 4 attempts for retry backoff
        assert len(sleep_calls) == 3
        assert sleep_calls == [0.1, 0.2, 0.4]

    @respx.mock
    def test_http_retry_exhaustion_429(self, tmp_path):
        """Verify 429 triggers up to 3 retries (4 total requests) and raises HTTPStatusError."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/rate_limited.json"

        route = respx.get(url).respond(status_code=429, text="Too Many Requests")

        fake_time = [1000.0]
        sleep_calls: list[float] = []

        def fake_sleep(s):
            sleep_calls.append(s)
            fake_time[0] += s

        with patch("time.monotonic", side_effect=lambda: fake_time[0]), patch(
            "time.sleep", side_effect=fake_sleep
        ):
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                client.get_json(url)

        assert exc_info.value.response.status_code == 429
        assert route.call_count == 4
        assert len(sleep_calls) == 3
        assert sleep_calls == [0.1, 0.2, 0.4]

    @respx.mock
    def test_http_retry_recovery_429_then_200(self, tmp_path):
        """Verify SecClient recovers and returns data when initial 429 is followed by 200."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/recovering.json"

        route = respx.get(url)
        route.side_effect = [
            httpx.Response(429, text="Rate Limited"),
            httpx.Response(200, json={"status": "recovered"}),
        ]

        with patch("time.sleep"):
            data = client.get_json(url)

        assert data == {"status": "recovered"}
        assert route.call_count == 2

    @respx.mock
    def test_http_retry_recovery_503_then_200(self, tmp_path):
        """Verify SecClient recovers and returns data when initial 503 is followed by 200."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/recovering_503.json"

        route = respx.get(url)
        route.side_effect = [
            httpx.Response(503, text="Temporary Glitch"),
            httpx.Response(200, json={"status": "recovered_503"}),
        ]

        with patch("time.sleep"):
            data = client.get_json(url)

        assert data == {"status": "recovered_503"}
        assert route.call_count == 2

    @respx.mock
    def test_non_retryable_404_fails_immediately(self, tmp_path):
        """Verify 404 raises immediately without retrying."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/not_found.json"

        route = respx.get(url).respond(status_code=404, text="Not Found")

        with patch("time.sleep") as mock_sleep:
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                client.get_json(url)

        assert exc_info.value.response.status_code == 404
        assert route.call_count == 1
        mock_sleep.assert_not_called()

    @respx.mock
    def test_non_retryable_500_fails_immediately(self, tmp_path):
        """Verify internal server error (500) fails without retry if only 429/503 are retryable."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/internal_error.json"

        route = respx.get(url).respond(status_code=500, text="Internal Server Error")

        with patch("time.sleep") as mock_sleep:
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                client.get_json(url)

        assert exc_info.value.response.status_code == 500
        assert route.call_count == 1
        mock_sleep.assert_not_called()

    @respx.mock
    def test_malformed_json_response_raises_json_decode_error(self, tmp_path):
        """Verify invalid JSON text returned with HTTP 200 raises json.JSONDecodeError."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/corrupted.json"

        respx.get(url).respond(
            status_code=200,
            headers={"content-type": "application/json"},
            text="<html><title>Proxy Error</title><body>Not a JSON payload</body></html>",
        )

        with pytest.raises(json.JSONDecodeError):
            client.get_json(url)

    @respx.mock
    def test_rate_limiter_throttles_burst_uncached_requests(self, tmp_path):
        """Verify burst of uncached requests respects max_rps rate limiting."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        # max_rps=20.0 -> interval = 0.05s between requests
        # 4 requests require at least 3 intervals = 0.15s
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=20.0)

        for i in range(4):
            respx.get(f"https://data.sec.gov/item/{i}.json").respond(
                status_code=200, json={"index": i}
            )

        start_time = time.monotonic()
        for i in range(4):
            client.get_json(f"https://data.sec.gov/item/{i}.json")
        elapsed = time.monotonic() - start_time

        assert elapsed >= 0.13, (
            f"Rate limiter did not throttle: 4 requests at 20 rps took {elapsed:.4f}s (expected >= 0.13s)"
        )

    @respx.mock
    def test_sec_client_ttl_zero_does_not_cache_for_subsequent_calls(self, tmp_path):
        """Verify calling get_json with ttl_days=0 does not persist a readable cache entry."""
        cache = _make_cache(tmp_path / "cache.sqlite")
        client = _make_sec_client(user_agent="Test/1.0", cache=cache, max_rps=1000.0)
        url = "https://data.sec.gov/api/no_cache.json"

        route = respx.get(url).respond(status_code=200, json={"v": 1})

        resp1 = client.get_json(url, ttl_days=0)
        assert resp1 == {"v": 1}
        assert route.call_count == 1

        # Second call with ttl_days=0 must hit network again because TTL is expired
        resp2 = client.get_json(url, ttl_days=0)
        assert resp2 == {"v": 1}
        assert route.call_count == 2

