"""Audio/video transcription with faster-whisper."""

import subprocess
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel


def _decode_16k_mono(path: str | Path) -> np.ndarray:
    """Decode any media to float32 mono 16kHz via ffmpeg.

    Avoids the faster-whisper internal decoder (incompatible with av>=15).
    """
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


def transcribe(
    path: str | Path,
    model: str = "small",
    language: str = "pt",
) -> list[dict]:
    whisper = WhisperModel(model, device="cpu", compute_type="int8")
    audio = _decode_16k_mono(path)
    segments, _info = whisper.transcribe(audio, language=language)
    out: list[dict] = []
    for seg in segments:
        out.append({"start": float(seg.start), "end": float(seg.end), "text": seg.text.strip()})
    return out
