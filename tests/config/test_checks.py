import pytest
from pydantic import ValidationError

from kairo.config import checks
from kairo.config.checks import (
    check_llm,
    check_transcription,
    resolve_draft,
    run_connection_checks,
)
from kairo.config.settings import Settings


class FakeResponse:
    def __init__(self, content: str | None) -> None:
        self.content = content


class FakeModel:
    def __init__(self, *, content: str | None = "OK", error: Exception | None = None):
        self.content = content
        self.error = error
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        if self.error is not None:
            raise self.error
        return FakeResponse(self.content)


def test_resolve_draft_keeps_saved_secret_when_blank():
    current = Settings(openrouter_api_key="saved")

    draft = resolve_draft(
        current,
        {"openrouter_api_key": "", "llm_provider": "ollama", "ollama_model": "x:1b"},
    )

    assert draft.openrouter_api_key == "saved"
    assert draft.llm_provider == "ollama"
    assert draft.ollama_model == "x:1b"


def test_resolve_draft_rejects_invalid_values():
    with pytest.raises(ValidationError):
        resolve_draft(Settings(), {"render_candidate_count": 99})


def test_check_llm_reports_success_with_draft_model(monkeypatch):
    seen = {}
    model = FakeModel()

    def factory(provider, *, model_id, temperature, max_tokens, settings):
        seen.update(
            provider=provider,
            model_id=model_id,
            settings=settings,
            max_tokens=max_tokens,
        )
        return model

    monkeypatch.setattr(checks, "build_model", factory)

    result = check_llm(Settings(llm_provider="groq", groq_model="draft-model"))

    assert result.ok is True
    assert seen["provider"] == "groq"
    assert seen["model_id"] == "draft-model"
    assert seen["max_tokens"] == 8
    assert model.calls


def test_check_llm_google_uses_the_google_model_field(monkeypatch):
    seen = {}

    def factory(provider, *, model_id, temperature, max_tokens, settings):
        seen.update(provider=provider, model_id=model_id, settings=settings)
        return FakeModel()

    monkeypatch.setattr(checks, "build_model", factory)

    result = check_llm(
        Settings(
            llm_provider="google",
            google_model="gemini-draft",
            google_api_key="draft-key",
        )
    )

    assert result.ok is True
    assert seen["provider"] == "google"
    assert seen["model_id"] == "gemini-draft"
    assert seen["settings"].google_api_key == "draft-key"


def test_check_llm_failure_is_generic(monkeypatch):
    def factory(*args, **kwargs):
        return FakeModel(error=RuntimeError("auth failed for sk-secret-value"))

    monkeypatch.setattr(checks, "build_model", factory)

    result = check_llm(Settings())

    assert result.ok is False
    assert "RuntimeError" in result.message
    assert "sk-secret-value" not in result.message


def test_check_llm_missing_key_is_reported(monkeypatch):
    def factory(*args, **kwargs):
        raise ValueError("OPENROUTER_API_KEY is not set")

    monkeypatch.setattr(checks, "build_model", factory)

    result = check_llm(Settings())

    assert result.ok is False
    assert "not configured" in result.message


def test_check_llm_empty_reply_is_a_failure(monkeypatch):
    monkeypatch.setattr(checks, "build_model", lambda *a, **k: FakeModel(content="  "))

    result = check_llm(Settings())

    assert result.ok is False
    assert "empty" in result.message


def test_check_transcription_depends_on_the_selected_provider():
    local = check_transcription(Settings(transcribe_provider="local"))
    assert local.ok is True
    assert "medium" in local.message

    cloud = check_transcription(Settings(transcribe_provider="groq", groq_api_key=None))
    assert cloud.ok is False

    configured = check_transcription(
        Settings(transcribe_provider="groq", groq_api_key="key")
    )
    assert configured.ok is True


def test_run_connection_checks_returns_both_checks(monkeypatch):
    monkeypatch.setattr(checks, "build_model", lambda *a, **k: FakeModel())

    results = run_connection_checks(Settings())

    assert set(results) == {"llm", "transcription"}
    assert results["llm"].ok is True
    assert results["transcription"].ok is True
