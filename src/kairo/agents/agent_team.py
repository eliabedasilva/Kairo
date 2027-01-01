"""Phase 10: Kairo Agno Agent Team builder, state snapshot, and turn runner.

The team coordinator is stateful across a chat session (`InMemoryDb` with
conversation history enabled), while its three specialist members (`Transcript
Review Agent`, `Find Agent`, and `Panels Agent`) and the `PIPELINE STATE`
context are dynamically rebuilt from the persisted JSON artifacts on every turn
via an uncached callable factory (`cache_callables=False`).
"""

import argparse
import json
import re
import shutil
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.in_memory import InMemoryDb
from agno.exceptions import ModelProviderError, ModelRateLimitError
from agno.team import Team, TeamMode

from kairo.agents.agent_find import build_find_agent
from kairo.agents.agent_panels import build_panels_agent
from kairo.agents.agent_transcript import build_transcript_review_agent
from kairo.agents.prompts import (
    FIND_AGENT_NAME,
    KAIRO_TEAM_INSTRUCTIONS,
    KAIRO_TEAM_NAME,
    KAIRO_TEAM_ROLE,
    PANELS_AGENT_NAME,
    TRANSCRIPT_REVIEW_AGENT_NAME,
)
from kairo.config.providers import build_model
from kairo.config.settings import DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT, load_settings
from kairo.render.invalidation import (
    DownstreamPaths,
    downstream_paths_for_transcript,
)
from kairo.transcript.segments import load_transcript_file, rehydrate_segments

__all__ = [
    "AUTONOMOUS_MODE_DIRECTIVE",
    "AUTONOMOUS_TOOL_CALL_LIMIT",
    "OPENING_ASSISTANT_MESSAGE_HEADER",
    "build_kairo_team",
    "detect_autonomous_request",
    "format_team_context",
    "load_team_state",
    "run_team_turn",
    "run_team_turn_stream",
]

AUTONOMOUS_TOOL_CALL_LIMIT = DEFAULT_AUTONOMOUS_TOOL_CALL_LIMIT

OPENING_ASSISTANT_MESSAGE_HEADER = (
    "OPENING ASSISTANT MESSAGE SHOWN IN THE CHAT (authoritative conversation "
    "context — short user replies may answer this message):"
)

AUTONOMOUS_MODE_DIRECTIVE = (
    "AUTONOMOUS MODE (explicit user request for THIS turn only): the user explicitly asked "
    "the coordinator to do everything alone. Conduct all remaining chat stages yourself "
    "without waiting for intermediate approvals: review and edit/delete the transcript as "
    "needed, propose and confirm the best cuts, propose and confirm the panels, and finish "
    "with the Previews tab next step. This authorization ends with this turn and does NOT "
    "cover Clear or video upload/replacement, which always require explicit user "
    "confirmation in the interface. Treat each specialist's persisted result as authoritative: "
    "run each remaining stage once in order, never create extra cuts, candidates, or panels "
    "to fix state that was already saved, and stop with a clear message if the provider fails "
    "(for example 429 rate limit)."
)

_AUTONOMOUS_PATTERNS = [
    re.compile(r"\bfa[cç]a\s+tudo\s+sozinh[oa]\b"),
    re.compile(r"\bfa[cç]a\s+tudo\s+por\s+conta\s+pr[oó]pria\b"),
    re.compile(r"\bpode[ms]?\s+fazer\s+tudo\s+sozinh[oa]\b"),
    re.compile(r"\bfa[cç]a\s+(?:o\s+)?(?:pipeline|fluxo|processo)\s+inteiro\s+sozinh[oa]\b"),
    re.compile(r"\btoque\s+(?:o\s+)?(?:pipeline|fluxo|processo)\s+sozinh[oa]\b"),
    re.compile(r"\bresolva\s+tudo\s+sozinh[oa]\b"),
    re.compile(r"\bfa[cç]a\s+tudo\s+sem\s+perguntar\b"),
    re.compile(r"\bfa[cç]a\s+tudo\s+voc[eê]\s+mesm[oa]\b"),
    re.compile(r"\bdo\s+it\s+all\s+yourself\b"),
    re.compile(r"\bdo\s+everything\s+yourself\b"),
    re.compile(r"\bdo\s+everything\s+(?:by\s+yourself|on\s+your\s+own)\b"),
    re.compile(r"\bhandle\s+(?:everything|it\s+all)\s+yourself\b"),
    re.compile(r"\byou\s+can\s+do\s+it\s+all\b"),
    re.compile(r"\brun\s+(?:the\s+)?(?:whole\s+)?(?:pipeline|flow|process)\s+yourself\b"),
    re.compile(r"\bdo\s+everything\s+without\s+asking\b"),
    re.compile(r"\btake\s+it\s+from\s+here\s+and\s+do\s+everything\b"),
    re.compile(r"\btake\s+care\s+of\s+everything\s+yourself\b"),
]
_NEGATION_TOKENS = {"não", "nao", "never", "nunca", "don't", "dont", "not", "jamais"}


