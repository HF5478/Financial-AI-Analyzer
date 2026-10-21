"""Tests for OpenAI-compatible LLM Gateway (LM Studio and OpenRouter).

Per Section 5.2 of Financial AI Analyzer Design Document (Task 6).
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx
from fin_analyzer.config import Settings
from fin_analyzer.insight.llm import (
    BackendUnavailable,
    LLMClient,
    LLMResult,
    get_judge,
    get_writer,
    ping,
)


@respx.mock
def test_local_uses_lmstudio_base_url():
    """Verify local writer calls configured LM Studio base URL with correct model."""
    settings = Settings(
        lmstudio_base_url="http://custom-host:8000/v1",
        writer_model_local="spark-x2.5-4b",
    )
    route = respx.post("http://custom-host:8000/v1/chat/completions").respond(
        200,
        json={
            "id": "chatcmpl-local-1",
            "object": "chat.completion",
            "created": 1700000000,
            "model": "spark-x2.5-4b",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "Local model insight"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 12,
                "completion_tokens": 8,
                "total_tokens": 20,
            },
        },
    )

    writer = get_writer("local", settings)
    assert writer.backend_name == "local"
    assert writer.model == "spark-x2.5-4b"
    assert writer.base_url == "http://custom-host:8000/v1"

    result = writer.complete([{"role": "user", "content": "Summarize revenue."}])
    assert result.text == "Local model insight"
    assert result.model == "spark-x2.5-4b"
    assert result.latency_s >= 0.0
    assert result.usage is not None
    assert result.usage["total_tokens"] == 20

    assert route.called
    assert route.calls.last.request.url == "http://custom-host:8000/v1/chat/completions"
    req_body = json.loads(route.calls.last.request.content)
    assert req_body["model"] == "spark-x2.5-4b"
    assert req_body["messages"] == [{"role": "user", "content": "Summarize revenue."}]


@respx.mock
def test_openrouter_sends_bearer_key():
    """Verify OpenRouter writer sends Bearer token in Authorization header."""
    secret_key = "sk-or-v1-abcdef1234567890"
    settings = Settings(
        openrouter_api_key=secret_key,
        writer_model_api="deepseek/deepseek-v4.1-flash",
    )
    route = respx.post("https://openrouter.ai/api/v1/chat/completions").respond(
        200,
        json={
            "id": "chatcmpl-or-1",
            "object": "chat.completion",
            "created": 1700000001,
            "model": "deepseek/deepseek-v4.1-flash",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "OpenRouter insight"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 15,
                "completion_tokens": 10,
                "total_tokens": 25,
            },
        },
    )

    writer = get_writer("openrouter", settings)
    assert writer.backend_name == "openrouter"
    assert writer.model == "deepseek/deepseek-v4.1-flash"

    result = writer.complete([{"role": "user", "content": "Analyze debt."}])
    assert result.text == "OpenRouter insight"
    assert route.called
    auth_header = route.calls.last.request.headers.get("authorization")
    assert auth_header == f"Bearer {secret_key}"


@respx.mock
def test_connection_error_raises_backend_unavailable():
    """Verify network connection errors are caught and re-raised as BackendUnavailable."""
    settings = Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
    )
    route = respx.post("http://localhost:1234/v1/chat/completions")
    route.side_effect = httpx.ConnectError("Connection refused by LM Studio")

    writer = get_writer("local", settings)
    with pytest.raises(BackendUnavailable) as exc_info:
        writer.complete([{"role": "user", "content": "ping"}])

    assert exc_info.value.backend == "local"
    assert "Connection refused" in str(exc_info.value) or "Connection error" in str(exc_info.value)


@respx.mock
def test_complete_timeout_error_raises_backend_unavailable():
    """Verify request timeout errors are caught and re-raised as BackendUnavailable."""
    settings = Settings(
        openrouter_api_key="sk-or-test",
        writer_model_api="deepseek/deepseek-v4.1-flash",
    )
    route = respx.post("https://openrouter.ai/api/v1/chat/completions")
    route.side_effect = httpx.ReadTimeout("Request timed out after 60s")

    writer = get_writer("openrouter", settings)
    with pytest.raises(BackendUnavailable) as exc_info:
        writer.complete([{"role": "user", "content": "long analysis"}])

    assert exc_info.value.backend == "openrouter"


@respx.mock
def test_complete_api_status_error_raises_backend_unavailable():
    """Verify 5xx / 4xx API status errors raise BackendUnavailable with backend name."""
    settings = Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
    )
    respx.post("http://localhost:1234/v1/chat/completions").respond(
        500,
        json={"error": {"message": "Internal server error"}},
    )

    writer = get_writer("local", settings)
    with pytest.raises(BackendUnavailable) as exc_info:
        writer.complete([{"role": "user", "content": "ping"}])

    assert exc_info.value.backend == "local"


def test_get_judge_none_when_disabled_or_no_key():
    """Verify get_judge returns None if disabled, missing key, or missing model."""
    # 1. Disabled via judge_enabled=False
    s1 = Settings(
        judge_enabled=False,
        openrouter_api_key="sk-or-valid-key",
        judge_model="meta-llama/llama-3.1-70b-instruct",
    )
    assert get_judge(s1) is None

    # 2. Missing openrouter_api_key (None)
    s2 = Settings(
        judge_enabled=True,
        openrouter_api_key=None,
        judge_model="meta-llama/llama-3.1-70b-instruct",
    )
    assert get_judge(s2) is None

    # 2b. Empty openrouter_api_key string
    s2b = Settings(
        judge_enabled=True,
        openrouter_api_key="",
        judge_model="meta-llama/llama-3.1-70b-instruct",
    )
    assert get_judge(s2b) is None

    # 3. Missing judge_model (None)
    s3 = Settings(
        judge_enabled=True,
        openrouter_api_key="sk-or-valid-key",
        judge_model=None,
    )
    assert get_judge(s3) is None

    # 3b. Empty judge_model string
    s3b = Settings(
        judge_enabled=True,
        openrouter_api_key="sk-or-valid-key",
        judge_model="   ",
    )
    assert get_judge(s3b) is None

    # 4. Valid configuration -> returns configured LLMClient
    s4 = Settings(
        judge_enabled=True,
        openrouter_api_key="sk-or-valid-key",
        judge_model="meta-llama/llama-3.1-70b-instruct",
    )
    judge = get_judge(s4)
    assert judge is not None
    assert isinstance(judge, LLMClient)
    assert judge.model == "meta-llama/llama-3.1-70b-instruct"
    assert judge.backend_name == "openrouter"
    assert judge.base_url == "https://openrouter.ai/api/v1"


@respx.mock
def test_complete_json_mode():
    """Verify response_format={'type': 'json_object'} is passed when json_mode=True."""
    settings = Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
    )
    route = respx.post("http://localhost:1234/v1/chat/completions").respond(
        200,
        json={
            "id": "json-1",
            "object": "chat.completion",
            "created": 1,
            "model": "spark-x2.5-4b",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": '{"summary": "healthy", "rating": "strong"}',
                    },
                    "finish_reason": "stop",
                }
            ],
        },
    )
    writer = get_writer("local", settings)

    # 1. json_mode=True: body contains response_format
    res = writer.complete(
        [{"role": "user", "content": "Output json."}],
        json_mode=True,
    )
    assert res.text == '{"summary": "healthy", "rating": "strong"}'
    body_json = json.loads(route.calls.last.request.content)
    assert body_json.get("response_format") == {"type": "json_object"}

    # 2. json_mode=False: body does not include response_format
    writer.complete(
        [{"role": "user", "content": "Plain text."}],
        json_mode=False,
    )
    body_plain = json.loads(route.calls.last.request.content)
    assert "response_format" not in body_plain or body_plain.get("response_format") is None


@respx.mock
def test_ping_success_and_failure():
    """Verify ping returns True on reachable backend and False on unreachable."""
    settings = Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
    )
    models_route = respx.get("http://localhost:1234/v1/models").respond(
        200,
        json={"data": [{"id": "spark-x2.5-4b", "object": "model"}]},
    )
    writer = get_writer("local", settings)

    # Success case via client.ping() and standalone ping(client)
    assert writer.ping() is True
    assert ping(writer) is True
    assert models_route.called

    # Failure case: models endpoint raises connection error
    models_route.side_effect = httpx.ConnectError("LM Studio offline")
    # Also ensure fallback chat completions fails
    completions_route = respx.post("http://localhost:1234/v1/chat/completions")
    completions_route.side_effect = httpx.ConnectError("LM Studio offline")

    assert writer.ping() is False
    assert ping(writer) is False


@respx.mock
def test_ping_chat_completion_fallback_when_models_unsupported():
    """Verify ping falls back to minimal completion if GET /models is 404 or unsupported."""
    settings = Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
    )
    respx.get("http://localhost:1234/v1/models").respond(404)
    completions_route = respx.post("http://localhost:1234/v1/chat/completions").respond(
        200,
        json={
            "id": "ping-comp-1",
            "object": "chat.completion",
            "created": 1,
            "model": "spark-x2.5-4b",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "pong"}}],
        },
    )
    writer = get_writer("local", settings)
    assert writer.ping() is True
    assert completions_route.called


def test_writer_invalid_backend_raises():
    """Verify invalid backend names raise ValueError or BackendUnavailable."""
    settings = Settings()
    with pytest.raises((ValueError, BackendUnavailable)):
        get_writer("anthropic", settings)  # type: ignore[arg-type]

    with pytest.raises((ValueError, BackendUnavailable)):
        get_writer("azure", settings)  # type: ignore[arg-type]

    with pytest.raises((ValueError, BackendUnavailable)):
        get_writer("", settings)  # type: ignore[arg-type]


def test_writer_openrouter_without_key_raises_backend_unavailable():
    """Verify openrouter writer without configured API key raises BackendUnavailable."""
    settings_none = Settings(openrouter_api_key=None)
    with pytest.raises(BackendUnavailable) as exc_info:
        get_writer("openrouter", settings_none)

    assert exc_info.value.backend == "openrouter"
    assert "not configured" in str(exc_info.value).lower()

    # Empty string also raises BackendUnavailable
    settings_empty = Settings(openrouter_api_key="   ")
    with pytest.raises(BackendUnavailable) as exc_info2:
        get_writer("openrouter", settings_empty)
    assert exc_info2.value.backend == "openrouter"


def test_llm_result_dataclass():
    """Verify LLMResult frozen dataclass attributes and immutability."""
    res = LLMResult(
        text="Sample output",
        model="test-model",
        latency_s=0.45,
        usage={"tokens": 10},
    )
    assert res.text == "Sample output"
    assert res.model == "test-model"
    assert res.latency_s == 0.45
    assert res.usage == {"tokens": 10}

    with pytest.raises(Exception):
        res.text = "Mutation should fail"  # type: ignore[misc]


def test_llm_client_context_manager():
    """Verify LLMClient supports context management and close()."""
    with LLMClient(
        base_url="http://localhost:1234/v1",
        api_key="test-key",
        model="test-model",
    ) as client:
        assert client.base_url == "http://localhost:1234/v1"
        assert client.model == "test-model"
    # Ensure client.close() does not raise
    client.close()
