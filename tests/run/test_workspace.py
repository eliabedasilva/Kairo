import json
from pathlib import Path

import pytest

import kairo.run.state as state_mod
import kairo.run.workspace as workspace_mod
from kairo.config.settings import Settings
from kairo.run.errors import (
    ActiveRunError,
    InvalidVideoError,
    RunBusyError,
    TranscriptionError,
    VideoTooLongError,
)
from kairo.run.paths import RunPaths
from kairo.run.state import VideoInfo
from kairo.run.workspace import RunWorkspace


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _write_chat_store(paths: RunPaths) -> None:
    paths.chat.mkdir(parents=True, exist_ok=True)
    (paths.chat / "agno_sessions.json").write_text("[]", encoding="utf-8")


def _source(tmp_path: Path, name: str = "input.mp4", data: bytes = b"video") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def _fake_probe(path: str | Path) -> VideoInfo:
    return VideoInfo(duration=42.0, width=1080, height=1920)


def _fake_transcribe(video: str | Path) -> list[dict]:
    return [
        {"start": 0.0, "end": 2.0, "text": "one"},
        {"start": 2.0, "end": 4.0, "text": "two"},
    ]


@pytest.fixture
def make_workspace(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        workspace_mod,
        "load_settings",
        lambda: Settings(max_video_seconds=300),
    )

    def _make(*, probe=None, transcribe_fn=None):
        return RunWorkspace(
            RunPaths(root=tmp_path),
            transcribe_fn=transcribe_fn or _fake_transcribe,
            video_probe=probe or _fake_probe,
        )

    return _make


def test_start_new_run_writes_a_single_current_video(tmp_path: Path, make_workspace):
    ws = make_workspace()

    target = ws.start_new_run(_source(tmp_path, data=b"video"))

    assert target == ws.paths.videos_dir / "current.mp4"
    assert target.read_bytes() == b"video"
    assert list(ws.paths.videos_dir.glob(".upload-*")) == []
    assert ws.paths.current_video == target


def test_start_new_run_rejects_an_active_run_without_confirmation(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path, "first.mp4", b"first"))

    with pytest.raises(ActiveRunError):
        ws.start_new_run(_source(tmp_path, "second.mp4", b"second"))

    assert ws.paths.current_video is not None
    assert ws.paths.current_video.read_bytes() == b"first"


def test_start_new_run_replaces_and_resets_the_previous_run(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path, "first.mp4", b"first"))
    _write_json(ws.paths.transcript, [{"start": 0.0, "end": 1.0, "text": "old"}])
    _write_json(ws.paths.suggestions, [{"id": "S1"}])
    _write_json(ws.paths.cuts, [{"id": "C1"}])
    _write_json(ws.paths.panels, [{"cut_id": "C1"}])
    _write_json(ws.paths.render, [{"cut_id": "C1"}])
    _write_chat_store(ws.paths)
    (ws.paths.preview_dir / "C1").mkdir(parents=True)
    (ws.paths.preview_dir / "C1" / "p1_c0.png").write_bytes(b"png")
    (ws.paths.outputs_dir / "C1.png").write_bytes(b"png")
    ws.paths.settings.write_text('{"max_video_seconds": 300}', encoding="utf-8")

    target = ws.start_new_run(_source(tmp_path, "second.mov", b"second"), replace=True)

    assert target == ws.paths.videos_dir / "current.mov"
    assert target.read_bytes() == b"second"
    assert not (ws.paths.videos_dir / "current.mp4").exists()
    assert not ws.paths.transcript.exists()
    assert not ws.paths.suggestions.exists()
    assert not ws.paths.cuts.exists()
    assert not ws.paths.panels.exists()
    assert not ws.paths.render.exists()
    assert ws.paths.chat.is_dir()
    assert not ws.paths.preview_dir.exists()
    assert list(ws.paths.outputs_dir.glob("*.png")) == []
    assert ws.paths.settings.is_file()


def test_start_new_run_rejects_invalid_input_before_clearing(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path, "first.mp4", b"first"))
    _write_json(ws.paths.transcript, [{"start": 0.0, "end": 1.0, "text": "old"}])

    with pytest.raises(InvalidVideoError):
        ws.start_new_run(_source(tmp_path, "notes.txt", b"text"))

    assert ws.paths.current_video.read_bytes() == b"first"
    assert ws.paths.transcript.is_file()


