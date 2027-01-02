"""Frame extraction, candidate sampling, and the panel crop rule."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import cv2
import numpy as np
from PIL import Image

from kairo.render.face import Face, detect_face

__all__ = [
    "Candidate",
    "FrameReader",
    "clamp_candidate_count",
    "crop_panel",
    "crop_panel_box",
    "extract_best_frame",
    "extract_candidates",
    "extract_frame",
    "extract_frames",
    "list_candidates",
    "score_frame",
]

DEFAULT_CANDIDATE_COUNT = 5
MIN_CANDIDATE_COUNT = 1
MAX_CANDIDATE_COUNT = 10
DEFAULT_MARGIN = 0.15
DEFAULT_FACE_BONUS = 300.0
MAX_FORWARD_GAP_SECONDS = 6.0


@dataclass
class Candidate:
    """One sampled frame for a panel: timestamp, score, face, and cropped image."""

    timestamp: float
    score: float
    face: Face | None
    image: Image.Image
    crop_box: tuple[int, int, int, int]

    @property
    def fallback(self) -> bool:
        return self.face is None


def clamp_candidate_count(value: int | None, default: int = DEFAULT_CANDIDATE_COUNT) -> int:
    """Clamp the configurable candidate count to the supported range."""
    if value is None:
        return default
    return min(max(int(value), MIN_CANDIDATE_COUNT), MAX_CANDIDATE_COUNT)


def _to_gray(image: Image.Image) -> np.ndarray | None:
    """Image -> gray array, or None when conversion fails."""
    try:
        return cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    except (cv2.error, ValueError):
        return None


def _sharpness(gray: np.ndarray) -> float:
    """Variance of Laplacian: higher = sharper (less blur)."""
    try:
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())
    except cv2.error:
        return 0.0


def _brightness_penalty(gray: np.ndarray) -> float:
    """Heavy penalty for crushed-black or blown-out frames."""
    mean = float(gray.mean())
    if mean < 30.0 or mean > 225.0:
        return 150.0
    return 0.0


def score_frame(
    gray: np.ndarray, has_face: bool, face_bonus: float = DEFAULT_FACE_BONUS
) -> float:
    """Score a candidate: sharpness + face bonus - exposure penalty."""
    return _sharpness(gray) + (face_bonus if has_face else 0.0) - _brightness_penalty(gray)


def list_candidates(
    start: float, end: float, n: int = DEFAULT_CANDIDATE_COUNT, margin: float = DEFAULT_MARGIN
) -> list[float]:
    """Uniform timestamps inside [start, end] shrunk by margin (avoids cut transitions)."""
    start, end = float(start), float(end)
    if end < start:
        start, end = end, start
    duration = end - start
    if duration <= 0:
        return [start]
    count = max(1, min(int(n), MAX_CANDIDATE_COUNT))
    if duration < 0.8:
        count = min(count, 3)
    lo = start + duration * margin
    hi = end - duration * margin
    if hi <= lo:
        return [(start + end) / 2.0]
    if count == 1:
        return [(lo + hi) / 2.0]
    step = (hi - lo) / (count - 1)
    return [lo + i * step for i in range(count)]


class FrameReader:
    """Reusable video capture that groups nearby timestamps.

    Seeking on compressed video decodes from the previous keyframe, so opening
    the file and seeking for every sampled frame is very expensive. This reader
    keeps one capture open and advances sequentially with `grab()` when the next
    timestamp is close, seeking only when the gap is large or the request goes
    backwards.
    """

    def __init__(self, video: str | Path) -> None:
        self.video = Path(video)
        self._capture: cv2.VideoCapture | None = None
        self._fps = 30.0
        self._next_frame_index: int | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _ensure_capture(self) -> cv2.VideoCapture:
        if self._capture is None:
            capture = cv2.VideoCapture(str(self.video))
            if not capture.isOpened():
                capture.release()
                raise ValueError(f"cannot open video: {self.video}")
            fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
            self._capture = capture
            self._fps = fps if fps > 0 else 30.0
            self._next_frame_index = None
        return self._capture

    def frames_at(
        self, timestamps: Sequence[float]
    ) -> dict[float, Image.Image]:
        """Return RGB frames for the requested timestamps, skipping unreadables."""
        values = [float(timestamp) for timestamp in timestamps]
        ordered = sorted(set(values))
        if not ordered:
            return {}
        capture = self._ensure_capture()
        fps = self._fps
        max_gap_frames = max(1, round(fps * MAX_FORWARD_GAP_SECONDS))
        frames: dict[float, Image.Image] = {}
        for timestamp in ordered:
            target_index = max(0, round(max(0.0, timestamp) * fps))
            next_index = self._next_frame_index
            need_seek = (
                next_index is None
                or target_index < next_index
                or target_index - next_index > max_gap_frames
            )
            if need_seek:
                capture.set(cv2.CAP_PROP_POS_FRAMES, target_index)
                self._next_frame_index = target_index
            else:
                while (
                    self._next_frame_index is not None
                    and self._next_frame_index < target_index
                ):
                    if not capture.grab():
                        break
                    self._next_frame_index += 1
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            self._next_frame_index = target_index + 1
            frames[timestamp] = Image.fromarray(
                cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            )
        return frames

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        self._fps = 30.0
        self._next_frame_index = None


def extract_frames(
    video: str | Path, timestamps: Sequence[float]
) -> dict[float, Image.Image]:
    """Extract multiple frames from one video, reusing the capture when possible."""
    with FrameReader(video) as reader:
        return reader.frames_at(timestamps)


def extract_frame(video: str | Path, timestamp: float) -> Image.Image:
    """Grab the frame at timestamp (seconds) as RGB image."""
    target = float(timestamp)
    with FrameReader(video) as reader:
        reader._ensure_capture()
        frames = reader.frames_at([target])
    frame = frames.get(target)
    if frame is None:
        raise ValueError(f"cannot read frame at {timestamp}s: {video}")
    return frame


def crop_panel_box(
    image: Image.Image, face: Face | None
) -> tuple[int, int, int, int]:
    """Square crop box for one panel, centered on the face box when available.

    Rule (owner-approved): `side = min(width, height)`; `x` comes from the face
    box center (image center when there is no face) and is clamped to the frame;
    `y = 0` on landscape frames, vertically centered only when `height > width`.
    """
    side = min(image.width, image.height)
    if face is not None:
        center_x, center_y = face.center
    else:
        center_x, center_y = image.width / 2, image.height / 2

    x = round(center_x - side / 2)
    x = max(0, min(x, image.width - side))
    if image.height > image.width:
        y = round(center_y - side / 2)
        y = max(0, min(y, image.height - side))
    else:
        y = 0
    return (x, y, x + side, y + side)


def crop_panel(image: Image.Image, face: Face | None = None) -> Image.Image:
    """Crop one panel with the square rule; always returns a `side x side` image."""
    return image.convert("RGB").crop(crop_panel_box(image, face))


def extract_candidates(
    video: str | Path,
    start: float,
    end: float,
    n: int = DEFAULT_CANDIDATE_COUNT,
    margin: float = DEFAULT_MARGIN,
    face_bonus: float = DEFAULT_FACE_BONUS,
    *,
    face_detector: Callable[[Image.Image], Face | None] | None = None,
    frame_reader: FrameReader | None = None,
) -> list[Candidate]:
    """Sample `n` frames inside [start, end], score them, and crop each one.

    Unreadable timestamps are skipped. Raises `ValueError` when no frame could be
    read at all.
    """
    detector = face_detector or detect_face
    timestamps = list_candidates(start, end, n=n, margin=margin)
    clamped = [max(0.0, timestamp) for timestamp in timestamps]
    if frame_reader is not None:
        frames = frame_reader.frames_at(clamped)
    else:
        frames = extract_frames(video, clamped)
    candidates: list[Candidate] = []
    for timestamp, target in zip(timestamps, clamped, strict=True):
        frame = frames.get(target)
        if frame is None:
            continue
        face = detector(frame)
        gray = _to_gray(frame)
        score = score_frame(gray, face is not None, face_bonus=face_bonus) if gray is not None else 0.0
        box = crop_panel_box(frame, face)
        candidates.append(
            Candidate(
                timestamp=timestamp,
                score=score,
                face=face,
                image=frame.crop(box),
                crop_box=box,
            )
        )
    if not candidates:
        raise ValueError(f"cannot read any frame between {start}s and {end}s: {video}")
    return candidates


def extract_best_frame(
    video: str | Path,
    start: float,
    end: float,
    n: int = DEFAULT_CANDIDATE_COUNT,
    margin: float = DEFAULT_MARGIN,
    face_bonus: float = DEFAULT_FACE_BONUS,
    *,
    face_detector: Callable[[Image.Image], Face | None] | None = None,
) -> Image.Image:
    """Return the highest-score cropped candidate inside [start, end]."""
    candidates = extract_candidates(
        video,
        start,
        end,
        n=n,
        margin=margin,
        face_bonus=face_bonus,
        face_detector=face_detector,
    )
    return max(candidates, key=lambda candidate: candidate.score).image
