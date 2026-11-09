"""Agno model factories for the supported providers."""

import os

DEFAULT_OLLAMA_MODEL = "gpt-oss:120b-cloud"
DEFAULT_OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
DEFAULT_MAX_TOKENS = 4096


def build_model(
    provider: str = "ollama",
    *,
    model_id: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = DEFAULT_MAX_TOKENS,
):
    """Build an Agno model for Ollama or OpenRouter."""
    if provider == "ollama":
        from agno.models.ollama import Ollama

        return Ollama(
            id=model_id or os.getenv("KAIRO_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL),
            host=os.getenv("OLLAMA_HOST") or None,
            options={"temperature": temperature, "num_predict": max_tokens},
        )
    if provider == "openrouter":
        from agno.models.openrouter import OpenRouter

        api_key = os.getenv("OPENROUTER_API_KEY", "")
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is not set")
        return OpenRouter(
            id=model_id or os.getenv("KAIRO_OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    raise ValueError(f"unknown provider: {provider}")
