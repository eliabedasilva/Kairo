"""Phase 10: Kairo Agno Agent Team builder, state snapshot, and turn runner.

The team coordinator is stateful across a chat session (`InMemoryDb` with
conversation history enabled), while its three specialist members (`Transcript
Review Agent`, `Find Agent`, and `Panels Agent`) and the `PIPELINE STATE`
context are dynamically rebuilt from the persisted JSON artifacts on every turn
via an uncached callable factory (`cache_callables=False`).
"""

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.in_memory import InMemoryDb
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
from kairo.transcript.segments import load_transcript_file, rehydrate_segments

__all__ = [
    "build_kairo_team",
    "format_team_context",
    "load_team_state",
    "run_team_turn",
]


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
    stem = source.stem
    return {
        "transcript": source,
        "suggestions": (
            Path(suggestions_path)
            if suggestions_path is not None
            else default_dir / f"{stem}.suggestions.json"
        ),
        "reviewed": (
            Path(reviewed_path)
            if reviewed_path is not None
            else default_dir / f"{stem}.reviewed.json"
        ),
        "candidates": (
            Path(candidates_path)
            if candidates_path is not None
            else default_dir / f"{stem}.candidates.json"
        ),
        "cuts": (
            Path(cuts_path) if cuts_path is not None else default_dir / f"{stem}.cuts.json"
        ),
        "panel_candidates": (
            Path(panel_candidates_path)
            if panel_candidates_path is not None
            else default_dir / f"{stem}.panel_candidates.json"
        ),
        "panels": (
            Path(panels_path)
            if panels_path is not None
            else default_dir / f"{stem}.panels.json"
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


def format_team_context(state: dict) -> str:
    """Format a compact PIPELINE STATE summary injected into the Team leader."""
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
) -> Team:
    """Build the Phase 10 Agno Team with session memory and dynamic JSON rehydration.

    The returned `Team` instance can be reused across multiple turns (`team.run` or
    `team.print_response`). It preserves chat history in `db` (`InMemoryDb` by
    default) while rebuilding the three specialist members and refreshing
    `PIPELINE STATE` from the JSON artifacts on every turn (`cache_callables=False`).
    """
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
            provider=provider,
            model_id=model_id,
        )
        panels_agent = build_panels_agent(
            paths["transcript"],
            cuts_path=paths["cuts"],
            candidates_path=paths["panel_candidates"],
            panels_path=paths["panels"],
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
            target_team.additional_context = format_team_context(current_state)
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
        mode=TeamMode.route,
        model=build_model(provider, model_id=model_id),
        members=_build_members,
        cache_callables=False,
        instructions=KAIRO_TEAM_INSTRUCTIONS,
        additional_context=format_team_context(initial_state),
        db=db if db is not None else InMemoryDb(),
        session_id=session_id or str(uuid4()),
        add_history_to_context=True,
        num_history_runs=5,
        add_team_history_to_members=True,
        num_team_history_runs=3,
        determine_input_for_members=False,
        add_member_tools_to_context=True,
        telemetry=False,
    )
    team_ref.append(team)
    return team


def _extract_routed_member(response: object) -> str | None:
    member_responses = getattr(response, "member_responses", None) or []
    for member_run in member_responses:
        name = getattr(member_run, "agent_name", None) or getattr(
            member_run, "team_name", None
        )
        if name:
            return str(name)
    tools = getattr(response, "tools", None) or []
    for tool in tools:
        tool_args = getattr(tool, "tool_args", None)
        if isinstance(tool_args, dict) and tool_args.get("member_id"):
            return str(tool_args["member_id"])
    return None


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
) -> dict:
    """Execute one chat turn (reusing `team` when provided) and return reply + state."""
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
        )
    )
    response = active_team.run(cleaned_message)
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
    active_team.additional_context = format_team_context(state)
    return {
        "reply": reply,
        "member": _extract_routed_member(response),
        "state": state,
    }


def _main() -> None:
    """Interactive terminal loop for manual testing with `team.print_response`."""
    from dotenv import load_dotenv

    parser = argparse.ArgumentParser(
        description="Interactive CLI for testing the stateful Kairo Team with print_response."
    )
    parser.add_argument(
        "--transcript",
        default="data/transcripts/breaking-bad.json",
        help="Path to the source transcript JSON (default: data/transcripts/breaking-bad.json).",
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
