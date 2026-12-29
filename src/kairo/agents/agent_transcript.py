"""Transcript Review Agent builder and flexible review tools.

The agent is stateless by design: every chat turn rebuilds it from the persisted
artifacts, so no Agno session/database is required. The JSON artifacts are the
single source of truth. Tools accept edits and deletions regardless of the
current suggestion or segment status, including already reviewed segments.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agno.agent import Agent

from kairo.agents.formatters import format_suggestions_table, format_transcript_table
from kairo.agents.prompts import (
    NEXT_STEP_AFTER_REVIEW,
    TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS,
    TRANSCRIPT_REVIEW_AGENT_NAME,
    TRANSCRIPT_REVIEW_AGENT_ROLE,
)
from kairo.config.providers import build_model
from kairo.transcript.segments import (
    format_numbered_transcript,
    load_transcript_file,
    rehydrate_segments,
)

__all__ = [
    "build_transcript_review_agent",
    "build_transcript_tools",
    "format_numbered_transcript",
    "format_review_context",
    "load_transcript_file",
]

_SUGGESTION_FIELDS = {"id", "segment_id", "type", "reason", "origin", "status"}


def _artifact_paths(
    transcript_path: Path,
    suggestions_path: str | Path | None,
    reviewed_path: str | Path | None,
) -> tuple[Path, Path]:
    default_dir = transcript_path.parent
    suggestions = (
        Path(suggestions_path)
        if suggestions_path is not None
        else default_dir / "suggestions.json"
    )
    reviewed = (
        Path(reviewed_path)
        if reviewed_path is not None
        else default_dir / "reviewed.json"
    )
    return suggestions, reviewed


@dataclass
class _ReviewState:
    segments: dict[int, dict]
    valid_ids: set[int]
    suggestions_path: Path
    reviewed_path: Path
    suggestions: list[dict] = field(default_factory=list)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _persist_suggestions(state: _ReviewState) -> None:
    _write_json(state.suggestions_path, state.suggestions)


def _persist_reviewed(state: _ReviewState) -> None:
    ordered = [dict(state.segments[seg_id]) for seg_id in sorted(state.segments)]
    _write_json(state.reviewed_path, ordered)


def _next_suggestion_id(state: _ReviewState) -> str:
    numbers = []
    for suggestion in state.suggestions:
        raw_id = str(suggestion.get("id") or "")
        if raw_id.startswith("S") and raw_id[1:].isdigit():
            numbers.append(int(raw_id[1:]))
    return f"S{max(numbers, default=0) + 1}"


def _require_valid_segment_id(state: _ReviewState, segment_id: int) -> int:
    if segment_id not in state.valid_ids:
        raise ValueError(f"invalid segment_id: {segment_id}")
    return int(segment_id)


def _require_active_segment(state: _ReviewState, segment_id: int) -> dict:
    _require_valid_segment_id(state, segment_id)
    if segment_id not in state.segments:
        raise ValueError(f"segment_id {segment_id} was already deleted")
    return state.segments[segment_id]


def _require_reason(reason: object) -> str:
    cleaned = str(reason or "").strip()
    if not cleaned:
        raise ValueError("reason must not be empty")
    return cleaned


def _require_text(value: object, name: str = "text") -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _find_suggestion(state: _ReviewState, suggestion_id: str) -> dict:
    for suggestion in state.suggestions:
        if suggestion["id"] == suggestion_id:
            return suggestion
    raise ValueError(f"unknown suggestion_id: {suggestion_id}")


def _load_suggestions(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"suggestions file must contain a list: {path}")
    for idx, item in enumerate(raw):
        if not isinstance(item, dict) or not _SUGGESTION_FIELDS.issubset(item):
            raise ValueError(f"invalid suggestion at index {idx}: {item}")
        if item["type"] not in ("edit", "delete"):
            raise ValueError(f"invalid suggestion type at index {idx}: {item['type']}")
        if item["status"] not in ("pending", "applied", "rejected"):
            raise ValueError(f"invalid suggestion status at index {idx}: {item['status']}")
    return raw


def format_review_context(state: _ReviewState) -> str:
    """Build the dynamic context injected on every agent rebuild."""
    lines = [
        format_numbered_transcript(state.segments),
        "",
        "REVIEWED TRANSCRIPT TABLE (present this exact markdown table when the user asks to see the transcript):",
        format_transcript_table(state.segments),
        "",
        "REVIEW STATE (rebuilt from the persisted JSON artifacts — authoritative):",
        f"Active segment_ids: {', '.join(str(i) for i in sorted(state.segments))}",
    ]
    pending = [s for s in state.suggestions if s["status"] == "pending"]
    if state.suggestions:
        lines.append("Existing suggestions (reuse them; DO NOT duplicate them):")
        for s in state.suggestions:
            target = "DELETE" if s["type"] == "delete" else f"EDIT -> {s['proposed_text']!r}"
            lines.append(
                f"- {s['id']} | segment_id={s['segment_id']} | {target} | "
                f"origin={s['origin']} | status={s['status']} | reason: {s['reason']}"
            )
        lines.append(
            f"Pending suggestions awaiting the user's decision: {len(pending)}. "
            "To apply an approved suggestion call edit_suggestion with status='applied' "
            "and omit proposed_text (the tool reuses the stored text). To reject one call "
            "edit_suggestion with status='rejected'. Use edit_suggestion to adjust a "
            "suggestion or delete_suggestion to remove it. Use edit_segment or "
            "write_segment (or delete_segment) for direct edits/deletions of reviewed "
            "segments, including already applied ones."
        )
        lines.extend(
            [
                "",
                "SUGGESTIONS TABLE (present this exact markdown table when reporting proposals or decisions):",
                format_suggestions_table(state.suggestions),
            ]
        )
    else:
        lines.append(
            "No suggestions exist yet. Register them with write_suggestion and wait for "
            "the user's decision; use edit_segment / write_segment / delete_segment for "
            "direct changes to reviewed segments."
        )
    return "\n".join(lines)


def build_transcript_tools(
    transcript_path: str | Path,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
) -> tuple[dict[str, Callable[..., str]], str]:
    """Create the flexible review tools and dynamic context for one chat turn.

    When both artifacts already exist, the state is rehydrated from them so the
    agent can be rebuilt from scratch on every message. Returns the tool mapping
    and the `additional_context` string for this turn.
    """
    source_path = Path(transcript_path)
    initial_segments = load_transcript_file(source_path)
    sugg_path, rev_path = _artifact_paths(source_path, suggestions_path, reviewed_path)

    has_state = sugg_path.is_file() and rev_path.is_file()
    if has_state:
        suggestions = _load_suggestions(sugg_path)
        active = rehydrate_segments(initial_segments, load_transcript_file(rev_path))
    else:
        suggestions = []
        active = {idx: dict(seg) for idx, seg in enumerate(initial_segments)}

    state = _ReviewState(
        segments=active,
        valid_ids=set(range(len(initial_segments))),
        suggestions_path=sugg_path,
        reviewed_path=rev_path,
        suggestions=suggestions,
    )
    if not has_state:
        # Initialize both artifacts, but never overwrite an existing run's state.
        _persist_suggestions(state)
        _persist_reviewed(state)

    def _persisted_transcript_table(segments: dict[int, dict] | None = None) -> str:
        if segments is not None:
            return format_transcript_table(segments)
        reviewed = load_transcript_file(state.reviewed_path)
        return format_transcript_table(rehydrate_segments(initial_segments, reviewed))

    def _persisted_suggestions_table() -> str:
        return format_suggestions_table(_load_suggestions(state.suggestions_path))

    def _pending_suggestions() -> int:
        return sum(1 for suggestion in state.suggestions if suggestion["status"] == "pending")

    def _write_reviewed_text(segment_id: int, text: str) -> None:
        if segment_id in state.segments:
            state.segments[segment_id]["text"] = text
            return
        original = initial_segments[segment_id]
        state.segments[segment_id] = {
            "start": float(original["start"]),
            "end": float(original["end"]),
            "text": text,
        }

    def _remove_reviewed_segment(segment_id: int) -> None:
        if len(state.segments) <= 1:
            raise ValueError("cannot delete the last remaining transcript segment")
        state.segments.pop(segment_id)

    def _append_user_suggestion(
        segment_id: int, *, is_delete: bool, text: str | None, reason: str
    ) -> str:
        suggestion_id = _next_suggestion_id(state)
        state.suggestions.append(
            {
                "id": suggestion_id,
                "segment_id": segment_id,
                "type": "delete" if is_delete else "edit",
                "proposed_text": None if is_delete else text,
                "reason": reason,
                "origin": "user",
                "status": "applied",
                "applied_text": None if is_delete else text,
            }
        )
        return suggestion_id

    def write_suggestion(
        segment_id: int,
        proposed_text: str | None,
        reason: str,
    ) -> str:
        """Register a pending edit or deletion suggestion for one transcript segment.

        Pass `proposed_text=None` to register a deletion suggestion. Pass a string
        to register a text correction. The transcript itself is not modified until
        the suggestion is approved.
        """
        current = _require_active_segment(state, segment_id)
        cleaned_reason = _require_reason(reason)
        if proposed_text is None:
            suggestion_id = _next_suggestion_id(state)
            state.suggestions.append(
                {
                    "id": suggestion_id,
                    "segment_id": segment_id,
                    "type": "delete",
                    "proposed_text": None,
                    "reason": cleaned_reason,
                    "origin": "agent",
                    "status": "pending",
                }
            )
            _persist_suggestions(state)
            return (
                f"Proposed deletion {suggestion_id} of segment {segment_id} "
                f"('{current['text']}') (reason: {cleaned_reason})\n\n"
                f"{_persisted_suggestions_table()}"
            )

        cleaned_text = _require_text(proposed_text, "proposed_text")
        if cleaned_text == current["text"]:
            raise ValueError("proposed_text is identical to the current text")
        suggestion_id = _next_suggestion_id(state)
        state.suggestions.append(
            {
                "id": suggestion_id,
                "segment_id": segment_id,
                "type": "edit",
                "proposed_text": cleaned_text,
                "reason": cleaned_reason,
                "origin": "agent",
                "status": "pending",
            }
        )
        _persist_suggestions(state)
        return (
            f"Proposed edit {suggestion_id} on segment {segment_id}: "
            f"'{current['text']}' -> '{cleaned_text}' (reason: {cleaned_reason})\n\n"
            f"{_persisted_suggestions_table()}"
        )

    def edit_suggestion(
        suggestion_id: str,
        reason: str | None = None,
        proposed_text: str | None = None,
        status: str | None = None,
    ) -> str:
        """Edit a suggestion or move it to pending, applied, or rejected.

        Works on a suggestion in any current status. Setting `status='applied'`
        writes its stored change to the reviewed transcript; `status='rejected'`
        only records the refusal. Setting `status='pending'` or rejecting an
        already applied suggestion does not roll back text already in the
        reviewed transcript — use `edit_segment` (or `write_segment`) for direct corrections.
        """
        suggestion = _find_suggestion(state, str(suggestion_id).strip())
        pending_before = _pending_suggestions()
        current_status = suggestion["status"]

        cleaned_reason = (
            _require_reason(reason) if reason is not None else str(suggestion["reason"])
        )
        cleaned_text: str | None = None
        if proposed_text is not None:
            cleaned_text = _require_text(proposed_text, "proposed_text")
        if status is not None:
            cleaned_status = str(status).strip().lower()
            if cleaned_status not in ("pending", "applied", "rejected"):
                raise ValueError("status must be 'pending', 'applied', or 'rejected'")
            target_status = cleaned_status
        else:
            target_status = current_status

        next_type = "edit" if cleaned_text is not None else suggestion["type"]
        next_text = cleaned_text if cleaned_text is not None else suggestion.get("proposed_text")
        next_reason = cleaned_reason

        transcript_changed = False
        applied_text = suggestion.get("applied_text")
        if target_status == "applied":
            if next_type == "delete":
                segment_id = suggestion["segment_id"]
                if segment_id in state.segments:
                    _require_active_segment(state, segment_id)
                    if len(state.segments) <= 1:
                        raise ValueError("cannot delete the last remaining transcript segment")
                    state.segments.pop(segment_id)
                    transcript_changed = True
                elif current_status != "applied":
                    raise ValueError(f"segment_id {segment_id} was already deleted")
                applied_text = None
            else:
                segment_id = suggestion["segment_id"]
                _require_valid_segment_id(state, segment_id)
                text = _require_text(next_text, "proposed_text")
                if segment_id in state.segments:
                    if state.segments[segment_id]["text"] != text:
                        state.segments[segment_id]["text"] = text
                        transcript_changed = True
                else:
                    if current_status == "applied":
                        raise ValueError(f"segment_id {segment_id} was already deleted")
                    _write_reviewed_text(segment_id, text)
                    transcript_changed = True
                applied_text = text

        suggestion["type"] = next_type
        suggestion["proposed_text"] = None if next_type == "delete" else next_text
        suggestion["reason"] = next_reason
        suggestion["status"] = target_status
        if target_status == "applied":
            suggestion["applied_text"] = applied_text

        _persist_suggestions(state)
        if transcript_changed:
            _persist_reviewed(state)

        if transcript_changed and target_status == "applied":
            action = (
                "deleted"
                if suggestion["type"] == "delete"
                else f"updated to '{suggestion.get('applied_text')}'"
            )
            message = (
                f"Applied {suggestion['id']}: segment {suggestion['segment_id']} {action}\n\n"
                f"{_persisted_transcript_table()}"
            )
        elif target_status == "rejected":
            message = (
                f"Rejected {suggestion['id']} on segment {suggestion['segment_id']}\n\n"
                f"{_persisted_suggestions_table()}"
            )
        elif target_status == "applied":
            message = (
                f"Applied {suggestion['id']}: no further transcript change was needed\n\n"
                f"{_persisted_transcript_table()}"
            )
        else:
            message = (
                f"Updated suggestion {suggestion['id']}\n\n"
                f"{_persisted_suggestions_table()}"
            )
        if pending_before > 0 and _pending_suggestions() == 0:
            message += f"\n\n{NEXT_STEP_AFTER_REVIEW}"
        return message

    def delete_suggestion(suggestion_id: str) -> str:
        """Remove a suggestion record regardless of its status."""
        suggestion = _find_suggestion(state, str(suggestion_id).strip())
        state.suggestions.remove(suggestion)
        _persist_suggestions(state)
        return f"Removed suggestion {suggestion['id']}\n\n{_persisted_suggestions_table()}"

    def edit_segment(segment_id: int, text: str, reason: str) -> str:
        """Directly edit a reviewed transcript segment, or restore a deleted one.

        Valid in any status, including already approved/reviewed segments. This
        writes the exact text to the reviewed transcript and records an applied
        user-origin entry in the suggestion history.
        """
        _require_valid_segment_id(state, segment_id)
        cleaned_reason = _require_reason(reason)
        cleaned_text = _require_text(text, "text")
        if segment_id in state.segments and state.segments[segment_id]["text"] == cleaned_text:
            raise ValueError("new text is identical to the current text")
        pending_before = _pending_suggestions()
        _write_reviewed_text(segment_id, cleaned_text)
        suggestion_id = _append_user_suggestion(
            segment_id, is_delete=False, text=cleaned_text, reason=cleaned_reason
        )
        _persist_suggestions(state)
        _persist_reviewed(state)
        message = (
            f"Applied {suggestion_id}: segment {segment_id} updated to '{cleaned_text}'\n\n"
            f"{_persisted_transcript_table()}"
        )
        if pending_before > 0 and _pending_suggestions() == 0:
            message += f"\n\n{NEXT_STEP_AFTER_REVIEW}"
        return message

    def write_segment(segment_id: int, text: str, reason: str) -> str:
        """Directly write/edit a reviewed transcript segment in any status (alias of edit_segment)."""
        return edit_segment(segment_id, text, reason)

    def delete_segment(segment_id: int, reason: str) -> str:
        """Directly delete a reviewed transcript segment regardless of its status."""
        _require_active_segment(state, segment_id)
        cleaned_reason = _require_reason(reason)
        pending_before = _pending_suggestions()
        _remove_reviewed_segment(segment_id)
        suggestion_id = _append_user_suggestion(
            segment_id, is_delete=True, text=None, reason=cleaned_reason
        )
        _persist_suggestions(state)
        _persist_reviewed(state)
        message = (
            f"Applied {suggestion_id}: segment {segment_id} deleted\n\n"
            f"{_persisted_transcript_table()}"
        )
        if pending_before > 0 and _pending_suggestions() == 0:
            message += f"\n\n{NEXT_STEP_AFTER_REVIEW}"
        return message

    tools: dict[str, Callable[..., str]] = {
        "write_suggestion": write_suggestion,
        "edit_suggestion": edit_suggestion,
        "delete_suggestion": delete_suggestion,
        "edit_segment": edit_segment,
        "write_segment": write_segment,
        "delete_segment": delete_segment,
    }
    return tools, format_review_context(state)


def build_transcript_review_agent(
    transcript_path: str | Path,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    *,
    provider: str | None = None,
    model_id: str | None = None,
) -> Agent:
    """Build the Transcript Review Agent for a single chat turn.

    Stateless by design: call this again on every user message. The tools reload
    the review state from `suggestions.json` and `reviewed.json`, and the
    injected context reflects the current state of the run.
    """
    tools, context = build_transcript_tools(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
    )
    return Agent(
        name=TRANSCRIPT_REVIEW_AGENT_NAME,
        role=TRANSCRIPT_REVIEW_AGENT_ROLE,
        model=build_model(provider, model_id=model_id),
        instructions=TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS,
        additional_context=context,
        tools=[
            tools["write_suggestion"],
            tools["edit_suggestion"],
            tools["delete_suggestion"],
            tools["edit_segment"],
            tools["write_segment"],
            tools["delete_segment"],
        ],
        telemetry=False,
    )
