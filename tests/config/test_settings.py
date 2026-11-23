from pathlib import Path

from kairo.config.settings import (
    DEFAULT_LANGUAGE,
    DEFAULT_LLM_PROVIDER,
    DEFAULT_MAX_VIDEO_SECONDS,
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_RENDER_CANDIDATE_COUNT,
    DEFAULT_RENDER_PREVIEW_SIZE,
    DEFAULT_TRANSCRIBE_PROVIDER,
    DEFAULT_WHISPER_MODEL,
    Settings,
    load_settings,
    save_settings,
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
    monkeypatch.delenv("KAIRO_RENDER_CANDIDATE_COUNT", raising=False)
    monkeypatch.delenv("KAIRO_RENDER_PREVIEW_SIZE", raising=False)
    monkeypatch.delenv("KAIRO_MAX_VIDEO_SECONDS", raising=False)
    cfg = load_settings(tmp_path / "missing.json")
    assert cfg.transcribe_provider == DEFAULT_TRANSCRIBE_PROVIDER
    assert cfg.whisper_model == DEFAULT_WHISPER_MODEL
    assert cfg.language == "en"
    assert cfg.language == DEFAULT_LANGUAGE
    assert cfg.llm_provider == "openrouter"
    assert cfg.llm_provider == DEFAULT_LLM_PROVIDER
    assert cfg.openrouter_model == "baidu/ernie-5.5-flash-preview:free"
    assert cfg.openrouter_model == DEFAULT_OPENROUTER_MODEL
    assert cfg.render_candidate_count == DEFAULT_RENDER_CANDIDATE_COUNT == 5
    assert cfg.render_preview_size == DEFAULT_RENDER_PREVIEW_SIZE == 540
    assert cfg.max_video_seconds == DEFAULT_MAX_VIDEO_SECONDS == 300


def test_max_video_seconds_follows_env_and_file_precedence(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("KAIRO_MAX_VIDEO_SECONDS", "90")
    assert load_settings(tmp_path / "missing.json").max_video_seconds == 90

    settings_file = tmp_path / "settings.json"
    save_settings(Settings(max_video_seconds=60), path=settings_file)
    assert load_settings(settings_file).max_video_seconds == 60


def test_render_settings_follow_env_and_file_precedence(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KAIRO_RENDER_CANDIDATE_COUNT", "3")
    monkeypatch.setenv("KAIRO_RENDER_PREVIEW_SIZE", "480")

    from_env = load_settings(tmp_path / "missing.json")
    assert from_env.render_candidate_count == 3
    assert from_env.render_preview_size == 480

    settings_file = tmp_path / "settings.json"
    save_settings(
        Settings(render_candidate_count=7, render_preview_size=720), path=settings_file
    )
    from_file = load_settings(settings_file)
    assert from_file.render_candidate_count == 7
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
