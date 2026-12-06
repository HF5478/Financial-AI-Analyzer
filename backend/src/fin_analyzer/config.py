from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    sec_user_agent: str = "FinancialAIAnalyzer user@example.com"
    cache_db: Path = Path("data/cache.sqlite")
    lmstudio_base_url: str = "http://localhost:1234/v1"
    writer_model_local: str = "spark-x2.5-4b"
    openrouter_api_key: str | None = None
    writer_model_api: str = "deepseek/deepseek-v4.1-flash"
    gemini_api_key: str | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    writer_model_gemini: str = "gemini-3.5-flash"
    judge_backend: Literal["openrouter", "gemini"] = "openrouter"
    judge_model: str | None = None
    judge_enabled: bool = True
    agent_model: str = "deepseek/deepseek-v4.1-flash-1017"
    tavily_api_key: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
