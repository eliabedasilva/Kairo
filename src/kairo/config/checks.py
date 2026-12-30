"""Lightweight provider connectivity checks for the Settings tab."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from agno.models.message import Message

from kairo.config.providers import build_model
from kairo.config.settings import SECRET_FIELDS, Settings

__all__ = [
    "CheckResult",
    "check_llm",
    "check_transcription",
    "resolve_draft",
    "run_connection_checks",
]

logger = logging.getLogger(__name__)

_PING = "Reply with the single word OK."
_MODEL_FIELDS = {
    "ollama": "ollama_model",
    "openrouter": "openrouter_model",
    "groq": "groq_model",
    "google": "google_model",
}


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one connection check, safe to return to the front-end."""

    ok: bool
    message: str


def resolve_draft(current: Settings, overrides: Mapping[str, object]) -> Settings:
    """Apply draft values on top of the saved settings for a non-persisted test."""
    draft = current.model_dump()
    for field, value in overrides.items():
        if value is None:
            continue
        if field in SECRET_FIELDS:
            cleaned = value.strip() if isinstance(value, str) else value
            if not cleaned:
                continue
            draft[field] = cleaned
        else:
            draft[field] = value
    return Settings.model_validate(draft)


def check_llm(settings: Settings, *, model_factory=None) -> CheckResult:
    """Run one minimal completion with the draft provider, model, and key."""
    provider = settings.llm_provider
    factory = model_factory or build_model
    try:
        model = factory(
            provider,
            model_id=getattr(settings, _MODEL_FIELDS[provider]),
            temperature=0.0,
            max_tokens=8,
            settings=settings,
        )
        response = model.invoke([Message(role="user", content=_PING)])
        text = str(getattr(response, "content", "") or "").strip()
    except ValueError:
        return CheckResult(False, "The provider is not configured. Check the API key.")
    except Exception as exc:  # noqa: BLE001 - provider SDKs raise many types
        logger.warning("LLM connection check failed (%s)", type(exc).__name__)
        return CheckResult(False, f"The provider check failed ({type(exc).__name__}).")

    if not text:
        return CheckResult(False, "The provider returned an empty reply.")
    return CheckResult(True, f"{provider} responded.")


def check_transcription(settings: Settings) -> CheckResult:
    """Report whether the selected transcription provider is ready to run."""
    if settings.transcribe_provider == "groq":
        if not settings.groq_api_key:
            return CheckResult(False, "The Groq API key is not set.")
        return CheckResult(True, "Groq is configured for cloud transcription.")
    return CheckResult(
        True, f"Local transcription uses the {settings.whisper_model} model on CPU."
    )


def run_connection_checks(settings: Settings) -> dict[str, CheckResult]:
    """Run every Settings-tab check without touching the saved file."""
    return {
        "llm": check_llm(settings),
        "transcription": check_transcription(settings),
    }
