"""Shared transcript segment utilities used by the Kairo agents."""

import json
from pathlib import Path

__all__ = [
    "active_ids",
    "format_numbered_transcript",
    "load_transcript_file",
    "rehydrate_segments",
    "resolve_transcript_path",
    "segment_text",
    "segment_times",
    "slice_segments",
]


def load_transcript_file(path: str | Path) -> list[dict]:
    """Load and validate a transcript JSON file of [{start, end, text}] segments."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"transcript file not found: {source}")
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("transcript must be a non-empty list of segments")

    normalized: list[dict] = []
    for idx, seg in enumerate(raw):
        if not isinstance(seg, dict) or any(key not in seg for key in ("start", "end", "text")):
            raise ValueError(f"segment {idx} must be an object with 'start', 'end', and 'text'")
        start = float(seg["start"])
        end = float(seg["end"])
        if end < start or start < 0:
            raise ValueError(f"segment {idx} has invalid timestamps: start={start}, end={end}")
        normalized.append({"start": start, "end": end, "text": str(seg["text"]).strip()})
    return normalized


def format_numbered_transcript(segments: dict[int, dict]) -> str:
    """Format active segments with their stable 0-based segment_id for agent context."""
    lines = ["Numbered transcript segments (use `segment_id` when calling tools):"]
    for segment_id in sorted(segments):
        seg = segments[segment_id]
        lines.append(
            f"[segment_id={segment_id}] ({float(seg['start']):.2f}s - "
            f"{float(seg['end']):.2f}s): {str(seg['text']).strip()}"
        )
    return "\n".join(lines)


def rehydrate_segments(original: list[dict], reviewed: list[dict]) -> dict[int, dict]:
    """Rebuild the stable segment_id map from reviewed timestamps.

    `reviewed.json` keeps the public [{start, end, text}] contract and never
    stores IDs, so IDs are recovered by matching the immutable (start, end)
    pair against the original transcript.
    """
    by_key = {(float(seg["start"]), float(seg["end"])): idx for idx, seg in enumerate(original)}
    active: dict[int, dict] = {}
    for seg in reviewed:
        key = (float(seg["start"]), float(seg["end"]))
        if key not in by_key:
            raise ValueError(f"reviewed segment {key} has no matching original segment")
        segment_id = by_key[key]
        if segment_id in active:
            raise ValueError(f"duplicate timestamp pair {key} in reviewed transcript")
        active[segment_id] = {"start": key[0], "end": key[1], "text": str(seg["text"]).strip()}
    if not active:
        raise ValueError("reviewed transcript is empty")
    return active


def resolve_transcript_path(transcript_path: str | Path) -> Path:
    """Prefer the reviewed transcript next to the original when it exists."""
    source = Path(transcript_path)
    reviewed = source.with_name(f"{source.stem}.reviewed.json")
    return reviewed if reviewed.is_file() else source


def active_ids(segments: dict[int, dict], start_segment: int, end_segment: int) -> list[int]:
    """Return the active segment_ids inside an inclusive range."""
    return [idx for idx in range(start_segment, end_segment + 1) if idx in segments]


def slice_segments(
    segments: dict[int, dict], start_segment: int, end_segment: int
) -> list[dict]:
    """Return the active segments inside an inclusive range, in order."""
    return [segments[idx] for idx in active_ids(segments, start_segment, end_segment)]


def segment_text(transcript: list[dict], start_segment: int, end_segment: int) -> str:
    """Join the text of a list-based transcript slice."""
    return " ".join(
        str(seg.get("text", "")).strip() for seg in transcript[start_segment : end_segment + 1]
    ).strip()


def segment_times(
    transcript: list[dict], start_segment: int, end_segment: int
) -> tuple[float, float]:
    """Return (start, end) for a list-based transcript slice."""
    return float(transcript[start_segment]["start"]), float(transcript[end_segment]["end"])
