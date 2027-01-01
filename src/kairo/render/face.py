"""YuNet (DNN) face detection with on-demand model download and graceful fallback.

`opencv-python` 5.x removed `cv2.CascadeClassifier` and no longer ships the Haar
XMLs, which silently disabled the earlier cascade-based detector. This module
uses `cv2.FaceDetectorYN` instead and is explicit about every degradation: when
the API or the model is unavailable, detection returns `None` and a one-time
warning is logged so the render can fall back to fixed framing knowingly.
"""

import logging
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

__all__ = [
    "DEFAULT_MODEL_DIR",
    "DEFAULT_SCORE_THRESHOLD",
    "MODEL_FILENAME",
    "MODEL_URL",
    "Face",
    "detect_face",
    "ensure_model",
    "reset_cache",
    "resolve_model_path",
]

logger = logging.getLogger(__name__)

MODEL_FILENAME = "face_detection_yunet_2023mar.onnx"
MODEL_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
    "face_detection_yunet/" + MODEL_FILENAME
)
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL_DIR = PROJECT_ROOT / "models" / "yunet"
DEFAULT_SCORE_THRESHOLD = 0.6
MAX_DETECTION_SIDE = 960
_MIN_MODEL_BYTES = 4096
_LFS_POINTER_PREFIX = b"version https://git-lfs"

_warned: set[str] = set()
_detectors: dict[tuple[str, int, int, float], object] = {}


@dataclass(frozen=True)
class Face:
    """A detected face: axis-aligned box, eye landmarks, and detector score."""

    x: int
    y: int
    width: int
    height: int
    right_eye: tuple[int, int]
    left_eye: tuple[int, int]
    score: float

    @property
    def box(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)

    @property
    def center(self) -> tuple[float, float]:
        """Center of the box, used by the panel crop rule."""
        return (self.x + self.width / 2, self.y + self.height / 2)


def resolve_model_path(path: str | Path | None = None) -> Path:
    """Explicit path wins; otherwise `models/yunet/<model>`."""
    return Path(path) if path is not None else DEFAULT_MODEL_DIR / MODEL_FILENAME


def _is_valid_model(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > _MIN_MODEL_BYTES


def _warn_once(message: str) -> None:
    if message in _warned:
        return
    _warned.add(message)
    logger.warning("%s", message)


def ensure_model(path: str | Path | None = None, *, download: bool = True) -> Path | None:
    """Return a usable ONNX model path, downloading it on first use when allowed."""
    target = resolve_model_path(path)
    if _is_valid_model(target):
        return target
    if not download:
        _warn_once(
            f"YuNet model not found at {target}; using fixed framing. "
            "Run once with network access to download it."
        )
        return None

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading YuNet model to %s", target)
        with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
            data = response.read()
        if len(data) < _MIN_MODEL_BYTES or data.startswith(_LFS_POINTER_PREFIX):
            raise ValueError("the download did not return the ONNX model")
        target.write_bytes(data)
        return target
    except (OSError, ValueError) as error:
        _warn_once(f"Could not download the YuNet model ({error}); using fixed framing.")
        return None


def _get_detector(
    model: Path,
    size: tuple[int, int],
    score_threshold: float,
    factory,
):
    key = (str(model), size[0], size[1], score_threshold)
    detector = _detectors.get(key)
    if detector is None:
        detector = factory(str(model), "", size, score_threshold, 0.3, 5000)
        _detectors[key] = detector
    return detector


def detect_face(
    image: Image.Image,
    *,
    model_path: str | Path | None = None,
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    download: bool = True,
) -> Face | None:
    """Return the highest-score face in `image`, or `None` when unavailable/absent."""
    factory = getattr(cv2, "FaceDetectorYN_create", None)
    if not callable(factory):
        _warn_once(
            "This OpenCV build has no FaceDetectorYN API; using fixed framing "
            "without face detection."
        )
        return None

    model = ensure_model(model_path, download=download)
    if model is None:
        return None

    rgb = image.convert("RGB")
    scale_x = 1.0
    scale_y = 1.0
    longest_side = max(rgb.size)
    if longest_side > MAX_DETECTION_SIDE:
        ratio = MAX_DETECTION_SIDE / longest_side
        width = max(1, round(rgb.width * ratio))
        height = max(1, round(rgb.height * ratio))
        scale_x = rgb.width / width
        scale_y = rgb.height / height
        rgb = rgb.resize((width, height))
    detector = _get_detector(model, rgb.size, score_threshold, factory)
    bgr = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
    _, faces = detector.detect(bgr)
    if faces is None or len(faces) == 0:
        return None

    best = max(([float(value) for value in face] for face in faces), key=lambda values: values[-1])
    x, y, width, height = (round(value) for value in best[:4])
    right_eye = (round(best[4]), round(best[5]))
    left_eye = (round(best[6]), round(best[7]))
    if scale_x != 1.0 or scale_y != 1.0:
        x = round(x * scale_x)
        y = round(y * scale_y)
        width = round(width * scale_x)
        height = round(height * scale_y)
        right_eye = (
            round(right_eye[0] * scale_x),
            round(right_eye[1] * scale_y),
        )
        left_eye = (
            round(left_eye[0] * scale_x),
            round(left_eye[1] * scale_y),
        )
    return Face(
        x=x,
        y=y,
        width=width,
        height=height,
        right_eye=right_eye,
        left_eye=left_eye,
        score=round(best[-1], 4),
    )


def reset_cache() -> None:
    """Clear the detector cache and one-time warnings (used by tests)."""
    _detectors.clear()
    _warned.clear()
