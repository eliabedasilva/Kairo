import pytest

from kairo.providers import build_model


def test_build_model_unknown_provider():
    with pytest.raises(ValueError):
        build_model("invalido")


def test_build_model_openrouter_requires_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ValueError):
        build_model("openrouter")


def test_build_model_groq_requires_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValueError):
        build_model("groq")


def test_build_model_ollama_uses_env_model(monkeypatch):
    monkeypatch.setenv("KAIRO_OLLAMA_MODEL", "custom:1b")
    model = build_model("ollama")
    assert model.id == "custom:1b"
