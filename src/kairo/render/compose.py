"""Final stage: compose the 1080x1620 2x3 grid from the selected preview frames.

This stage is deterministic and LLM-free: it reads `<name>.render.json`, re-extracts
the frame of each panel at its `selected_timestamp` in native resolution, applies
the same panel crop rule used by the preview, and composes the grid with
`render_grid`. The artifact's `output` field is updated with the PNG path.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from kairo.config.settings import PROJECT_ROOT
from kairo.render.face import Face, detect_face
from kairo.render.frames import crop_panel, extract_frame
from kairo.render.grid import render_grid
from kairo.render.preview import load_render_file, save_render_file

__all__ = [
    "GRID_HEIGHT",
    "GRID_WIDTH",
    "PANELS_PER_CUT",
    "render_all",
    "render_cut",
    "render_output_path",
]

GRID_WIDTH = 1080
GRID_HEIGHT = 1620
PANELS_PER_CUT = 6


def _render_name(render_path: str | Path) -> str:
    """`breaking-bad.render.json` -> `breaking-bad`."""
    name = Path(render_path).stem
    return name.removesuffix(".render")


def render_output_path(
    render_path: str | Path, cut_id: str, output_dir: str | Path | None = None
) -> Path:
    """Final PNG path: `data/outputs/<name>/<cut_id>.png` by default."""
    base = (
        Path(output_dir)
        if output_dir is not None
        else PROJECT_ROOT / "data" / "outputs" / _render_name(render_path)
    )
    return base / f"{cut_id}.png"


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _find_cut(artifact: list[dict], cut_id: str) -> dict:
    cut = next((item for item in artifact if item.get("cut_id") == cut_id), None)
    if cut is None:
        raise ValueError(f"render file has no cut '{cut_id}'")
    return cut


def _ordered_panels(cut: dict) -> list[dict]:
    panels = cut.get("panels")
    if not isinstance(panels, list) or len(panels) != PANELS_PER_CUT:
        count = len(panels) if isinstance(panels, list) else "non-list"
        raise ValueError(
            f"cut {cut.get('cut_id')} has {count} panels (expected {PANELS_PER_CUT})"
        )
    ordered = sorted(panels, key=lambda panel: int(panel.get("panel_index", 0)))
    indexes = [int(panel.get("panel_index", 0)) for panel in ordered]
    if indexes != list(range(1, PANELS_PER_CUT + 1)):
        raise ValueError(f"cut {cut.get('cut_id')} panel_index must be 1..6 (got {indexes})")
    return ordered


def _panel_timestamp(cut: dict, panel: dict) -> float:
    timestamp = panel.get("selected_timestamp")
    if timestamp is None:
        raise ValueError(
            f"cut {cut.get('cut_id')} panel {panel.get('panel_index')} has no selected frame"
        )
    return float(timestamp)


def _compose_frames(
    video_path: str | Path,
    cut: dict,
    *,
    face_detector: Callable[[Image.Image], Face | None] | None = None,
) -> tuple[list[Image.Image], list[str]]:
    detector = face_detector or detect_face
    frames: list[Image.Image] = []
    captions: list[str] = []
    for panel in _ordered_panels(cut):
        timestamp = _panel_timestamp(cut, panel)
        frame = extract_frame(video_path, timestamp)
        frames.append(crop_panel(frame, detector(frame)))
        captions.append(str(panel.get("text", "")))
    return frames, captions


def render_cut(
    video_path: str | Path,
    render_path: str | Path,
    cut_id: str,
    *,
    output_dir: str | Path | None = None,
    face_detector: Callable[[Image.Image], Face | None] | None = None,
) -> Path:
    """Compose and save the final PNG for one cut, updating `output` in the artifact."""
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError(f"video file not found: {video}")
    path = Path(render_path)
    artifact = load_render_file(path)
    cut = _find_cut(artifact, cut_id)

    frames, captions = _compose_frames(video, cut, face_detector=face_detector)
    image = render_grid(frames, captions, GRID_WIDTH, GRID_HEIGHT)

    target = render_output_path(path, cut_id, output_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)

    cut["output"] = _relative(target)
    save_render_file(path, artifact)
    return target


def render_all(
    video_path: str | Path,
    render_path: str | Path,
    *,
    output_dir: str | Path | None = None,
    face_detector: Callable[[Image.Image], Face | None] | None = None,
) -> list[Path]:
    """Render every cut in the artifact and return the written PNG paths."""
    path = Path(render_path)
    artifact = load_render_file(path)
    if not artifact:
        raise ValueError(f"render file has no cuts: {path}")
    return [
        render_cut(
            video_path,
            path,
            str(cut["cut_id"]),
            output_dir=output_dir,
            face_detector=face_detector,
        )
        for cut in artifact
    ]


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Render the final 2x3 PNGs from a render artifact's selections."
    )
    parser.add_argument("--render", required=True, help="render artifact JSON")
    parser.add_argument("--video", required=True, help="source video")
    parser.add_argument("--cut", default=None, help="render only this cut_id")
    parser.add_argument("--out", default=None, help="output directory")
    args = parser.parse_args()

    if args.cut:
        targets = [
            render_cut(args.video, args.render, args.cut, output_dir=args.out)
        ]
    else:
        targets = render_all(args.video, args.render, output_dir=args.out)
    for target in targets:
        print(f"{target} ({Image.open(target).size[0]}x{Image.open(target).size[1]})")


if __name__ == "__main__":
    _main()