def test_start_new_run_rejects_too_long_video_before_clearing(
    tmp_path: Path, make_workspace
):
    def probe(path):
        duration = 400.0 if Path(path).name == "long.mp4" else 42.0
        return VideoInfo(duration, 1080, 1920)

    ws = make_workspace(probe=probe)
    ws.start_new_run(_source(tmp_path, "first.mp4", b"first"))
    _write_json(ws.paths.transcript, [{"start": 0.0, "end": 1.0, "text": "old"}])

    with pytest.raises(VideoTooLongError):
        ws.start_new_run(_source(tmp_path, "long.mp4", b"long"), replace=True)

    assert ws.paths.current_video.read_bytes() == b"first"
    assert ws.paths.transcript.is_file()


def test_start_new_run_cleans_orphan_artifacts_when_no_video_exists(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    _write_json(ws.paths.transcript, [{"start": 0.0, "end": 1.0, "text": "old"}])
    _write_json(ws.paths.cuts, [{"id": "C1"}])

    ws.start_new_run(_source(tmp_path))

    assert not ws.paths.transcript.exists()
    assert not ws.paths.cuts.exists()


def test_transcribe_writes_the_fixed_transcript(tmp_path: Path, make_workspace):
    calls: list[Path] = []

    def transcribe(video):
        calls.append(Path(video))
        return _fake_transcribe(video)

    ws = make_workspace(transcribe_fn=transcribe)
    ws.start_new_run(_source(tmp_path))

    path = ws.transcribe()

    assert path == ws.paths.transcript
    assert calls == [ws.paths.current_video]
    assert json.loads(path.read_text(encoding="utf-8")) == _fake_transcribe(path)


def test_transcribe_is_idempotent_without_force(tmp_path: Path, make_workspace):
    calls = []
    ws = make_workspace(transcribe_fn=lambda video: calls.append(video) or [])
    ws.start_new_run(_source(tmp_path))
    old = [{"start": 0.0, "end": 1.0, "text": "old"}]
    _write_json(ws.paths.transcript, old)

    path = ws.transcribe()

    assert path == ws.paths.transcript
    assert calls == []
    assert json.loads(path.read_text(encoding="utf-8")) == old


def test_transcribe_force_replaces_and_clears_derived_artifacts(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path))
    _write_json(ws.paths.transcript, [{"start": 0.0, "end": 1.0, "text": "old"}])
    _write_json(ws.paths.suggestions, [{"id": "S1"}])
    _write_json(ws.paths.reviewed, [{"start": 0.0, "end": 1.0, "text": "old"}])
    _write_json(ws.paths.cuts, [{"id": "C1"}])
    _write_json(ws.paths.panels, [{"cut_id": "C1"}])
    _write_json(ws.paths.render, [{"cut_id": "C1"}])
    _write_chat_store(ws.paths)
    ws.paths.chat_started.write_text("", encoding="utf-8")
    (ws.paths.preview_dir / "C1").mkdir(parents=True)
    (ws.paths.preview_dir / "C1" / "p1_c0.png").write_bytes(b"png")
    (ws.paths.outputs_dir / "C1.png").write_bytes(b"png")

    path = ws.transcribe(force=True)

    assert json.loads(path.read_text(encoding="utf-8")) == _fake_transcribe(path)
    assert not ws.paths.suggestions.exists()
    assert not ws.paths.reviewed.exists()
    assert not ws.paths.cuts.exists()
    assert not ws.paths.panels.exists()
    assert not ws.paths.render.exists()
    assert not ws.paths.chat_started.exists()
    assert ws.paths.chat.is_dir()
    assert not ws.paths.preview_dir.exists()
    assert list(ws.paths.outputs_dir.glob("*.png")) == []
    assert ws.paths.current_video is not None


def test_transcribe_failure_keeps_the_previous_state(tmp_path: Path, make_workspace):
    def fail(video):
        raise RuntimeError("boom")

    ws = make_workspace(transcribe_fn=fail)
    ws.start_new_run(_source(tmp_path))
    old = [{"start": 0.0, "end": 1.0, "text": "old"}]
    _write_json(ws.paths.transcript, old)
    _write_json(ws.paths.cuts, [{"id": "C1"}])

    with pytest.raises(TranscriptionError):
        ws.transcribe(force=True)

    assert json.loads(ws.paths.transcript.read_text(encoding="utf-8")) == old
    assert ws.paths.cuts.is_file()
    assert list(ws.paths.transcripts_dir.glob(".transcript-*")) == []


