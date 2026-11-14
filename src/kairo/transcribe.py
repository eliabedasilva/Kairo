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
    model: str = "medium",
    language: str = "pt",
) -> list[dict]:
    whisper = WhisperModel(model, device="cpu", compute_type="int8")
    audio = _decode_16k_mono(path)
    segments, _info = whisper.transcribe(audio, language=language)
    out: list[dict] = []
    for seg in segments:
        out.append({"start": float(seg.start), "end": float(seg.end), "text": seg.text.strip()})
    return out


def transcribe_v2(
    path: str | Path,
    model: str = "medium",
    language: str = "pt",
) -> list[dict]:
    """Transcribe with the original openai-whisper (torch, CPU).

    Same contract as transcribe: returns [{start, end, text}].
    Reuses the ffmpeg 16kHz mono decode so both engines hear the same audio.
    """
    import whisper as openai_whisper

    asr = openai_whisper.load_model(model, device="cpu")
    audio = _decode_16k_mono(path)
    result = asr.transcribe(audio, language=language, verbose=False)
    out: list[dict] = []
    for seg in result.get("segments", []):
        out.append(
            {"start": float(seg["start"]), "end": float(seg["end"]), "text": str(seg["text"]).strip()}
        )
    return out