def detect_autonomous_request(message: str) -> bool:
    """Detect an explicit request for the coordinator to do everything alone.

    Only explicit phrases in Portuguese or English trigger the one-turn
    autonomous mode. Negated phrases (e.g. 'não faça tudo sozinho',
    'do not do everything yourself') do not trigger it.
    """
    normalized = " ".join(str(message or "").lower().split())
    if not normalized:
        return False
    for pattern in _AUTONOMOUS_PATTERNS:
        for match in pattern.finditer(normalized):
            prefix_tokens = re.findall(r"[\w'’]+", normalized[: match.start()])
            if any(token in _NEGATION_TOKENS for token in prefix_tokens[-2:]):
                continue
            return True
    return False


def _resolve_team_paths(
    transcript_path: str | Path,
    *,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    panel_candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
) -> dict[str, Path]:
    source = Path(transcript_path)
    default_dir = source.parent
    return {
        "transcript": source,
        "suggestions": (
            Path(suggestions_path)
            if suggestions_path is not None
            else default_dir / "suggestions.json"
        ),
        "reviewed": (
            Path(reviewed_path)
            if reviewed_path is not None
            else default_dir / "reviewed.json"
        ),
        "candidates": (
            Path(candidates_path)
            if candidates_path is not None
            else default_dir / "candidates.json"
        ),
        "cuts": (
            Path(cuts_path) if cuts_path is not None else default_dir / "cuts.json"
        ),
        "panel_candidates": (
            Path(panel_candidates_path)
            if panel_candidates_path is not None
            else default_dir / "panel_candidates.json"
        ),
        "panels": (
            Path(panels_path)
            if panels_path is not None
            else default_dir / "panels.json"
        ),
    }


def _read_json_list(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"artifact file must contain a JSON list: {path}")
    return raw


def load_team_state(
    transcript_path: str | Path,
    *,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    panel_candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
) -> dict:
    """Return a structured snapshot of all Kairo JSON artifacts for the run."""
    paths = _resolve_team_paths(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        panel_candidates_path=panel_candidates_path,
        panels_path=panels_path,
    )
    original = load_transcript_file(paths["transcript"])
    reviewed = (
        load_transcript_file(paths["reviewed"])
        if paths["reviewed"].is_file()
        else list(original)
    )
    active_map = rehydrate_segments(original, reviewed)
    active_segments = [
        {"segment_id": seg_id, **active_map[seg_id]} for seg_id in sorted(active_map)
    ]

    suggestions = _read_json_list(paths["suggestions"])
    candidates = _read_json_list(paths["candidates"])
    cuts = _read_json_list(paths["cuts"])
    panel_candidates = _read_json_list(paths["panel_candidates"])
    panels = _read_json_list(paths["panels"])

    return {
        "transcript": {
            "path": str(paths["transcript"]),
            "reviewed_path": str(paths["reviewed"]),
            "total_segments": len(original),
            "active_segments": len(active_segments),
            "segments": active_segments,
        },
        "review": {
            "suggestions_path": str(paths["suggestions"]),
            "suggestions": suggestions,
            "counts": {
                "pending": sum(1 for s in suggestions if s.get("status") == "pending"),
                "applied": sum(1 for s in suggestions if s.get("status") == "applied"),
                "rejected": sum(1 for s in suggestions if s.get("status") == "rejected"),
            },
        },
        "find": {
            "candidates_path": str(paths["candidates"]),
            "cuts_path": str(paths["cuts"]),
            "candidates": candidates,
            "cuts": cuts,
            "counts": {
                "proposed": sum(1 for c in candidates if c.get("status") == "proposed"),
                "confirmed": sum(1 for c in candidates if c.get("status") == "confirmed"),
                "discarded": sum(1 for c in candidates if c.get("status") == "discarded"),
                "finalized": len(cuts),
            },
        },
        "panels": {
            "candidates_path": str(paths["panel_candidates"]),
            "panels_path": str(paths["panels"]),
            "candidates": panel_candidates,
            "panels": panels,
            "counts": {
                "proposed": sum(
                    1 for c in panel_candidates if c.get("status") == "proposed"
                ),
                "confirmed": sum(
                    1 for c in panel_candidates if c.get("status") == "confirmed"
                ),
                "discarded": sum(
                    1 for c in panel_candidates if c.get("status") == "discarded"
                ),
                "finalized": len(panels),
            },
        },
    }


