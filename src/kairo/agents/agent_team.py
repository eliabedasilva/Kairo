"""Phase 10: Kairo Agno Agent Team builder, state snapshot, and turn runner.

The team is stateless by design: every chat turn rebuilds the team and all three
specialist agents (`Transcript Review Agent`, `Find Agent`, and `Panels Agent`)
from the persisted JSON artifacts, with no Agno database or session persistence.
"""

import json
from pathlib import Path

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
) -> Team:
    """Build the stateless Phase 10 Agno Team for a single chat turn.

    Instantiates the three specialist agents in pipeline order so all artifacts
    are initialized or rehydrated, then composes them into a `TeamMode.route`
    Agno Team with a dynamic `PIPELINE STATE` context.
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

    state = load_team_state(
        paths["transcript"],
        suggestions_path=paths["suggestions"],
        reviewed_path=paths["reviewed"],
        candidates_path=paths["candidates"],
        cuts_path=paths["cuts"],
        panel_candidates_path=paths["panel_candidates"],
        panels_path=paths["panels"],
    )

    return Team(
        name=KAIRO_TEAM_NAME,
        role=KAIRO_TEAM_ROLE,
        mode=TeamMode.route,
        model=build_model(provider, model_id=model_id),
        members=[review_agent, find_agent, panels_agent],
        instructions=KAIRO_TEAM_INSTRUCTIONS,
        additional_context=format_team_context(state),
        determine_input_for_members=False,
        add_member_tools_to_context=True,
        telemetry=False,
    )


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
    suggestions_path: str | Path | None = None,
    reviewed_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    cuts_path: str | Path | None = None,
    panel_candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    provider: str | None = None,
    model_id: str | None = None,
) -> dict:
    """Rebuild the stateless team, execute one chat turn, and return reply + state."""
    cleaned_message = str(message or "").strip()
    if not cleaned_message:
        raise ValueError("message must not be empty")

    team = build_kairo_team(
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
    response = team.run(cleaned_message)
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
    return {
        "reply": reply,
        "member": _extract_routed_member(response),
        "state": state,
    }
