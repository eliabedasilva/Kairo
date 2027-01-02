import json
from pathlib import Path

from tests.api.conftest import ApiHarness, upload


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_state_starts_empty(api: ApiHarness):
    response = api.client.get("/api/state")

    assert response.status_code == 200
    body = response.json()
    assert body["video"]["exists"] is False
    assert body["transcript"]["exists"] is False
    assert body["chat"]["exists"] is False


def test_upload_requires_confirmation_to_replace(api: ApiHarness):
    first = upload(api)
    assert first.status_code == 200
    assert first.json()["video"] == "data/videos/current.mp4"
    assert api.chat.cleared == 1

    blocked = upload(api)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "active_run"
    assert api.chat.cleared == 1

    replaced = upload(api, name="second.mov", content=b"second", replace=True)
    assert replaced.status_code == 200
    assert replaced.json()["video"] == "data/videos/current.mov"
    assert replaced.json()["state"]["video"]["exists"] is True
    assert api.chat.cleared == 2


def test_upload_rejects_invalid_or_too_long_video(api: ApiHarness):
    invalid = upload(api, name="notes.txt")
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_video"

    too_long = upload(api, name="long.mp4", content=b"long")
    assert too_long.status_code == 400
    assert too_long.json()["error"]["code"] == "video_too_long"


def test_transcribe_writes_the_fixed_transcript(api: ApiHarness):
    upload(api)

    response = api.client.post("/api/transcribe")

    assert response.status_code == 200
    body = response.json()
    assert body["transcript"] == "data/transcripts/transcript.json"
    assert body["state"]["transcript"]["segments"] == 1
    assert len(api.transcribe_calls) == 1
    assert api.paths.transcript.is_file()

    again = api.client.post("/api/transcribe")
    assert again.status_code == 200
    assert len(api.transcribe_calls) == 1


def test_transcribe_without_video_returns_missing_video(api: ApiHarness):
    response = api.client.post("/api/transcribe")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_video"


def test_transcribe_status_is_idle_by_default(api: ApiHarness):
    response = api.client.get("/api/transcribe/status")

    assert response.status_code == 200
    assert response.json() == {"active": False, "started_at_ms": None}


def test_transcribe_status_tracks_running_and_clears_after_success(api: ApiHarness):
    upload(api)
    observed: dict[str, object] = {}

    def fake_transcribe(video):
        observed["mid"] = dict(api.app.state.transcription_job)
        return [{"start": 0.0, "end": 2.0, "text": "hello"}]

    api.workspace._transcribe_fn = fake_transcribe

    response = api.client.post("/api/transcribe")

    assert response.status_code == 200
    mid = observed["mid"]
    assert isinstance(mid, dict)
    assert mid["active"] is True
    assert isinstance(mid["started_at_ms"], int)
    assert api.client.get("/api/transcribe/status").json() == {
        "active": False,
        "started_at_ms": None,
    }


def test_transcribe_status_clears_after_failure(api: ApiHarness):
    upload(api)

    def explode(video):
        raise RuntimeError("model exploded")

    api.workspace._transcribe_fn = explode

    response = api.client.post("/api/transcribe")

    assert response.status_code == 502
    assert api.client.get("/api/transcribe/status").json() == {
        "active": False,
        "started_at_ms": None,
    }


def test_busy_transcribe_does_not_clear_an_existing_running_status(api: ApiHarness):
    upload(api)
    api.app.state.transcription_job = {"active": True, "started_at_ms": 12345}
    assert api.app.state.run_lock.acquire(blocking=False)
    try:
        response = api.client.post("/api/transcribe")
    finally:
        api.app.state.run_lock.release()

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "busy"
    assert api.client.get("/api/transcribe/status").json() == {
        "active": True,
        "started_at_ms": 12345,
    }


def _seed_derived_artifacts(api: ApiHarness) -> None:
    api.chat.messages = [{"role": "user", "content": "hello", "created_at": 1}]
    _write_json(api.paths.suggestions, [{"id": "S1", "status": "pending"}])
    _write_json(api.paths.reviewed, [{"id": "S1"}])
    _write_json(api.paths.candidates, [{"id": "C1", "status": "proposed"}])
    _write_json(api.paths.cuts, [{"id": "C1"}])
    _write_json(api.paths.panels, [{"cut_id": "C1"}])
    _write_json(api.paths.render, [{"cut_id": "C1"}])
    (api.paths.preview_dir / "C1").mkdir(parents=True)
    (api.paths.preview_dir / "C1" / "p1_c0.png").write_bytes(b"png")
    (api.paths.outputs_dir / "C1.png").write_bytes(b"png")


