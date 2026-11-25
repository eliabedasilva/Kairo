import numpy as np
from PIL import Image

import kairo.render.frames as frames_mod
from kairo.render.face import Face
from kairo.render.frames import (
    clamp_candidate_count,
    crop_panel,
    crop_panel_box,
    extract_best_frame,
    extract_candidates,
    list_candidates,
    score_frame,
)


def _wide() -> Image.Image:
    return Image.new("RGB", (320, 200), (10, 120, 200))


def _gradient() -> Image.Image:
    img = Image.new("RGB", (320, 200))
    pixels = img.load()
    for x in range(320):
        for y in range(200):
            pixels[x, y] = (x % 256, 0, 0)
    return img


def _face(x: int, y: int, w: int, h: int, score: float = 0.9) -> Face:
    return Face(
        x=x,
        y=y,
        width=w,
        height=h,
        right_eye=(x + w // 3, y + h // 3),
        left_eye=(x + 2 * w // 3, y + h // 3),
        score=score,
    )


def test_crop_panel_box_falls_back_to_center():
    assert crop_panel_box(_wide(), None) == (60, 0, 260, 200)


def test_crop_panel_box_centers_on_face_box():
    # Face center x = 150 + 30 = 180 -> x = 180 - 100 = 80.
    assert crop_panel_box(_wide(), _face(150, 60, 60, 60)) == (80, 0, 280, 200)


def test_crop_panel_box_clamps_to_frame_edges():
    # Face near the left edge: x would be negative, so it clamps to 0.
    assert crop_panel_box(_wide(), _face(0, 60, 20, 20)) == (0, 0, 200, 200)


def test_crop_panel_box_portrait_centers_vertically():
    portrait = Image.new("RGB", (320, 400))
    # side = 320, center = (160, 180) -> x = 0, y = 20.
    assert crop_panel_box(portrait, _face(130, 150, 60, 60)) == (0, 20, 320, 340)


def test_crop_panel_box_portrait_clamps_y_at_bottom():
    portrait = Image.new("RGB", (320, 400))
    # center y = 360 -> y = 200, clamped to 400 - 320 = 80.
    assert crop_panel_box(portrait, _face(130, 340, 60, 40)) == (0, 80, 320, 400)


def test_crop_panel_returns_square_with_face_centered():
    out = crop_panel(_gradient(), _face(150, 60, 60, 60))
    assert out.size == (200, 200)
    # Crop starts at x=80, so the leftmost column of the crop is gradient x=80.
    assert out.getpixel((0, 100))[0] == 80


def test_crop_panel_without_face_uses_image_center():
    out = crop_panel(_gradient(), None)
    assert out.size == (200, 200)
    assert out.getpixel((0, 100))[0] == 60


def test_list_candidates_avoids_edges():
    cands = list_candidates(10.0, 12.0, n=5, margin=0.15)
    assert len(cands) == 5
    assert cands == sorted(cands)
    assert min(cands) >= 10.3 - 1e-6
    assert max(cands) <= 11.7 + 1e-6


def test_list_candidates_short_speech():
    cands = list_candidates(5.0, 5.5, n=5)
    assert 1 <= len(cands) <= 3


def test_clamp_candidate_count():
    assert clamp_candidate_count(None) == 5
    assert clamp_candidate_count(0) == 1
    assert clamp_candidate_count(3) == 3
    assert clamp_candidate_count(99) == 10


def test_score_prefers_sharp_and_face():
    sharp = np.tile(np.array([[0, 255] * 10, [255, 0] * 10] * 10, dtype=np.uint8), (1, 1))
    flat = np.full((40, 40), 128, dtype=np.uint8)
    assert score_frame(sharp, False) > score_frame(flat, False)
    assert score_frame(flat, True) > score_frame(flat, False)


def test_extract_candidates_returns_cropped_scored_frames(monkeypatch):
    monkeypatch.setattr(frames_mod, "extract_frame", lambda video, ts: _wide())
    candidates = extract_candidates(
        "fake.mp4", 10.0, 12.0, n=5, face_detector=lambda image: None
    )

    assert len(candidates) == 5
    assert [c.timestamp for c in candidates] == list_candidates(10.0, 12.0, n=5)
    assert all(c.image.size == (200, 200) for c in candidates)
    assert all(c.fallback for c in candidates)
    assert all(c.crop_box == (60, 0, 260, 200) for c in candidates)


def test_extract_candidates_records_detected_face(monkeypatch):
    monkeypatch.setattr(frames_mod, "extract_frame", lambda video, ts: _wide())
    detected = _face(150, 60, 60, 60)
    candidates = extract_candidates(
        "fake.mp4", 10.0, 12.0, n=3, face_detector=lambda image: detected
    )

    assert len(candidates) == 3
    assert all(c.face is detected for c in candidates)
    assert all(not c.fallback for c in candidates)
    assert candidates[0].crop_box == (80, 0, 280, 200)


def test_extract_candidates_skips_unreadable_timestamps(monkeypatch):
    calls = {"n": 0}

    def fake_extract(video, timestamp):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("cannot read")
        return _wide()

    monkeypatch.setattr(frames_mod, "extract_frame", fake_extract)
    candidates = extract_candidates(
        "fake.mp4", 10.0, 12.0, n=5, face_detector=lambda image: None
    )
    assert len(candidates) == 4


def test_extract_candidates_raises_when_nothing_is_readable(monkeypatch):
    def fake_extract(video, timestamp):
        raise ValueError("cannot read")

    monkeypatch.setattr(frames_mod, "extract_frame", fake_extract)
    try:
        extract_candidates("fake.mp4", 10.0, 12.0, n=5, face_detector=lambda image: None)
    except ValueError as error:
        assert "cannot read any frame" in str(error)
    else:  # pragma: no cover - the call above must raise
        raise AssertionError("expected ValueError")


def test_extract_best_frame_picks_highest_score(monkeypatch):
    timestamps = list_candidates(10.0, 12.0, n=5)

    def fake_extract(video, timestamp):
        # Encode the timestamp in the red channel so we can tell frames apart.
        value = round(timestamp * 10) % 256
        return Image.new("RGB", (320, 200), (value, 0, 0))

    scores = [10.0, 50.0, 30.0, 5.0, 40.0]
    calls = {"i": 0}

    def fake_score(gray, has_face, face_bonus=300.0):
        index = calls["i"]
        calls["i"] += 1
        return scores[index] if index < len(scores) else 0.0

    monkeypatch.setattr(frames_mod, "extract_frame", fake_extract)
    monkeypatch.setattr(frames_mod, "score_frame", fake_score)
    out = extract_best_frame("fake.mp4", 10.0, 12.0, n=5, face_detector=lambda image: None)

    assert out.size == (200, 200)
    assert out.getpixel((0, 0))[0] == round(timestamps[1] * 10) % 256
