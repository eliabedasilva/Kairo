import json
from pathlib import Path

import pytest
from PIL import Image

import kairo.render.frames as frames_mod
import kairo.render.preview as preview_mod
from kairo.render.face import Face
from kairo.render.preview import (
    build_preview,
    load_render_file,
    render_path_for,
    resolve_video_path,
    set_selection,
)


def _write_transcript(path: Path) -> None:
    path.write_text(
        json.dumps([{"start": 0.0, "end": 2.0, "text": "hello"}], ensure_ascii=False),
        encoding="utf-8",
    )


def _panels(cut_id: str = "C1", count: int = 6) -> list[dict]:
    return [
        {
            "cut_id": cut_id,
            "start_segment": 0,
            "end_segment": 11,
            "start": 0.0,
            "end": 12.0,
            "title": "Cut",
            "reason": "approved",
            "panels": [
                {
                    "panel_index": index + 1,
                    "start_segment": index * 2,
                    "end_segment": index * 2 + 1,
                    "start": float(index * 2),
                    "end": float(index * 2 + 2),
                    "words": 1,
                    "text": f"line {index + 1}",
                }
                for index in range(count)
            ],
        }
    ]


def _write_panels(path: Path, cut_id: str = "C1", count: int = 6) -> list[dict]:
    payload = _panels(cut_id, count)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def _face(x: int = 150, y: int = 60, w: int = 60, h: int = 60) -> Face:
    return Face(
        x=x,
        y=y,
        width=w,
        height=h,
        right_eye=(x + 20, y + 20),
        left_eye=(x + 40, y + 20),
        score=0.9,
    )


def _frame(timestamp: float) -> Image.Image:
    return Image.new("RGB", (320, 200), (round(timestamp * 10) % 256, 0, 0))