def test_transcribe_invalid_output_keeps_the_previous_state(
    tmp_path: Path, make_workspace
):
    ws = make_workspace(transcribe_fn=lambda video: [])
    ws.start_new_run(_source(tmp_path))
    old = [{"start": 0.0, "end": 1.0, "text": "old"}]
    _write_json(ws.paths.transcript, old)

    with pytest.raises(TranscriptionError):
        ws.transcribe(force=True)

    assert json.loads(ws.paths.transcript.read_text(encoding="utf-8")) == old


def test_clear_chat_preserves_video_transcript_and_settings(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path))
    ws.transcribe()
    ws.paths.settings.write_text('{"max_video_seconds": 300}', encoding="utf-8")
    _write_json(ws.paths.suggestions, [{"id": "S1"}])
    _write_json(ws.paths.cuts, [{"id": "C1"}])
    _write_json(ws.paths.panels, [{"cut_id": "C1"}])
    _write_json(ws.paths.render, [{"cut_id": "C1"}])
    _write_chat_store(ws.paths)
    ws.paths.chat_started.write_text("", encoding="utf-8")
    (ws.paths.preview_dir / "C1").mkdir(parents=True)
    (ws.paths.preview_dir / "C1" / "p1_c0.png").write_bytes(b"png")
    (ws.paths.outputs_dir / "C1.png").write_bytes(b"png")

    removed = ws.clear_chat()

    assert ws.paths.current_video is not None
    assert ws.paths.transcript.is_file()
    assert ws.paths.settings.is_file()
    assert not ws.paths.suggestions.exists()
    assert not ws.paths.cuts.exists()
    assert not ws.paths.panels.exists()
    assert not ws.paths.render.exists()
    assert not ws.paths.chat_started.exists()
    assert ws.paths.chat.is_dir()
    assert not ws.paths.preview_dir.exists()
    assert list(ws.paths.outputs_dir.glob("*.png")) == []
    assert ws.paths.chat not in removed


def test_start_chat_marks_started_and_clears_derived_artifacts(
    tmp_path: Path, make_workspace
):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path))
    ws.transcribe()
    _write_json(ws.paths.suggestions, [{"id": "S1"}])
    _write_json(ws.paths.cuts, [{"id": "C1"}])
    _write_chat_store(ws.paths)

    marker = ws.start_chat()

    assert marker == ws.paths.chat_started
    assert marker.is_file()
    assert ws.state()["chat"]["started"] is True
    assert ws.paths.current_video is not None
    assert ws.paths.transcript.is_file()
    assert not ws.paths.suggestions.exists()
    assert not ws.paths.cuts.exists()


def test_reset_removes_the_run_and_preserves_settings(tmp_path: Path, make_workspace):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path))
    ws.transcribe()
    ws.paths.settings.write_text('{"max_video_seconds": 300}', encoding="utf-8")
    _write_chat_store(ws.paths)
    ws.paths.chat_started.write_text("", encoding="utf-8")

    ws.reset()

    assert ws.paths.current_video is None
    assert not ws.paths.transcript.exists()
    assert not ws.paths.chat_started.exists()
    assert ws.paths.chat.is_dir()
    assert ws.paths.settings.is_file()


def test_mutations_reject_concurrent_run_operations(tmp_path: Path, make_workspace):
    seen: list[str] = []
    holder: dict[str, RunWorkspace] = {}

    def transcribe(video):
        with pytest.raises(RunBusyError):
            holder["ws"].clear_chat()
        seen.append("busy")
        return _fake_transcribe(video)

    ws = make_workspace(transcribe_fn=transcribe)
    holder["ws"] = ws
    ws.start_new_run(_source(tmp_path))

    ws.transcribe()

    assert seen == ["busy"]


def test_state_uses_the_active_video_metadata(tmp_path: Path, make_workspace, monkeypatch):
    ws = make_workspace()
    ws.start_new_run(_source(tmp_path))
    monkeypatch.setattr(
        state_mod,
        "probe_video",
        lambda path: VideoInfo(duration=42.0, width=1080, height=1920),
    )

    state = ws.state()

    assert state["video"]["path"] == "data/videos/current.mp4"
    assert state["video"]["duration"] == 42.0
    assert state["video"]["width"] == 1080
    assert state["video"]["height"] == 1920
