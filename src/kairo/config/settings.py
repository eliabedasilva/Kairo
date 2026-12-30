"""Centralized local settings persisted in data/settings.json."""

import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "data" / "settings.json"

DEFAULT_TRANSCRIBE_PROVIDER = "local"
DEFAULT_WHISPER_MODEL = "medium"
DEFAULT_GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"
DEFAULT_LANGUAGE = "en"

DEFAULT_RENDER_CANDIDATE_COUNT = 5
DEFAULT_RENDER_PREVIEW_SIZE = 540
DEFAULT_MAX_VIDEO_SECONDS = 600
DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT = 4

DEFAULT_LLM_PROVIDER = "openrouter"
DEFAULT_OLLAMA_MODEL = "gpt-oss:120b-cloud"
DEFAULT_OPENROUTER_MODEL = "baidu/ernie-5.5-flash-preview:free"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GOOGLE_MODEL = "gemini-3.5-flash-lite"

# Secret fields exposed to the API only as presence/source flags.
SECRET_FIELDS: dict[str, str] = {
    "openrouter_api_key": "OPENROUTER_API_KEY",
    "groq_api_key": "GROQ_API_KEY",
    "google_api_key": "GOOGLE_API_KEY",
}

TRANSCRIBE_PROVIDERS = ("local", "groq")
LLM_PROVIDERS = ("ollama", "openrouter", "groq", "google")


class Settings(BaseModel):
    """Runtime settings for transcription, LLM providers, and credentials."""

    transcribe_provider: Literal["local", "groq"] = DEFAULT_TRANSCRIBE_PROVIDER
    whisper_model: str = Field(default=DEFAULT_WHISPER_MODEL, min_length=1)
    groq_whisper_model: str = Field(default=DEFAULT_GROQ_WHISPER_MODEL, min_length=1)
    language: str = Field(default=DEFAULT_LANGUAGE, min_length=1)

    render_candidate_count: int = Field(default=DEFAULT_RENDER_CANDIDATE_COUNT, ge=1, le=10)
    render_preview_size: int = Field(default=DEFAULT_RENDER_PREVIEW_SIZE, ge=64, le=1080)
    max_video_seconds: int = Field(default=DEFAULT_MAX_VIDEO_SECONDS, ge=1, le=600)
    autonomous_tool_call_limit: int = Field(
        default=DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT, ge=1, le=10
    )

    llm_provider: Literal["ollama", "openrouter", "groq", "google"] = DEFAULT_LLM_PROVIDER
    ollama_model: str = Field(default=DEFAULT_OLLAMA_MODEL, min_length=1)
    openrouter_model: str = Field(default=DEFAULT_OPENROUTER_MODEL, min_length=1)
    groq_model: str = Field(default=DEFAULT_GROQ_MODEL, min_length=1)
    google_model: str = Field(default=DEFAULT_GOOGLE_MODEL, min_length=1)

    ollama_host: str | None = None
    openrouter_api_key: str | None = None
    groq_api_key: str | None = None
    google_api_key: str | None = None

    @field_validator(
        "ollama_host",
        "openrouter_api_key",
        "groq_api_key",
        "google_api_key",
        mode="before",
    )
    @classmethod
    def _blank_to_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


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
        "autonomous_tool_call_limit": os.getenv("KAIRO_AUTONOMOUS_TOOL_CALL_LIMIT")
        or DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT,
        "llm_provider": os.getenv("KAIRO_LLM_PROVIDER") or DEFAULT_LLM_PROVIDER,
        "ollama_model": os.getenv("KAIRO_OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL,
        "openrouter_model": os.getenv("KAIRO_OPENROUTER_MODEL") or DEFAULT_OPENROUTER_MODEL,
        "groq_model": os.getenv("KAIRO_GROQ_MODEL") or DEFAULT_GROQ_MODEL,
        "google_model": os.getenv("KAIRO_GOOGLE_MODEL") or DEFAULT_GOOGLE_MODEL,
        "ollama_host": os.getenv("OLLAMA_HOST") or None,
        "openrouter_api_key": os.getenv("OPENROUTER_API_KEY") or None,
        "groq_api_key": os.getenv("GROQ_API_KEY") or None,
        "google_api_key": os.getenv("GOOGLE_API_KEY") or None,
    }


def _target_path(path: str | Path | None) -> Path:
    return Path(path) if path is not None else DEFAULT_SETTINGS_PATH


def _read_saved(target: Path) -> dict[str, object]:
    """Read the persisted JSON file, ignoring malformed or unknown entries."""
    if not target.is_file():
        return {}
    try:
        saved = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    return {key: value for key, value in saved.items() if key in Settings.model_fields}


def load_settings(path: str | Path | None = None) -> Settings:
    """Load settings with precedence: data/settings.json > env > default."""
    merged: dict[str, object] = dict(_env_defaults())
    for key, value in _read_saved(_target_path(path)).items():
        if value is not None and value != "":
            merged[key] = value
    return Settings.model_validate(merged)


def save_settings(settings: Settings | dict[str, object], path: str | Path | None = None) -> Settings:
    """Validate and persist settings to data/settings.json."""
    target = _target_path(path)
    validated = settings if isinstance(settings, Settings) else Settings.model_validate(settings)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(validated.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return validated


def public_settings(settings: Settings) -> dict[str, object]:
    """Return every setting except the secret fields."""
    return settings.model_dump(exclude=set(SECRET_FIELDS))


def key_sources(path: str | Path | None = None) -> dict[str, str | None]:
    """Report where each secret comes from without returning its value."""
    saved = _read_saved(_target_path(path))
    sources: dict[str, str | None] = {}
    for field, env_name in SECRET_FIELDS.items():
        value = saved.get(field)
        if isinstance(value, str) and value.strip():
            sources[field] = "settings"
        elif os.getenv(env_name):
            sources[field] = "env"
        else:
            sources[field] = None
    return sources


def update_settings(
    values: Mapping[str, object],
    *,
    secrets: Mapping[str, object] | None = None,
    clear_keys: Iterable[str] = (),
    path: str | Path | None = None,
) -> Settings:
    """Validate and merge settings without copying env keys into the file.

    Non-secret fields are replaced by `values`. Secrets only change when a
    non-empty value is provided or when they are listed in `clear_keys`; an
    empty secret keeps whatever is already stored.
    """
    target = _target_path(path)
    clear_keys = list(clear_keys)
    unknown = [key for key in (*values, *(secrets or {}), *clear_keys) if key not in Settings.model_fields]
    if unknown:
        raise ValueError(f"unknown setting: {min(set(unknown))}")

    payload = _read_saved(target)
    payload.update(values)

    for field, value in (secrets or {}).items():
        if field not in SECRET_FIELDS:
            raise ValueError(f"{field} is not a secret setting")
        cleaned = value.strip() if isinstance(value, str) else value
        if cleaned:
            payload[field] = cleaned

    for field in clear_keys:
        if field not in SECRET_FIELDS:
            raise ValueError(f"{field} is not a secret setting")
        payload.pop(field, None)

    Settings.model_validate({**_env_defaults(), **payload})
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return load_settings(target)
