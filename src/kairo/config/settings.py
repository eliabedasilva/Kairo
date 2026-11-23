"""Centralized local settings persisted in data/settings.json."""

import json
import os
from pathlib import Path

from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "data" / "settings.json"

DEFAULT_TRANSCRIBE_PROVIDER = "local"
DEFAULT_WHISPER_MODEL = "medium"
DEFAULT_GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"
DEFAULT_LANGUAGE = "en"

DEFAULT_RENDER_CANDIDATE_COUNT = 5
DEFAULT_RENDER_PREVIEW_SIZE = 540
DEFAULT_MAX_VIDEO_SECONDS = 300

DEFAULT_LLM_PROVIDER = "openrouter"
DEFAULT_OLLAMA_MODEL = "gpt-oss:120b-cloud"
DEFAULT_OPENROUTER_MODEL = "baidu/ernie-5.5-flash-preview:free"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


class Settings(BaseModel):
    """Runtime settings for transcription, LLM providers, and credentials."""

    transcribe_provider: str = DEFAULT_TRANSCRIBE_PROVIDER
    whisper_model: str = DEFAULT_WHISPER_MODEL
    groq_whisper_model: str = DEFAULT_GROQ_WHISPER_MODEL
    language: str = DEFAULT_LANGUAGE

    render_candidate_count: int = DEFAULT_RENDER_CANDIDATE_COUNT
    render_preview_size: int = DEFAULT_RENDER_PREVIEW_SIZE
    max_video_seconds: int = DEFAULT_MAX_VIDEO_SECONDS

    llm_provider: str = DEFAULT_LLM_PROVIDER
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    openrouter_model: str = DEFAULT_OPENROUTER_MODEL
    groq_model: str = DEFAULT_GROQ_MODEL

    ollama_host: str | None = None
    openrouter_api_key: str | None = None
    groq_api_key: str | None = None


def _env_defaults() -> dict[str, str | None]:
    return {
        "transcribe_provider": os.getenv("KAIRO_TRANSCRIBE_PROVIDER") or DEFAULT_TRANSCRIBE_PROVIDER,
        "whisper_model": os.getenv("KAIRO_WHISPER_MODEL") or DEFAULT_WHISPER_MODEL,
        "groq_whisper_model": os.getenv("KAIRO_GROQ_WHISPER_MODEL") or DEFAULT_GROQ_WHISPER_MODEL,
        "language": os.getenv("KAIRO_LANGUAGE") or DEFAULT_LANGUAGE,
        "render_candidate_count": os.getenv("KAIRO_RENDER_CANDIDATE_COUNT")
        or DEFAULT_RENDER_CANDIDATE_COUNT,
        "render_preview_size": os.getenv("KAIRO_RENDER_PREVIEW_SIZE")
        or DEFAULT_RENDER_PREVIEW_SIZE,
        "max_video_seconds": os.getenv("KAIRO_MAX_VIDEO_SECONDS")
        or DEFAULT_MAX_VIDEO_SECONDS,
        "llm_provider": os.getenv("KAIRO_LLM_PROVIDER") or DEFAULT_LLM_PROVIDER,
        "ollama_model": os.getenv("KAIRO_OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL,
        "openrouter_model": os.getenv("KAIRO_OPENROUTER_MODEL") or DEFAULT_OPENROUTER_MODEL,
        "groq_model": os.getenv("KAIRO_GROQ_MODEL") or DEFAULT_GROQ_MODEL,
        "ollama_host": os.getenv("OLLAMA_HOST") or None,
        "openrouter_api_key": os.getenv("OPENROUTER_API_KEY") or None,
        "groq_api_key": os.getenv("GROQ_API_KEY") or None,
    }


def load_settings(path: str | Path | None = None) -> Settings:
    """Load settings with precedence: data/settings.json > env > default."""
    target = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    merged: dict[str, object] = dict(_env_defaults())
    if target.is_file():
        saved = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            for key, value in saved.items():
                if value is not None and value != "":
                    merged[key] = value
    return Settings.model_validate(merged)


def save_settings(settings: Settings | dict[str, object], path: str | Path | None = None) -> Settings:
    """Validate and persist settings to data/settings.json."""
    target = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    validated = settings if isinstance(settings, Settings) else Settings.model_validate(settings)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(validated.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return validated