def format_team_context(
    state: dict,
    *,
    autonomous: bool = False,
    initial_message: str | None = None,
) -> str:
    """Format the dynamic Team context: pipeline state, opening message, autonomy."""
    tr = state["transcript"]
    rev = state["review"]
    fnd = state["find"]
    pnl = state["panels"]

    sugg_ids = (
        ", ".join(f"{s['id']}({s['status']})" for s in rev["suggestions"]) or "none"
    )
    cand_ids = (
        ", ".join(f"{c['id']}({c['status']})" for c in fnd["candidates"]) or "none"
    )
    cut_ids = ", ".join(str(c["id"]) for c in fnd["cuts"]) or "none"
    panel_cand_ids = (
        ", ".join(f"{c['cut_id']}({c['status']})" for c in pnl["candidates"]) or "none"
    )
    panel_final_ids = ", ".join(str(p["cut_id"]) for p in pnl["panels"]) or "none"

    lines = [
        "PIPELINE STATE (rebuilt from the persisted JSON artifacts — authoritative):",
        (
            f"1. Stage 1 — Transcript Review (`{TRANSCRIPT_REVIEW_AGENT_NAME}`): "
            f"{tr['active_segments']}/{tr['total_segments']} active segments | "
            f"suggestions: pending={rev['counts']['pending']}, "
            f"applied={rev['counts']['applied']}, rejected={rev['counts']['rejected']} "
            f"[{sugg_ids}]"
        ),
        (
            f"2. Stage 2 — Cut Discovery (`{FIND_AGENT_NAME}`): "
            f"candidates: proposed={fnd['counts']['proposed']}, "
            f"confirmed={fnd['counts']['confirmed']}, "
            f"discarded={fnd['counts']['discarded']} [{cand_ids}] | "
            f"finalized cuts in cuts.json: {fnd['counts']['finalized']} [{cut_ids}]"
        ),
        (
            f"3. Stage 3 — 6-Panel Selection (`{PANELS_AGENT_NAME}`): "
            f"panel candidates: proposed={pnl['counts']['proposed']}, "
            f"confirmed={pnl['counts']['confirmed']}, "
            f"discarded={pnl['counts']['discarded']} [{panel_cand_ids}] | "
            f"finalized panel sets in panels.json: {pnl['counts']['finalized']} "
            f"[{panel_final_ids}]"
        ),
    ]
    cleaned_initial = str(initial_message or "").strip()
    if cleaned_initial:
        lines.extend(["", OPENING_ASSISTANT_MESSAGE_HEADER, cleaned_initial])
    if autonomous:
        lines.extend(["", AUTONOMOUS_MODE_DIRECTIVE])
    return "\n".join(lines)


