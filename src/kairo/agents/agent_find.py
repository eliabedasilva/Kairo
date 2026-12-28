"""Phase 8: Find Agent builder and cut proposal/decision tools.

The agent is stateless by design: every chat turn rebuilds it from the persisted
artifacts, so no Agno session/database is required. The JSON artifacts are the
single source of truth.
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
        if item["status"] not in ("proposed", "confirmed", "discarded"):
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


def _require_text(value: object, name: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _find_candidate(state: _FindState, cut_id: str) -> dict:
    for candidate in state.candidates:
        if candidate["id"] == cut_id:
            return candidate
    raise ValueError(f"unknown cut_id: {cut_id}")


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


def _duplicate_range(
    state: _FindState, start_segment: int, end_segment: int, exclude_id: str | None = None
) -> bool:
    return any(
        c["start_segment"] == start_segment
        and c["end_segment"] == end_segment
        and c["id"] != exclude_id
        for c in state.candidates
    )


def _validate_evidence(evidence: list[int], ids: list[int]) -> list[int]:
    if not evidence:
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
        lines.append("Existing cuts (DO NOT propose these again):")
        for c in state.candidates:
            ids = active_ids(state.segments, c["start_segment"], c["end_segment"])
            duration = round(
                float(state.segments[ids[-1]]["end"]) - float(state.segments[ids[0]]["start"]), 2
            )
            lines.append(
                f"- {c['id']} | segments {c['start_segment']}-{c['end_segment']} | "
                f"{duration:.2f}s | status={c['status']} | origin={c['origin']} | "
                f"title={c['title']!r} | hook={c['hook']!r}"
            )
        confirmed = sum(1 for c in state.candidates if c["status"] == "confirmed")
        lines.append(
            f"Confirmed cuts ready to finalize: {confirmed}. "
            "Use `update_cut` only on proposed cuts, `decide_cut` for the user's decision, "
            "and `finalize_cuts` when the user agrees."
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
            "No cuts exist yet. Propose 1-5 cuts with `propose_cut` and wait for the user's "
            "decision."
        )
    return "\n".join(lines)


def build_find_tools(
    transcript_path: str | Path,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
) -> tuple[dict[str, Callable[..., str]], str]:
    """Create the Find Agent tools and dynamic context for one chat turn.

    Uses the reviewed transcript when it exists next to the original, and
    rehydrates the candidate state from the persisted artifacts so the agent can
    be rebuilt on every message.
    """
    source_path = Path(transcript_path)
    original = load_transcript_file(source_path)
    resolved = resolve_transcript_path(source_path)
    reviewed = original if resolved == source_path else load_transcript_file(resolved)

    cand_path, cuts_path_resolved = _find_artifact_paths(source_path, candidates_path, cuts_path)
    has_state = cand_path.is_file()
    candidates = _load_candidates(cand_path) if has_state else []

    state = _FindState(
        segments=rehydrate_segments(original, reviewed),
        valid_ids=set(range(len(original))),
        candidates_path=cand_path,
        cuts_path=cuts_path_resolved,
        candidates=candidates,
    )
    if not has_state:
        _persist_candidates(state)
    if not state.cuts_path.is_file():
        _write_json(state.cuts_path, [])

    def _persisted_cuts_table() -> str:
        return format_cuts_table(_load_candidates(state.candidates_path), state.segments)

    def propose_cut(
        start_segment: int,
        end_segment: int,
        title: str,
        hook: str,
        why: str,
        evidence: list[int],
    ) -> str:
        """Register a proposed story cut backed by real transcript segments.

        WHEN TO USE:
        - When a moment has a complete arc (setup + twist + payoff), a hook on
          the first line, a closing beat on the last, and stands on its own.
        - Prefer 20-60 seconds and at least 6 active segments. Overlap with another
          candidate is allowed as an alternative.

        WHEN NOT TO USE:
        - Never propose a cut you cannot back with `evidence` segment_ids.
        - Never invent a quote, timestamp, or arc.
        - Never propose the same range twice or exceed the candidate limit.

        Args:
            start_segment: Stable segment_id where the cut starts.
            end_segment: Stable segment_id where the cut ends (inclusive).
            title: Short label for the cut.
            hook: The line that hooks the viewer on the first panel.
            why: Why the cut works as a self-contained story.
            evidence: segment_ids inside the range that prove the arc.
        """
        ids = _range_ids(state, start_segment, end_segment)
        if len(state.candidates) >= FIND_MAX_CANDIDATES:
            raise ValueError(f"candidate limit reached ({FIND_MAX_CANDIDATES})")
        if _duplicate_range(state, start_segment, end_segment):
            raise ValueError("a candidate with the same range already exists")
        cleaned_title = _require_text(title, "title")
        cleaned_hook = _require_text(hook, "hook")
        cleaned_why = _require_text(why, "why")
        cleaned_evidence = _validate_evidence(evidence, ids)
        cut_id = f"C{len(state.candidates) + 1}"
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
                "status": "proposed",
            }
        )
        _persist_candidates(state)
        return (
            f"Proposed {cut_id} (segments {start_segment}-{end_segment}, "
            f"{round(fields['end'] - fields['start'], 2)}s): {cleaned_title!r}\n\n"
            f"{_persisted_cuts_table()}"
        )

    def update_cut(cut_id: str, start_segment: int, end_segment: int, reason: str) -> str:
        """Move the borders of a proposed cut without changing its identity.

        WHEN TO USE:
        - When the user asks to start/end a cut earlier or later, or to fix a
          boundary that breaks the arc.

        WHEN NOT TO USE:
        - Never adjust a cut that was already confirmed or discarded; use
          `decide_cut` and ask the user to reopen it first.
        - Never change the range into a duplicate of another candidate.

        Args:
            cut_id: Candidate id, for example C1.
            start_segment: New stable segment_id for the start.
            end_segment: New stable segment_id for the end (inclusive).
            reason: Why the borders moved.
        """
        candidate = _find_candidate(state, cut_id)
        if candidate["status"] != "proposed":
            raise ValueError(f"cut {cut_id} is not proposed")
        cleaned_reason = _require_text(reason, "reason")
        ids = _range_ids(state, start_segment, end_segment)
        if _duplicate_range(state, start_segment, end_segment, exclude_id=cut_id):
            raise ValueError("another candidate already uses this range")
        fields = _cut_fields(state, ids)
        candidate.update(
            {
                "start_segment": start_segment,
                "end_segment": end_segment,
                **fields,
                "decision_reason": cleaned_reason,
            }
        )
        state.finalized = False
        _persist_candidates(state)
        return (
            f"Updated {cut_id} to segments {start_segment}-{end_segment} ({cleaned_reason})\n\n"
            f"{_persisted_cuts_table()}"
        )

    def decide_cut(cut_id: str, decision: str, reason: str) -> str:
        """Record the user's decision about a candidate: confirmed or discarded.

        WHEN TO USE:
        - When the user explicitly approves or rejects a specific candidate.

        WHEN NOT TO USE:
        - Never decide on your own or invent a decision the user did not state.

        Args:
            cut_id: Candidate id, for example C1.
            decision: Either 'confirmed' or 'discarded'.
            reason: The user's reason, if given, or a short factual note.
        """
        cleaned_decision = str(decision).strip().lower()
        if cleaned_decision not in ("confirmed", "discarded"):
            raise ValueError("decision must be 'confirmed' or 'discarded'")
        candidate = _find_candidate(state, cut_id)
        cleaned_reason = _require_text(reason, "reason")
        candidate["status"] = cleaned_decision
        candidate["decision_reason"] = cleaned_reason
        state.finalized = False
        _persist_candidates(state)
        return (
            f"{cleaned_decision.title()} {cut_id} "
            f"(segments {candidate['start_segment']}-{candidate['end_segment']})\n\n"
            f"{_persisted_cuts_table()}"
        )

    def create_cut(start_segment: int, end_segment: int, reason: str) -> str:
        """Register a confirmed cut that the user explicitly asked for.

        WHEN TO USE:
        - Only when the user requests a specific cut the agent did not propose.

        WHEN NOT TO USE:
        - Never use it to confirm an existing agent suggestion; use `decide_cut`.
        - Never use it without an explicit user request.

        Args:
            start_segment: Stable segment_id where the requested cut starts.
            end_segment: Stable segment_id where it ends (inclusive).
            reason: The user's request, recorded verbatim.
        """
        ids = _range_ids(state, start_segment, end_segment)
        if len(state.candidates) >= FIND_MAX_CANDIDATES:
            raise ValueError(f"candidate limit reached ({FIND_MAX_CANDIDATES})")
        if _duplicate_range(state, start_segment, end_segment):
            raise ValueError("a candidate with the same range already exists")
        cleaned_reason = _require_text(reason, "reason")
        cut_id = f"C{len(state.candidates) + 1}"
        fields = _cut_fields(state, ids)
        state.candidates.append(
            {
                "id": cut_id,
                "start_segment": start_segment,
                "end_segment": end_segment,
                **fields,
                "title": "",
                "hook": "",
                "why": "",
                "evidence": ids,
                "origin": "user",
                "status": "confirmed",
                "decision_reason": cleaned_reason,
            }
        )
        state.finalized = False
        _persist_candidates(state)
        return (
            f"Created and confirmed {cut_id} (segments {start_segment}-{end_segment}) "
            f"as requested: {cleaned_reason}\n\n"
            f"{_persisted_cuts_table()}"
        )

    def finalize_cuts() -> str:
        """Write `cuts.json` from the cuts the user confirmed.

        WHEN TO USE:
        - After the user agrees with the confirmed selection and the cuts are
          ready for the Panels Agent.
        - Again, if the user changes the selection after a previous finalize.

        WHEN NOT TO USE:
        - Never finalize without at least one confirmed cut.
        """
        confirmed = [c for c in state.candidates if c["status"] == "confirmed"]
        if not confirmed:
            raise ValueError("no confirmed cuts to finalize")
        _persist_cuts(state)
        state.finalized = True
        ids = ", ".join(c["id"] for c in sorted(confirmed, key=lambda c: c["start_segment"]))
        return (
            f"Finalized {len(confirmed)} cut(s): {ids}\n\n"
            f"{_persisted_cuts_table()}\n\n{NEXT_STEP_AFTER_CUTS}"
        )

    tools: dict[str, Callable[..., str]] = {
        "propose_cut": propose_cut,
        "update_cut": update_cut,
        "decide_cut": decide_cut,
        "create_cut": create_cut,
        "finalize_cuts": finalize_cuts,
    }
    return tools, format_candidate_context(state)


def build_find_agent(
    transcript_path: str | Path,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    *,
    provider: str | None = None,
    model_id: str | None = None,
) -> Agent:
    """Build the Phase 8 Find Agent for a single chat turn.

    Stateless by design: call this again on every user message. The tools reload
    the candidate state from `candidates.json` and `cuts.json`, and the
    injected context reflects the current state of the run.
    """
    tools, context = build_find_tools(
        transcript_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
    )
    return Agent(
        name=FIND_AGENT_NAME,
        role=FIND_AGENT_ROLE,
        model=build_model(provider, model_id=model_id),
        instructions=FIND_AGENT_INSTRUCTIONS,
        additional_context=context,
        tools=[
            tools["propose_cut"],
            tools["update_cut"],
            tools["decide_cut"],
            tools["create_cut"],
            tools["finalize_cuts"],
        ],
        telemetry=False,
    )
