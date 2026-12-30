"""Find Agent builder and flexible cut tools.

The agent is stateless by design: every chat turn rebuilds it from the persisted
artifacts, so no Agno session/database is required. The JSON artifacts are the
single source of truth. Cuts can be created, edited, or deleted in any status;
`cuts.json` is regenerated automatically from the confirmed cuts and downstream
artifacts for the affected cut are invalidated.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agno.agent import Agent

from kairo.agents.formatters import format_cuts_table
from kairo.agents.prompts import (
    FIND_AGENT_INSTRUCTIONS,
    FIND_AGENT_NAME,
    FIND_AGENT_ROLE,
    NEXT_STEP_AFTER_CUTS,
)
from kairo.config.providers import build_model
from kairo.render.invalidation import (
    DownstreamPaths,
    downstream_paths_for_transcript,
    invalidate_cut_downstream,
)
from kairo.transcript.segments import (
    active_ids,
    format_numbered_transcript,
    load_transcript_file,
    rehydrate_segments,
    resolve_transcript_path,
)

__all__ = [
    "FIND_MAX_CANDIDATES",
    "FIND_MIN_SEGMENTS",
    "build_find_agent",
    "build_find_tools",
    "format_candidate_context",
]

FIND_MIN_SEGMENTS = 6
FIND_MAX_CANDIDATES = 5
FIND_PREFERRED_MIN_SECONDS = 20.0
FIND_PREFERRED_MAX_SECONDS = 60.0
_CUT_STATUSES = ("proposed", "confirmed", "discarded")

_FIND_CANDIDATE_FIELDS = {
    "id",
    "start_segment",
    "end_segment",
    "start",
    "end",
    "text",
    "title",
    "hook",
    "why",
    "evidence",
    "origin",
    "status",
}


@dataclass
class _FindState:
    segments: dict[int, dict]
    valid_ids: set[int]
    candidates_path: Path
    cuts_path: Path
    downstream_paths: DownstreamPaths
    candidates: list[dict] = field(default_factory=list)
    finalized: bool = False


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_artifact_paths(
    transcript_path: Path,
    candidates_path: str | Path | None,
    cuts_path: str | Path | None,
) -> tuple[Path, Path]:
    default_dir = transcript_path.parent
    candidates = (
        Path(candidates_path)
        if candidates_path is not None
        else default_dir / "candidates.json"
    )
    cuts = Path(cuts_path) if cuts_path is not None else default_dir / "cuts.json"
    return candidates, cuts


def _load_candidates(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"candidates file must contain a list: {path}")
    for idx, item in enumerate(raw):
        if not isinstance(item, dict) or not _FIND_CANDIDATE_FIELDS.issubset(item):
            raise ValueError(f"invalid candidate at index {idx}: {item}")
        if item["status"] not in _CUT_STATUSES:
            raise ValueError(f"invalid candidate status at index {idx}: {item['status']}")
    return raw


def _persist_candidates(state: _FindState) -> None:
    _write_json(state.candidates_path, state.candidates)


def _persist_cuts(state: _FindState) -> None:
    confirmed = [c for c in state.candidates if c["status"] == "confirmed"]
    ordered = sorted(confirmed, key=lambda c: (c["start_segment"], c["end_segment"]))
    _write_json(
        state.cuts_path,
        [
            {
                "id": c["id"],
                "start_segment": c["start_segment"],
                "end_segment": c["end_segment"],
                "start": c["start"],
                "end": c["end"],
                "text": c["text"],
                "title": c.get("title") or "",
                "hook": c.get("hook") or "",
                "reason": c.get("decision_reason") or c.get("why") or c.get("reason") or "",
            }
            for c in ordered
        ],
    )
    state.finalized = bool(confirmed)


def _require_text(value: object, name: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _require_status(value: object) -> str:
    cleaned = str(value or "").strip().lower()
    if cleaned not in _CUT_STATUSES:
        raise ValueError("status must be 'proposed', 'confirmed', or 'discarded'")
    return cleaned


def _find_candidate(state: _FindState, cut_id: str) -> dict | None:
    cleaned = str(cut_id or "").strip()
    for candidate in state.candidates:
        if candidate["id"] == cleaned:
            return candidate
    return None


def _next_cut_id(state: _FindState) -> str:
    numbers = []
    for candidate in state.candidates:
        raw_id = str(candidate.get("id") or "")
        if raw_id.startswith("C") and raw_id[1:].isdigit():
            numbers.append(int(raw_id[1:]))
    return f"C{max(numbers, default=0) + 1}"


def _range_ids(state: _FindState, start_segment: int, end_segment: int) -> list[int]:
    if start_segment not in state.valid_ids or end_segment not in state.valid_ids:
        raise ValueError(f"invalid segment range: {start_segment}-{end_segment}")
    if end_segment < start_segment:
        raise ValueError(f"end_segment must be >= start_segment: {start_segment}-{end_segment}")
    if start_segment not in state.segments or end_segment not in state.segments:
        raise ValueError("range touches a deleted segment")
    ids = active_ids(state.segments, start_segment, end_segment)
    if len(ids) < FIND_MIN_SEGMENTS:
        raise ValueError(
            f"a cut must cover at least {FIND_MIN_SEGMENTS} active segments (got {len(ids)})"
        )
    return ids


def _cut_fields(state: _FindState, ids: list[int]) -> dict:
    first = state.segments[ids[0]]
    last = state.segments[ids[-1]]
    text = " ".join(str(state.segments[i]["text"]).strip() for i in ids).strip()
    return {"start": float(first["start"]), "end": float(last["end"]), "text": text}


def _find_duplicate_range(
    state: _FindState, start_segment: int, end_segment: int, exclude_id: str | None = None
) -> dict | None:
    for candidate in state.candidates:
        if (
            candidate["start_segment"] == start_segment
            and candidate["end_segment"] == end_segment
            and candidate["id"] != exclude_id
        ):
            return candidate
    return None


def _read_find_state(
    transcript_path: Path,
    candidates_path: str | Path | None,
    cuts_path: str | Path | None,
    downstream_paths: DownstreamPaths | None,
) -> tuple[_FindState, bool]:
    """Load the cut state from persisted artifacts (fresh read)."""
    source_path = Path(transcript_path)
    original = load_transcript_file(source_path)
    resolved = resolve_transcript_path(source_path)
    reviewed = original if resolved == source_path else load_transcript_file(resolved)
    cand_path, cuts_path_resolved = _find_artifact_paths(
        source_path, candidates_path, cuts_path
    )
    has_state = cand_path.is_file()
    candidates = _load_candidates(cand_path) if has_state else []
    downstream = downstream_paths or downstream_paths_for_transcript(source_path)
    state = _FindState(
        segments=rehydrate_segments(original, reviewed),
        valid_ids=set(range(len(original))),
        candidates_path=cand_path,
        cuts_path=cuts_path_resolved,
        downstream_paths=downstream,
        candidates=candidates,
        finalized=any(c["status"] == "confirmed" for c in candidates),
    )
    return state, has_state


def _validate_evidence(evidence: object, ids: list[int]) -> list[int]:
    if not isinstance(evidence, (list, tuple)) or not evidence:
        raise ValueError("evidence must list at least one segment_id")
    cleaned = sorted({int(item) for item in evidence})
    outside = [item for item in cleaned if item not in ids]
    if outside:
        raise ValueError(f"evidence outside the cut range: {outside}")
    return cleaned


def format_candidate_context(state: _FindState) -> str:
    """Build the dynamic context injected on every Find Agent rebuild."""
    lines = [
        format_numbered_transcript(state.segments),
        "",
        "CANDIDATE STATE (rebuilt from the persisted JSON artifacts — authoritative):",
        f"Finalized: {state.finalized}",
        f"Candidates: {len(state.candidates)}/{FIND_MAX_CANDIDATES}",
    ]
    if state.candidates:
        lines.append("Existing cuts:")
        for c in state.candidates:
            ids = active_ids(state.segments, c["start_segment"], c["end_segment"])
            if ids:
                duration = round(
                    float(state.segments[ids[-1]]["end"])
                    - float(state.segments[ids[0]]["start"]),
                    2,
                )
            else:
                duration = 0.0
            lines.append(
                f"- {c['id']} | segments {c['start_segment']}-{c['end_segment']} | "
                f"{duration:.2f}s | status={c['status']} | origin={c['origin']} | "
                f"title={c['title']!r} | hook={c['hook']!r}"
            )
        confirmed = sum(1 for c in state.candidates if c["status"] == "confirmed")
        lines.append(
            f"Confirmed cuts saved automatically for the Panels Agent: {confirmed}. "
            "Use write_cut for a new cut, edit_cut to change any field or status "
            "(including confirmed cuts), and delete_cut to remove a cut. Never confirm, "
            "discard, or delete without the user's request or explicit decision."
        )
        lines.extend(
            [
                "",
                "CUTS TABLE (present this exact markdown table when the user asks to see the cuts):",
                format_cuts_table(state.candidates, state.segments),
            ]
        )
    else:
        lines.append(
            "No cuts exist yet. Create 1-5 cuts with write_cut(status='proposed') and "
            "wait for the user's decision."
        )
    return "\n".join(lines)


def build_find_tools(
    transcript_path: str | Path,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    *,
    downstream_paths: DownstreamPaths | None = None,
) -> tuple[dict[str, Callable[..., str]], str]:
    """Create the flexible Find Agent tools and dynamic context for one chat turn.

    Uses the reviewed transcript when it exists next to the original, and
    rehydrates the cut state from the persisted artifacts so the agent can be
    rebuilt on every message. Confirmed cuts are written to `cuts.json`
    automatically and downstream artifacts of modified cuts are invalidated.
    """
    downstream = downstream_paths or downstream_paths_for_transcript(
        Path(transcript_path)
    )
    state, has_state = _read_find_state(
        Path(transcript_path), candidates_path, cuts_path, downstream
    )
    if not has_state:
        _persist_candidates(state)
    if not state.cuts_path.is_file():
        _write_json(state.cuts_path, [])

    def _refresh_state() -> None:
        fresh, _has = _read_find_state(
            Path(transcript_path), candidates_path, cuts_path, downstream
        )
        state.segments = fresh.segments
        state.valid_ids = fresh.valid_ids
        state.candidates = fresh.candidates
        state.finalized = fresh.finalized

    def _persisted_cuts_table() -> str:
        return format_cuts_table(_load_candidates(state.candidates_path), state.segments)

    def _persist_and_invalidate(cut_ids: set[str]) -> None:
        _persist_candidates(state)
        _persist_cuts(state)
        for cut_id in sorted(cut_ids):
            invalidate_cut_downstream(state.downstream_paths, cut_id)

    def write_cut(
        start_segment: int,
        end_segment: int,
        title: str,
        hook: str,
        why: str,
        status: str,
        reason: str,
        evidence: list[int] | None = None,
    ) -> str:
        """Create a new cut with an explicit status (proposed, confirmed, or discarded).

        WHEN TO USE:
        - To register a story cut backed by real transcript segments. Prefer
          20-60 seconds and at least 6 active segments; overlap with an existing
          candidate is allowed, duplicate ranges are not.
        - Set `status='proposed'` while asking the user to decide, or
          `status='confirmed'` when the user explicitly requested/approved a cut.

        WHEN NOT TO USE:
        - Never invent a quote, timestamp, or arc; `evidence` must list segment_ids
          inside the range that prove the story arc.
        - Never exceed the candidate limit or duplicate an existing range: a
          duplicate range returns the existing cut id with a clear message and
          creates nothing, so do not retry it — use `edit_cut` instead.

        Args:
            start_segment: Stable segment_id where the cut starts.
            end_segment: Stable segment_id where the cut ends (inclusive).
            title: Short label for the cut.
            hook: The line that hooks the viewer on the first panel.
            why: Why the cut works as a self-contained story.
            status: 'proposed', 'confirmed', or 'discarded'.
            reason: The user's request/decision or a short factual note.
            evidence: segment_ids inside the range that prove the arc; defaults
                to every active segment in the range when omitted.
        """
        _refresh_state()
        ids = _range_ids(state, start_segment, end_segment)
        duplicate = _find_duplicate_range(state, start_segment, end_segment)
        if duplicate is not None:
            return (
                f"A cut with segments {start_segment}-{end_segment} already exists "
                f"as {duplicate['id']}; use edit_cut on {duplicate['id']} instead of "
                f"creating a duplicate.\n\n{_persisted_cuts_table()}"
            )
        if len(state.candidates) >= FIND_MAX_CANDIDATES:
            return (
                f"No new cut was created: the candidate limit ({FIND_MAX_CANDIDATES}) "
                f"was reached. Edit or delete an existing cut instead.\n\n"
                f"{_persisted_cuts_table()}"
            )
        cleaned_title = _require_text(title, "title")
        cleaned_hook = _require_text(hook, "hook")
        cleaned_why = _require_text(why, "why")
        cleaned_status = _require_status(status)
        cleaned_reason = _require_text(reason, "reason")
        cleaned_evidence = _validate_evidence(
            evidence if evidence is not None else ids, ids
        )
        cut_id = _next_cut_id(state)
        fields = _cut_fields(state, ids)
        state.candidates.append(
            {
                "id": cut_id,
                "start_segment": start_segment,
                "end_segment": end_segment,
                **fields,
                "title": cleaned_title,
                "hook": cleaned_hook,
                "why": cleaned_why,
                "evidence": cleaned_evidence,
                "origin": "agent",
                "status": cleaned_status,
                "decision_reason": cleaned_reason,
            }
        )
        _persist_and_invalidate({cut_id})
        message = (
            f"Saved {cut_id} (segments {start_segment}-{end_segment}, "
            f"{round(fields['end'] - fields['start'], 2)}s): {cleaned_title!r} "
            f"[status={cleaned_status}]\n\n{_persisted_cuts_table()}"
        )
        if cleaned_status == "confirmed":
            message += f"\n\n{NEXT_STEP_AFTER_CUTS}"
        return message

    def edit_cut(
        cut_id: str | None = None,
        reason: str = "",
        start_segment: int | None = None,
        end_segment: int | None = None,
        title: str | None = None,
        hook: str | None = None,
        why: str | None = None,
        evidence: list[int] | None = None,
        status: str | None = None,
    ) -> str:
        """Edit any field or status of a cut, regardless of its current status.

        ALWAYS pass the existing `cut_id` explicitly (for example 'C2'); never
        omit it. Omitting `cut_id` or using an unknown id returns a clear message
        with the current table instead of raising. Valid on proposed, confirmed,
        and discarded cuts alike. Moving borders keeps the same cut id and
        invalidates panels/previews tied to that cut; `cuts.json` is updated
        automatically when the status becomes/leaves confirmed. A duplicate range
        returns a clear message and leaves the cut unchanged.
        """
        _refresh_state()
        cleaned_cut_id = str(cut_id or "").strip()
        if not cleaned_cut_id:
            return (
                "cut_id is required: pass the existing cut id (for example 'C1') "
                "from CANDIDATE STATE; no change was made.\n\n"
                f"{_persisted_cuts_table()}"
            )
        candidate = _find_candidate(state, cleaned_cut_id)
        if candidate is None:
            return (
                f"Cut {cleaned_cut_id} does not exist; use an existing id from "
                f"CANDIDATE STATE; no change was made.\n\n"
                f"{_persisted_cuts_table()}"
            )
        old_status = candidate["status"]
        cleaned_reason = _require_text(reason, "reason")
        range_changed = start_segment is not None or end_segment is not None

        new_start = candidate["start_segment"] if start_segment is None else start_segment
        new_end = candidate["end_segment"] if end_segment is None else end_segment
        if range_changed:
            ids = _range_ids(state, new_start, new_end)
            duplicate = _find_duplicate_range(
                state, new_start, new_end, exclude_id=candidate["id"]
            )
            if duplicate is not None:
                return (
                    f"Range {new_start}-{new_end} is already used by "
                    f"{duplicate['id']}; no change was made to {candidate['id']}.\n\n"
                    f"{_persisted_cuts_table()}"
                )
            fields = _cut_fields(state, ids)
            evidence_source: object = evidence if evidence is not None else ids
        else:
            ids = active_ids(state.segments, new_start, new_end)
            fields = {}
            evidence_source = evidence if evidence is not None else candidate.get("evidence")

        cleaned_evidence = _validate_evidence(evidence_source, ids)
        cleaned_title = (
            _require_text(title, "title") if title is not None else candidate["title"]
        )
        cleaned_hook = (
            _require_text(hook, "hook") if hook is not None else candidate["hook"]
        )
        cleaned_why = _require_text(why, "why") if why is not None else candidate["why"]
        cleaned_status = _require_status(status) if status is not None else old_status

        candidate.update(
            {
                "start_segment": new_start,
                "end_segment": new_end,
                **fields,
                "title": cleaned_title,
                "hook": cleaned_hook,
                "why": cleaned_why,
                "evidence": cleaned_evidence,
                "status": cleaned_status,
                "decision_reason": cleaned_reason,
            }
        )
        _persist_and_invalidate({candidate["id"]})
        if range_changed:
            message = (
                f"Updated {candidate['id']} to segments {new_start}-{new_end} "
                f"({cleaned_reason}) [status={cleaned_status}]"
            )
        else:
            message = (
                f"Updated {candidate['id']} ({cleaned_reason}) [status={cleaned_status}]"
            )
        message += (
            "\n\n"
            f"{_persisted_cuts_table()}"
        )
        if cleaned_status == "confirmed":
            message += f"\n\n{NEXT_STEP_AFTER_CUTS}"
        return message

    def delete_cut(cut_id: str | None = None, reason: str = "") -> str:
        """Delete a cut regardless of status and invalidate its downstream artifacts.

        Missing/unknown `cut_id` (including deleting an already removed cut) is a
        safe no-op with a clear message, so repeated calls never raise.
        """
        _refresh_state()
        cleaned_cut_id = str(cut_id or "").strip()
        if not cleaned_cut_id:
            return (
                "cut_id is required: pass the existing cut id (for example 'C1'); "
                "nothing was deleted.\n\n"
                f"{_persisted_cuts_table()}"
            )
        candidate = _find_candidate(state, cleaned_cut_id)
        if candidate is None:
            return (
                f"No cut {cleaned_cut_id} exists; nothing to delete.\n\n"
                f"{_persisted_cuts_table()}"
            )
        _require_text(reason, "reason")
        state.candidates.remove(candidate)
        _persist_and_invalidate({candidate["id"]})
        return (
            f"Deleted {candidate['id']} (segments "
            f"{candidate['start_segment']}-{candidate['end_segment']})\n\n"
            f"{_persisted_cuts_table()}"
        )

    tools: dict[str, Callable[..., str]] = {
        "write_cut": write_cut,
        "edit_cut": edit_cut,
        "delete_cut": delete_cut,
    }
    return tools, format_candidate_context(state)


def build_find_agent(
    transcript_path: str | Path,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    *,
    downstream_paths: DownstreamPaths | None = None,
    provider: str | None = None,
    model_id: str | None = None,
) -> Agent:
    """Build the Find Agent for a single chat turn.

    Stateless by design: call this again on every user message. The tools reload
    the cut state from `candidates.json`, `cuts.json`, and the reviewed
    transcript on every call, and a pre-hook refreshes the injected context
    before each delegation so a long-lived member never acts on a stale snapshot.
    """
    source_path = Path(transcript_path)
    resolved_downstream = downstream_paths or downstream_paths_for_transcript(source_path)
    tools, context = build_find_tools(
        transcript_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        downstream_paths=resolved_downstream,
    )

    def _refresh_context(agent: Agent) -> None:
        fresh, _has = _read_find_state(
            source_path, candidates_path, cuts_path, resolved_downstream
        )
        agent.additional_context = format_candidate_context(fresh)

    return Agent(
        name=FIND_AGENT_NAME,
        role=FIND_AGENT_ROLE,
        model=build_model(provider, model_id=model_id),
        instructions=FIND_AGENT_INSTRUCTIONS,
        additional_context=context,
        tools=[tools["write_cut"], tools["edit_cut"], tools["delete_cut"]],
        pre_hooks=[_refresh_context],
        telemetry=False,
    )
