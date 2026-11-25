"""Read-only state snapshot and video probing for the active run."""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import cv2

from kairo.run.errors import InvalidVideoError
from kairo.run.paths import RunPaths
from kairo.transcript.segments import rehydrate_segments

__all__ = ["VideoInfo", "load_run_state", "probe_video"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VideoInfo:
    """Metadata read from the active video."""

    duration: float | None
    width: int | None
    height: int | None


def probe_video(path: str | Path) -> VideoInfo:
    """Read duration and dimensions with OpenCV, or raise `InvalidVideoError`."""
    video = Path(path)
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        capture.release()
        raise InvalidVideoError(f"cannot open video: {video}")

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    finally:
        capture.release()

    duration = frame_count / fps if fps > 0 and frame_count > 0 else None
    return VideoInfo(
        duration=round(duration, 3) if duration is not None else None,
        width=width or None,
        height=height or None,
    )


def _read_list(path: Path) -> list[dict]:
    """Read a JSON list of objects; missing or malformed files yield an empty list."""
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _status_counts(items: list[dict], statuses: tuple[str, ...]) -> dict[str, int]:
    return {
        status: sum(1 for item in items if item.get("status") == status)
        for status in statuses
    }


def _active_segment_count(transcript: list[dict], reviewed: list[dict]) -> int:
    if not transcript:
        return 0
    if not reviewed:
        return len(transcript)
    try:
        return len(rehydrate_segments(transcript, reviewed))
    except (KeyError, TypeError, ValueError):
        return 0


def load_run_state(paths: RunPaths) -> dict:
    """Return a JSON-serializable snapshot of the active run."""
    video_path = paths.current_video
    video_info: VideoInfo | None = None
    if video_path is not None:
        try:
            video_info = probe_video(video_path)
        except Exception:
            logger.warning("could not probe active video: %s", video_path, exc_info=True)

    transcript = _read_list(paths.transcript)
    suggestions = _read_list(paths.suggestions)
    reviewed = _read_list(paths.reviewed)
    candidates = _read_list(paths.candidates)
    cuts = _read_list(paths.cuts)
    panels = _read_list(paths.panels)

    review_counts = _status_counts(suggestions, ("pending", "applied", "rejected"))
    find_counts = _status_counts(candidates, ("proposed", "confirmed", "discarded"))
    previews = (
        len(list(paths.preview_dir.rglob("*.png")))
        if paths.preview_dir.is_dir()
        else 0
    )
    outputs = sorted(
        paths.relative(path)
        for path in paths.outputs_dir.glob("*.png")
        if path.is_file()
    )

    return {
        "video": {
            "path": paths.relative(video_path) if video_path is not None else None,
            "exists": video_path is not None,
            "duration": video_info.duration if video_info is not None else None,
            "width": video_info.width if video_info is not None else None,
            "height": video_info.height if video_info is not None else None,
        },
        "transcript": {
            "path": paths.relative(paths.transcript),
            "exists": paths.transcript.is_file(),
            "segments": len(transcript),
        },
        "review": {
            "suggestions": paths.suggestions.is_file(),
            "reviewed": paths.reviewed.is_file(),
            "pending": review_counts["pending"],
            "applied": review_counts["applied"],
            "rejected": review_counts["rejected"],
            "active_segments": _active_segment_count(transcript, reviewed),
        },
        "find": {
            "candidates": len(candidates),
            "cuts": len(cuts),
            "proposed": find_counts["proposed"],
            "confirmed": find_counts["confirmed"],
            "discarded": find_counts["discarded"],
        },
        "panels": {
            "finalized": len(panels),
            "cut_ids": [
                str(panel["cut_id"])
                for panel in panels
                if panel.get("cut_id") is not None
            ],
        },
        "render": {
            "artifact": paths.render.is_file(),
            "previews": previews,
            "outputs": outputs,
        },
        "chat": {
            "path": paths.relative(paths.chat),
            "exists": paths.chat.is_dir(),
            "started": paths.chat_started.is_file(),
        },
    }
