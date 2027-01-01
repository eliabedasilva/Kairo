import io

import numpy as np
from PIL import Image

import kairo.render.face as face_mod
from kairo.render.face import Face, detect_face, ensure_model, reset_cache


class _Detector:
    def __init__(self, rows):
        self.rows = rows
        self.calls = 0

    def detect(self, bgr):
        self.calls += 1
        return 1, np.array(self.rows, dtype=np.float32)


def _row(x, y, w, h, score=0.9):
    return [
        x,
        y,
        w,
        h,
        x + 10,
        y + 10,
        x + w - 10,
        y + 10,
        x + w // 2,
        y + h // 2,
        x + 10,
        y + h - 10,
        x + w - 10,
        y + h - 10,
        score,
    ]


def _image():
    return Image.new("RGB", (320, 200), (10, 120, 200))


def _model(tmp_path, size=5000):
    path = tmp_path / "yunet.onnx"
    path.write_bytes(b"x" * size)
    return path


class _Response(io.BytesIO):
    pass


def setup_function():
    reset_cache()


def teardown_function():
    reset_cache()


def test_detect_face_parses_the_best_face(tmp_path, monkeypatch):
    model = _model(tmp_path)
    detector = _Detector([_row(10, 20, 60, 80, 0.7), _row(100, 30, 50, 60, 0.95)])
    monkeypatch.setattr(face_mod.cv2, "FaceDetectorYN_create", lambda *args, **kwargs: detector)

    face = detect_face(_image(), model_path=model, download=False)

    assert face == Face(
        x=100,
        y=30,
        width=50,
        height=60,
        right_eye=(110, 40),
        left_eye=(140, 40),
        score=0.95,
    )
    assert face.box == (100, 30, 50, 60)
    assert face.center == (125.0, 60.0)


def test_detect_face_downscales_large_images_and_scales_boxes_back(
    tmp_path, monkeypatch
):
    model = _model(tmp_path)
    sizes: list[tuple[int, int]] = []

    def factory(*args):
        sizes.append(args[2])
        return _Detector([_row(50, 25, 25, 25, 0.9)])

    monkeypatch.setattr(face_mod.cv2, "FaceDetectorYN_create", factory)
    large = Image.new("RGB", (1920, 1080), (10, 120, 200))

    face = detect_face(large, model_path=model, download=False)

    assert sizes == [(960, 540)]
    assert face == Face(
        x=100,
        y=50,
        width=50,
        height=50,
        right_eye=(120, 70),
        left_eye=(130, 70),
        score=0.9,
    )


def test_detect_face_returns_none_when_no_face_is_found(tmp_path, monkeypatch):
    model = _model(tmp_path)
    detector = _Detector([])
    monkeypatch.setattr(face_mod.cv2, "FaceDetectorYN_create", lambda *args, **kwargs: detector)

    assert detect_face(_image(), model_path=model, download=False) is None


def test_detect_face_caches_the_detector_per_image_size(tmp_path, monkeypatch):
    model = _model(tmp_path)
    created = []

    def factory(*args):
        created.append(args)
        return _Detector([_row(10, 20, 60, 60)])

    monkeypatch.setattr(face_mod.cv2, "FaceDetectorYN_create", factory)

    detect_face(_image(), model_path=model, download=False)
    detect_face(_image(), model_path=model, download=False)
    assert len(created) == 1

    detect_face(Image.new("RGB", (400, 200)), model_path=model, download=False)
    assert len(created) == 2


def test_detect_face_warns_once_when_opencv_has_no_api(monkeypatch, caplog):
    monkeypatch.setattr(face_mod.cv2, "FaceDetectorYN_create", None)

    with caplog.at_level("WARNING", logger=face_mod.__name__):
        assert detect_face(_image()) is None
        assert detect_face(_image()) is None

    assert caplog.text.count("no FaceDetectorYN API") == 1


def test_detect_face_degrades_with_a_warning_when_model_is_missing(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(
        face_mod.cv2, "FaceDetectorYN_create", lambda *args, **kwargs: _Detector([])
    )
    missing = tmp_path / "missing.onnx"

    with caplog.at_level("WARNING", logger=face_mod.__name__):
        assert detect_face(_image(), model_path=missing, download=False) is None
        assert detect_face(_image(), model_path=missing, download=False) is None

    assert "YuNet model not found" in caplog.text
    assert caplog.text.count("YuNet model not found") == 1


def test_ensure_model_downloads_once_and_reuses_the_file(tmp_path, monkeypatch):
    target = tmp_path / "yunet.onnx"
    downloads = {"n": 0}

    def fake_urlopen(url, timeout=60):
        downloads["n"] += 1
        return _Response(b"x" * 5000)

    monkeypatch.setattr(face_mod.urllib.request, "urlopen", fake_urlopen)

    assert ensure_model(target) == target
    assert target.stat().st_size == 5000
    assert ensure_model(target) == target
    assert downloads["n"] == 1


def test_ensure_model_rejects_a_git_lfs_pointer(tmp_path, monkeypatch):
    target = tmp_path / "yunet.onnx"
    pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 232589\n"

    monkeypatch.setattr(
        face_mod.urllib.request, "urlopen", lambda url, timeout=60: _Response(pointer)
    )

    assert ensure_model(target) is None
    assert not target.exists()


def test_ensure_model_reports_download_failures(tmp_path, monkeypatch, caplog):
    def failing_urlopen(url, timeout=60):
        raise OSError("offline")

    monkeypatch.setattr(face_mod.urllib.request, "urlopen", failing_urlopen)
    target = tmp_path / "yunet.onnx"

    with caplog.at_level("WARNING", logger=face_mod.__name__):
        assert ensure_model(target) is None

    assert "Could not download the YuNet model" in caplog.text
    assert not target.exists()


def test_resolve_model_path_defaults_to_models_yunet():
    from kairo.render.face import DEFAULT_MODEL_DIR, MODEL_FILENAME

    assert face_mod.resolve_model_path() == DEFAULT_MODEL_DIR / MODEL_FILENAME
