from pathlib import Path
from fin_analyzer.config import Settings, get_settings


def test_settings_defaults():
    settings = Settings()
    assert settings.sec_user_agent == "FinancialAIAnalyzer user@example.com"
    assert settings.cache_db == Path("data/cache.sqlite")
    assert settings.lmstudio_base_url == "http://localhost:1234/v1"
    assert settings.writer_model_local == "spark-x2.5-4b"
    assert settings.openrouter_api_key is None
    assert settings.writer_model_api == "deepseek/deepseek-v4.1-flash"
    assert settings.judge_model is None
    assert settings.judge_enabled is True


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "CustomAgent custom@domain.com")
    monkeypatch.setenv("CACHE_DB", "/tmp/custom_cache.sqlite")
    monkeypatch.setenv("LMSTUDIO_BASE_URL", "http://127.0.0.1:8000/v1")
    monkeypatch.setenv("WRITER_MODEL_LOCAL", "custom-model")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test12345")
    monkeypatch.setenv("WRITER_MODEL_API", "custom-api-model")
    monkeypatch.setenv("JUDGE_MODEL", "judge-model-v1")
    monkeypatch.setenv("JUDGE_ENABLED", "false")

    settings = Settings()
    assert settings.sec_user_agent == "CustomAgent custom@domain.com"
    assert settings.cache_db == Path("/tmp/custom_cache.sqlite")
    assert settings.lmstudio_base_url == "http://127.0.0.1:8000/v1"
    assert settings.writer_model_local == "custom-model"
    assert settings.openrouter_api_key == "sk-or-test12345"
    assert settings.writer_model_api == "custom-api-model"
    assert settings.judge_model == "judge-model-v1"
    assert settings.judge_enabled is False


def test_get_settings_cached():
    get_settings.cache_clear()
    s1 = get_settings()
    s2 = get_settings()
    assert s1 is s2
