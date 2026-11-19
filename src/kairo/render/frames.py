"""Frame extraction with face-aware square crop."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

CASCADE_FILES = [
    "haarcascade_frontalface_default.xml",
    "haarcascade_profileface.xml",
]


def _load_cascades(directory: str | Path | None = None) -> list:
    """Load frontal + profile Haar cascades. Returns the ones available."""
    base = Path(cv2.data.haarcascades) if directory is None else Path(directory)
    cascades = []
    try:
        for name in CASCADE_FILES:
            cascade = cv2.CascadeClassifier(str(base / name))
            if not cascade.empty():
                cascades.append(cascade)
    except (AttributeError, cv2.error):
        pass
    return cascades


def _load_cascade(path: str | Path | None = None):
    """Load a single cascade (kept for backward compatibility)."""
    if path is not None:
        cascade = cv2.CascadeClassifier(str(path))
        return cascade if not cascade.empty() else None
    loaded = _load_cascades()
    return loaded[0] if loaded else None


def _largest_face(gray: np.ndarray, cascade) -> tuple[int, int, int, int] | None:
    """Return the largest (x, y, w, h) face box, or None."""
    try:
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(40, 40))
    except cv2.error:
        return None
    if faces is None or len(faces) == 0:
        return None
    return max(faces, key=lambda box: int(box[2]) * int(box[3]))


def find_face_box(image: Image.Image, cascades: list | None = None) -> tuple[int, int, int, int] | None:
    """Find the largest face box across frontal + profile cascades."""
    if cascades is None:
        cascades = _load_cascades()
    try:
        gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    except (cv2.error, ValueError):
        return None
    best_box = None
    best_area = 0
    for cascade in cascades:
        box = _largest_face(gray, cascade)
        if box is not None:
            area = int(box[2]) * int(box[3])
            if area > best_area:
                best_area = area
                best_box = box
    return best_box


def square_crop(image: Image.Image, cascades: list | None = None, cascade=None) -> Image.Image:
    """Square crop with headroom: eyes at ~35% from top, fallback upper-third."""
    if cascade is not None:
        cascades = [cascade]
    image = image.convert("RGB")
    side = min(image.width, image.height)
    box = find_face_box(image, cascades)
    if box is not None:
        box_x, box_y, box_w, box_h = (int(v) for v in box)
        center_x = box_x + box_w // 2
        eyes_y = box_y + int(0.4 * box_h)
        center_y = eyes_y + int(0.15 * side)
    else:
        center_x = image.width // 2
        # Landscape: side == height, vertical is fixed. Portrait: bias to upper-third.
        center_y = int(image.height * 0.38) if image.height > image.width else image.height // 2
    center_x = min(max(center_x, side // 2), image.width - side // 2)
    center_y = min(max(center_y, side // 2), image.height - side // 2)
    return image.crop((center_x - side // 2, center_y - side // 2, center_x + side // 2, center_y + side // 2))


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


def score_frame(gray: np.ndarray, has_face: bool, face_bonus: float = 300.0) -> float:
    """Score a candidate: sharpness + face bonus - exposure penalty."""
    return _sharpness(gray) + (face_bonus if has_face else 0.0) - _brightness_penalty(gray)


def list_candidates(start: float, end: float, n: int = 5, margin: float = 0.15) -> list[float]:
    """Uniform timestamps inside [start, end] shrunk by margin (avoids cut transitions)."""
    start, end = float(start), float(end)
    if end < start:
        start, end = end, start
    duration = end - start
    if duration <= 0:
        return [start]
    count = max(1, min(int(n), 7))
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


def extract_frame(video: str | Path, timestamp: float) -> Image.Image:
    """Grab the frame at timestamp (seconds) as RGB image."""
    capture = cv2.VideoCapture(str(video))
    try:
        if not capture.isOpened():
            raise ValueError(f"cannot open video: {video}")
        capture.set(cv2.CAP_PROP_POS_MSEC, float(timestamp) * 1000.0)
        ok, frame = capture.read()
        if not ok or frame is None:
            raise ValueError(f"cannot read frame at {timestamp}s: {video}")
        return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    finally:
        capture.release()


def extract_square_frame(
    video: str | Path,
    timestamp: float,
    cascades: list | None = None,
    cascade=None,
    neighbors: tuple[float, ...] = (-0.5, 0.5),
) -> Image.Image:
    """Extract frame with face-aware square crop.

    Tries timestamp first, then neighboring timestamps, so a blink or
    motion blur at the exact mid point does not lose the face.
    Falls back to the center crop of the mid frame.
    """
    if cascade is not None:
        cascades = [cascade]
    if cascades is None:
        cascades = _load_cascades()
    mid_frame = None
    for offset in (0.0, *neighbors):
        candidate_ts = max(0.0, float(timestamp) + offset)
        try:
            frame = extract_frame(video, candidate_ts)
        except ValueError:
            continue
        if mid_frame is None:
            mid_frame = frame
        if find_face_box(frame, cascades) is not None:
            return square_crop(frame, cascades=cascades)
    if mid_frame is None:
        raise ValueError(f"cannot read frame at {timestamp}s: {video}")
    return square_crop(mid_frame, cascades=cascades)


def extract_best_frame(
    video: str | Path,
    start: float,
    end: float,
    n: int = 5,
    cascades: list | None = None,
    cascade=None,
    margin: float = 0.15,
) -> Image.Image:
    """Pick the sharpest face-positive frame inside [start, end].

    Samples list_candidates (margin avoids transitions), scores each with
    score_frame (sharpness + face bonus - exposure penalty), returns the
    best square-cropped. Falls back to the mid frame when nothing scores.
    """
    if cascade is not None:
        cascades = [cascade]
    if cascades is None:
        cascades = _load_cascades()
    candidates = list_candidates(start, end, n=n, margin=margin)
    best_frame = None
    best_score = float("-inf")
    first_frame = None
    for ts in candidates:
        try:
            frame = extract_frame(video, max(0.0, ts))
        except ValueError:
            continue
        if first_frame is None:
            first_frame = frame
        gray = _to_gray(frame)
        if gray is None:
            continue
        has_face = find_face_box(frame, cascades) is not None
        score = score_frame(gray, has_face)
        if score > best_score:
            best_score = score
            best_frame = frame
    if best_frame is None:
        if first_frame is None:
            mid = (float(start) + float(end)) / 2.0
            raise ValueError(f"cannot read frame at {mid}s: {video}")
        best_frame = first_frame
    return square_crop(best_frame, cascades=cascades)
