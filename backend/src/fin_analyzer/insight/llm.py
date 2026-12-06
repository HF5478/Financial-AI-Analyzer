"""OpenAI-compatible LLM Gateway for Financial AI Analyzer.

Per Section 5.2 of Financial AI Analyzer Design Document:
- Multi-backend gateway: LM Studio (local) and OpenRouter (hosted API).
- Unified client with timeout, latency measurement, error wrapping, and JSON mode.
- Health probe (ping) for backend reachability.
- Factory functions: get_writer and get_judge.
- CLI smoke test entrypoint.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import sys
import time
from typing import Any, Literal

import httpx
import openai
from fin_analyzer.config import Settings


class BackendUnavailable(Exception):
    """Raised when an LLM backend is unreachable, misconfigured, or returns an error."""

    def __init__(self, backend: str, message: str = "") -> None:
        self.backend: str = backend
        self.message: str = message
        full_msg = f"{backend}: {message}" if message else backend
        super().__init__(full_msg)


@dataclass(frozen=True)
class LLMResult:
    """Result of an LLM completion."""

    text: str
    model: str
    latency_s: float
    usage: dict[str, Any] | None = None


@dataclass(frozen=True)
class ToolCall:
    """One tool call requested by the model (arguments kept as the raw JSON string)."""

    id: str
    name: str
    arguments: str
    # Provider-specific fields to echo back unchanged on the next turn
    # (e.g. Gemini's extra_content.google.thought_signature, required for multi-step tool use).
    extra: dict[str, Any] | None = None


@dataclass(frozen=True)
class ToolTurn:
    """One completion that may contain text and/or tool calls."""

    text: str
    tool_calls: list[ToolCall]
    model: str
    latency_s: float


class LLMClient:
    """Unified client for OpenAI-compatible LLM backends (LM Studio, OpenRouter)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float = 30.0,
        backend_name: str = "llm",
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url: str = base_url
        self.api_key: str = api_key
        self.model: str = model
        self.timeout_s: float = timeout_s
        self.backend_name: str = backend_name
        self._http_client: httpx.Client = http_client or httpx.Client()
        self.client: openai.OpenAI = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_s,
            http_client=self._http_client,
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        json_mode: bool = False,
    ) -> LLMResult:
        """Call the LLM backend to complete the given chat messages."""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        self._provider_tweaks(kwargs)

        start_time = time.perf_counter()
        try:
            response = self.client.chat.completions.create(**kwargs)
        except openai.BadRequestError as err:
            # Fallback if local backend (LM Studio) rejects json_object response_format
            if json_mode and "response_format" in kwargs:
                kwargs.pop("response_format", None)
                try:
                    response = self.client.chat.completions.create(**kwargs)
                except (openai.OpenAIError, httpx.HTTPError, ConnectionError, TimeoutError) as inner_err:
                    raise BackendUnavailable(backend=self.backend_name, message=str(inner_err)) from inner_err
            else:
                raise BackendUnavailable(backend=self.backend_name, message=str(err)) from err
        except (openai.OpenAIError, httpx.HTTPError, ConnectionError, TimeoutError) as err:
            raise BackendUnavailable(backend=self.backend_name, message=str(err)) from err

        latency_s = time.perf_counter() - start_time

        text = ""
        if response.choices and len(response.choices) > 0:
            content = response.choices[0].message.content
            text = content if content is not None else ""

        model_returned = getattr(response, "model", None) or self.model

        usage_dict: dict[str, Any] | None = None
        usage_obj = getattr(response, "usage", None)
        if usage_obj is not None:
            if hasattr(usage_obj, "model_dump"):
                usage_dict = usage_obj.model_dump()
            elif isinstance(usage_obj, dict):
                usage_dict = usage_obj
            else:
                try:
                    usage_dict = dict(usage_obj)
                except Exception:
                    usage_dict = None

        return LLMResult(
            text=text,
            model=model_returned,
            latency_s=latency_s,
            usage=usage_dict,
        )

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> ToolTurn:
        """One OpenAI-style tool-calling turn. Returns text and/or requested tool calls."""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "tools": tools,
            "tool_choice": "auto",
        }
        self._provider_tweaks(kwargs)
        start_time = time.perf_counter()
        try:
            response = self.client.chat.completions.create(**kwargs)
        except (openai.OpenAIError, httpx.HTTPError, ConnectionError, TimeoutError) as err:
            raise BackendUnavailable(backend=self.backend_name, message=str(err)) from err
        latency_s = time.perf_counter() - start_time

        text = ""
        calls: list[ToolCall] = []
        if response.choices:
            msg = response.choices[0].message
            text = msg.content or ""
            for tc in getattr(msg, "tool_calls", None) or []:
                extra = getattr(tc, "model_extra", None)
                calls.append(
                    ToolCall(
                        id=str(getattr(tc, "id", "") or ""),
                        name=str(tc.function.name),
                        arguments=str(tc.function.arguments or "{}"),
                        extra=dict(extra) if isinstance(extra, dict) and extra else None,
                    )
                )
        model_returned = getattr(response, "model", None) or self.model
        return ToolTurn(text=text, tool_calls=calls, model=model_returned, latency_s=latency_s)

    def _provider_tweaks(self, kwargs: dict[str, Any]) -> None:
        """Gemini counts hidden reasoning tokens in max_tokens: keep reasoning low and leave room."""
        if self.backend_name == "gemini":
            kwargs["reasoning_effort"] = "low"
            kwargs["max_tokens"] = max(int(kwargs.get("max_tokens") or 0), 8192)
        elif self.backend_name == "openrouter":
            # Hosted reasoning models spend hidden tokens against max_tokens and can return an
            # empty answer when the budget runs out: keep reasoning short and leave headroom.
            extra = dict(kwargs.get("extra_body") or {})
            extra.setdefault("reasoning", {"effort": "low"})
            kwargs["extra_body"] = extra
            kwargs["max_tokens"] = max(int(kwargs.get("max_tokens") or 0), 8192)

    def ping(self, timeout_s: float = 5.0) -> bool:
        """Probe whether the backend is reachable."""
        # 1. Attempt lightweight models.list
        try:
            self.client.models.list(timeout=timeout_s)
            return True
        except Exception:
            pass

        # 2. Fallback to minimal chat completion if /models is not supported or not routed
        try:
            self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=1,
                timeout=timeout_s,
            )
            return True
        except Exception:
            return False

    def close(self) -> None:
        """Close the underlying HTTP client."""
        try:
            self._http_client.close()
        except Exception:
            pass
        try:
            self.client.close()
        except Exception:
            pass

    def __enter__(self) -> LLMClient:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def ping(client: LLMClient) -> bool:
    """Probe whether the LLM backend is reachable."""
    return client.ping()


