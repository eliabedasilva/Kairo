import json

import pytest

from tests.api.conftest import ApiHarness, upload


def test_run_chat_turn_uses_the_persisted_session(tmp_path, monkeypatch):
    import kairo.api.routes.chat as chat_mod
    from kairo.agents.chat_store import ChatStore
    from kairo.run.paths import RunPaths

    calls: dict[str, object] = {}

    def fake_build(transcript_path, *, db, session_id):
        calls["build"] = (transcript_path, db, session_id)
        return "team"

    def fake_run(message, transcript_path, *, team):
        calls["run"] = (message, transcript_path, team)
        return {"reply": "ok", "member": None, "state": {}}

    monkeypatch.setattr(chat_mod, "build_kairo_team", fake_build)
    monkeypatch.setattr(chat_mod, "run_team_turn", fake_run)

    paths = RunPaths(root=tmp_path)
    store = ChatStore(tmp_path / "data" / "chat")

    result = chat_mod.run_chat_turn("hi", paths, store)

    assert result == {"reply": "ok", "member": None, "state": {}}
    assert calls["build"] == (paths.transcript, store.db, "kairo")
    assert calls["run"] == ("hi", paths.transcript, "team")


def test_run_chat_turn_passes_the_persisted_initial_message_to_the_team(
    tmp_path, monkeypatch
):
    import kairo.api.routes.chat as chat_mod
    from kairo.agents.chat_store import ChatStore
    from kairo.run.paths import RunPaths

    calls: dict[str, object] = {}

    def fake_build(transcript_path, *, db, session_id, initial_message=None):
        calls["build"] = (transcript_path, db, session_id, initial_message)
        return "team"

    def fake_run(message, transcript_path, *, team):
        calls["run"] = (message, transcript_path, team)
        return {"reply": "ok", "member": None, "state": {}}

    monkeypatch.setattr(chat_mod, "build_kairo_team", fake_build)
    monkeypatch.setattr(chat_mod, "run_team_turn", fake_run)

    paths = RunPaths(root=tmp_path)
    store = ChatStore(tmp_path / "data" / "chat")
    store.set_initial_message("initial transcript table plus question")

    result = chat_mod.run_chat_turn("Pode procurar", paths, store)

    assert result == {"reply": "ok", "member": None, "state": {}}
    assert calls["build"] == (
        paths.transcript,
        store.db,
        "kairo",
        "initial transcript table plus question",
    )
    assert calls["run"] == ("Pode procurar", paths.transcript, "team")


def test_chat_history_returns_store_messages(api: ApiHarness):
    api.chat.messages = [
        {"role": "user", "content": "hello", "created_at": 1},
        {"role": "assistant", "content": "hi", "created_at": 2},
    ]

    response = api.client.get("/api/chat")

    assert response.status_code == 200
    assert response.json() == {"messages": api.chat.messages}


def test_chat_history_returns_agent_member_when_present(api: ApiHarness):
    api.chat.messages = [
        {"role": "user", "content": "hello", "created_at": 1},
        {
            "role": "assistant",
            "content": "hi",
            "created_at": 2,
            "member": "Find Agent",
        },
    ]

    response = api.client.get("/api/chat")

    assert response.status_code == 200
    assert response.json() == {"messages": api.chat.messages}


