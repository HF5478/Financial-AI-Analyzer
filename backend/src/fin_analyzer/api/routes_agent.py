"""AI analyst chat API (tool-calling agent over the existing analytics).

- POST /api/agent/chat    request/response per the AI Analyst spec; 503 llm_unavailable without a backend.
- GET  /api/agent/status  whether the agent can run, its model, and whether web search is configured.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from fin_analyzer.config import Settings, get_settings
from fin_analyzer.insight.llm import BackendUnavailable, LLMClient

router = APIRouter(prefix="/api/agent", tags=["agent"])

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MAX_MESSAGES_IN = 40
MAX_CONTENT_CHARS = 4000


class AgentMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_CONTENT_CHARS)


class WorkspaceItem(BaseModel):
    id: str
    type: str
    title: str


class AgentChatRequest(BaseModel):
    messages: list[AgentMessage] = Field(min_length=1, max_length=MAX_MESSAGES_IN)
    workspace: list[WorkspaceItem] = Field(default_factory=list)


class AgentStatusResponse(BaseModel):
    available: bool
    model: str | None
    web_search: bool


def _has_key(value: str | None) -> bool:
    return bool(value and value.strip())


def get_agent_client(settings: Settings) -> LLMClient | None:
    """The tool-calling LLM client, or None when no backend is configured.

    OpenRouter (AGENT_MODEL) is used when its key is set; otherwise Gemini (WRITER_MODEL_GEMINI).
    """
    if not _has_key(settings.openrouter_api_key):
        if _has_key(settings.gemini_api_key):
            return LLMClient(
                base_url=settings.gemini_base_url,
                api_key=settings.gemini_api_key or "",
                model=settings.writer_model_gemini,
                timeout_s=120.0,
                backend_name="gemini",
            )
        return None
    return LLMClient(
        base_url=OPENROUTER_BASE_URL,
        api_key=settings.openrouter_api_key or "",
        model=settings.agent_model,
        timeout_s=90.0,
        backend_name="openrouter",
    )


def _web_search_enabled(settings: Settings) -> bool:
    return _has_key(settings.tavily_api_key) or _has_key(settings.openrouter_api_key)


def _unavailable(message: str) -> JSONResponse:
    return JSONResponse(status_code=503, content={"error": "llm_unavailable", "message": message})


@router.get("/status", response_model=AgentStatusResponse)
def agent_status(settings: Settings = Depends(get_settings)) -> AgentStatusResponse:
    cfg = settings
    client = get_agent_client(cfg)
    return AgentStatusResponse(
        available=client is not None,
        model=client.model if client is not None else None,
        web_search=_web_search_enabled(cfg),
    )


@router.post("/chat")
def agent_chat(body: AgentChatRequest, settings: Settings = Depends(get_settings)) -> Any:
    """Answer the latest user message with tool calls; returns reply, views, citations and guard."""
    cfg = settings
    if body.messages[-1].role != "user":
        return JSONResponse(status_code=422, content={"error": "invalid_request",
                                                      "message": "The last message must be from the user."})
    client = get_agent_client(cfg)
    if client is None:
        return _unavailable("AI analyst is offline. Add OPENROUTER_API_KEY to backend/.env.")
    from fin_analyzer.agent.loop import run_agent  # lazy: the agent package imports api helpers

    try:
        return run_agent(
            messages=[m.model_dump() for m in body.messages],
            workspace=[w.model_dump() for w in body.workspace],
            client=client,
            settings=cfg,
        )
    except BackendUnavailable as err:
        return _unavailable(f"Backend '{err.backend}' unavailable: {err}")
    finally:
        client.close()
