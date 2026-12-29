from pathlib import Path

import pytest

from kairo.run.errors import RunError
from kairo.run.paths import RunPaths


def test_fixed_paths_live_under_data(tmp_path: Path):
    paths = RunPaths(root=tmp_path)

    assert paths.data_dir == tmp_path / "data"
    assert paths.videos_dir == tmp_path / "data" / "videos"
    assert paths.transcripts_dir == tmp_path / "data" / "transcripts"
    assert paths.outputs_dir == tmp_path / "data" / "outputs"
    assert paths.transcript == paths.transcripts_dir / "transcript.json"
    assert paths.suggestions == paths.transcripts_dir / "suggestions.json"
    assert paths.reviewed == paths.transcripts_dir / "reviewed.json"
    assert paths.candidates == paths.transcripts_dir / "candidates.json"
    assert paths.cuts == paths.transcripts_dir / "cuts.json"
    assert paths.panel_candidates == paths.transcripts_dir / "panel_candidates.json"
    assert paths.panels == paths.transcripts_dir / "panels.json"
    assert paths.render == paths.outputs_dir / "render.json"
    assert paths.preview_dir == paths.outputs_dir / "preview"
    assert paths.chat == paths.data_dir / "chat"
    assert paths.settings == paths.data_dir / "settings.json"
    assert paths.output_for("C1") == paths.outputs_dir / "C1.png"


def test_current_video_is_none_or_single(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    assert paths.current_video is None

    video = paths.videos_dir / "current.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    assert paths.current_video == video

    (paths.videos_dir / "current.mov").write_bytes(b"video")
    with pytest.raises(RunError, match="multiple active videos"):
        _ = paths.current_video


def test_output_for_rejects_path_traversal(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    for value in ("", " ", "../C1", "dir/C1", "dir\\C1", ".", ".."):
        with pytest.raises(ValueError):
            paths.output_for(value)


def test_preview_image_builds_the_fixed_path(tmp_path: Path):
    paths = RunPaths(root=tmp_path)

    assert paths.preview_cut_dir("C1") == paths.preview_dir / "C1"
    assert (
        paths.preview_image("C1", 2, 3)
        == paths.preview_dir / "C1" / "p2_c3.png"
    )


def test_preview_image_rejects_invalid_inputs(tmp_path: Path):
    paths = RunPaths(root=tmp_path)

    for value in ("", " ", "../C1", "dir/C1", "dir\\C1", ".", ".."):
        with pytest.raises(ValueError):
            paths.preview_image(value, 1, 0)
    for panel in (0, 7, -1):
        with pytest.raises(ValueError):
            paths.preview_image("C1", panel, 0)
    with pytest.raises(ValueError):
        paths.preview_image("C1", 1, -1)


def test_relative_keeps_paths_inside_the_root_portable(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    inside = paths.transcripts_dir / "transcript.json"
    outside = tmp_path.parent / "outside.json"

    assert paths.relative(inside) == "data/transcripts/transcript.json"
    assert paths.relative(outside) == outside.resolve().as_posix()