def test_chat_requires_a_transcript(api: ApiHarness):
    response = api.client.post("/api/chat", json={"message": "hello"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_transcript"


def test_chat_returns_reply_member_and_state(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")

    response = api.client.post("/api/chat", json={"message": "find cuts"})

    assert response.status_code == 200
    assert response.json() == {
        "reply": "reply: find cuts",
        "member": "Find Agent",
        "state": {"message": "find cuts"},
        "duration_ms": 12400,
    }


def test_chat_history_returns_duration_when_present(api: ApiHarness):
    api.chat.messages = [
        {"role": "user", "content": "hello", "created_at": 1},
        {
            "role": "assistant",
            "content": "hi",
            "created_at": 2,
            "member": "Find Agent",
            "duration_ms": 12400,
        },
    ]

    response = api.client.get("/api/chat")

    assert response.status_code == 200
    assert response.json() == {"messages": api.chat.messages}


@pytest.mark.parametrize("message", ["", "   "])
def test_empty_message_is_invalid(api: ApiHarness, message: str):
    upload(api)
    api.client.post("/api/transcribe")

    response = api.client.post("/api/chat", json={"message": message})

    assert response.status_code in (400, 422)
    assert response.json()["error"]["code"] == "invalid_request"


def test_run_chat_turn_records_the_turn_duration_with_its_run_id(
    tmp_path, monkeypatch
):
    import kairo.api.routes.chat as chat_mod
    from kairo.agents.chat_store import ChatStore
    from kairo.run.paths import RunPaths

    def fake_build(transcript_path, *, db, session_id, initial_message=None):
        return "team"

    def fake_run(message, transcript_path, *, team):
        return {
            "reply": "ok",
            "member": "Find Agent",
            "state": {},
            "duration_ms": 7,
            "run_id": "run-1",
        }

    monkeypatch.setattr(chat_mod, "build_kairo_team", fake_build)
    monkeypatch.setattr(chat_mod, "run_team_turn", fake_run)

    paths = RunPaths(root=tmp_path)
    store = ChatStore(tmp_path / "data" / "chat")

    result = chat_mod.run_chat_turn("hi", paths, store)

    recorded = json.loads((paths.chat / "turn_durations.json").read_text("utf-8"))
    assert isinstance(result["duration_ms"], int)
    assert result["duration_ms"] >= 0
    assert recorded == {"run-1": result["duration_ms"]}


def test_run_chat_turn_stream_records_duration_and_strips_internal_run_id(
    tmp_path, monkeypatch
):
    import kairo.api.routes.chat as chat_mod
    from kairo.agents.chat_store import ChatStore
    from kairo.run.paths import RunPaths

    def fake_build(transcript_path, *, db, session_id, initial_message=None):
        return "team"

    def fake_stream(
        message,
        transcript_path,
        *,
        team,
        started_at=None,
    ):
        yield {"type": "agent_start", "member": "Kairo Team"}
        yield {
            "type": "done",
            "reply": "ok",
            "member": "Find Agent",
            "state": {},
            "duration_ms": 12400,
            "_run_id": "run-stream",
        }

    monkeypatch.setattr(chat_mod, "build_kairo_team", fake_build)
    monkeypatch.setattr(chat_mod, "run_team_turn_stream", fake_stream)

    paths = RunPaths(root=tmp_path)
    store = ChatStore(tmp_path / "data" / "chat")

    events = list(chat_mod.run_chat_turn_stream("hi", paths, store))

    assert events[0] == {"type": "agent_start", "member": "Kairo Team"}
    assert events[1]["type"] == "done"
    assert "_run_id" not in events[1]
    assert events[1]["duration_ms"] == 12400
    recorded = json.loads((paths.chat / "turn_durations.json").read_text("utf-8"))
    assert recorded == {"run-stream": 12400}


def test_chat_stream_emits_ndjson_agent_events_and_done(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")

    def fake_stream(message, paths, chat_store):
        yield {"type": "agent_start", "member": "Kairo Team"}
        yield {"type": "agent_end", "member": "Kairo Team"}
        yield {"type": "agent_start", "member": "Find Agent"}
        yield {"type": "agent_end", "member": "Find Agent"}
        yield {
            "type": "done",
            "reply": f"reply: {message}",
            "member": "Find Agent",
            "state": {"message": message},
            "duration_ms": 12400,
        }

    api.app.state.run_turn_stream = fake_stream
    response = api.client.post("/api/chat/stream", json={"message": "find cuts"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [
        json.loads(line) for line in response.text.splitlines() if line.strip()
    ]
    assert events == [
        {"type": "agent_start", "member": "Kairo Team"},
        {"type": "agent_end", "member": "Kairo Team"},
        {"type": "agent_start", "member": "Find Agent"},
        {"type": "agent_end", "member": "Find Agent"},
        {
            "type": "done",
            "reply": "reply: find cuts",
            "member": "Find Agent",
            "state": {"message": "find cuts"},
            "duration_ms": 12400,
        },
    ]
    assert api.app.state.run_lock.acquire(blocking=False)
    api.app.state.run_lock.release()


def test_chat_stream_requires_a_transcript(api: ApiHarness):
    response = api.client.post("/api/chat/stream", json={"message": "hello"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_transcript"


def test_chat_stream_returns_busy_while_a_run_mutation_is_active(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    assert api.app.state.run_lock.acquire(blocking=False)
    try:
        response = api.client.post("/api/chat/stream", json={"message": "hello"})
    finally:
        api.app.state.run_lock.release()

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "busy"


def test_chat_stream_failure_before_first_event_returns_provider_error(
    api: ApiHarness,
):
    upload(api)
    api.client.post("/api/transcribe")
    secret = "test-only-stream-secret"

    def failing_stream(message, paths, chat_store):
        raise RuntimeError(f"provider rejected {secret}")
        yield  # pragma: no cover - makes this a generator

    api.app.state.run_turn_stream = failing_stream
    response = api.client.post("/api/chat/stream", json={"message": "hello"})

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"
    assert secret not in response.text
    assert api.app.state.run_lock.acquire(blocking=False)
    api.app.state.run_lock.release()


def test_chat_stream_failure_after_start_emits_error_event_without_leaking_secret(
    api: ApiHarness,
):
    upload(api)
    api.client.post("/api/transcribe")
    secret = "test-only-stream-secret"

    def failing_stream(message, paths, chat_store):
        yield {"type": "agent_start", "member": "Kairo Team"}
        raise RuntimeError(f"provider rejected {secret}")

    api.app.state.run_turn_stream = failing_stream
    response = api.client.post("/api/chat/stream", json={"message": "hello"})

    assert response.status_code == 200
    events = [
        json.loads(line) for line in response.text.splitlines() if line.strip()
    ]
    assert events == [
        {"type": "agent_start", "member": "Kairo Team"},
        {
            "type": "error",
            "code": "provider_error",
            "message": "The chat provider failed. Check Settings and try again.",
        },
    ]
    assert secret not in response.text
    assert api.app.state.run_lock.acquire(blocking=False)
    api.app.state.run_lock.release()


def test_provider_failure_does_not_leak_secrets(api: ApiHarness, monkeypatch):
    upload(api)
    api.client.post("/api/transcribe")
    secret = "test-only-provider-secret"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)

    def fail(message, paths, chat_store):
        raise RuntimeError(f"provider rejected {secret}")

    api.app.state.run_turn = fail
    response = api.client.post("/api/chat", json={"message": "hello"})

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"
    assert secret not in response.text


def test_chat_returns_busy_while_a_run_mutation_is_active(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    assert api.app.state.run_lock.acquire(blocking=False)
    try:
        response = api.client.post("/api/chat", json={"message": "hello"})
    finally:
        api.app.state.run_lock.release()

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "busy"


def test_upload_clears_the_persisted_chat(api: ApiHarness):
    api.chat.messages = [{"role": "user", "content": "old", "created_at": 1}]

    upload(api)

    assert api.chat.messages == []
    assert api.chat.cleared == 1


def test_start_chat_requires_a_transcript(api: ApiHarness):
    response = api.client.post("/api/chat/start")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_transcript"


def test_start_chat_marks_started_and_clears_derived_artifacts(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    api.chat.messages = [{"role": "user", "content": "old", "created_at": 1}]
    api.paths.suggestions.write_text("[]", encoding="utf-8")
    api.paths.cuts.write_text("[]", encoding="utf-8")
    cleared = api.chat.cleared

    response = api.client.post("/api/chat/start", json={"language": "pt-BR"})

    assert response.status_code == 200
    assert response.json()["state"]["chat"]["started"] is True
    assert api.paths.chat_started.is_file()
    assert api.paths.current_video is not None
    assert api.paths.transcript.is_file()
    assert not api.paths.suggestions.exists()
    assert not api.paths.cuts.exists()
    assert len(api.chat.messages) == 1
    initial = api.chat.messages[0]
    assert initial["role"] == "assistant"
    assert "| segment_id | start | end | text |" in initial["content"]
    assert "| 0 | 0.00s | 2.00s | hello |" in initial["content"]
    assert "Esta é a transcrição atual:" in initial["content"]
    assert "Deseja que eu procure erros de transcrição" in initial["content"]
    assert api.chat.cleared == cleared + 1


@pytest.mark.parametrize("payload", [None, {"language": "en-US"}, {"language": "fr-FR"}])
def test_start_chat_uses_english_fallback_for_unsupported_or_missing_language(
    api: ApiHarness, payload: dict | None
):
    upload(api)
    api.client.post("/api/transcribe")

    if payload is None:
        response = api.client.post("/api/chat/start")
    else:
        response = api.client.post("/api/chat/start", json=payload)

    assert response.status_code == 200
    initial = api.chat.messages[0]["content"]
    assert "Here is the current transcript:" in initial
    assert "Would you like me to look for ASR errors" in initial


def test_clear_removes_the_initial_message_from_history(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    api.client.post("/api/chat/start")
    assert len(api.chat.history()) == 1

    api.client.post("/api/clear")

    assert api.chat.history() == []


def test_clear_removes_the_started_marker(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    api.client.post("/api/chat/start")

    response = api.client.post("/api/clear")

    assert response.status_code == 200
    assert response.json()["state"]["chat"]["started"] is False
    assert not api.paths.chat_started.exists()
    assert api.paths.transcript.is_file()


def test_force_transcribe_removes_the_started_marker(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    api.client.post("/api/chat/start")

    response = api.client.post("/api/transcribe", params={"force": "true"})

    assert response.status_code == 200
    assert response.json()["state"]["chat"]["started"] is False
    assert not api.paths.chat_started.exists()


def test_replacing_the_video_removes_the_started_marker(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    api.client.post("/api/chat/start")

    replaced = upload(api, name="second.mp4", content=b"second", replace=True)

    assert replaced.status_code == 200
    assert replaced.json()["state"]["chat"]["started"] is False
    assert not api.paths.chat_started.exists()