def _patch_frames(monkeypatch, face_after: float | None = None) -> None:
    """Fake the video: solid frames; optionally a face only after `face_after` seconds."""

    class _FakeReader:
        def __init__(self, video):
            self.video = video

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return None

        def frames_at(self, timestamps):
            return {float(ts): _frame(float(ts)) for ts in timestamps}

    monkeypatch.setattr(preview_mod, "FrameReader", _FakeReader)

    def fake_detect(image):
        if face_after is None:
            return None
        red = image.getpixel((0, 0))[0]
        return _face() if red > round(face_after * 10) % 256 else None

    monkeypatch.setattr(frames_mod, "detect_face", fake_detect)


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch) -> dict[str, Path]:
    """A tmp project root so preview images land under data/outputs as in production."""
    monkeypatch.setattr(preview_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("KAIRO_RENDER_CANDIDATE_COUNT", raising=False)
    monkeypatch.delenv("KAIRO_RENDER_PREVIEW_SIZE", raising=False)
    monkeypatch.setattr(
        preview_mod,
        "load_settings",
        lambda path=None: __import__(
            "kairo.config.settings", fromlist=["Settings"]
        ).Settings(render_candidate_count=5, render_preview_size=540),
    )
    transcript = tmp_path / "data" / "transcripts" / "clip.json"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    _write_transcript(transcript)
    panels = transcript.with_name("clip.panels.json")
    _write_panels(panels)
    video = tmp_path / "data" / "videos" / "clip.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"fake")
    return {"root": tmp_path, "transcript": transcript, "panels": panels, "video": video}


def test_build_preview_writes_artifact_and_cropped_images(workspace, monkeypatch):
    _patch_frames(monkeypatch)
    panels_before = workspace["panels"].read_text(encoding="utf-8")

    artifact = build_preview(
        workspace["video"],
        workspace["transcript"],
        workspace["panels"],
        preview_size=120,
    )

    assert len(artifact) == 1
    cut = artifact[0]
    assert cut["cut_id"] == "C1"
    assert cut["output"] is None
    assert len(cut["panels"]) == 6

    artifact_path = render_path_for()
    assert artifact_path.is_file()
    assert json.loads(artifact_path.read_text(encoding="utf-8")) == artifact

    for panel in cut["panels"]:
        assert len(panel["candidates"]) == 5
        times = [candidate["timestamp"] for candidate in panel["candidates"]]
        assert times == sorted(times)
        assert all(panel["start"] <= ts <= panel["end"] for ts in times)
        assert panel["selected"] in range(len(panel["candidates"]))
        assert panel["selected_timestamp"] == panel["candidates"][panel["selected"]]["timestamp"]
        for candidate in panel["candidates"]:
            image_path = workspace["root"] / candidate["image"]
            assert image_path.is_file()
            assert Image.open(image_path).size == (120, 120)
            assert candidate["image"].startswith("data/outputs/preview/C1/p")
            assert candidate["fallback"] is True
            assert candidate["face_box"] is None

    assert workspace["panels"].read_text(encoding="utf-8") == panels_before


def test_build_preview_preselects_the_highest_score_candidate(workspace, monkeypatch):
    # Only frames after 1.0s carry a face, so they win the +300 bonus.
    _patch_frames(monkeypatch, face_after=1.0)

    artifact = build_preview(
        workspace["video"],
        workspace["transcript"],
        workspace["panels"],
        preview_size=120,
    )

    panel = artifact[0]["panels"][0]
    selected = panel["candidates"][panel["selected"]]
    assert selected["face_box"] is not None
    assert selected["fallback"] is False
    assert selected["timestamp"] > 1.0


def test_build_preview_respects_explicit_count_and_size(workspace, monkeypatch):
    _patch_frames(monkeypatch)

    artifact = build_preview(
        workspace["video"],
        workspace["transcript"],
        workspace["panels"],
        candidate_count=2,
        preview_size=64,
    )

    panel = artifact[0]["panels"][0]
    assert len(panel["candidates"]) == 2
    image_path = workspace["root"] / panel["candidates"][0]["image"]
    assert Image.open(image_path).size == (64, 64)


def test_build_preview_uses_settings_counts(workspace, monkeypatch):
    _patch_frames(monkeypatch)
    from kairo.config.settings import Settings

    monkeypatch.setattr(
        preview_mod,
        "load_settings",
        lambda path=None: Settings(render_candidate_count=3, render_preview_size=100),
    )

    artifact = build_preview(
        workspace["video"],
        workspace["transcript"],
        workspace["panels"],
    )

    panel = artifact[0]["panels"][0]
    assert len(panel["candidates"]) == 3
    assert Image.open(workspace["root"] / panel["candidates"][0]["image"]).size == (100, 100)


def test_build_preview_is_idempotent(workspace, monkeypatch):
    _patch_frames(monkeypatch)

    first = build_preview(
        workspace["video"], workspace["transcript"], workspace["panels"], preview_size=120
    )
    second = build_preview(
        workspace["video"], workspace["transcript"], workspace["panels"], preview_size=120
    )

    assert len(first) == len(second) == 1
    assert len(second[0]["panels"]) == 6


def test_build_preview_reports_panel_progress(workspace, monkeypatch):
    _patch_frames(monkeypatch)
    updates: list[tuple[int, int]] = []

    build_preview(
        workspace["video"],
        workspace["transcript"],
        workspace["panels"],
        preview_size=120,
        on_progress=lambda completed, total: updates.append((completed, total)),
    )

    assert updates == [(0, 6), (1, 6), (2, 6), (3, 6), (4, 6), (5, 6), (6, 6)]


def test_build_preview_rejects_invalid_inputs(workspace, monkeypatch):
    _patch_frames(monkeypatch)

    with pytest.raises(ValueError, match="must have 6 panels"):
        _write_panels(workspace["panels"], count=5)
        build_preview(workspace["video"], workspace["transcript"], workspace["panels"])

    _write_panels(workspace["panels"])
    with pytest.raises(ValueError, match="preview_size must be >= 64"):
        build_preview(
            workspace["video"], workspace["transcript"], workspace["panels"], preview_size=32
        )

    with pytest.raises(FileNotFoundError, match="transcript file not found"):
        build_preview(workspace["video"], workspace["root"] / "nope.json", workspace["panels"])

    with pytest.raises(FileNotFoundError, match="video file not found"):
        build_preview(workspace["root"] / "nope.mp4", workspace["transcript"], workspace["panels"])


def test_set_selection_updates_and_persists(workspace, monkeypatch):
    _patch_frames(monkeypatch)
    artifact = build_preview(
        workspace["video"], workspace["transcript"], workspace["panels"], preview_size=120
    )
    render_path = render_path_for()
    target = artifact[0]["panels"][1]["candidates"][2]
    artifact[0]["output"] = "data/outputs/C1.png"
    output = render_path.parent / "C1.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"png")
    preview_mod.save_render_file(render_path, artifact)

    updated = set_selection(render_path, "C1", 2, 2)
    panel = next(p for p in updated[0]["panels"] if p["panel_index"] == 2)

    assert panel["selected"] == 2
    assert panel["selected_timestamp"] == target["timestamp"]
    assert updated[0]["output"] is None
    reloaded = load_render_file(render_path)
    assert reloaded[0]["panels"][1]["selected"] == 2
    assert reloaded[0]["output"] is None

    with pytest.raises(ValueError, match="unknown cut_id"):
        set_selection(render_path, "C9", 1, 0)
    with pytest.raises(ValueError, match="unknown panel_index"):
        set_selection(render_path, "C1", 9, 0)
    with pytest.raises(ValueError, match="candidate_index must be between 0 and 4"):
        set_selection(render_path, "C1", 1, 5)
    with pytest.raises(ValueError, match="candidate_index must be between 0 and 4"):
        set_selection(render_path, "C1", 1, -1)


def test_set_selection_removes_the_stale_final_image(workspace, monkeypatch):
    _patch_frames(monkeypatch)
    artifact = build_preview(
        workspace["video"], workspace["transcript"], workspace["panels"], preview_size=120
    )
    render_path = render_path_for()
    output = render_path.parent / "C1.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"png")
    artifact[0]["output"] = "data/outputs/C1.png"
    preview_mod.save_render_file(render_path, artifact)

    updated = set_selection(render_path, "C1", 3, 1)

    assert updated[0]["output"] is None
    assert not output.exists()
    # Selecting again without a recorded output is a no-op, not an error.
    set_selection(render_path, "C1", 4, 1)
    assert not output.exists()


def test_set_selection_never_deletes_a_recorded_output_outside_the_artifact_dir(
    workspace, monkeypatch
):
    _patch_frames(monkeypatch)
    artifact = build_preview(
        workspace["video"], workspace["transcript"], workspace["panels"], preview_size=120
    )
    render_path = render_path_for()
    outside = workspace["root"] / "elsewhere" / "C1.png"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_bytes(b"png")
    artifact[0]["output"] = str(outside)
    preview_mod.save_render_file(render_path, artifact)

    set_selection(render_path, "C1", 2, 1)

    assert outside.exists()


def test_set_selection_survives_an_unremovable_stale_file(workspace, monkeypatch):
    _patch_frames(monkeypatch)
    artifact = build_preview(
        workspace["video"], workspace["transcript"], workspace["panels"], preview_size=120
    )
    render_path = render_path_for()
    blocked = render_path.parent / "C1.png"
    blocked.mkdir(parents=True, exist_ok=True)
    artifact[0]["output"] = "data/outputs/C1.png"
    preview_mod.save_render_file(render_path, artifact)

    updated = set_selection(render_path, "C1", 2, 1)

    assert updated[0]["output"] is None
    assert blocked.is_dir()


def test_build_preview_rejects_unsafe_cut_ids(workspace, monkeypatch):
    _patch_frames(monkeypatch)

    for cut_id in ("../escape", "a/b", "..", ""):
        _write_panels(workspace["panels"], cut_id=cut_id)
        with pytest.raises(ValueError, match="invalid cut_id"):
            build_preview(
                workspace["video"],
                workspace["transcript"],
                workspace["panels"],
                preview_size=120,
            )


def test_set_selection_requires_an_existing_render_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="render file not found"):
        set_selection(tmp_path / "missing.render.json", "C1", 1, 0)


def test_resolve_video_path_finds_the_single_current_video(tmp_path: Path):
    videos = tmp_path / "videos"
    videos.mkdir()
    current = videos / "current.mkv"
    current.write_bytes(b"fake")

    assert resolve_video_path(videos_dir=videos) == current

    (videos / "current.mp4").write_bytes(b"fake")
    with pytest.raises(ValueError, match="multiple active videos"):
        resolve_video_path(videos_dir=videos)

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError, match="no active video found"):
        resolve_video_path(videos_dir=empty)
