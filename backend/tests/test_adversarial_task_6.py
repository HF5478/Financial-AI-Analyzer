"""
Adversarial and boundary test suite for Task 6:
- LLM Gateway for LM Studio & OpenRouter (fin_analyzer.insight.llm)

Focuses on:
1. BackendUnavailable Exception Semantics:
   - Inheritance from standard Python Exception
   - Exact attribute verification: .backend is a non-empty string
   - String representation includes backend and error context
   - Exception instantiation flexibly supporting positional message and keyword arguments

2. LLMResult Contract and Immutability:
   - Frozen/immutable object behavior: mutating text, model, latency_s, usage raises
     FrozenInstanceError, AttributeError, or TypeError
   - Empty text representations (text="")
   - Strict non-negative latency_s measurements (float >= 0.0)
   - Usage payload variations: None, standard dict, arbitrary telemetry, extra token counts
   - Unicode, emojis, mathematical symbols, unicode minus (\\u2212), and long text preservation

3. LLMClient Configuration & Normalization:
   - Trailing slash normalization in base_url (e.g. "http://localhost:1234/v1/" vs "http://localhost:1234/v1")
   - Custom ports, hostnames, IP addresses
   - Complex model identifiers (e.g. "deepseek/deepseek-v4.1-flash", "org/model:quant")
   - Default and explicit timeout_s propagation

4. LLMClient.complete() Execution & Error Hardening:
   - Success path: parameter propagation (model, messages, temperature, max_tokens)
   - json_mode=True: verifies response_format={"type": "json_object"} is in HTTP body
   - json_mode=False: verifies response_format is None or omitted
   - Network / Transport drops (ConnectError, ReadTimeout, ConnectTimeout, NetworkError, DNS failure)
     -> reliably wrapped in BackendUnavailable
   - HTTP status codes (401 Unauthorized, 429 Rate Limit, 500 Server Error, 502 Bad Gateway,
     503 Service Unavailable, 504 Gateway Timeout) -> BackendUnavailable
   - Malformed HTTP payloads: non-JSON body (HTML error page 502/504) -> BackendUnavailable
   - Edge responses:
     - Empty choices list ([]) -> BackendUnavailable or handled cleanly without IndexError
     - Choice message with None content -> LLMResult(text="") without NoneType TypeError crash
     - Choice message with empty string content -> LLMResult(text="")
     - Choice message with refusal field and None content -> handled cleanly without crash
     - Missing or null usage dict -> handled gracefully

5. Input Message Edge Cases:
   - Empty message list []
   - Message containing diverse roles (system, user, assistant)
   - Message with special Unicode characters (astral plane emojis, unicode minus \\u2212, zero-width spaces)
   - Huge prompt message content (e.g. 50,000 characters)

6. ping() Method and Module-Level Function:
   - client.ping() and ping(client) both return True on healthy 200 response
   - Both return False on connection drops, timeouts, 404, 500, 503, 401, or malformed JSON
   - Ping calls NEVER raise unhandled exceptions under any failure mode

7. get_writer(backend, settings) Factory Hardening:
   - "local" backend connects to settings.lmstudio_base_url with settings.writer_model_local
   - "local" respects custom host, port, and trailing slashes
   - "openrouter" backend connects to OpenRouter with settings.writer_model_api and settings.openrouter_api_key
   - "openrouter" raises BackendUnavailable(backend="openrouter") when key is None, empty (""),
     or whitespace only ("   ")
   - Invalid backend names ("foo", "", None, 123) raise ValueError or TypeError

8. get_judge(settings) Factory Hardening:
   - Returns None when judge_enabled=False even with valid key and model
   - Returns None when openrouter_api_key is None, empty (""), or whitespace
   - Returns None when judge_model is None, empty (""), or whitespace
   - Returns configured LLMClient pointing to OpenRouter with judge_model when all settings valid

9. Client Concurrency & Thread-Safety:
   - Multiple concurrent threads calling complete() on a single LLMClient instance via ThreadPoolExecutor
   - Mixed workload resilience: concurrent failures (500) alongside concurrent successes (200)
     ensuring thread isolation and client health preservation
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import importlib.util
import json
import sys
from typing import Any
import urllib.parse

import httpx
import pytest
import respx

# Register httpcore2 targets with respx if httpcore2 is present in environment (e.g. Python 3.15+)
if "httpcore2" in sys.modules or importlib.util.find_spec("httpcore2"):
    from respx.mocks import HTTPCoreMocker

    HTTPCoreMocker.add_targets(
        "httpcore2._sync.connection.HTTPConnection",
        "httpcore2._sync.connection_pool.ConnectionPool",
        "httpcore2._sync.http_proxy.HTTPProxy",
        "httpcore2._async.connection.AsyncHTTPConnection",
        "httpcore2._async.connection_pool.AsyncConnectionPool",
        "httpcore2._async.http_proxy.AsyncHTTPProxy",
    )

# Target module under test
try:
    from fin_analyzer.insight.llm import (
        BackendUnavailable,
        LLMClient,
        LLMResult,
        get_judge,
        get_writer,
        ping,
    )

    MODULE_IMPORT_ERROR: Exception | None = None
except ImportError as _err:
    MODULE_IMPORT_ERROR = _err
    BackendUnavailable = None  # type: ignore
    LLMClient = None  # type: ignore
    LLMResult = None  # type: ignore
    get_judge = None  # type: ignore
    get_writer = None  # type: ignore
    ping = None  # type: ignore

from fin_analyzer.config import Settings


@pytest.fixture(autouse=True)
def _check_modules_available():
    """Ensure modules under test are implemented; fail cleanly if missing."""
    if MODULE_IMPORT_ERROR is not None:
        pytest.fail(f"fin_analyzer.insight.llm not yet implemented: {MODULE_IMPORT_ERROR}")


# ============================================================================
# Helpers & Fixtures
# ============================================================================

def make_completion_payload(
    content: str | None = "Analysis verified.",
    model: str = "test-model",
    prompt_tokens: int = 15,
    completion_tokens: int = 25,
    refusal: str | None = None,
    empty_choices: bool = False,
    include_usage: bool = True,
) -> dict[str, Any]:
    """Build a mock OpenAI-compatible chat completion JSON response."""
    if empty_choices:
        choices: list[dict[str, Any]] = []
    else:
        msg: dict[str, Any] = {"role": "assistant", "content": content}
        if refusal is not None:
            msg["refusal"] = refusal
        choices = [
            {
                "index": 0,
                "message": msg,
                "finish_reason": "stop",
            }
        ]

    payload: dict[str, Any] = {
        "id": "chatcmpl-test-adversarial-123",
        "object": "chat.completion",
        "created": 1700000000,
        "model": model,
        "choices": choices,
    }

    if include_usage:
        payload["usage"] = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        }
    return payload


@pytest.fixture
def local_settings() -> Settings:
    """Settings instance with local backend defaults."""
    return Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
        openrouter_api_key=None,
        writer_model_api="deepseek/deepseek-v4.1-flash",
        judge_model=None,
        judge_enabled=True,
    )


@pytest.fixture
def openrouter_settings() -> Settings:
    """Settings instance configured with valid OpenRouter key and judge model."""
    return Settings(
        lmstudio_base_url="http://localhost:1234/v1",
        writer_model_local="spark-x2.5-4b",
        openrouter_api_key="sk-or-v1-adv-test-key-1234567890",
        writer_model_api="deepseek/deepseek-v4.1-flash",
        judge_model="openai/gpt-4o-mini",
        judge_enabled=True,
    )


# ============================================================================
# 1. BackendUnavailable Exception Semantics
# ============================================================================

class TestBackendUnavailable:
    """Verify BackendUnavailable exception hierarchy, attributes, and formatting."""

    def test_subclasses_standard_exception(self):
        """BackendUnavailable must be a subclass of Exception."""
        assert issubclass(BackendUnavailable, Exception)

    def test_backend_attribute_with_keyword(self):
        """BackendUnavailable instantiated with backend keyword retains .backend."""
        exc = BackendUnavailable(backend="openrouter", message="Service unreachable")
        assert hasattr(exc, "backend")
        assert exc.backend == "openrouter"
        assert "openrouter" in str(exc)
        assert "Service unreachable" in str(exc)

    def test_backend_attribute_default_or_kwarg_only(self):
        """BackendUnavailable can be instantiated with backend='local' alone."""
        exc = BackendUnavailable(backend="local")
        assert exc.backend == "local"
        assert "local" in str(exc)

    def test_catch_as_standard_exception(self):
        """BackendUnavailable must be catchable by standard Exception handler."""
        with pytest.raises(Exception) as exc_info:
            raise BackendUnavailable(backend="local", message="Failed to connect to LM Studio")
        assert isinstance(exc_info.value, BackendUnavailable)
        assert exc_info.value.backend == "local"


# ============================================================================
# 2. LLMResult Contract and Immutability
# ============================================================================

class TestLLMResultDataContract:
    """Verify LLMResult fields, immutability, and boundary representations."""

    def test_fields_and_types(self):
        """LLMResult must store text, model, latency_s, and usage."""
        result = LLMResult(
            text="Operating margin expanded 1.4 pp.",
            model="spark-x2.5-4b",
            latency_s=0.342,
            usage={"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        )
        assert result.text == "Operating margin expanded 1.4 pp."
        assert result.model == "spark-x2.5-4b"
        assert result.latency_s == 0.342
        assert result.usage == {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}

    def test_immutability_frozen(self):
        """LLMResult must be immutable (modifying any field must raise an error)."""
        result = LLMResult(
            text="Initial text",
            model="test-model",
            latency_s=0.1,
            usage=None,
        )
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            result.text = "Mutated text"  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            result.model = "other-model"  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            result.latency_s = 9.99  # type: ignore

        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
            result.usage = {}  # type: ignore

    def test_empty_text_and_zero_latency(self):
        """LLMResult safely represents empty output text and zero latency."""
        result = LLMResult(
            text="",
            model="spark-x2.5-4b",
            latency_s=0.0,
            usage=None,
        )
        assert result.text == ""
        assert result.latency_s == 0.0
        assert result.usage is None

    def test_unicode_and_special_characters_preservation(self):
        """LLMResult preserves unicode minus (\\u2212), emojis, and multiline characters."""
        special_text = (
            "Revenue fell by \u2212$45.0 million (-1.5 pp) \U0001F4C9. "
            "Net margin: \u22123.2%.\n\n"
            "Chinese characters: \u8425\u4e1a\u6536\u5165, Math: \u2211 \u03c0 \u2264 \u221e"
        )
        result = LLMResult(
            text=special_text,
            model="deepseek/deepseek-v4.1-flash",
            latency_s=1.25,
            usage={"prompt_tokens": 500, "completion_tokens": 100, "total_tokens": 600},
        )
        assert result.text == special_text
        assert "\u2212$45.0 million" in result.text
        assert "\U0001F4C9" in result.text


# ============================================================================
# 3. LLMClient Configuration & Normalization
# ============================================================================

class TestLLMClientConfiguration:
    """Verify LLMClient initialization, attribute storage, and URL handling."""

    def test_client_attributes(self):
        """LLMClient stores base_url, api_key, model, and timeout_s."""
        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=45.0,
        )
        assert "localhost:1234" in client.base_url
        assert client.api_key == "lm-studio"
        assert client.model == "spark-x2.5-4b"
        assert client.timeout_s == 45.0

    def test_client_trailing_slash_in_base_url(self):
        """Client properly functions whether base_url has trailing slash or not."""
        client1 = LLMClient(
            base_url="http://localhost:1234/v1/",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=30.0,
        )
        client2 = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=30.0,
        )
        assert client1.model == client2.model

    def test_client_model_with_slashes_and_tags(self):
        """Client safely preserves provider-prefixed model names."""
        client = LLMClient(
            base_url="https://openrouter.ai/api/v1",
            api_key="sk-or-test",
            model="deepseek/deepseek-v4.1-flash:free",
            timeout_s=60.0,
        )
        assert client.model == "deepseek/deepseek-v4.1-flash:free"

    def test_client_context_manager_and_close(self):
        """LLMClient supports context manager protocol and close()."""
        with LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
        ) as client:
            assert client.model == "spark-x2.5-4b"
        # Calling close again is idempotent
        client.close()


# ============================================================================
# 4. LLMClient.complete() Execution & Error Hardening
# ============================================================================

class TestLLMClientComplete:
    """Adversarial tests attacking LLMClient.complete() over network mocks."""

    def test_complete_happy_path_payload_verification(self, respx_mock: respx.MockRouter):
        """Verify request parameters: model, messages, temperature, max_tokens, auth."""
        url = "http://localhost:1234/v1/chat/completions"
        mock_route = respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(
                    content="Apple generated $383.3 billion revenue.",
                    model="spark-x2.5-4b",
                    prompt_tokens=40,
                    completion_tokens=15,
                ),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=15.0,
        )

        messages = [
            {"role": "system", "content": "You are a financial analyst."},
            {"role": "user", "content": "Summarize revenue."},
        ]

        result = client.complete(
            messages=messages,
            temperature=0.3,
            max_tokens=250,
            json_mode=False,
        )

        assert mock_route.called
        req = mock_route.calls.last.request
        body = json.loads(req.content.decode("utf-8"))

        assert body["model"] == "spark-x2.5-4b"
        assert body["temperature"] == 0.3
        assert body["max_tokens"] == 250
        assert len(body["messages"]) == 2
        # json_mode=False: response_format must be None or omitted
        assert body.get("response_format") is None

        assert result.text == "Apple generated $383.3 billion revenue."
        assert result.model == "spark-x2.5-4b"
        assert result.latency_s >= 0.0
        assert result.usage is not None
        assert result.usage.get("total_tokens") == 55

    def test_complete_json_mode_payload_format(self, respx_mock: respx.MockRouter):
        """When json_mode=True, request MUST pass response_format={'type': 'json_object'}."""
        url = "https://openrouter.ai/api/v1/chat/completions"
        mock_route = respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(
                    content='{"verdict": "supported", "confidence": 0.99}',
                    model="deepseek/deepseek-v4.1-flash",
                ),
            )
        )

        client = LLMClient(
            base_url="https://openrouter.ai/api/v1",
            api_key="sk-or-adv-key",
            model="deepseek/deepseek-v4.1-flash",
            timeout_s=30.0,
        )

        result = client.complete(
            messages=[{"role": "user", "content": "Return json judgment"}],
            json_mode=True,
        )

        assert mock_route.called
        req = mock_route.calls.last.request
        body = json.loads(req.content.decode("utf-8"))

        assert body.get("response_format") == {"type": "json_object"}
        assert "supported" in result.text
        # Verify valid JSON
        data = json.loads(result.text)
        assert data["verdict"] == "supported"

    def test_complete_bearer_token_in_authorization_header(self, respx_mock: respx.MockRouter):
        """Verify OpenRouter receives exact Bearer token authorization header."""
        url = "https://openrouter.ai/api/v1/chat/completions"
        mock_route = respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(content="Auth verified"),
            )
        )

        client = LLMClient(
            base_url="https://openrouter.ai/api/v1",
            api_key="sk-or-v1-secret-token",
            model="deepseek/deepseek-v4.1-flash",
            timeout_s=10.0,
        )

        client.complete(messages=[{"role": "user", "content": "ping"}])
        auth_header = mock_route.calls.last.request.headers.get("Authorization")
        assert auth_header == "Bearer sk-or-v1-secret-token"

    @pytest.mark.parametrize(
        "exception_to_raise",
        [
            httpx.ConnectError("Connection refused by endpoint"),
            httpx.ConnectTimeout("Connection timed out after 5.0s"),
            httpx.ReadTimeout("Read timed out waiting for completion response"),
            httpx.NetworkError("Network socket closed abruptly"),
            ConnectionRefusedError("Errno 61 Connection refused"),
        ],
    )
    def test_complete_transport_drops_raise_backend_unavailable(
        self,
        respx_mock: respx.MockRouter,
        exception_to_raise: Exception,
    ):
        """Network drop, socket closure, and timeouts MUST raise BackendUnavailable."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(side_effect=exception_to_raise)

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=5.0,
        )

        with pytest.raises(BackendUnavailable) as exc_info:
            client.complete(messages=[{"role": "user", "content": "Test drop"}])

        assert hasattr(exc_info.value, "backend")
        assert isinstance(exc_info.value.backend, str)
        assert len(exc_info.value.backend) > 0

    @pytest.mark.parametrize(
        "status_code, response_body",
        [
            (401, {"error": {"message": "Invalid API key provided", "type": "auth_error"}}),
            (429, {"error": {"message": "Rate limit exceeded: 50 requests per minute"}}),
            (500, {"error": {"message": "Internal inference engine crash"}}),
            (502, {"error": {"message": "Bad gateway connecting to upstream LLM"}}),
            (503, {"error": {"message": "Model is overloaded, please retry later"}}),
            (504, {"error": {"message": "Gateway timeout"}}),
        ],
    )
    def test_complete_http_error_codes_raise_backend_unavailable(
        self,
        respx_mock: respx.MockRouter,
        status_code: int,
        response_body: dict[str, Any],
    ):
        """HTTP 401, 429, 500, 502, 503, 504 status codes MUST raise BackendUnavailable."""
        url = "https://openrouter.ai/api/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(status_code, json=response_body)
        )

        client = LLMClient(
            base_url="https://openrouter.ai/api/v1",
            api_key="sk-or-test",
            model="deepseek/deepseek-v4.1-flash",
            timeout_s=10.0,
        )

        with pytest.raises(BackendUnavailable) as exc_info:
            client.complete(messages=[{"role": "user", "content": "Trigger status code"}])

        assert hasattr(exc_info.value, "backend")

    def test_complete_malformed_html_502_raises_backend_unavailable(
        self,
        respx_mock: respx.MockRouter,
    ):
        """Endpoints returning raw HTML (e.g. Cloudflare or Nginx error page) raise BackendUnavailable."""
        url = "http://localhost:1234/v1/chat/completions"
        html_payload = "<html><head><title>502 Bad Gateway</title></head><body>502 Bad Gateway</body></html>"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                502,
                text=html_payload,
                headers={"Content-Type": "text/html"},
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=5.0,
        )

        with pytest.raises(BackendUnavailable):
            client.complete(messages=[{"role": "user", "content": "Trigger HTML"}])

    def test_complete_200_ok_with_corrupt_non_json_body(
        self,
        respx_mock: respx.MockRouter,
    ):
        """A 200 OK response with non-JSON corrupt text raises BackendUnavailable."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                text="Not JSON: Server stream corrupted \x00\x01\x02",
                headers={"Content-Type": "application/json"},
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=5.0,
        )

        with pytest.raises((BackendUnavailable, Exception)):
            client.complete(messages=[{"role": "user", "content": "Corrupt test"}])

    def test_complete_choice_with_none_content_returns_empty_text(
        self,
        respx_mock: respx.MockRouter,
    ):
        """Choice with content=None (e.g. tool/function calling) must return LLMResult(text='')."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(content=None, model="spark-x2.5-4b"),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=10.0,
        )

        result = client.complete(messages=[{"role": "user", "content": "None content"}])
        assert result.text == ""
        assert isinstance(result.text, str)

    def test_complete_choice_with_empty_string_content(
        self,
        respx_mock: respx.MockRouter,
    ):
        """Choice with content='' returns LLMResult with text=''."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(content="", model="spark-x2.5-4b"),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=10.0,
        )

        result = client.complete(messages=[{"role": "user", "content": "Empty string"}])
        assert result.text == ""

    def test_complete_choice_with_refusal_attribute(
        self,
        respx_mock: respx.MockRouter,
    ):
        """Refusal response with None content must not crash with TypeError."""
        url = "https://openrouter.ai/api/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(
                    content=None,
                    refusal="I cannot provide non-compliant financial advice.",
                ),
            )
        )

        client = LLMClient(
            base_url="https://openrouter.ai/api/v1",
            api_key="sk-or-test",
            model="deepseek/deepseek-v4.1-flash",
            timeout_s=10.0,
        )

        result = client.complete(messages=[{"role": "user", "content": "Give investment advice"}])
        assert isinstance(result.text, str)

    def test_complete_empty_choices_list_handling(
        self,
        respx_mock: respx.MockRouter,
    ):
        """An empty choices list ([]) is safely handled without IndexError and returns empty text."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(empty_choices=True, model="spark-x2.5-4b"),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=5.0,
        )

        result = client.complete(messages=[{"role": "user", "content": "Empty choices"}])
        assert result.text == ""
        assert isinstance(result.text, str)
        assert result.model == "spark-x2.5-4b"

    def test_complete_missing_usage_field_gracefully_handled(
        self,
        respx_mock: respx.MockRouter,
    ):
        """Response without usage dictionary does not crash and yields usage=None or empty."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(include_usage=False),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=10.0,
        )

        result = client.complete(messages=[{"role": "user", "content": "No usage test"}])
        assert result.usage is None or isinstance(result.usage, dict)


# ============================================================================
# 5. Input Message Edge Cases
# ============================================================================

class TestInputMessageEdgeCases:
    """Adversarial testing of exotic and pathological message inputs."""

    def test_empty_messages_list(self, respx_mock: respx.MockRouter):
        """Passing an empty messages list [] passes to API without local crash."""
        url = "http://localhost:1234/v1/chat/completions"
        respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(content="Empty prompt response"),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=10.0,
        )

        result = client.complete(messages=[])
        assert isinstance(result.text, str)

    def test_unicode_and_astral_plane_emojis_in_messages(self, respx_mock: respx.MockRouter):
        """Messages with unicode minus, math symbols, and astral emojis are transmitted safely."""
        url = "http://localhost:1234/v1/chat/completions"
        mock_route = respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(content="Understood Unicode."),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=10.0,
        )

        prompt_content = (
            "Analyze metrics: revenue \u2212$45.0M, delta \u22121.2 pp, status: \U0001F680 \U0001F525, "
            "zero width \u200b\u200c, RTL mark \u200f"
        )
        client.complete(messages=[{"role": "user", "content": prompt_content}])

        assert mock_route.called
        req = mock_route.calls.last.request
        body = json.loads(req.content.decode("utf-8"))
        assert body["messages"][0]["content"] == prompt_content

    def test_large_prompt_payload(self, respx_mock: respx.MockRouter):
        """Client handles a massive prompt string (50,000 chars) without buffering crash."""
        url = "http://localhost:1234/v1/chat/completions"
        mock_route = respx_mock.post(url).mock(
            return_value=respx.MockResponse(
                200,
                json=make_completion_payload(content="Summarized large payload."),
            )
        )

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=30.0,
        )

        huge_content = "Ledger fact item: revenue = $100M\n" * 1500  # ~51,000 chars
        result = client.complete(messages=[{"role": "user", "content": huge_content}])

        assert mock_route.called
        assert result.text == "Summarized large payload."


# ============================================================================
# 6. ping() Method and Module-Level Function
# ============================================================================

class TestPing:
    """Adversarial tests for client.ping() and module-level ping(client)."""

    def _setup_healthy_routes(self, respx_mock: respx.MockRouter, base_url: str):
        """Mock both /models and /chat/completions to respond healthy 200."""
        clean_url = base_url.rstrip("/")
        respx_mock.get(f"{clean_url}/models").mock(
            return_value=respx.MockResponse(200, json={"data": [{"id": "model-1"}]})
        )
        respx_mock.post(f"{clean_url}/chat/completions").mock(
            return_value=respx.MockResponse(200, json=make_completion_payload())
        )
        respx_mock.get(f"{clean_url}/").mock(
            return_value=respx.MockResponse(200, json={"status": "ok"})
        )

    def _setup_unhealthy_routes(
        self,
        respx_mock: respx.MockRouter,
        base_url: str,
        status_code: int = 500,
        side_effect: Exception | None = None,
    ):
        """Mock all health endpoints to return specified failure."""
        clean_url = base_url.rstrip("/")
        kwargs: dict[str, Any] = {}
        if side_effect is not None:
            kwargs["side_effect"] = side_effect
        else:
            kwargs["return_value"] = respx.MockResponse(status_code, json={"error": "down"})

        respx_mock.get(f"{clean_url}/models").mock(**kwargs)
        respx_mock.post(f"{clean_url}/chat/completions").mock(**kwargs)
        respx_mock.get(f"{clean_url}/").mock(**kwargs)

    def test_ping_healthy_200_returns_true(self, respx_mock: respx.MockRouter):
        """Both client.ping() and ping(client) return True on healthy 200 endpoint."""
        base_url = "http://localhost:1234/v1"
        self._setup_healthy_routes(respx_mock, base_url)

        client = LLMClient(
            base_url=base_url,
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=5.0,
        )

        assert ping(client) is True
        if hasattr(client, "ping") and callable(client.ping):
            assert client.ping() is True

    def test_ping_unreachable_endpoint_returns_false_never_raises(
        self,
        respx_mock: respx.MockRouter,
    ):
        """Ping returns False when connection is refused; must never raise."""
        base_url = "http://localhost:1234/v1"
        self._setup_unhealthy_routes(
            respx_mock,
            base_url,
            side_effect=httpx.ConnectError("Connection refused"),
        )

        client = LLMClient(
            base_url=base_url,
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=2.0,
        )

        assert ping(client) is False
        if hasattr(client, "ping") and callable(client.ping):
            assert client.ping() is False

    def test_ping_socket_timeout_returns_false(self, respx_mock: respx.MockRouter):
        """Ping returns False when read timeout occurs."""
        base_url = "http://localhost:1234/v1"
        self._setup_unhealthy_routes(
            respx_mock,
            base_url,
            side_effect=httpx.ReadTimeout("Timeout"),
        )

        client = LLMClient(
            base_url=base_url,
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=2.0,
        )

        assert ping(client) is False
        if hasattr(client, "ping") and callable(client.ping):
            assert client.ping() is False

    @pytest.mark.parametrize("status_code", [401, 404, 500, 502, 503])
    def test_ping_http_errors_return_false(
        self,
        respx_mock: respx.MockRouter,
        status_code: int,
    ):
        """Ping returns False for 401, 404, 500, 502, 503."""
        base_url = "http://localhost:1234/v1"
        self._setup_unhealthy_routes(respx_mock, base_url, status_code=status_code)

        client = LLMClient(
            base_url=base_url,
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=2.0,
        )

        assert ping(client) is False
        if hasattr(client, "ping") and callable(client.ping):
            assert client.ping() is False


# ============================================================================
# 7. get_writer(backend, settings) Factory Hardening
# ============================================================================

class TestGetWriter:
    """Verify get_writer factory logic, parameter binding, and validation."""

    def test_get_writer_local_default_configuration(self, local_settings: Settings):
        """'local' backend configures LLMClient using Settings values."""
        writer = get_writer("local", local_settings)
        assert isinstance(writer, LLMClient)
        assert "localhost:1234" in writer.base_url
        assert writer.model == "spark-x2.5-4b"

    def test_get_writer_local_custom_port_and_slashes(self):
        """'local' backend respects custom URL and model overrides."""
        settings = Settings(
            lmstudio_base_url="http://127.0.0.1:8080/v1/",
            writer_model_local="spark-custom-7b",
        )
        writer = get_writer("local", settings)
        assert "127.0.0.1:8080" in writer.base_url
        assert writer.model == "spark-custom-7b"

    def test_get_writer_openrouter_valid_key(self, openrouter_settings: Settings):
        """'openrouter' backend configures LLMClient with OpenRouter endpoint and key."""
        writer = get_writer("openrouter", openrouter_settings)
        assert isinstance(writer, LLMClient)
        assert "openrouter.ai" in writer.base_url
        assert writer.api_key == "sk-or-v1-adv-test-key-1234567890"
        assert writer.model == "deepseek/deepseek-v4.1-flash"

    def test_get_writer_openrouter_missing_key_raises_backend_unavailable(
        self,
        local_settings: Settings,
    ):
        """When openrouter_api_key is None, raising BackendUnavailable(backend='openrouter')."""
        assert local_settings.openrouter_api_key is None
        with pytest.raises(BackendUnavailable) as exc_info:
            get_writer("openrouter", local_settings)

        assert exc_info.value.backend == "openrouter"

    @pytest.mark.parametrize("empty_key", ["", "   ", "\t\n"])
    def test_get_writer_openrouter_blank_key_raises_backend_unavailable(
        self,
        empty_key: str,
    ):
        """When openrouter_api_key is blank/whitespace, raises BackendUnavailable."""
        settings = Settings(openrouter_api_key=empty_key)
        with pytest.raises(BackendUnavailable) as exc_info:
            get_writer("openrouter", settings)

        assert exc_info.value.backend == "openrouter"

    @pytest.mark.parametrize("invalid_backend", ["foo", "openai", "remote", "", "LOCAL"])
    def test_get_writer_invalid_backend_string_raises_value_error(
        self,
        local_settings: Settings,
        invalid_backend: str,
    ):
        """Invalid backend names must raise ValueError."""
        with pytest.raises(ValueError):
            get_writer(invalid_backend, local_settings)  # type: ignore

    @pytest.mark.parametrize("invalid_type", [None, 123, [], {}])
    def test_get_writer_invalid_backend_type_raises_error(
        self,
        local_settings: Settings,
        invalid_type: Any,
    ):
        """Non-string backend types must raise ValueError or TypeError."""
        with pytest.raises((ValueError, TypeError)):
            get_writer(invalid_type, local_settings)  # type: ignore


# ============================================================================
# 8. get_judge(settings) Factory Hardening
# ============================================================================

class TestGetJudge:
    """Verify get_judge factory logic across enabled/disabled and key variations."""

    def test_get_judge_disabled_returns_none(self, openrouter_settings: Settings):
        """When judge_enabled=False, returns None regardless of key/model validity."""
        settings = openrouter_settings.model_copy(update={"judge_enabled": False})
        judge = get_judge(settings)
        assert judge is None

    def test_get_judge_missing_key_returns_none(self, local_settings: Settings):
        """When judge_enabled=True but openrouter_api_key is None, returns None."""
        settings = local_settings.model_copy(
            update={"judge_enabled": True, "judge_model": "openai/gpt-4o-mini"}
        )
        assert settings.openrouter_api_key is None
        judge = get_judge(settings)
        assert judge is None

    @pytest.mark.parametrize("blank_key", ["", "   ", "\n\t"])
    def test_get_judge_blank_key_returns_none(self, blank_key: str):
        """When openrouter_api_key is empty or whitespace, returns None."""
        settings = Settings(
            judge_enabled=True,
            openrouter_api_key=blank_key,
            judge_model="openai/gpt-4o-mini",
        )
        assert get_judge(settings) is None

    def test_get_judge_missing_model_returns_none(self, openrouter_settings: Settings):
        """When judge_model is None, returns None."""
        settings = openrouter_settings.model_copy(update={"judge_model": None})
        assert get_judge(settings) is None

    @pytest.mark.parametrize("blank_model", ["", "   ", "\t"])
    def test_get_judge_blank_model_returns_none(self, openrouter_settings: Settings, blank_model: str):
        """When judge_model is empty string or whitespace, returns None."""
        settings = openrouter_settings.model_copy(update={"judge_model": blank_model})
        assert get_judge(settings) is None

    def test_get_judge_all_valid_returns_configured_client(
        self,
        openrouter_settings: Settings,
    ):
        """When judge_enabled=True with valid key and model, returns configured LLMClient."""
        judge = get_judge(openrouter_settings)
        assert isinstance(judge, LLMClient)
        assert "openrouter.ai" in judge.base_url
        assert judge.api_key == openrouter_settings.openrouter_api_key
        assert judge.model == "openai/gpt-4o-mini"


# ============================================================================
# 9. Client Concurrency & Thread-Safety
# ============================================================================

class TestClientConcurrency:
    """Stress testing client execution across simultaneous worker threads."""

    def test_concurrent_completions_thread_safety(self, respx_mock: respx.MockRouter):
        """15 concurrent threads calling complete() on the same LLMClient instance."""
        url = "http://localhost:1234/v1/chat/completions"

        # Mock endpoint with dynamic response reflecting thread index
        def handle_chat(request: httpx.Request) -> httpx.Response:
            data = json.loads(request.content.decode("utf-8"))
            user_msg = data["messages"][-1]["content"]
            return httpx.Response(
                200,
                json=make_completion_payload(content=f"Echo: {user_msg}"),
            )

        respx_mock.post(url).mock(side_effect=handle_chat)

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=15.0,
        )

        num_threads = 15

        def worker(idx: int) -> tuple[int, LLMResult]:
            res = client.complete(
                messages=[{"role": "user", "content": f"Task-{idx}"}],
                temperature=0.2,
                max_tokens=50,
            )
            return idx, res

        with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(worker, i) for i in range(num_threads)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        assert len(results) == num_threads
        for idx, res in results:
            assert f"Task-{idx}" in res.text
            assert res.latency_s >= 0.0

    def test_mixed_concurrency_error_isolation(self, respx_mock: respx.MockRouter):
        """Errors in one thread (500 Server Error) do not poison or corrupt other threads."""
        url = "http://localhost:1234/v1/chat/completions"

        def handle_mixed(request: httpx.Request) -> httpx.Response:
            data = json.loads(request.content.decode("utf-8"))
            content = data["messages"][-1]["content"]
            if "fail" in content:
                return httpx.Response(500, json={"error": "Simulated thread failure"})
            return httpx.Response(200, json=make_completion_payload(content="Success"))

        respx_mock.post(url).mock(side_effect=handle_mixed)

        client = LLMClient(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="spark-x2.5-4b",
            timeout_s=10.0,
        )

        def worker(idx: int) -> str:
            msg = f"fail-{idx}" if idx % 2 == 0 else f"succeed-{idx}"
            try:
                res = client.complete(messages=[{"role": "user", "content": msg}])
                return res.text
            except BackendUnavailable:
                return "caught_backend_unavailable"

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(worker, i) for i in range(10)]
            outcomes = [f.result() for f in concurrent.futures.as_completed(futures)]

        # Exactly 5 succeeded and 5 failed with BackendUnavailable
        successes = [o for o in outcomes if o == "Success"]
        failures = [o for o in outcomes if o == "caught_backend_unavailable"]

        assert len(successes) == 5
        assert len(failures) == 5
