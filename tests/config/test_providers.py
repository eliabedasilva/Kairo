from pathlib import Path

import pytest

import kairo.config.providers as pmod
from kairo.config.providers import DEFAULT_MAX_TOKENS, build_model
from kairo.config.settings import Settings, save_settings


def test_build_model_unknown_provider(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(pmod, "load_settings", lambda: Settings())
    with pytest.raises(ValueError):
        build_model("invalido")


def test_build_model_openrouter_requires_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(pmod, "load_settings", lambda: Settings(openrouter_api_key=None))
    with pytest.raises(ValueError):
        build_model("openrouter")


def test_build_model_groq_requires_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(pmod, "load_settings", lambda: Settings(groq_api_key=None))
    with pytest.raises(ValueError):
        build_model("groq")


def test_build_model_google_requires_key(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(pmod, "load_settings", lambda: Settings(google_api_key=None))
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        build_model("google")


def test_build_model_google_uses_model_and_budget():
    model = build_model(
        "google",
        settings=Settings(
            google_api_key="test-key",
            google_model="gemini-test-model",
        ),
    )
    assert model.id == "gemini-test-model"
    assert model.api_key == "test-key"
    assert model.max_output_tokens == DEFAULT_MAX_TOKENS
    assert model.temperature == 0.2


def test_build_model_openrouter_uses_large_budget_and_low_reasoning():
    model = build_model(
        "openrouter",
        settings=Settings(
            openrouter_api_key="test-key",
            openrouter_model="test/model:free",
        ),
    )
    assert DEFAULT_MAX_TOKENS == 16384
    assert model.id == "test/model:free"
    assert model.max_tokens == DEFAULT_MAX_TOKENS
    assert model.reasoning_effort == "low"


def test_build_model_ollama_uses_env_model(tmp_path: Path, monkeypatch):
    import kairo.config.settings as smod

    monkeypatch.setattr(smod, "DEFAULT_SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setenv("KAIRO_OLLAMA_MODEL", "custom:1b")
    model = build_model("ollama")
    assert model.id == "custom:1b"


def test_build_model_uses_settings_json_when_args_omitted(tmp_path: Path, monkeypatch):
    import kairo.config.settings as smod

    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(smod, "DEFAULT_SETTINGS_PATH", settings_path)
    save_settings(
        Settings(llm_provider="ollama", ollama_model="from-settings:7b"),
        path=settings_path,
    )
    model = build_model()
    assert model.id == "from-settings:7b"
