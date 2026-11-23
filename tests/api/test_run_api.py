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
