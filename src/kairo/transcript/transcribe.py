"""Audio/video transcription with local openai-whisper or Groq cloud ASR."""

import subprocess
from pathlib import Path

import numpy as np
import whisper as openai_whisper

from kairo.config.settings import (
    DEFAULT_GROQ_WHISPER_MODEL,
    DEFAULT_WHISPER_MODEL,
    load_settings,
)

__all__ = [
    "DEFAULT_GROQ_WHISPER_MODEL",
    "DEFAULT_WHISPER_MODEL",
    "transcribe",
]


def _decode_16k_mono(path: str | Path) -> np.ndarray:
    """Decode any media to float32 mono 16kHz via ffmpeg."""
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(path),
        "-ar",
        "16000",
        "-ac",
        "1",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-",
    ]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def _encode_16k_wav(path: str | Path) -> bytes:
    """Encode any media to 16kHz mono WAV bytes in memory via ffmpeg."""
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(path),
        "-vn",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-f",
        "wav",
        "-acodec",
        "pcm_s16le",
        "-",
    ]
    return subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout


def _extract_segment_field(seg: object, key: str) -> object:
    if isinstance(seg, dict):
        return seg[key]
    return getattr(seg, key)


def transcribe(
    path: str | Path,
    model: str | None = None,
    language: str | None = None,
    provider: str | None = None,
) -> list[dict]:
    """Transcribe media locally with openai-whisper or in the cloud with Groq.

    Returns a list of segments: [{"start": float, "end": float, "text": str}].
    """
    cfg = load_settings()
    resolved_provider = provider or cfg.transcribe_provider
    resolved_language = language or cfg.language

    if resolved_provider == "local":
        resolved_model = model or cfg.whisper_model
        asr = openai_whisper.load_model(resolved_model, device="cpu")
        audio = _decode_16k_mono(path)
        result = asr.transcribe(audio, language=resolved_language, verbose=False)
        out: list[dict] = []
        for seg in result.get("segments", []):
            out.append(
                {
                    "start": float(seg["start"]),
                    "end": float(seg["end"]),
                    "text": str(seg["text"]).strip(),
                }
            )
        return out

    if resolved_provider == "groq":
        from groq import Groq

        api_key = cfg.groq_api_key or ""
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set")
        resolved_model = model or cfg.groq_whisper_model
        wav_bytes = _encode_16k_wav(path)
        client = Groq(api_key=api_key)
        response = client.audio.transcriptions.create(
            file=("audio.wav", wav_bytes, "audio/wav"),
            model=resolved_model,
            language=resolved_language,
            response_format="verbose_json",
            timestamp_granularities=["segment"],
        )
        raw_segments = (
            response.get("segments", [])
            if isinstance(response, dict)
            else getattr(response, "segments", None) or []
        )
        out = []
        for seg in raw_segments:
            out.append(
                {
                    "start": float(_extract_segment_field(seg, "start")),
                    "end": float(_extract_segment_field(seg, "end")),
                    "text": str(_extract_segment_field(seg, "text")).strip(),
                }
            )
        return out

    raise ValueError(f"unknown provider: {resolved_provider}")