def _has(value: str | None) -> bool:
    return bool(value and value.strip())


def get_writer(
    backend: Literal["local", "openrouter", "gemini"],
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> LLMClient:
    """Get the LLMClient configured as the report writer for the specified backend."""
    if backend == "local":
        return LLMClient(
            base_url=settings.lmstudio_base_url,
            api_key="lm-studio",
            model=settings.writer_model_local,
            timeout_s=60.0,
            backend_name="local",
            http_client=http_client,
        )
    elif backend == "openrouter":
        if not settings.openrouter_api_key or not settings.openrouter_api_key.strip():
            raise BackendUnavailable(
                backend="openrouter",
                message="OpenRouter API key not configured",
            )
        return LLMClient(
            base_url="https://openrouter.ai/api/v1",
            api_key=settings.openrouter_api_key,
            model=settings.writer_model_api,
            timeout_s=60.0,
            backend_name="openrouter",
            http_client=http_client,
        )
    elif backend == "gemini":
        if not _has(settings.gemini_api_key):
            raise BackendUnavailable(backend="gemini", message="Gemini API key not configured")
        return LLMClient(
            base_url=settings.gemini_base_url,
            api_key=settings.gemini_api_key or "",
            model=settings.writer_model_gemini,
            timeout_s=120.0,
            backend_name="gemini",
            http_client=http_client,
        )
    else:
        raise ValueError(f"Unknown backend: {backend!r}. Expected 'local', 'openrouter' or 'gemini'.")


def get_judge(
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> LLMClient | None:
    """Get the LLMClient configured as the judge, or None if disabled/unconfigured."""
    if not settings.judge_enabled:
        return None
    if not _has(settings.judge_model):
        return None
    if settings.judge_backend == "gemini":
        if not _has(settings.gemini_api_key):
            return None
        return LLMClient(
            base_url=settings.gemini_base_url,
            api_key=settings.gemini_api_key or "",
            model=settings.judge_model or "",
            timeout_s=120.0,
            backend_name="gemini",
            http_client=http_client,
        )
    if not _has(settings.openrouter_api_key):
        return None

    return LLMClient(
        base_url="https://openrouter.ai/api/v1",
        api_key=settings.openrouter_api_key or "",
        model=settings.judge_model or "",
        timeout_s=60.0,
        backend_name="openrouter",
        http_client=http_client,
    )


def smoke_test() -> None:
    """CLI smoke test entrypoint for LM Studio and OpenRouter backends."""
    from fin_analyzer.config import get_settings

    settings = get_settings()
    print("=== Financial AI Analyzer LLM Gateway Smoke Test ===")

    # 1. Local backend
    print(f"\n[1/2] Probing local backend ({settings.lmstudio_base_url}, model={settings.writer_model_local})...")
    try:
        local_writer = get_writer("local", settings)
        reachable = local_writer.ping()
        print(f"Ping reachable: {reachable}")
        if reachable:
            res = local_writer.complete(
                messages=[{"role": "user", "content": "Respond with the single word 'OK'."}],
                max_tokens=10,
            )
            print(f"Completion success: {res.text.strip()} (latency: {res.latency_s:.2f}s, model: {res.model})")
        else:
            print("Local backend is not reachable via ping.")
    except Exception as exc:
        print(f"Local backend error: {exc}")

    # 2. OpenRouter backend
    print(f"\n[2/2] Probing OpenRouter backend (model={settings.writer_model_api})...")
    if not settings.openrouter_api_key:
        print("OpenRouter backend: skipped (no OPENROUTER_API_KEY configured).")
    else:
        try:
            api_writer = get_writer("openrouter", settings)
            reachable = api_writer.ping()
            print(f"Ping reachable: {reachable}")
            if reachable:
                res = api_writer.complete(
                    messages=[{"role": "user", "content": "Respond with the single word 'OK'."}],
                    max_tokens=10,
                )
                print(f"Completion success: {res.text.strip()} (latency: {res.latency_s:.2f}s, model: {res.model})")
            else:
                print("OpenRouter backend is not reachable via ping.")
        except Exception as exc:
            print(f"OpenRouter backend error: {exc}")

    # 3. Judge status
    print("\n--- Judge configuration ---")
    judge = get_judge(settings)
    if judge is None:
        print("Judge is disabled or not configured.")
    else:
        print(f"Judge configured with model: {judge.model}")


if __name__ == "__main__":
    if "--smoke" in sys.argv:
        smoke_test()
    else:
        print("Usage: python -m fin_analyzer.insight.llm --smoke")
