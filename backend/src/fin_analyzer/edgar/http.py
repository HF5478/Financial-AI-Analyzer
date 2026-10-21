import json
import threading
import time
from typing import Any, Self
import httpx
from fin_analyzer.storage.cache import Cache


class SecClient:
    """HTTP client for SEC EDGAR with rate limiting, retries, and SQLite caching."""

    def __init__(
        self,
        user_agent: str,
        cache: Cache,
        max_rps: float = 10.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.cache = cache
        self.max_rps = max_rps
        self._last_request_time = 0.0
        self._lock = threading.Lock()
        self._owns_client = client is None
        self._client = client or httpx.Client(
            headers={"User-Agent": user_agent},
            follow_redirects=True,
            timeout=30.0,
        )

    def _enforce_rate_limit(self) -> None:
        if self.max_rps <= 0:
            return
        min_interval = 1.0 / self.max_rps
        with self._lock:
            now = time.monotonic()
            if self._last_request_time > 0.0:
                target_time = self._last_request_time + min_interval
                while True:
                    remaining = target_time - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(remaining)
                self._last_request_time = target_time
            else:
                self._last_request_time = now

    def get_json(self, url: str, ttl_days: int = 7) -> dict[str, Any]:
        """Fetch JSON from cache or SEC EDGAR endpoint.

        1. Check cache. If found, return without rate limit or network delay.
        2. If not found, enforce rate limiting.
        3. Make HTTP GET with User-Agent header.
        4. Retry on HTTP 429 and 503 up to 3 times with exponential backoff.
        5. Raise httpx.HTTPStatusError if response is not 2xx.
        6. Save raw content bytes into cache.
        7. Parse and return JSON dict.
        """
        cached_data = self.cache.get(url)
        if cached_data is not None:
            return json.loads(cached_data)

        self._enforce_rate_limit()

        max_retries = 3
        response: httpx.Response | None = None

        for attempt in range(max_retries + 1):
            response = self._client.get(url, headers={"User-Agent": self.user_agent})

            if response.status_code in (429, 503) and attempt < max_retries:
                retry_after = response.headers.get("Retry-After")
                delay: float | None = None
                if retry_after:
                    try:
                        delay = float(retry_after)
                    except (ValueError, TypeError):
                        delay = None
                if delay is None:
                    delay = 0.1 * (2**attempt)
                time.sleep(delay)
                continue

            break

        assert response is not None
        response.raise_for_status()

        self.cache.put(url, response.content, ttl_days=ttl_days)
        return response.json()

    def close(self) -> None:
        """Close underlying HTTP client if owned."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()
