import numpy as np
from PIL import Image

import kairo.render.frames as frames_mod
from kairo.render.frames import (
    _load_cascade,
    extract_best_frame,
    extract_square_frame,
    find_face_box,
    list_candidates,
    score_frame,
    square_crop,
)


class _NoFace:
    def detectMultiScale(self, *args, **kwargs):
        return ()


class _OneFace:
    def detectMultiScale(self, *args, **kwargs):
        return np.array([[20, 30, 60, 60]])


class _OneFaceAt:
    def __init__(self, x, y, w, h):
        self.box = np.array([[x, y, w, h]])

    def detectMultiScale(self, *args, **kwargs):
        return self.box


def _wide():
    return Image.new("RGB", (320, 200), (10, 120, 200))


def _gradient():
    img = Image.new("RGB", (320, 200))
    pixels = img.load()
    for x in range(320):
        for y in range(200):
            pixels[x, y] = (x % 256, 0, 0)
    return img


def test_square_crop_falls_back_to_center():
    out = square_crop(_wide(), cascades=[_NoFace()])
    assert out.size == (200, 200)


def test_square_crop_centers_on_face():
    out = square_crop(_gradient(), cascades=[_OneFace()])
    assert out.size == (200, 200)
    assert out.getpixel((0, 100))[0] == 0


def test_find_face_box_checks_all_cascades():
    assert find_face_box(_wide(), cascades=[_NoFace()]) is None
    assert find_face_box(_wide(), cascades=[_NoFace(), _OneFace()]) is not None


def test_extract_square_frame_tries_neighbors(monkeypatch):
    calls = []

    def fake_extract(video, timestamp):
        calls.append(timestamp)
        return _gradient()

    boxes = [None, (20, 30, 60, 60), (20, 30, 60, 60)]
    monkeypatch.setattr(frames_mod, "extract_frame", fake_extract)
    monkeypatch.setattr(frames_mod, "find_face_box", lambda img, cascades=None: boxes.pop(0))
    out = extract_square_frame("fake.mp4", 10.0, cascades=[_NoFace()])
    assert out.size == (200, 200)
    assert calls[0] == 10.0
    assert len(calls) >= 2


def test_load_cascade_real_or_none():
    cascade = _load_cascade()
    assert cascade is None or not cascade.empty()


def test_list_candidates_avoids_edges():
    cands = list_candidates(10.0, 12.0, n=5, margin=0.15)
    assert len(cands) == 5
    assert cands == sorted(cands)
    assert min(cands) >= 10.3 - 1e-6
    assert max(cands) <= 11.7 + 1e-6


def test_list_candidates_short_speech():
    cands = list_candidates(5.0, 5.5, n=5)
    assert 1 <= len(cands) <= 3


def test_score_prefers_sharp_and_face():
    sharp = np.tile(np.array([[0, 255] * 10, [255, 0] * 10] * 10, dtype=np.uint8), (1, 1))
    flat = np.full((40, 40), 128, dtype=np.uint8)
    assert score_frame(sharp, False) > score_frame(flat, False)
    assert score_frame(flat, True) > score_frame(flat, False)


def test_extract_best_frame_picks_highest_score(monkeypatch):
    seen = []

    def fake_extract(video, timestamp):
        seen.append(timestamp)
        return _gradient()

    scores = [10.0, 50.0, 30.0, 5.0, 40.0]
    calls = {"i": 0}

    def fake_score(gray, has_face):
        i = calls["i"]
        calls["i"] += 1
        return scores[i] if i < len(scores) else 0.0

    monkeypatch.setattr(frames_mod, "extract_frame", fake_extract)
    monkeypatch.setattr(frames_mod, "score_frame", fake_score)
    monkeypatch.setattr(frames_mod, "find_face_box", lambda img, cascades=None: None)
    out = extract_best_frame("fake.mp4", 10.0, 12.0, n=5, cascades=[_NoFace()])
    assert out.size == (200, 200)
    # best score (50.0) is the 2nd candidate
    assert seen[1] == list_candidates(10.0, 12.0, n=5)[1]


def test_square_crop_headroom_places_eyes():
    # 320x400 portrait, face box y=150 h=60 -> eyes_y=174, side=320, ideal top=62.
    img = Image.new("RGB", (320, 400), (10, 120, 200))
    pixels = img.load()
    for x in range(320):
        pixels[x, 174] = (255, 0, 0)
    out = square_crop(img, cascades=[_OneFaceAt(130, 150, 60, 60)])
    assert out.size == (320, 320)
    # red line should be ~35% from top (112px), tolerance for clamp
    found = None
    px = out.load()
    for y in range(320):
        if px[10, y] == (255, 0, 0):
            found = y
            break
    assert found is not None
    assert abs(found - int(0.35 * 320)) <= 20
