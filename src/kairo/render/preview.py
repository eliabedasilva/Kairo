"""Preview stage: N cropped candidate frames per panel plus the user's selection.

The preview artifact is `data/outputs/render.json` (the single render state
file). It records, for every confirmed cut in `data/transcripts/panels.json`,
the six panels with their verbatim captions, the candidate frames (timestamp,
score, face box, crop box, preview image path) and which candidate is selected.
Neither the panels file nor the transcripts are modified.
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from kairo.config.settings import PROJECT_ROOT, load_settings
from kairo.render.frames import (
    Candidate,
    FrameReader,
    clamp_candidate_count,
    extract_candidates,
)

__all__ = [
    "build_preview",
    "load_render_file",
    "render_path_for",
    "resolve_video_path",
    "save_render_file",
    "set_selection",
]

logger = logging.getLogger(__name__)

PANELS_PER_CUT = 6
MIN_PREVIEW_SIZE = 64

_CUT_FIELDS = {"cut_id", "start_segment", "end_segment", "start", "end", "panels"}
_PANEL_FIELDS = {"panel_index", "start", "end", "text"}
_INVALID_PATH_CHARS = set('<>:"/\\|?*')


def _clean_cut_id(cut_id: object) -> str:
    """Return a cut id usable as one path segment."""
    value = str(cut_id).strip()
    if (
        not value
        or value in {".", ".."}
        or value.endswith((" ", "."))
        or any(char in _INVALID_PATH_CHARS or ord(char) < 32 for char in value)
    ):
        raise ValueError(f"invalid cut_id: {cut_id!r}")
    return value


def render_path_for(outputs_dir: str | Path | None = None) -> Path:
    """Default render artifact path: `data/outputs/render.json`."""
    base = (
        Path(outputs_dir)
        if outputs_dir is not None
        else PROJECT_ROOT / "data" / "outputs"
    )
    return base / "render.json"


def resolve_video_path(*, videos_dir: str | Path | None = None) -> Path:
    """Find the single active `data/videos/current.*` video."""
    base = (
        Path(videos_dir)
        if videos_dir is not None
        else PROJECT_ROOT / "data" / "videos"
    )
    candidates = sorted(base.glob("current.*"))
    if not candidates:
        raise FileNotFoundError(
            f"no active video found; expected {base / 'current.*'}"
        )
    if len(candidates) > 1:
        listed = ", ".join(str(path) for path in candidates)
        raise ValueError(f"multiple active videos found: {listed}")
    return candidates[0]


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _relative(path: Path) -> str:
    """Store paths relative to the project root so the artifact is portable."""
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_panels(path: Path) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"panels file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"panels file must contain a non-empty list of cuts: {path}")

    cuts: list[dict] = []
    for index, cut in enumerate(raw):
        if not isinstance(cut, dict) or not _CUT_FIELDS.issubset(cut):
            raise ValueError(f"invalid cut at index {index}: missing {_CUT_FIELDS}")
        try:
            cut_id = _clean_cut_id(cut["cut_id"])
        except ValueError as exc:
            raise ValueError(f"invalid cut at index {index}: {exc}") from exc
        panels = cut["panels"]
        if not isinstance(panels, list) or len(panels) != PANELS_PER_CUT:
            count = len(panels) if isinstance(panels, list) else "non-list"
            raise ValueError(f"cut {cut_id} must have {PANELS_PER_CUT} panels (got {count})")
        normalized: list[dict] = []
        for panel in panels:
            if not isinstance(panel, dict) or not _PANEL_FIELDS.issubset(panel):
                raise ValueError(f"cut {cut_id} has an invalid panel: {panel}")
            normalized.append(
                {
                    "panel_index": int(panel["panel_index"]),
                    "start_segment": panel.get("start_segment"),
                    "end_segment": panel.get("end_segment"),
                    "start": float(panel["start"]),
                    "end": float(panel["end"]),
                    "text": str(panel["text"]),
                }
            )
        cuts.append(
            {
                "cut_id": cut_id,
                "start_segment": cut.get("start_segment"),
                "end_segment": cut.get("end_segment"),
                "start": float(cut["start"]),
                "end": float(cut["end"]),
                "title": str(cut.get("title") or ""),
                "panels": normalized,
            }
        )
    return cuts


def _candidate_entry(
    candidate: Candidate, index: int, image_path: Path
) -> dict:
    face = candidate.face
    return {
        "index": index,
        "timestamp": round(float(candidate.timestamp), 3),
        "score": round(float(candidate.score), 2),
        "face_box": list(face.box) if face is not None else None,
        "crop_box": list(candidate.crop_box),
        "fallback": candidate.fallback,
        "image": _relative(image_path),
    }


def build_preview(
    video_path: str | Path,
    transcript_path: str | Path,
    panels_path: str | Path,
    render_path: str | Path | None = None,
    *,
    candidate_count: int | None = None,
    preview_size: int | None = None,
    output_dir: str | Path | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """Build the preview artifacts for every confirmed cut and persist the state.

    Candidate images are cropped with the panel crop rule and resized to
    `preview_size` (default from settings). Re-running rebuilds everything from
    scratch and resets the selections to the highest-score candidate.
    """
    settings = load_settings()
    count = clamp_candidate_count(
        candidate_count if candidate_count is not None else settings.render_candidate_count
    )
    size = int(preview_size if preview_size is not None else settings.render_preview_size)
    if size < MIN_PREVIEW_SIZE:
        raise ValueError(f"preview_size must be >= {MIN_PREVIEW_SIZE} (got {size})")

    transcript = Path(transcript_path)
    if not transcript.is_file():
        raise FileNotFoundError(f"transcript file not found: {transcript}")
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError(f"video file not found: {video}")

    cuts = _load_panels(Path(panels_path))
    artifact_path = (
        Path(render_path) if render_path is not None else render_path_for()
    )
    base_output = (
        Path(output_dir)
        if output_dir is not None
        else PROJECT_ROOT / "data" / "outputs" / "preview"
    )

    artifact: list[dict] = []
    total_panels = sum(len(cut["panels"]) for cut in cuts)
    completed_panels = 0
    if on_progress is not None:
        on_progress(0, total_panels)
    with FrameReader(video) as frame_reader:
        for cut in cuts:
            cut_dir = base_output / cut["cut_id"]
            cut_dir.mkdir(parents=True, exist_ok=True)
            panels: list[dict] = []
            for panel in cut["panels"]:
                candidates = extract_candidates(
                    video,
                    panel["start"],
                    panel["end"],
                    n=count,
                    frame_reader=frame_reader,
                )
                entries: list[dict] = []
                for index, candidate in enumerate(candidates):
                    image_path = cut_dir / f"p{panel['panel_index']}_c{index}.png"
                    candidate.image.resize((size, size)).save(image_path)
                    entries.append(_candidate_entry(candidate, index, image_path))
                best = max(range(len(entries)), key=lambda idx: entries[idx]["score"])
                panels.append(
                    {
                        **panel,
                        "selected": best,
                        "selected_timestamp": entries[best]["timestamp"],
                        "candidates": entries,
                    }
                )
                completed_panels += 1
                if on_progress is not None:
                    on_progress(completed_panels, total_panels)
            artifact.append({**cut, "panels": panels, "output": None})

    _write_json(artifact_path, artifact)
    return artifact


def load_render_file(render_path: str | Path) -> list[dict]:
    """Read an existing `data/outputs/render.json`."""
    path = Path(render_path)
    if not path.is_file():
        raise FileNotFoundError(f"render file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"render file must contain a list of cuts: {path}")
    return raw


def save_render_file(render_path: str | Path, artifact: list[dict]) -> None:
    """Persist a render artifact (used by the preview and the compose stage)."""
    _write_json(Path(render_path), artifact)


def _stale_output_path(render_path: Path, cut: dict) -> Path | None:
    """Locate the final PNG invalidated by a frame change.

    Only a path directly inside the artifact's own directory is accepted, so a
    stale or tampered artifact cannot delete files elsewhere. The recorded
    `output` is preferred; otherwise the sibling `<cut_id>.png` is used.
    """
    render_dir = render_path.resolve().parent
    recorded = cut.get("output")
    if recorded:
        candidate = Path(str(recorded))
        if not candidate.is_absolute():
            candidate = PROJECT_ROOT / candidate
        resolved = candidate.resolve()
        if resolved.parent == render_dir:
            return resolved
    try:
        cut_id = _clean_cut_id(cut.get("cut_id"))
    except ValueError:
        return None
    return render_dir / f"{cut_id}.png"


def _unlink_output(target: Path) -> None:
    try:
        target.unlink(missing_ok=True)
    except OSError:
        logger.warning("could not remove stale output: %s", target, exc_info=True)


def set_selection(
    render_path: str | Path,
    cut_id: str,
    panel_index: int,
    candidate_index: int,
) -> list[dict]:
    """Select a candidate frame for one panel and persist the artifact."""
    path = Path(render_path)
    artifact = load_render_file(path)

    cut = next((item for item in artifact if item.get("cut_id") == cut_id), None)
    if cut is None:
        raise ValueError(f"unknown cut_id in render file: {cut_id}")
    panel = next(
        (item for item in cut["panels"] if int(item.get("panel_index", 0)) == int(panel_index)),
        None,
    )
    if panel is None:
        raise ValueError(f"unknown panel_index {panel_index} for cut {cut_id}")
    candidates = panel["candidates"]
    if not 0 <= int(candidate_index) < len(candidates):
        raise ValueError(
            f"candidate_index must be between 0 and {len(candidates) - 1} "
            f"(got {candidate_index})"
        )

    # A frame change invalidates the final image rendered from the old choice.
    stale = _stale_output_path(path, cut) if cut.get("output") else None
    panel["selected"] = int(candidate_index)
    panel["selected_timestamp"] = candidates[int(candidate_index)]["timestamp"]
    cut["output"] = None
    save_render_file(path, artifact)
    if stale is not None:
        _unlink_output(stale)
    return artifact


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the render preview for the confirmed cuts of a transcript."
    )
    parser.add_argument(
        "--transcript",
        default=str(PROJECT_ROOT / "data" / "transcripts" / "transcript.json"),
        help="source transcript JSON (default: data/transcripts/transcript.json)",
    )
    parser.add_argument("--panels", default=None, help="panels JSON (default: data/transcripts/panels.json)")
    parser.add_argument("--video", default=None, help="source video (default: data/videos/current.*)")
    parser.add_argument("--render", default=None, help="render artifact path")
    parser.add_argument("--count", type=int, default=None, help="candidates per panel")
    parser.add_argument("--size", type=int, default=None, help="preview image size")
    parser.add_argument("--out", default=None, help="preview images directory")
    args = parser.parse_args()

    transcript = Path(args.transcript)
    panels = Path(args.panels) if args.panels else transcript.with_name("panels.json")
    video = Path(args.video) if args.video else resolve_video_path()
    artifact = build_preview(
        video,
        transcript,
        panels,
        args.render,
        candidate_count=args.count,
        preview_size=args.size,
        output_dir=args.out,
    )
    total = sum(len(panel["candidates"]) for cut in artifact for panel in cut["panels"])
    print(f"video: {video}")
    print(f"cuts: {len(artifact)} | panels: {sum(len(c['panels']) for c in artifact)} | images: {total}")
    print(f"artifact: {render_path_for() if args.render is None else args.render}")
    for cut in artifact:
        selected = ", ".join(
            f"P{panel['panel_index']}@{panel['selected_timestamp']:.2f}s"
            for panel in cut["panels"]
        )
        print(f"  {cut['cut_id']}: {selected}")


if __name__ == "__main__":
    sys.exit(_main())
