import json
from pathlib import Path

import pytest

import kairo.run.state as state_mod
from kairo.run.errors import InvalidVideoError
from kairo.run.paths import RunPaths
from kairo.run.state import VideoInfo, load_run_state, probe_video


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_empty_run_state_reports_nothing_configured(tmp_path: Path):
    state = load_run_state(RunPaths(root=tmp_path))

    assert state["video"] == {
        "path": None,
        "exists": False,
        "duration": None,
        "width": None,
        "height": None,
    }
    assert state["transcript"] == {
        "path": "data/transcripts/transcript.json",
        "exists": False,
        "segments": 0,
    }
    assert state["review"] == {
        "suggestions": False,
        "reviewed": False,
        "pending": 0,
        "applied": 0,
        "rejected": 0,
        "active_segments": 0,
    }
    assert state["find"] == {
        "candidates": 0,
        "cuts": 0,
        "proposed": 0,
        "confirmed": 0,
        "discarded": 0,
    }
    assert state["panels"] == {"finalized": 0, "cut_ids": []}
    assert state["render"] == {"artifact": False, "previews": 0, "outputs": []}
    assert state["chat"] == {
        "path": "data/chat",
        "exists": False,
        "started": False,
    }


def test_populated_run_state_reports_artifacts_and_counts(
    tmp_path: Path, monkeypatch
):
    paths = RunPaths(root=tmp_path)
    video = paths.videos_dir / "current.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    monkeypatch.setattr(
        state_mod,
        "probe_video",
        lambda path: VideoInfo(duration=42.5, width=1080, height=1920),
    )

    _write_json(
        paths.transcript,
        [
            {"start": 0.0, "end": 2.0, "text": "one"},
            {"start": 2.0, "end": 4.0, "text": "two"},
        ],
    )
    _write_json(paths.reviewed, [{"start": 0.0, "end": 2.0, "text": "one"}])
    _write_json(
        paths.suggestions,
        [
            {"id": "S1", "status": "pending"},
            {"id": "S2", "status": "applied"},
            {"id": "S3", "status": "rejected"},
        ],
    )
    _write_json(
        paths.candidates,
        [
            {"id": "C1", "status": "confirmed"},
            {"id": "C2", "status": "discarded"},
        ],
    )
    _write_json(paths.cuts, [{"id": "C1"}])
    _write_json(paths.panels, [{"cut_id": "C1", "panels": []}])
    _write_json(paths.render, [{"cut_id": "C1"}])
    paths.chat.mkdir(parents=True, exist_ok=True)
    (paths.chat / "agno_sessions.json").write_text("[]", encoding="utf-8")
    paths.chat_started.write_text("", encoding="utf-8")

    preview = paths.preview_dir / "C1" / "p1_c0.png"
    preview.parent.mkdir(parents=True)
    preview.write_bytes(b"png")
    (preview.parent / "p1_c1.png").write_bytes(b"png")
    (paths.outputs_dir / "C1.png").write_bytes(b"png")

    state = load_run_state(paths)

    assert state["video"] == {
        "path": "data/videos/current.mp4",
        "exists": True,
        "duration": 42.5,
        "width": 1080,
        "height": 1920,
    }
    assert state["transcript"]["exists"] is True
    assert state["transcript"]["segments"] == 2
    assert state["review"] == {
        "suggestions": True,
        "reviewed": True,
        "pending": 1,
        "applied": 1,
        "rejected": 1,
        "active_segments": 1,
    }
    assert state["find"] == {
        "candidates": 2,
        "cuts": 1,
        "proposed": 0,
        "confirmed": 1,
        "discarded": 1,
    }
    assert state["panels"] == {"finalized": 1, "cut_ids": ["C1"]}
    assert state["render"] == {
        "artifact": True,
        "previews": 2,
        "outputs": ["data/outputs/C1.png"],
    }
    assert state["chat"] == {
        "path": "data/chat",
        "exists": True,
        "started": True,
    }


def test_malformed_json_is_tolerated(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    paths.transcripts_dir.mkdir(parents=True)
    paths.transcript.write_text("{not json", encoding="utf-8")
    paths.suggestions.write_text("{}", encoding="utf-8")

    state = load_run_state(paths)

    assert state["transcript"]["exists"] is True
    assert state["transcript"]["segments"] == 0
    assert state["review"]["pending"] == 0


def test_probe_failure_does_not_break_the_snapshot(tmp_path: Path, monkeypatch):
    paths = RunPaths(root=tmp_path)
    video = paths.videos_dir / "current.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    monkeypatch.setattr(
        state_mod, "probe_video", lambda path: (_ for _ in ()).throw(RuntimeError("bad"))
    )

    state = load_run_state(paths)

    assert state["video"]["exists"] is True
    assert state["video"]["duration"] is None


def test_probe_video_rejects_missing_file(tmp_path: Path):
    with pytest.raises(InvalidVideoError):
        probe_video(tmp_path / "missing.mp4")
