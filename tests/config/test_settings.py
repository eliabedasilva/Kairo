import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from kairo.config.settings import (
    DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT,
    DEFAULT_GOOGLE_MODEL,
    DEFAULT_LANGUAGE,
    DEFAULT_LLM_PROVIDER,
    DEFAULT_MAX_VIDEO_SECONDS,
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_RENDER_CANDIDATE_COUNT,
    DEFAULT_RENDER_PREVIEW_SIZE,
    DEFAULT_TRANSCRIBE_PROVIDER,
    DEFAULT_WHISPER_MODEL,
    Settings,
    key_sources,
    load_settings,
    public_settings,
    save_settings,
    update_settings,
)


def test_project_root_points_at_the_repository_root():
    from kairo.config.settings import DEFAULT_SETTINGS_PATH, PROJECT_ROOT

    # Regression: after the src/kairo refactor the module moved one level deeper.
    assert (PROJECT_ROOT / "pyproject.toml").is_file()
    assert (PROJECT_ROOT / "specs").is_dir()
    assert DEFAULT_SETTINGS_PATH == PROJECT_ROOT / "data" / "settings.json"


def test_load_settings_defaults_when_file_missing(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("KAIRO_TRANSCRIBE_PROVIDER", raising=False)
    monkeypatch.delenv("KAIRO_WHISPER_MODEL", raising=False)
    monkeypatch.delenv("KAIRO_LANGUAGE", raising=False)
    monkeypatch.delenv("KAIRO_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("KAIRO_OPENROUTER_MODEL", raising=False)
    monkeypatch.delenv("KAIRO_GOOGLE_MODEL", raising=False)
    monkeypatch.delenv("KAIRO_RENDER_CANDIDATE_COUNT", raising=False)
    monkeypatch.delenv("KAIRO_RENDER_PREVIEW_SIZE", raising=False)
    monkeypatch.delenv("KAIRO_MAX_VIDEO_SECONDS", raising=False)
    monkeypatch.delenv("KAIRO_AUTONOMOUS_TOOL_CALL_LIMIT", raising=False)
    cfg = load_settings(tmp_path / "missing.json")
    assert cfg.transcribe_provider == DEFAULT_TRANSCRIBE_PROVIDER
    assert cfg.whisper_model == DEFAULT_WHISPER_MODEL
    assert cfg.language == "en"
    assert cfg.language == DEFAULT_LANGUAGE
    assert cfg.llm_provider == "openrouter"
    assert cfg.llm_provider == DEFAULT_LLM_PROVIDER
    assert cfg.openrouter_model == "baidu/ernie-5.5-flash-preview:free"
    assert cfg.openrouter_model == DEFAULT_OPENROUTER_MODEL
    assert cfg.google_model == DEFAULT_GOOGLE_MODEL == "gemini-3.5-flash-lite"
    assert cfg.render_candidate_count == DEFAULT_RENDER_CANDIDATE_COUNT == 5
    assert cfg.render_preview_size == DEFAULT_RENDER_PREVIEW_SIZE == 540
    assert cfg.max_video_seconds == DEFAULT_MAX_VIDEO_SECONDS == 600
    assert cfg.autonomous_tool_call_limit == DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT == 4


def test_autonomous_tool_call_limit_follows_env_and_file_precedence(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("KAIRO_AUTONOMOUS_TOOL_CALL_LIMIT", "6")
    assert load_settings(tmp_path / "missing.json").autonomous_tool_call_limit == 6

    settings_file = tmp_path / "settings.json"
    save_settings(Settings(autonomous_tool_call_limit=3), path=settings_file)
    assert load_settings(settings_file).autonomous_tool_call_limit == 3


def test_max_video_seconds_follows_env_and_file_precedence(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("KAIRO_MAX_VIDEO_SECONDS", "90")
    assert load_settings(tmp_path / "missing.json").max_video_seconds == 90

    settings_file = tmp_path / "settings.json"
    save_settings(Settings(max_video_seconds=60), path=settings_file)
    assert load_settings(settings_file).max_video_seconds == 60


def test_google_settings_follow_env_and_file_precedence(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KAIRO_GOOGLE_MODEL", "gemini-from-env")
    assert load_settings(tmp_path / "missing.json").google_model == "gemini-from-env"

    settings_file = tmp_path / "settings.json"
    save_settings(Settings(google_model="gemini-from-file"), path=settings_file)
    assert load_settings(settings_file).google_model == "gemini-from-file"


def test_render_settings_follow_env_and_file_precedence(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KAIRO_RENDER_CANDIDATE_COUNT", "3")
    monkeypatch.setenv("KAIRO_RENDER_PREVIEW_SIZE", "480")

    from_env = load_settings(tmp_path / "missing.json")
    assert from_env.render_candidate_count == 3
    assert from_env.render_preview_size == 480

    settings_file = tmp_path / "settings.json"
    save_settings(
        Settings(render_candidate_count=10, render_preview_size=720), path=settings_file
    )
    from_file = load_settings(settings_file)
    assert from_file.render_candidate_count == 10
    assert from_file.render_preview_size == 720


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


def _values(**overrides):
    base = {
        "transcribe_provider": "local",
        "whisper_model": "medium",
        "groq_whisper_model": "whisper-large-v3-turbo",
        "language": "en",
        "render_candidate_count": 5,
        "render_preview_size": 540,
        "max_video_seconds": 300,
        "autonomous_tool_call_limit": 4,
        "llm_provider": "openrouter",
        "ollama_model": "gpt-oss:120b-cloud",
        "openrouter_model": "baidu/ernie-5.5-flash-preview:free",
        "groq_model": "openai/gpt-oss-120b",
        "google_model": "gemini-3.5-flash-lite",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("transcribe_provider", "whisper"),
        ("llm_provider", "openai"),
        ("render_candidate_count", 0),
        ("render_candidate_count", 11),
        ("render_preview_size", 0),
        ("render_preview_size", 2000),
        ("max_video_seconds", 0),
        ("max_video_seconds", 601),
        ("autonomous_tool_call_limit", 0),
        ("autonomous_tool_call_limit", 11),
        ("whisper_model", ""),
        ("google_model", ""),
    ],
)
def test_settings_reject_invalid_values(field, value):
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_public_settings_never_includes_secrets():
    settings = Settings(
        openrouter_api_key="or-secret",
        groq_api_key="groq-secret",
        google_api_key="google-secret",
    )
    public = public_settings(settings)
    assert "llm_provider" in public
    assert "openrouter_api_key" not in public
    assert "groq_api_key" not in public
    assert "google_api_key" not in public
    assert public["google_model"] == "gemini-3.5-flash-lite"


def test_key_sources_reports_settings_env_and_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "env-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "google-env-key")
    path = tmp_path / "settings.json"
    update_settings(_values(), secrets={"openrouter_api_key": "saved-key"}, path=path)

    sources = key_sources(path)
    assert sources["openrouter_api_key"] == "settings"
    assert sources["groq_api_key"] == "env"
    assert sources["google_api_key"] == "env"


def test_update_settings_keeps_empty_secret_and_clears_on_request(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    path = tmp_path / "settings.json"

    update_settings(_values(), secrets={"openrouter_api_key": "saved-key"}, path=path)
    update_settings(_values(llm_provider="ollama"), path=path)

    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["openrouter_api_key"] == "saved-key"
    assert stored["llm_provider"] == "ollama"

    update_settings(_values(), clear_keys=["openrouter_api_key"], path=path)
    assert "openrouter_api_key" not in json.loads(path.read_text(encoding="utf-8"))


def test_update_settings_does_not_copy_env_secret_into_file(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "env-secret")
    path = tmp_path / "settings.json"

    update_settings(_values(render_candidate_count=3), path=path)

    stored = json.loads(path.read_text(encoding="utf-8"))
    assert "openrouter_api_key" not in stored
    assert load_settings(path).openrouter_api_key == "env-secret"
    assert key_sources(path)["openrouter_api_key"] == "env"


def test_update_settings_rejects_unknown_or_non_secret_fields(tmp_path):
    path = tmp_path / "settings.json"
    with pytest.raises(ValueError):
        update_settings(_values(), secrets={"not_a_setting": "x"}, path=path)
    with pytest.raises(ValueError):
        update_settings(_values(), clear_keys=["llm_provider"], path=path)
    with pytest.raises(ValueError):
        update_settings({"not_a_setting": 1}, path=path)
