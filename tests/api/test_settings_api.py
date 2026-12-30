import json

import pytest

from kairo.config.checks import CheckResult

SECRET_ENV_VARS = ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GOOGLE_API_KEY")


def payload(**overrides):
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


@pytest.fixture(autouse=True)
def _clear_secret_env(monkeypatch):
    for name in SECRET_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_get_settings_masks_env_key(api, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "super-secret-value")

    response = api.client.get("/api/settings")

    assert response.status_code == 200
    body = response.json()
    assert "super-secret-value" not in response.text
    assert body["settings"]["llm_provider"] == "openrouter"
    assert body["keys"]["openrouter_api_key"] == {
        "configured": True,
        "source": "env",
    }
    assert body["keys"]["groq_api_key"] == {"configured": False, "source": None}
    assert body["keys"]["google_api_key"] == {"configured": False, "source": None}
    assert not api.settings_path.exists()


def test_put_settings_persists_full_payload_and_masks_key(api):
    body = payload(render_candidate_count=3, llm_provider="ollama")
    body["openrouter_api_key"] = "saved-secret"

    response = api.client.put("/api/settings", json=body)

    assert response.status_code == 200
    assert "saved-secret" not in response.text
    assert response.json()["keys"]["openrouter_api_key"] == {
        "configured": True,
        "source": "settings",
    }
    stored = json.loads(api.settings_path.read_text(encoding="utf-8"))
    assert stored["render_candidate_count"] == 3
    assert stored["autonomous_tool_call_limit"] == 4
    assert stored["llm_provider"] == "ollama"
    assert stored["openrouter_api_key"] == "saved-secret"


def test_put_settings_round_trips_autonomous_tool_call_limit_and_allows_omission(api):
    saved = api.client.put(
        "/api/settings", json=payload(autonomous_tool_call_limit=7)
    )
    assert saved.status_code == 200
    assert saved.json()["settings"]["autonomous_tool_call_limit"] == 7
    stored = json.loads(api.settings_path.read_text(encoding="utf-8"))
    assert stored["autonomous_tool_call_limit"] == 7

    # Older clients that omit the new field keep the saved value.
    omitted = payload()
    omitted.pop("autonomous_tool_call_limit")
    response = api.client.put("/api/settings", json=omitted)
    assert response.status_code == 200
    assert response.json()["settings"]["autonomous_tool_call_limit"] == 7


def test_put_settings_saves_google_provider_and_masks_key(api):
    body = payload(
        llm_provider="google",
        google_model="gemini-3.5-flash-lite",
    )
    body["google_api_key"] = "google-saved-secret"

    response = api.client.put("/api/settings", json=body)

    assert response.status_code == 200
    assert "google-saved-secret" not in response.text
    assert response.json()["keys"]["google_api_key"] == {
        "configured": True,
        "source": "settings",
    }
    assert response.json()["settings"]["llm_provider"] == "google"
    assert response.json()["settings"]["google_model"] == "gemini-3.5-flash-lite"
    stored = json.loads(api.settings_path.read_text(encoding="utf-8"))
    assert stored["google_api_key"] == "google-saved-secret"

    cleared = payload(clear_keys=["google_api_key"])
    response = api.client.put("/api/settings", json=cleared)
    assert response.status_code == 200
    assert response.json()["keys"]["google_api_key"]["configured"] is False
    assert "google_api_key" not in json.loads(
        api.settings_path.read_text(encoding="utf-8")
    )


def test_put_settings_empty_key_keeps_stored_and_clear_removes(api):
    body = payload()
    body["openrouter_api_key"] = "saved-secret"
    assert api.client.put("/api/settings", json=body).status_code == 200

    kept = payload(render_preview_size=480)
    kept["openrouter_api_key"] = ""
    assert api.client.put("/api/settings", json=kept).status_code == 200
    stored = json.loads(api.settings_path.read_text(encoding="utf-8"))
    assert stored["openrouter_api_key"] == "saved-secret"
    assert stored["render_preview_size"] == 480

    cleared = payload(clear_keys=["openrouter_api_key"])
    response = api.client.put("/api/settings", json=cleared)
    assert response.status_code == 200
    assert "openrouter_api_key" not in json.loads(
        api.settings_path.read_text(encoding="utf-8")
    )
    assert response.json()["keys"]["openrouter_api_key"]["configured"] is False


@pytest.mark.parametrize(
    "override",
    [
        {"llm_provider": "openai"},
        {"google_model": ""},
        {"transcribe_provider": "whisper"},
        {"render_candidate_count": 11},
        {"render_preview_size": 0},
        {"max_video_seconds": 601},
        {"autonomous_tool_call_limit": 0},
        {"autonomous_tool_call_limit": 11},
        {"whisper_model": ""},
    ],
)
def test_put_settings_invalid_values_use_invalid_settings(api, override):
    response = api.client.put("/api/settings", json=payload(**override))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_settings"


def test_put_settings_missing_field_is_invalid_request(api):
    body = payload()
    body.pop("language")

    response = api.client.put("/api/settings", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_put_settings_unknown_clear_key_is_invalid_settings(api):
    response = api.client.put(
        "/api/settings", json=payload(clear_keys=["llm_provider"])
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_settings"


def test_connection_test_uses_draft_values_without_saving(api):
    seen = {}

    def fake_check(settings):
        seen["settings"] = settings
        return {
            "llm": CheckResult(True, "draft provider ok"),
            "transcription": CheckResult(False, "groq key missing"),
        }

    api.app.state.connection_check = fake_check

    response = api.client.post(
        "/api/settings/test",
        json=payload(
            llm_provider="groq",
            groq_model="draft-model",
            groq_api_key="draft-secret",
        ),
    )

    assert response.status_code == 200
    assert seen["settings"].llm_provider == "groq"
    assert seen["settings"].groq_model == "draft-model"
    assert seen["settings"].groq_api_key == "draft-secret"
    assert response.json() == {
        "llm": {"ok": True, "message": "draft provider ok"},
        "transcription": {"ok": False, "message": "groq key missing"},
    }
    assert "draft-secret" not in response.text
    assert not api.settings_path.exists()


def test_connection_test_uses_google_draft_values_without_saving(api):
    seen = {}

    def fake_check(settings):
        seen["settings"] = settings
        return {
            "llm": CheckResult(True, "google ok"),
            "transcription": CheckResult(True, "local ok"),
        }

    api.app.state.connection_check = fake_check
    body = payload(
        llm_provider="google",
        google_model="gemini-draft",
    )
    body["google_api_key"] = "google-draft-secret"

    response = api.client.post("/api/settings/test", json=body)

    assert response.status_code == 200
    assert seen["settings"].llm_provider == "google"
    assert seen["settings"].google_model == "gemini-draft"
    assert seen["settings"].google_api_key == "google-draft-secret"
    assert "google-draft-secret" not in response.text
    assert not api.settings_path.exists()


def test_connection_test_invalid_draft_uses_invalid_settings(api):
    response = api.client.post("/api/settings/test", json={"llm_provider": "bogus"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_settings"


def test_connection_test_failure_is_generic_and_leaks_nothing(api):
    def boom(settings):
        raise RuntimeError("provider rejected key sk-should-not-leak")

    api.app.state.connection_check = boom

    response = api.client.post(
        "/api/settings/test", json={"openrouter_api_key": "sk-should-not-leak"}
    )

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"
    assert "sk-should-not-leak" not in response.text