def test_transcribe_without_force_keeps_chat_and_derived_artifacts(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    _seed_derived_artifacts(api)
    cleared = api.chat.cleared

    response = api.client.post("/api/transcribe")

    assert response.status_code == 200
    assert len(api.transcribe_calls) == 1
    assert api.chat.cleared == cleared
    assert api.chat.messages != []
    for path in (
        api.paths.suggestions,
        api.paths.reviewed,
        api.paths.candidates,
        api.paths.cuts,
        api.paths.panels,
        api.paths.render,
    ):
        assert path.is_file()


def test_force_transcribe_replaces_transcript_and_clears_chat_and_artifacts(
    api: ApiHarness,
):
    upload(api)
    api.client.post("/api/transcribe")
    _seed_derived_artifacts(api)
    api.paths.transcript.write_text(
        json.dumps([{"start": 0.0, "end": 1.0, "text": "old"}]), encoding="utf-8"
    )
    cleared = api.chat.cleared

    response = api.client.post("/api/transcribe", params={"force": "true"})

    assert response.status_code == 200
    assert len(api.transcribe_calls) == 2
    assert json.loads(api.paths.transcript.read_text(encoding="utf-8")) == [
        {"start": 0.0, "end": 2.0, "text": "hello"}
    ]
    assert api.paths.current_video is not None
    assert api.chat.cleared == cleared + 1
    assert api.chat.messages == []
    for path in (
        api.paths.suggestions,
        api.paths.reviewed,
        api.paths.candidates,
        api.paths.cuts,
        api.paths.panels,
        api.paths.render,
    ):
        assert not path.exists()
    assert not api.paths.preview_dir.exists()
    assert list(api.paths.outputs_dir.glob("*.png")) == []
    assert response.json()["state"]["transcript"]["segments"] == 1
    assert response.json()["state"]["find"]["cuts"] == 0


def test_force_transcribe_failure_keeps_the_previous_state(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    _seed_derived_artifacts(api)
    api.paths.transcript.write_text(
        json.dumps([{"start": 0.0, "end": 1.0, "text": "old"}]), encoding="utf-8"
    )

    def explode(video):
        raise RuntimeError("model exploded")

    api.workspace._transcribe_fn = explode

    response = api.client.post("/api/transcribe", params={"force": "true"})

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "transcription_failed"
    assert "model exploded" not in response.text
    assert json.loads(api.paths.transcript.read_text(encoding="utf-8")) == [
        {"start": 0.0, "end": 1.0, "text": "old"}
    ]
    assert api.chat.messages != []
    assert api.paths.cuts.is_file()
    assert api.paths.render.is_file()


def test_clear_preserves_video_and_transcript(api: ApiHarness):
    upload(api)
    api.client.post("/api/transcribe")
    api.chat.messages = [{"role": "user", "content": "hello", "created_at": 1}]
    _write_json(api.paths.suggestions, [{"id": "S1"}])
    _write_json(api.paths.cuts, [{"id": "C1"}])
    _write_json(api.paths.panels, [{"cut_id": "C1"}])
    _write_json(api.paths.render, [{"cut_id": "C1"}])
    (api.paths.preview_dir / "C1").mkdir(parents=True)
    (api.paths.preview_dir / "C1" / "p1_c0.png").write_bytes(b"png")
    (api.paths.outputs_dir / "C1.png").write_bytes(b"png")

    response = api.client.post("/api/clear")

    assert response.status_code == 200
    body = response.json()
    assert api.paths.current_video is not None
    assert api.paths.transcript.is_file()
    assert not api.paths.suggestions.exists()
    assert not api.paths.cuts.exists()
    assert not api.paths.panels.exists()
    assert not api.paths.render.exists()
    assert not api.paths.preview_dir.exists()
    assert list(api.paths.outputs_dir.glob("*.png")) == []
    assert api.chat.messages == []
    assert "data/transcripts/suggestions.json" in body["removed"]
    assert body["state"]["find"]["cuts"] == 0


def test_clear_on_empty_run_is_ok(api: ApiHarness):
    response = api.client.post("/api/clear")

    assert response.status_code == 200
    assert response.json()["removed"] == []
    assert api.chat.cleared == 1


def test_mutation_returns_busy_when_the_run_lock_is_held(api: ApiHarness):
    assert api.app.state.run_lock.acquire(blocking=False)
    try:
        response = api.client.post("/api/transcribe")
    finally:
        api.app.state.run_lock.release()

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "busy"