def build_kairo_team(
    transcript_path: str | Path,
    *,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    panel_candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    provider: str | None = None,
    model_id: str | None = None,
    session_id: str | None = None,
    db: BaseDb | None = None,
    initial_message: str | None = None,
) -> Team:
    """Build the Phase 10 Agno Team with session memory and dynamic JSON rehydration.

    The returned `Team` instance can be reused across multiple turns (`team.run` or
    `team.print_response`). It preserves chat history in `db` (`InMemoryDb` by
    default) while rebuilding the three specialist members and refreshing
    `PIPELINE STATE` and the opening assistant message from the persisted artifacts
    on every turn (`cache_callables=False`).
    """
    cleaned_initial = str(initial_message or "").strip() or None
    paths = _resolve_team_paths(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        panel_candidates_path=panel_candidates_path,
        panels_path=panels_path,
    )
    team_ref: list[Team] = []

    default_downstream = downstream_paths_for_transcript(paths["transcript"])
    downstream = DownstreamPaths(
        panel_candidates=paths["panel_candidates"],
        panels=paths["panels"],
        render=default_downstream.render,
        preview_dir=default_downstream.preview_dir,
        outputs_dir=default_downstream.outputs_dir,
    )

    def _build_members(team: Team | None = None) -> list[Agent]:
        review_agent = build_transcript_review_agent(
            paths["transcript"],
            suggestions_path=paths["suggestions"],
            reviewed_path=paths["reviewed"],
            provider=provider,
            model_id=model_id,
        )
        find_agent = build_find_agent(
            paths["transcript"],
            candidates_path=paths["candidates"],
            cuts_path=paths["cuts"],
            downstream_paths=downstream,
            provider=provider,
            model_id=model_id,
        )
        panels_agent = build_panels_agent(
            paths["transcript"],
            cuts_path=paths["cuts"],
            candidates_path=paths["panel_candidates"],
            panels_path=paths["panels"],
            downstream_paths=downstream,
            provider=provider,
            model_id=model_id,
        )
        current_state = load_team_state(
            paths["transcript"],
            suggestions_path=paths["suggestions"],
            reviewed_path=paths["reviewed"],
            candidates_path=paths["candidates"],
            cuts_path=paths["cuts"],
            panel_candidates_path=paths["panel_candidates"],
            panels_path=paths["panels"],
        )
        target_team = team or (team_ref[0] if team_ref else None)
        if target_team is not None:
            target_team.additional_context = format_team_context(
                current_state,
                autonomous=bool(getattr(target_team, "_kairo_autonomous_mode", False)),
                initial_message=getattr(
                    target_team, "_kairo_initial_message", cleaned_initial
                ),
            )
        return [review_agent, find_agent, panels_agent]

    # Initialize artifacts on disk immediately at construction time.
    _build_members()
    initial_state = load_team_state(
        paths["transcript"],
        suggestions_path=paths["suggestions"],
        reviewed_path=paths["reviewed"],
        candidates_path=paths["candidates"],
        cuts_path=paths["cuts"],
        panel_candidates_path=paths["panel_candidates"],
        panels_path=paths["panels"],
    )

    team = Team(
        name=KAIRO_TEAM_NAME,
        role=KAIRO_TEAM_ROLE,
        mode=TeamMode.coordinate,
        model=build_model(provider, model_id=model_id),
        members=_build_members,
        cache_callables=False,
        instructions=KAIRO_TEAM_INSTRUCTIONS,
        additional_context=format_team_context(
            initial_state, initial_message=cleaned_initial
        ),
        db=db if db is not None else InMemoryDb(),
        session_id=session_id or str(uuid4()),
        add_history_to_context=True,
        num_history_runs=5,
        add_team_history_to_members=True,
        num_team_history_runs=3,
        determine_input_for_members=True,
        add_member_tools_to_context=True,
        telemetry=False,
    )
    team._kairo_initial_message = cleaned_initial
    team_ref.append(team)
    return team


def _extract_routed_member(response: object) -> str | None:
    names: list[str] = []
    member_responses = getattr(response, "member_responses", None) or []
    for member_run in member_responses:
        name = getattr(member_run, "agent_name", None) or getattr(
            member_run, "team_name", None
        )
        if name and str(name) not in names:
            names.append(str(name))
    if not names:
        tools = getattr(response, "tools", None) or []
        for tool in tools:
            tool_args = getattr(tool, "tool_args", None)
            if isinstance(tool_args, dict) and tool_args.get("member_id"):
                name = str(tool_args["member_id"])
                if name not in names:
                    names.append(name)
    if len(names) == 1:
        return names[0]
    return None


