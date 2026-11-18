from pathlib import Path

from kairo.config.settings import (
    DEFAULT_LANGUAGE,
    DEFAULT_LLM_PROVIDER,
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_TRANSCRIBE_PROVIDER,
    DEFAULT_WHISPER_MODEL,
    Settings,
    load_settings,
    save_settings,
)


def test_load_settings_defaults_when_file_missing(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("KAIRO_TRANSCRIBE_PROVIDER", raising=False)
    monkeypatch.delenv("KAIRO_WHISPER_MODEL", raising=False)
    monkeypatch.delenv("KAIRO_LANGUAGE", raising=False)
    monkeypatch.delenv("KAIRO_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("KAIRO_OPENROUTER_MODEL", raising=False)
    cfg = load_settings(tmp_path / "missing.json")
    assert cfg.transcribe_provider == DEFAULT_TRANSCRIBE_PROVIDER
    assert cfg.whisper_model == DEFAULT_WHISPER_MODEL
    assert cfg.language == "en"
    assert cfg.language == DEFAULT_LANGUAGE
    assert cfg.llm_provider == "openrouter"
    assert cfg.llm_provider == DEFAULT_LLM_PROVIDER
    assert cfg.openrouter_model == "baidu/ernie-5.5-flash-preview:free"
    assert cfg.openrouter_model == DEFAULT_OPENROUTER_MODEL


def test_save_and_load_settings_precedence_over_env(tmp_path: Path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setenv("KAIRO_WHISPER_MODEL", "small")
    monkeypatch.setenv("GROQ_API_KEY", "env-key")

    saved = save_settings(
        Settings(
            transcribe_provider="groq",
            whisper_model="large-v3",
            groq_api_key="json-key",
        ),
        path=settings_file,
    )
    assert saved.transcribe_provider == "groq"

    loaded = load_settings(settings_file)
    assert loaded.transcribe_provider == "groq"
    assert loaded.whisper_model == "large-v3"
    assert loaded.groq_api_key == "json-key"
