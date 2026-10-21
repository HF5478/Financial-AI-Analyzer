from pathlib import Path
import time
import httpx
import pytest
import respx
from fin_analyzer.storage.cache import Cache
from fin_analyzer.edgar.http import SecClient


@respx.mock
def test_sec_client_sends_user_agent(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")
    url = "https://data.sec.gov/api/test.json"
    route = respx.get(url).respond(200, json={"status": "ok"})

    with SecClient(user_agent=ua, cache=cache) as client:
        data = client.get_json(url)

    assert data == {"status": "ok"}
    assert route.called
    assert route.calls.last.request.headers.get("user-agent") == ua


@respx.mock
def test_sec_client_uses_cache(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")
    url = "https://data.sec.gov/api/cached.json"
    route = respx.get(url).respond(200, json={"hello": "world"})

    with SecClient(user_agent=ua, cache=cache) as client:
        # First call fetches from network and caches
        first = client.get_json(url)
        assert first == {"hello": "world"}
        assert route.call_count == 1

        # Second call must retrieve from cache without HTTP request
        second = client.get_json(url)
        assert second == {"hello": "world"}
        assert route.call_count == 1


@respx.mock
def test_sec_client_rate_limit(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")

    for i in range(11):
        respx.get(f"https://data.sec.gov/item/{i}").respond(200, json={"index": i})

    with SecClient(user_agent=ua, cache=cache, max_rps=10.0) as client:
        start = time.monotonic()
        for i in range(11):
            client.get_json(f"https://data.sec.gov/item/{i}")
        duration = time.monotonic() - start

    assert duration >= 1.0, f"Expected 11 calls at 10 rps to take >= 1.0s, took {duration:.3f}s"


@respx.mock
def test_sec_client_retries_429_and_succeeds(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")
    url = "https://data.sec.gov/api/rate_limit.json"

    route = respx.get(url)
    route.side_effect = [
        httpx.Response(429, headers={"Retry-After": "0.01"}),
        httpx.Response(200, json={"success": True}),
    ]

    with SecClient(user_agent=ua, cache=cache) as client:
        data = client.get_json(url)

    assert data == {"success": True}
    assert route.call_count == 2


@respx.mock
def test_sec_client_retries_503_up_to_3_times(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")
    url = "https://data.sec.gov/api/server_err.json"

    route = respx.get(url)
    route.side_effect = [
        httpx.Response(503),
        httpx.Response(503),
        httpx.Response(503),
        httpx.Response(200, json={"finally": "ok"}),
    ]

    with SecClient(user_agent=ua, cache=cache) as client:
        data = client.get_json(url)

    assert data == {"finally": "ok"}
    assert route.call_count == 4


@respx.mock
def test_sec_client_raises_http_status_error_on_persistent_failure(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")
    url = "https://data.sec.gov/api/fail.json"

    respx.get(url).respond(503)

    with SecClient(user_agent=ua, cache=cache) as client:
        with pytest.raises(httpx.HTTPStatusError):
            client.get_json(url)


@respx.mock
def test_sec_client_raises_http_status_error_on_404(tmp_path: Path):
    ua = "SampleApp user@domain.com"
    cache = Cache(tmp_path / "cache.sqlite")
    url = "https://data.sec.gov/api/not_found.json"

    respx.get(url).respond(404)

    with SecClient(user_agent=ua, cache=cache) as client:
        with pytest.raises(httpx.HTTPStatusError):
            client.get_json(url)
