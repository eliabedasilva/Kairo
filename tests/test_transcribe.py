from pathlib import Path

import kairo.transcribe as tmod
from kairo.transcribe import transcribe


class _FakeSeg:
    def __init__(self, start: float, end: float, text: str):
        self.start = start
        self.end = end
        self.text = text


class _FakeModel:
    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path: str, language: str = "pt"):
        segs = [_FakeSeg(0.0, 2.5, " olá mundo "), _FakeSeg(2.5, 5.0, "segundo teste")]
        return segs, {}


def test_transcribe_uses_model_and_cleans(monkeypatch):
    import numpy as np

    monkeypatch.setattr(tmod, "WhisperModel", _FakeModel)
    monkeypatch.setattr(tmod, "_decode_16k_mono", lambda p: np.zeros(16000, dtype=np.float32))
    out = transcribe(Path("fake.mp4"), model="small", language="pt")
    assert out == [
        {"start": 0.0, "end": 2.5, "text": "olá mundo"},
        {"start": 2.5, "end": 5.0, "text": "segundo teste"},
    ]
