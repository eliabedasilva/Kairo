"""Phase 7: Transcript Review Agent builder and suggestion/apply tools.

The agent is stateless by design: every chat turn rebuilds it from the persisted
artifacts, so no Agno session/database is required. The JSON artifacts are the
single source of truth.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agno.agent import Agent

from kairo.prompts import (
    TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS,
    TRANSCRIPT_REVIEW_AGENT_NAME,
    TRANSCRIPT_REVIEW_AGENT_ROLE,
)
from kairo.providers import build_model

__all__ = [
    "build_transcript_review_agent",
    "build_transcript_tools",
    "format_numbered_transcript",
    "format_review_context",
    "load_transcript_file",
]

_SUGGESTION_FIELDS = {"id", "segment_id", "type", "reason", "origin", "status"}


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
        normalized.append(
            {
                "start": start,
                "end": end,
                "text": str(seg["text"]).strip(),
            }
        )
    return normalized


def format_numbered_transcript(segments: dict[int, dict]) -> str:
    """Format active segments with their stable 0-based segment_id for agent context."""
    lines = ["Numbered transcript segments (use `segment_id` when calling tools):"]
    for segment_id in sorted(segments):
        seg = segments[segment_id]
        start = float(seg["start"])
        end = float(seg["end"])
        text = str(seg["text"]).strip()
        lines.append(f"[segment_id={segment_id}] ({start:.2f}s - {end:.2f}s): {text}")
    return "\n".join(lines)


def _artifact_paths(
    transcript_path: Path,
    suggestions_path: str | Path | None,
    reviewed_path: str | Path | None,
) -> tuple[Path, Path]:
    default_dir = transcript_path.parent
    default_stem = transcript_path.stem
    suggestions = (
        Path(suggestions_path)
        if suggestions_path is not None
        else default_dir / f"{default_stem}.suggestions.json"
    )
    reviewed = (
        Path(reviewed_path)
        if reviewed_path is not None
        else default_dir / f"{default_stem}.reviewed.json"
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
    return f"S{len(state.suggestions) + 1}"


def _require_active_segment(state: _ReviewState, segment_id: int) -> dict:
    if segment_id not in state.valid_ids:
        raise ValueError(f"invalid segment_id: {segment_id}")
    if segment_id not in state.segments:
        raise ValueError(f"segment_id {segment_id} was already deleted")
    return state.segments[segment_id]


def _require_reason(reason: str) -> str:
    cleaned = str(reason).strip()
    if not cleaned:
        raise ValueError("reason must not be empty")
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


def _rehydrate_segments(original: list[dict], reviewed: list[dict]) -> dict[int, dict]:
    """Rebuild the stable segment_id map from reviewed.json timestamps.

    `reviewed.json` keeps the public [{start, end, text}] contract and never
    stores IDs, so IDs are recovered by matching the immutable (start, end)
    pair against the original transcript.
    """
    by_key = {
        (float(seg["start"]), float(seg["end"])): idx for idx, seg in enumerate(original)
    }
    active: dict[int, dict] = {}
    for seg in reviewed:
        key = (float(seg["start"]), float(seg["end"]))
        if key not in by_key:
            raise ValueError(f"reviewed segment {key} has no matching original segment")
        segment_id = by_key[key]
        if segment_id in active:
            raise ValueError(f"duplicate timestamp pair {key} in reviewed transcript")
        active[segment_id] = {
            "start": key[0],
            "end": key[1],
            "text": str(seg["text"]).strip(),
        }
    if not active:
        raise ValueError("reviewed transcript is empty")
    return active


def format_review_context(state: _ReviewState) -> str:
    """Build the dynamic context injected on every agent rebuild."""
    lines = [
        format_numbered_transcript(state.segments),
        "",
        "REVIEW STATE (rebuilt from the persisted JSON artifacts — authoritative):",
        f"Active segment_ids: {', '.join(str(i) for i in sorted(state.segments))}",
    ]
    pending = [s for s in state.suggestions if s["status"] == "pending"]
    if state.suggestions:
        lines.append("Existing suggestions (DO NOT propose these again):")
        for s in state.suggestions:
            target = "DELETE" if s["type"] == "delete" else f"EDIT -> {s['proposed_text']!r}"
            lines.append(
                f"- {s['id']} | segment_id={s['segment_id']} | {target} | "
                f"origin={s['origin']} | status={s['status']} | reason: {s['reason']}"
            )
        lines.append(
            f"Pending suggestions awaiting the user's decision: {len(pending)}. "
            "To apply an approved one, call apply_change with "
            "source='agent_suggestion:<id>' and OMIT new_text (the tool uses the exact "
            "stored proposed_text). "
            "To refuse one, call reject_suggestion. Never call propose_edit or "
            "propose_deletion for a segment that already has a suggestion."
        )
    else:
        lines.append(
            "No suggestions exist yet. Register them with propose_edit / "
            "propose_deletion and wait for the user's decision."
        )
    return "\n".join(lines)


def build_transcript_tools(
    transcript_path: str | Path,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
) -> tuple[dict[str, Callable[..., str]], str]:
    """Create the review tools and the dynamic context for one chat turn.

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
        active = _rehydrate_segments(initial_segments, load_transcript_file(rev_path))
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

    def propose_edit(segment_id: int, proposed_text: str, reason: str) -> str:
        """Register a suggested text correction for a single transcript segment.

        WHEN TO USE:
        - To collapse an ASR loop repetition inside a single segment.
        - To fix a loanword or proper noun spelled phonetically in the video's
          language (e.g., 'raquear' -> 'hackear', 'onio' -> 'onion').
        - To fix an unmistakable phonetic word error proven by scene context.

        WHEN NOT TO USE:
        - Never propose a merely plausible replacement for a doubtful word.
        - Never propose paraphrases, grammar fixes, or style edits.
        - Never re-propose a suggestion already listed in REVIEW STATE.
        - Proposing does NOT modify the transcript; only `apply_change` does.

        Args:
            segment_id: Stable 0-based ID from the numbered transcript.
            proposed_text: The exact corrected text for this single segment.
            reason: The specific ASR defect being corrected.
        """
        current = _require_active_segment(state, segment_id)
        cleaned_text = str(proposed_text).strip()
        if not cleaned_text:
            raise ValueError("proposed_text must not be empty")
        if cleaned_text == current["text"]:
            raise ValueError("proposed_text is identical to the current text")
        cleaned_reason = _require_reason(reason)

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
            f"'{current['text']}' -> '{cleaned_text}' (reason: {cleaned_reason})"
        )

    def propose_deletion(segment_id: int, reason: str) -> str:
        """Register a suggested deletion of an entire transcript segment.

        WHEN TO USE:
        - Extreme, provable ASR artifacts unrelated to the scene (end-cards,
          watermarks, trailing noise, or a segment in the wrong language).
        - Low-narrative segments that carry no story and would become weak
          captions in the 2x3 grid (isolated laughter, bare exclamations,
          empty interjections).

        WHEN NOT TO USE:
        - Never propose deleting genuine dialogue or repeated lines that carry
          the story. Repetition alone is not proof of an ASR error.
        - Never re-propose a suggestion already listed in REVIEW STATE.
        - Proposing does NOT modify the transcript; only `apply_change` does.

        Args:
            segment_id: Stable 0-based ID of the segment to remove.
            reason: Why the full context proves this segment is removable.
        """
        current = _require_active_segment(state, segment_id)
        cleaned_reason = _require_reason(reason)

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
            f"('{current['text']}') (reason: {cleaned_reason})"
        )

    def reject_suggestion(suggestion_id: str) -> str:
        """Mark a proposed suggestion as rejected after the user refuses it in chat.

        WHEN TO USE:
        - When the user explicitly declines a pending suggestion.

        WHEN NOT TO USE:
        - Do not reject a suggestion that was already applied.

        Args:
            suggestion_id: ID returned by `propose_edit` or `propose_deletion`.
        """
        suggestion = _find_suggestion(state, str(suggestion_id).strip())
        if suggestion["status"] != "pending":
            raise ValueError(f"suggestion {suggestion_id} is not pending")
        suggestion["status"] = "rejected"
        _persist_suggestions(state)
        return f"Rejected {suggestion_id} on segment {suggestion['segment_id']}"

    def apply_change(
        segment_id: int,
        reason: str,
        source: str,
        new_text: str | None = None,
    ) -> str:
        """Apply exactly one approved suggestion or one user-requested change.

        This is the ONLY tool that writes the reviewed transcript. It is always
        driven by an explicit user decision in the chat.

        WHEN TO USE:
        - `source='agent_suggestion:<id>'`: the user approved that suggestion.
          OMIT `new_text` — the tool uses the exact `proposed_text` already stored
          in the suggestion, so you never re-type accented or long text.
        - `source='user_request'`: the user asked for a change of their own,
          including one the agent never proposed.

        WHEN NOT TO USE:
        - Never apply a change the user did not approve or request.
        - Never use a made-up source value.
        - Never pass a `new_text` that differs from an approved suggestion's
          stored `proposed_text`.

        Args:
            segment_id: Stable 0-based ID of the target segment.
            reason: Why this exact change is being applied.
            source: Either 'user_request' or 'agent_suggestion:<suggestion_id>'.
            new_text: Omit for approved suggestions. For `user_request`, pass the
                exact requested text for an edit, or omit it for a deletion.
        """
        _require_active_segment(state, segment_id)
        cleaned_reason = _require_reason(reason)
        cleaned_source = str(source).strip()
        supplied_text = None if new_text is None else str(new_text).strip()
        if isinstance(new_text, str) and not supplied_text:
            raise ValueError("pass new_text=None for a deletion, not an empty string")

        if cleaned_source == "user_request":
            is_delete = new_text is None
            cleaned_text = supplied_text
            suggestion_id = _next_suggestion_id(state)
            state.suggestions.append(
                {
                    "id": suggestion_id,
                    "segment_id": segment_id,
                    "type": "delete" if is_delete else "edit",
                    "proposed_text": cleaned_text,
                    "reason": cleaned_reason,
                    "origin": "user",
                    "status": "applied",
                }
            )
        elif cleaned_source.startswith("agent_suggestion:"):
            suggestion_id = cleaned_source.split(":", 1)[1].strip()
            suggestion = _find_suggestion(state, suggestion_id)
            if suggestion["status"] != "pending":
                raise ValueError(f"suggestion {suggestion_id} is not pending")
            if suggestion["segment_id"] != segment_id:
                raise ValueError(f"suggestion {suggestion_id} targets another segment")
            proposed = suggestion["proposed_text"]
            if supplied_text is not None and supplied_text != proposed:
                raise ValueError(
                    "new_text must match the suggestion's proposed_text; omit it"
                )
            is_delete = suggestion["type"] == "delete"
            cleaned_text = proposed
            suggestion["status"] = "applied"
            suggestion["applied_text"] = cleaned_text
        else:
            raise ValueError("source must be 'user_request' or 'agent_suggestion:<id>'")

        if is_delete:
            if len(state.segments) <= 1:
                raise ValueError("cannot delete the last remaining transcript segment")
            state.segments.pop(segment_id)
        else:
            state.segments[segment_id]["text"] = cleaned_text

        _persist_suggestions(state)
        _persist_reviewed(state)
        action = "deleted" if is_delete else f"updated to '{cleaned_text}'"
        return (
            f"Applied {suggestion_id}: segment {segment_id} {action} "
            f"(source: {cleaned_source}, reason: {cleaned_reason})"
        )

    tools: dict[str, Callable[..., str]] = {
        "propose_edit": propose_edit,
        "propose_deletion": propose_deletion,
        "apply_change": apply_change,
        "reject_suggestion": reject_suggestion,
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
    """Build the Phase 7 Transcript Review Agent for a single chat turn.

    Stateless by design: call this again on every user message. The tools reload
    the review state from `*.suggestions.json` and `*.reviewed.json`, and the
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
            tools["propose_edit"],
            tools["propose_deletion"],
            tools["apply_change"],
            tools["reject_suggestion"],
        ],
        telemetry=False,
    )