def _member_display_name(member_id: object) -> str | None:
    """Resolve an Agno member id/slug (for example `find-agent`) to its name."""
    cleaned = str(member_id or "").strip()
    if not cleaned:
        return None
    known_names = (
        TRANSCRIPT_REVIEW_AGENT_NAME,
        FIND_AGENT_NAME,
        PANELS_AGENT_NAME,
        KAIRO_TEAM_NAME,
    )
    lowered = cleaned.lower()
    for name in known_names:
        if lowered in {name.lower(), name.lower().replace(" ", "-")}:
            return name
    return cleaned.replace("_", " ").replace("-", " ").title()


def _stream_event_name(event: object) -> str:
    return str(getattr(event, "event", "") or "")


def _is_final_team_output(item: object) -> bool:
    """Agno yields the final TeamRunOutput after the event stream when requested."""
    return (
        not getattr(item, "event", None)
        and hasattr(item, "content")
        and (hasattr(item, "member_responses") or hasattr(item, "run_id"))
    )


def _delegate_member_from_event(event: object) -> str | None:
    """Return the target member name for a delegate tool call, when present."""
    tool = getattr(event, "tool", None)
    if tool is None:
        return None
    tool_name = str(getattr(tool, "tool_name", "") or "").lower()
    if tool_name != "delegate_task_to_member":
        return None
    args = getattr(tool, "tool_args", None)
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    if not isinstance(args, dict):
        return None
    return _member_display_name(args.get("member_id"))


def _stream_error_message(event: object) -> str:
    error_type = str(getattr(event, "error_type", "") or "")
    text = str(getattr(event, "content", "") or "").strip()
    if "RateLimit" in error_type or "429" in text or "rate limit" in text.lower():
        return (
            "The model provider rate limit was reached (429). Wait and try again; "
            "completed stages were saved and will not be repeated."
        )
    detail = text or "unknown error"
    return (
        f"The model provider failed: {detail}. Completed stages were saved and "
        "will not be repeated."
    )


def run_team_turn(
    message: str,
    transcript_path: str | Path,
    *,
    team: Team | None = None,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    panel_candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    provider: str | None = None,
    model_id: str | None = None,
    initial_message: str | None = None,
) -> dict:
    """Execute one chat turn (reusing `team` when provided) and return reply + state.

    In AUTONOMOUS MODE the coordinator gets a bounded tool-call budget for the
    turn from `settings.autonomous_tool_call_limit` (restored afterwards) so it
    performs each stage once instead of retrying in a loop. Provider failures
    (for example HTTP 429) are surfaced as a clear RuntimeError after the current
    state is preserved; completed stages are never repeated automatically.
    """
    started = time.perf_counter()
    cleaned_message = str(message or "").strip()
    if not cleaned_message:
        raise ValueError("message must not be empty")

    active_team = (
        team
        if team is not None
        else build_kairo_team(
            transcript_path,
            suggestions_path=suggestions_path,
            reviewed_path=reviewed_path,
            candidates_path=candidates_path,
            cuts_path=cuts_path,
            panel_candidates_path=panel_candidates_path,
            panels_path=panels_path,
            provider=provider,
            model_id=model_id,
            initial_message=initial_message,
        )
    )
    if initial_message is not None:
        active_team._kairo_initial_message = str(initial_message).strip() or None
    resolved_initial = getattr(active_team, "_kairo_initial_message", None)
    autonomous = detect_autonomous_request(cleaned_message)
    previous_autonomous = bool(getattr(active_team, "_kairo_autonomous_mode", False))
    previous_tool_call_limit = getattr(active_team, "tool_call_limit", None)
    active_team._kairo_autonomous_mode = autonomous
    if autonomous:
        active_team.tool_call_limit = load_settings().autonomous_tool_call_limit
    state_before = load_team_state(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        panel_candidates_path=panel_candidates_path,
        panels_path=panels_path,
    )
    active_team.additional_context = format_team_context(
        state_before,
        autonomous=autonomous,
        initial_message=resolved_initial,
    )
    try:
        response = active_team.run(cleaned_message)
    except ModelRateLimitError as exc:
        raise RuntimeError(
            "The model provider rate limit was reached (429). Wait and try again; "
            "completed stages were saved and will not be repeated."
        ) from exc
    except ModelProviderError as exc:
        raise RuntimeError(
            f"The model provider failed ({getattr(exc, 'status_code', 'unknown')}): "
            f"{getattr(exc, 'message', str(exc))}. Completed stages were saved and "
            "will not be repeated."
        ) from exc
    finally:
        active_team._kairo_autonomous_mode = previous_autonomous
        active_team.tool_call_limit = previous_tool_call_limit
    reply = str(getattr(response, "content", "") or "").strip()
    state = load_team_state(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        panel_candidates_path=panel_candidates_path,
        panels_path=panels_path,
    )
    active_team.additional_context = format_team_context(
        state, autonomous=False, initial_message=resolved_initial
    )
    duration_ms = max(0, round((time.perf_counter() - started) * 1000))
    return {
        "reply": reply,
        "member": _extract_routed_member(response),
        "state": state,
        "duration_ms": duration_ms,
        "run_id": getattr(response, "run_id", None),
    }


