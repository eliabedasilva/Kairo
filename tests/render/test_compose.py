import json
from pathlib import Path

import pytest
from PIL import Image

import kairo.render.compose as compose_mod
import kairo.render.frames as frames_mod
import kairo.render.preview as preview_mod
from kairo.render.compose import render_all, render_cut, render_output_path
from kairo.render.face import Face
from kairo.render.preview import build_preview, load_render_file


def _cut(cut_id: str = "C1", selected: int = 0) -> dict:
    return {
        "cut_id": cut_id,
        "start_segment": 0,
        "end_segment": 11,
        "start": 0.0,
        "end": 12.0,
        "title": "Cut",
        "output": None,
        "panels": [
            {
                "panel_index": index + 1,
                "start_segment": index * 2,
                "end_segment": index * 2 + 1,
                "start": float(index * 2),
                "end": float(index * 2 + 2),
                "text": f"caption {index + 1}",
                "selected": selected,
                "selected_timestamp": float(index * 2) + 0.75,
                "candidates": [
                    {
                        "index": 0,
                        "timestamp": float(index * 2) + 0.75,
                        "score": 100.0,
                        "face_box": None,
                        "crop_box": [60, 0, 260, 200],
                        "fallback": True,
                        "image": f"data/outputs/preview/{cut_id}/p{index + 1}_c0.png",
                    }
                ],
            }
            for index in range(6)
        ],
    }


def _write_render(path: Path, cuts: list[dict]) -> list[dict]:
    path.write_text(json.dumps(cuts, ensure_ascii=False), encoding="utf-8")
    return cuts


