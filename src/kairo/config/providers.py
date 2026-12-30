"""Agno model factories for the supported providers."""

from agno.models.ollama import Ollama
from agno.models.openrouter import OpenRouter

from kairo.config.settings import (
    DEFAULT_GOOGLE_MODEL,
    DEFAULT_GROQ_MODEL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OPENROUTER_MODEL,
    Settings,
    load_settings,
)

DEFAULT_MAX_TOKENS = 16384

__all__ = [
    "DEFAULT_GOOGLE_MODEL",
    "DEFAULT_GROQ_MODEL",
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_OLLAMA_MODEL",
    "DEFAULT_OPENROUTER_MODEL",
    "build_model",
]


def build_model(
    provider: str | None = None,
    *,
    model_id: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    settings: Settings | None = None,
):
    """Build an Agno model for Ollama, OpenRouter, Groq, or Google AI Studio."""
    cfg = settings or load_settings()
    resolved_provider = provider or cfg.llm_provider

    if resolved_provider == "ollama":
        return Ollama(
            id=model_id or cfg.ollama_model,
            host=cfg.ollama_host or None,
            options={"temperature": temperature, "num_predict": max_tokens},
        )
    if resolved_provider == "openrouter":
        api_key = cfg.openrouter_api_key or ""
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is not set")
        return OpenRouter(
            id=model_id or cfg.openrouter_model,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_effort="low",
        )
    if resolved_provider == "groq":
        from agno.models.groq import Groq

        api_key = cfg.groq_api_key or ""
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set")
        return Groq(
            id=model_id or cfg.groq_model,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    if resolved_provider == "google":
        from agno.models.google import Gemini

        api_key = cfg.google_api_key or ""
        if not api_key:
            raise ValueError("GOOGLE_API_KEY is not set")
        return Gemini(
            id=model_id or cfg.google_model,
            api_key=api_key,
            temperature=temperature,
            max_output_tokens=max_tokens,
        )
    raise ValueError(f"unknown provider: {resolved_provider}")
