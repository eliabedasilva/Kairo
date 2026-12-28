"""Markdown tables for the persisted Kairo artifacts shown in the chat."""

from collections.abc import Mapping, Sequence
from typing import Any

__all__ = [
    "format_cuts_table",
    "format_panels_table",
    "format_suggestions_table",
    "format_transcript_table",
]


def _cell(value: object) -> str:
    text = (
        str(value if value is not None else "")
        .replace("\r\n", " ")
        .replace("\n", " ")
        .replace("\r", " ")
    )
    return text.replace("|", "\\|").strip()


def _row(values: Sequence[object]) -> str:
    return "| " + " | ".join(_cell(value) for value in values) + " |"


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    lines = [
        _row(headers),
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend(_row(row) for row in rows)
    return "\n".join(lines)


def _seconds(value: object) -> str:
    return f"{float(value):.2f}s"


def format_transcript_table(
    segments: Mapping[int, dict[str, Any]] | Sequence[dict[str, Any]],
) -> str:
    """Format the reviewed transcript as a markdown table.

    Accepts either the active ``{segment_id: segment}`` mapping or a persisted
    reviewed transcript list (where the list index is the stable segment_id).
    """
    if isinstance(segments, Mapping):
        entries = sorted(
            ((int(segment_id), segment) for segment_id, segment in segments.items()),
            key=lambda item: item[0],
        )
    else:
        entries = sorted(
            (
                (
                    int(segment.get("segment_id", index)),
                    segment,
                )
                for index, segment in enumerate(segments)
            ),
            key=lambda item: item[0],
        )

    rows = [
        [
            segment_id,
            _seconds(segment["start"]),
            _seconds(segment["end"]),
            segment["text"],
        ]
        for segment_id, segment in entries
    ]
    return _table(["segment_id", "start", "end", "text"], rows)


def format_suggestions_table(suggestions: Sequence[dict[str, Any]]) -> str:
    """Format persisted transcript review suggestions as a markdown table."""
    rows: list[list[object]] = []
    for suggestion in suggestions:
        action = str(suggestion.get("type") or "")
        proposed_text = suggestion.get("proposed_text")
        rows.append(
            [
                suggestion.get("id", ""),
                suggestion.get("segment_id", ""),
                action,
                proposed_text if proposed_text is not None else "",
                suggestion.get("reason") or "",
                suggestion.get("status") or "",
            ]
        )
    return _table(
        ["suggestion_id", "segment_id", "action", "proposed_text", "reason", "status"],
        rows,
    )


def _segment_text(
    segments: Mapping[int, dict[str, Any]] | Sequence[dict[str, Any]] | None,
    segment_id: object,
) -> str:
    if segments is None:
        return ""
    try:
        index = int(segment_id)
    except (TypeError, ValueError):
        return ""
    if isinstance(segments, Mapping):
        segment = segments.get(index)
        if segment is None:
            segment = segments.get(segment_id)  # type: ignore[arg-type]
    elif 0 <= index < len(segments):
        segment = segments[index]
    else:
        segment = None
    if not isinstance(segment, dict):
        return ""
    return str(segment.get("text") or "").strip()


def format_cuts_table(
    candidates: Sequence[dict[str, Any]],
    segments: Mapping[int, dict[str, Any]] | Sequence[dict[str, Any]] | None = None,
) -> str:
    """Format persisted cut candidates (id, segments, start/end text, title, status)."""
    rows = []
    for candidate in candidates:
        start_segment = candidate.get("start_segment", "")
        end_segment = candidate.get("end_segment", "")
        start_text = _segment_text(segments, start_segment) if segments is not None else ""
        end_text = _segment_text(segments, end_segment) if segments is not None else ""
        if not start_text:
            start_text = str(candidate.get("start_text") or "")
        if not end_text:
            end_text = str(candidate.get("end_text") or "")
        rows.append(
            [
                candidate.get("id", ""),
                f"{start_segment}-{end_segment}",
                start_text,
                end_text,
                candidate.get("title") or "",
                candidate.get("status") or "",
            ]
        )
    return _table(
        ["id", "segments", "start_text", "end_text", "title", "status"],
        rows,
    )


def format_panels_table(candidates: Sequence[dict[str, Any]]) -> str:
    """Format persisted panel candidates as one row per panel P1-P6."""
    rows: list[list[object]] = []
    for candidate in candidates:
        cut_id = candidate.get("cut_id", "")
        status = candidate.get("status") or ""
        panels = candidate.get("panels")
        if not isinstance(panels, list):
            panels = [candidate]
        for index, panel in enumerate(panels, start=1):
            panel_index = int(panel.get("panel_index", index))
            rows.append(
                [
                    cut_id,
                    status,
                    f"P{panel_index}",
                    f"{panel.get('start_segment', '')}-{panel.get('end_segment', '')}",
                    _seconds(panel.get("start", 0.0)),
                    _seconds(panel.get("end", 0.0)),
                    panel.get("text", ""),
                ]
            )
    return _table(
        ["cut_id", "status", "panel", "segments", "start", "end", "text"],
        rows,
    )
