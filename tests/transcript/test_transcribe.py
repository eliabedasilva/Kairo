from pathlib import Path

import numpy as np
import pytest

import kairo.config.settings as smod
import kairo.transcript.transcribe as tmod
from kairo.config.settings import Settings, save_settings
from kairo.transcript.transcribe import transcribe


class _FakeWhisperASR:
    def __init__(self, expected_model: str):
        self.expected_model = expected_model

    def transcribe(self, audio, language: str = "pt", verbose: bool = False):
        return {
            "segments": [
                {"start": 0.0, "end": 2.5, "text": " olá mundo "},
                {"start": 2.5, "end": 5.0, "text": "segundo teste"},
            ]
        }


def test_transcribe_local_openai_whisper_cleans_segments(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(smod, "DEFAULT_SETTINGS_PATH", tmp_path / "missing.json")
    loaded: dict[str, object] = {}

    def _fake_load_model(model: str, device: str = "cpu"):
        loaded["model"] = model
        loaded["device"] = device
        return _FakeWhisperASR(model)

    monkeypatch.setattr(tmod.openai_whisper, "load_model", _fake_load_model)
    monkeypatch.setattr(tmod, "_decode_16k_mono", lambda p: np.zeros(16000, dtype=np.float32))

    out = transcribe(Path("fake.mp4"), model="small", language="pt", provider="local")
    assert loaded == {"model": "small", "device": "cpu"}
    assert out == [
        {"start": 0.0, "end": 2.5, "text": "olá mundo"},
        {"start": 2.5, "end": 5.0, "text": "segundo teste"},
    ]


def test_transcribe_groq_uses_cloud_api_and_settings(tmp_path: Path, monkeypatch):
    import groq as groq_pkg

    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(smod, "DEFAULT_SETTINGS_PATH", settings_path)
    save_settings(
        Settings(
            transcribe_provider="groq",
            groq_whisper_model="whisper-large-v3-turbo",
            groq_api_key="test-groq-key",
            language="en",
        ),
        path=settings_path,
    )

    captured: dict[str, object] = {}

    class _FakeSegObj:
        def __init__(self, start: float, end: float, text: str):
            self.start = start
            self.end = end
            self.text = text

    class _FakeResponse:
        def __init__(self):
            self.segments = [
                _FakeSegObj(0.0, 1.25, " first line "),
                _FakeSegObj(1.25, 3.5, " second line "),
            ]

    class _FakeTranscriptions:
        def create(self, **kwargs):
            captured["create_kwargs"] = kwargs
            return _FakeResponse()

    class _FakeAudio:
        transcriptions = _FakeTranscriptions()

    class _FakeGroqClient:
        def __init__(self, api_key: str):
            captured["api_key"] = api_key
            self.audio = _FakeAudio()

    monkeypatch.setattr(groq_pkg, "Groq", _FakeGroqClient)
    monkeypatch.setattr(tmod, "_encode_16k_wav", lambda p: b"RIFFfakewav")

    out = transcribe(Path("fake.mp4"))
    assert captured["api_key"] == "test-groq-key"
    create_kwargs = captured["create_kwargs"]
    assert isinstance(create_kwargs, dict)
    assert create_kwargs["model"] == "whisper-large-v3-turbo"
    assert create_kwargs["language"] == "en"
    assert create_kwargs["response_format"] == "verbose_json"
    assert create_kwargs["timestamp_granularities"] == ["segment"]
    assert out == [
        {"start": 0.0, "end": 1.25, "text": "first line"},
        {"start": 1.25, "end": 3.5, "text": "second line"},
    ]


def test_transcribe_groq_requires_key(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(smod, "DEFAULT_SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        transcribe(Path("fake.mp4"), provider="groq")


def test_transcribe_unknown_provider(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(smod, "DEFAULT_SETTINGS_PATH", tmp_path / "missing.json")
    with pytest.raises(ValueError, match="unknown provider"):
        transcribe(Path("fake.mp4"), provider="invalid")