def run_team_turn_stream(
    message: str,
    transcript_path: str | Path,
    *,
    team: Team | None = None,
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    panel_candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    provider: str | None = None,
    model_id: str | None = None,
    initial_message: str | None = None,
    started_at: float | None = None,
) -> Iterator[dict]:
    """Stream normalized agent activity events for one chat turn.

    Yields `agent_start` / `agent_end` events as the Agno Team delegates work
    and finishes with a `done` event containing reply, member, state, duration
    and the persisted run id. The sync `run_team_turn` contract is preserved.
    """
    started = time.perf_counter() if started_at is None else started_at
    cleaned_message = str(message or "").strip()
    if not cleaned_message:
        raise ValueError("message must not be empty")

    active_team = (
        team
        if team is not None
        else build_kairo_team(
            transcript_path,
            suggestions_path=suggestions_path,
            reviewed_path=reviewed_path,
            candidates_path=candidates_path,
            cuts_path=cuts_path,
            panel_candidates_path=panel_candidates_path,
            panels_path=panels_path,
            provider=provider,
            model_id=model_id,
            initial_message=initial_message,
        )
    )
    if initial_message is not None:
        active_team._kairo_initial_message = str(initial_message).strip() or None
    resolved_initial = getattr(active_team, "_kairo_initial_message", None)
    autonomous = detect_autonomous_request(cleaned_message)
    previous_autonomous = bool(getattr(active_team, "_kairo_autonomous_mode", False))
    previous_tool_call_limit = getattr(active_team, "tool_call_limit", None)
    active_team._kairo_autonomous_mode = autonomous
    if autonomous:
        active_team.tool_call_limit = load_settings().autonomous_tool_call_limit
    state_before = load_team_state(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        panel_candidates_path=panel_candidates_path,
        panels_path=panels_path,
    )
    active_team.additional_context = format_team_context(
        state_before,
        autonomous=autonomous,
        initial_message=resolved_initial,
    )

    current_member = KAIRO_TEAM_NAME
    final_response: object | None = None
    completed_event: object | None = None
    stream: object | None = None
    try:
        try:
            stream = active_team.run(
                cleaned_message,
                stream=True,
                stream_events=True,
                yield_run_output=True,
            )
            yield {"type": "agent_start", "member": current_member}
            for item in stream:
                if _is_final_team_output(item):
                    final_response = item
                    continue
                event_name = _stream_event_name(item)
                if not event_name:
                    continue
                if event_name == "TeamRunError":
                    raise RuntimeError(_stream_error_message(item))
                if event_name == "TeamRunCompleted":
                    completed_event = item
                    continue

                next_member: str | None = None
                tool = getattr(item, "tool", None)
                tool_name = str(getattr(tool, "tool_name", "") or "").lower()
                if event_name == "TeamToolCallStarted":
                    next_member = _delegate_member_from_event(item)
                elif event_name == "TeamToolCallCompleted" and tool_name in {
                    "delegate_task_to_member",
                    "delegate_task_to_members",
                }:
                    next_member = KAIRO_TEAM_NAME
                elif event_name == "RunStarted":
                    agent_name = getattr(item, "agent_name", None)
                    if agent_name:
                        next_member = str(agent_name)
                elif (
                    event_name in {"RunCompleted", "RunCancelled", "RunError"}
                    and getattr(item, "agent_name", None)
                ) or event_name == "TeamRunStarted":
                    next_member = KAIRO_TEAM_NAME

                if next_member and next_member != current_member:
                    yield {"type": "agent_end", "member": current_member}
                    current_member = next_member
                    yield {"type": "agent_start", "member": current_member}
        except ModelRateLimitError as exc:
            raise RuntimeError(
                "The model provider rate limit was reached (429). Wait and try again; "
                "completed stages were saved and will not be repeated."
            ) from exc
        except ModelProviderError as exc:
            raise RuntimeError(
                f"The model provider failed ({getattr(exc, 'status_code', 'unknown')}): "
                f"{getattr(exc, 'message', str(exc))}. Completed stages were saved and "
                "will not be repeated."
            ) from exc
    finally:
        if stream is not None:
            close_stream = getattr(stream, "close", None)
            if callable(close_stream):
                close_stream()
        active_team._kairo_autonomous_mode = previous_autonomous
        active_team.tool_call_limit = previous_tool_call_limit

    response = final_response if final_response is not None else completed_event
    if response is None:
        raise RuntimeError("The team returned no response.")
    reply = str(getattr(response, "content", "") or "").strip()
    state = load_team_state(
        transcript_path,
        suggestions_path=suggestions_path,
        reviewed_path=reviewed_path,
        candidates_path=candidates_path,
        cuts_path=cuts_path,
        panel_candidates_path=panel_candidates_path,
        panels_path=panels_path,
    )
    active_team.additional_context = format_team_context(
        state, autonomous=False, initial_message=resolved_initial
    )
    duration_ms = max(0, round((time.perf_counter() - started) * 1000))
    yield {"type": "agent_end", "member": current_member}
    yield {
        "type": "done",
        "reply": reply,
        "member": _extract_routed_member(response),
        "state": state,
        "duration_ms": duration_ms,
        "_run_id": getattr(response, "run_id", None),
    }