def _frame(timestamp: float) -> Image.Image:
    return Image.new("RGB", (320, 200), (round(timestamp * 10) % 256, 0, 0))


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch) -> dict[str, Path]:
    monkeypatch.setattr(compose_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(preview_mod, "PROJECT_ROOT", tmp_path)
    def frame_provider(video, ts):
        return _frame(ts)

    monkeypatch.setattr(frames_mod, "extract_frame", frame_provider)
    monkeypatch.setattr(compose_mod, "extract_frame", frame_provider)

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
    monkeypatch.setattr(frames_mod, "detect_face", lambda image: None)
    monkeypatch.setattr(compose_mod, "detect_face", lambda image: None)
    video = tmp_path / "data" / "videos" / "clip.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"fake")
    render = tmp_path / "data" / "outputs" / "render.json"
    render.parent.mkdir(parents=True, exist_ok=True)
    return {"root": tmp_path, "video": video, "render": render}


def test_render_cut_composes_grid_with_ordered_verbatim_captions(workspace, monkeypatch):
    _write_render(workspace["render"], [_cut()])
    calls: list[tuple[int, list[Image.Image], list[str]]] = []
    real_render_grid = compose_mod.render_grid

    def spy(frames, captions, width, height):
        calls.append((len(frames), list(frames), list(captions)))
        return real_render_grid(frames, captions, width, height)

    monkeypatch.setattr(compose_mod, "render_grid", spy)

    target = render_cut(workspace["video"], workspace["render"], "C1")

    assert target == workspace["root"] / "data" / "outputs" / "C1.png"
    assert target.is_file()
    assert Image.open(target).size == (1080, 1620)

    count, frames, captions = calls[0]
    assert count == 6
    assert captions == [f"caption {index}" for index in range(1, 7)]
    # Every frame arrives cropped to the panel square (320x200 -> 200x200).
    assert all(frame.size == (200, 200) for frame in frames)

    artifact = load_render_file(workspace["render"])
    assert artifact[0]["output"] == "data/outputs/C1.png"


def test_render_cut_uses_the_detector_for_the_crop(workspace, monkeypatch):
    _write_render(workspace["render"], [_cut()])
    face = Face(
        x=150, y=60, width=60, height=60, right_eye=(170, 80), left_eye=(190, 80), score=0.9
    )
    seen: list[Image.Image] = []

    def fake_detect(image):
        seen.append(image)
        return face

    target = render_cut(
        workspace["video"], workspace["render"], "C1", face_detector=fake_detect
    )

    assert target.is_file()
    assert len(seen) == 6


def test_render_all_renders_every_cut(workspace):
    _write_render(workspace["render"], [_cut("C1"), _cut("C2", selected=0)])

    targets = render_all(workspace["video"], workspace["render"])

    assert [path.name for path in targets] == ["C1.png", "C2.png"]
    artifact = load_render_file(workspace["render"])
    assert [cut["output"] for cut in artifact] == [
        "data/outputs/C1.png",
        "data/outputs/C2.png",
    ]


def test_render_is_idempotent(workspace):
    _write_render(workspace["render"], [_cut()])

    first = render_cut(workspace["video"], workspace["render"], "C1")
    second = render_cut(workspace["video"], workspace["render"], "C1")

    assert first == second
    assert len(list((workspace["root"] / "data" / "outputs").glob("*.png"))) == 1
    assert len(load_render_file(workspace["render"])) == 1


def test_render_cut_rejects_invalid_state(workspace):
    _write_render(workspace["render"], [_cut()])

    with pytest.raises(ValueError, match="render file has no cut 'C9'"):
        render_cut(workspace["video"], workspace["render"], "C9")

    with pytest.raises(FileNotFoundError, match="video file not found"):
        render_cut(workspace["root"] / "nope.mp4", workspace["render"], "C1")

    broken = _cut()
    broken["panels"][2]["selected_timestamp"] = None
    _write_render(workspace["render"], [broken])
    with pytest.raises(ValueError, match="panel 3 has no selected frame"):
        render_cut(workspace["video"], workspace["render"], "C1")

    _write_render(workspace["render"], [_cut()])
    short = _cut()
    short["panels"] = short["panels"][:5]
    _write_render(workspace["render"], [short])
    with pytest.raises(ValueError, match="has 5 panels"):
        render_cut(workspace["video"], workspace["render"], "C1")

    with pytest.raises(ValueError, match="render file has no cuts"):
        empty = workspace["root"] / "data" / "outputs" / "empty.render.json"
        _write_render(empty, [])
        render_all(workspace["video"], empty)


def test_render_cut_requires_an_existing_render_file(workspace):
    with pytest.raises(FileNotFoundError, match="render file not found"):
        render_cut(workspace["video"], workspace["root"] / "missing.render.json", "C1")


def test_render_output_path_defaults_to_outputs_dir(workspace):
    assert render_output_path("C1") == workspace["root"] / "data" / "outputs" / "C1.png"


def test_preview_then_render_end_to_end(workspace, monkeypatch):
    panels = [
        {
            "cut_id": "C1",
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
                    "words": 2,
                    "text": f"line {index + 1}",
                }
                for index in range(6)
            ],
        }
    ]
    panels_path = workspace["root"] / "data" / "transcripts" / "panels.json"
    panels_path.parent.mkdir(parents=True, exist_ok=True)
    panels_path.write_text(json.dumps(panels, ensure_ascii=False), encoding="utf-8")
    transcript = workspace["root"] / "data" / "transcripts" / "transcript.json"
    transcript.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(
        preview_mod,
        "load_settings",
        lambda path=None: __import__(
            "kairo.config.settings", fromlist=["Settings"]
        ).Settings(render_candidate_count=2, render_preview_size=64),
    )

    build_preview(
        workspace["video"],
        transcript,
        panels_path,
        workspace["render"],
    )
    targets = render_all(workspace["video"], workspace["render"])

    assert len(targets) == 1
    assert Image.open(targets[0]).size == (1080, 1620)
    artifact = load_render_file(workspace["render"])
    assert artifact[0]["panels"][0]["selected"] in (0, 1)
    assert artifact[0]["output"] == "data/outputs/C1.png"