def _main() -> None:
    """Interactive terminal loop for manual testing with `team.print_response`."""
    from dotenv import load_dotenv

    parser = argparse.ArgumentParser(
        description="Interactive CLI for testing the stateful Kairo Team with print_response."
    )
    parser.add_argument(
        "--transcript",
        default="data/transcripts/transcript.json",
        help="Path to the source transcript JSON (default: data/transcripts/transcript.json).",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Write artifacts directly next to --transcript instead of using a temporary copy.",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="Optional LLM provider override (openrouter, groq, ollama).",
    )
    parser.add_argument(
        "--model-id",
        default=None,
        help="Optional model ID override.",
    )
    args = parser.parse_args()

    load_dotenv()
    source = Path(args.transcript)
    if not source.is_file():
        raise SystemExit(f"Transcript file not found: {source}")

    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if args.in_place:
            active_transcript = source
        else:
            temp_dir = tempfile.TemporaryDirectory(prefix="kairo-team-")
            active_transcript = Path(temp_dir.name) / source.name
            shutil.copy2(source, active_transcript)

        team = build_kairo_team(
            active_transcript,
            provider=args.provider,
            model_id=args.model_id,
        )
        print(f"Kairo Team ready | session_id={team.session_id}")
        print(f"Working transcript: {active_transcript}")
        print("Commands: ':state' to inspect PIPELINE STATE, ':q' or 'exit' to quit.\n")

        while True:
            try:
                user_input = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not user_input:
                continue
            if user_input.lower() in {":q", "quit", "exit"}:
                break
            if user_input.lower() == ":state":
                print(format_team_context(load_team_state(active_transcript)))
                continue
            team.print_response(user_input, stream=True)
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


if __name__ == "__main__":
    _main()
