import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from agno.db.in_memory import InMemoryDb
from agno.models.ollama import Ollama
from agno.team import TeamMode

import kairo.agents.agent_find as fmod
import kairo.agents.agent_panels as pmod
import kairo.agents.agent_team as tmod
import kairo.agents.agent_transcript as rmod
from kairo.agents.agent_team import (
    build_kairo_team,
    format_team_context,
    load_team_state,
    run_team_turn,
)
from kairo.agents.prompts import (
    FIND_AGENT_NAME,
    KAIRO_TEAM_INSTRUCTIONS,
    KAIRO_TEAM_NAME,
    KAIRO_TEAM_ROLE,
    PANELS_AGENT_NAME,
    TRANSCRIPT_REVIEW_AGENT_NAME,
)


def _write_transcript(path: Path, count: int = 8) -> list[dict]:
    segments = [
        {
            "start": float(i) * 2.0,
            "end": float(i) * 2.0 + 2.0,
            "text": f"short line number {i} here",
        }
        for i in range(count)
    ]
    path.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    return segments


def _stub_models(monkeypatch) -> None:
    def fake(provider=None, model_id=None):
        return Ollama(id="fake-model")

    monkeypatch.setattr(rmod, "build_model", fake)
    monkeypatch.setattr(fmod, "build_model", fake)
    monkeypatch.setattr(pmod, "build_model", fake)
    monkeypatch.setattr(tmod, "build_model", fake)


def test_build_kairo_team_wires_stateful_session_dynamic_members_and_artifacts(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    original = _write_transcript(source)

    team = build_kairo_team(source, session_id="test-session-1")

    assert team.name == KAIRO_TEAM_NAME
    assert team.role == KAIRO_TEAM_ROLE
    assert team.mode == TeamMode.route
    assert team.respond_directly is True
    assert team.determine_input_for_members is False
    assert team.add_member_tools_to_context is True
    assert team.cache_callables is False
    assert team.session_id == "test-session-1"
    assert isinstance(team.db, InMemoryDb)
    assert team.add_history_to_context is True
    assert team.add_team_history_to_members is True
    assert team.instructions == KAIRO_TEAM_INSTRUCTIONS
    assert team.additional_context is not None
    assert "PIPELINE STATE" in team.additional_context

    assert callable(team.members)
    resolved_members = team.members(team=team)
    member_names = [m.name for m in resolved_members]
    assert member_names == [
        TRANSCRIPT_REVIEW_AGENT_NAME,
        FIND_AGENT_NAME,
        PANELS_AGENT_NAME,
    ]

    # All JSON artifacts are initialized on turn 1 without touching the original transcript.
    assert (tmp_path / "clip.suggestions.json").is_file()
    assert (tmp_path / "clip.reviewed.json").is_file()
    assert (tmp_path / "clip.candidates.json").is_file()
    assert (tmp_path / "clip.cuts.json").is_file()
    assert (tmp_path / "clip.panel_candidates.json").is_file()
    assert (tmp_path / "clip.panels.json").is_file()
    assert json.loads(source.read_text(encoding="utf-8")) == original


def test_load_team_state_and_dynamic_member_refresh_reflect_all_three_stages(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source, count=8)

    # Single stateful team instance before any tools run.
    team = build_kairo_team(source)
    initial = load_team_state(source)
    assert initial["transcript"]["total_segments"] == 8
    assert initial["transcript"]["active_segments"] == 8
    assert initial["review"]["counts"] == {"pending": 0, "applied": 0, "rejected": 0}
    assert initial["find"]["counts"] == {
        "proposed": 0,
        "confirmed": 0,
        "discarded": 0,
        "finalized": 0,
    }
    assert initial["panels"]["counts"] == {
        "proposed": 0,
        "confirmed": 0,
        "discarded": 0,
        "finalized": 0,
    }

    # Drive Stage 1 (Transcript Review), Stage 2 (Find), and Stage 3 (Panels) via tools.
    r_tools, _ = rmod.build_transcript_tools(source)
    r_tools["propose_deletion"](0, "low-narrative opening exclamation")
    r_tools["apply_change"](0, "user approved deletion", "agent_suggestion:S1")

    f_tools, _ = fmod.build_find_tools(source)
    f_tools["propose_cut"](1, 7, "Main Arc", "short line number 1 here", "complete arc", [1, 7])
    f_tools["decide_cut"]("C1", "confirmed", "user confirmed C1")
    f_tools["finalize_cuts"]()

    p_tools, _ = pmod.build_panels_tools(source)
    p_tools["propose_panels"](
        "C1",
        [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 7]],
        "6 beats across segments 1-7",
    )
    p_tools["decide_panels"]("C1", "confirmed", "user confirmed panels")
    p_tools["finalize_panels"]()

    state = load_team_state(source)
    assert state["transcript"]["total_segments"] == 8
    assert state["transcript"]["active_segments"] == 7
    assert state["transcript"]["segments"][0]["segment_id"] == 1
    assert state["review"]["counts"] == {"pending": 0, "applied": 1, "rejected": 0}
    assert state["find"]["counts"] == {
        "proposed": 0,
        "confirmed": 1,
        "discarded": 0,
        "finalized": 1,
    }
    assert state["panels"]["counts"] == {
        "proposed": 0,
        "confirmed": 1,
        "discarded": 0,
        "finalized": 1,
    }

    ctx = format_team_context(state)
    assert "7/8 active segments" in ctx
    assert "S1(applied)" in ctx
    assert "C1(confirmed)" in ctx
    assert "finalized cuts in cuts.json: 1 [C1]" in ctx
    assert "finalized panel sets in panels.json: 1 [C1]" in ctx

    # Re-resolving members on the SAME team instance refreshes additional_context and member state.
    assert callable(team.members)
    refreshed_members = team.members(team=team)
    assert team.additional_context == ctx
    assert "S1" in (refreshed_members[0].additional_context or "")
    assert "C1" in (refreshed_members[1].additional_context or "")
    assert "C1" in (refreshed_members[2].additional_context or "")


@dataclass
class _FakeMemberRun:
    agent_name: str
    content: str


@dataclass
class _FakeTeamRunOutput:
    content: str
    member_responses: list[_FakeMemberRun] = field(default_factory=list)


def test_run_team_turn_reuses_stateful_team_and_rehydrates_artifacts_each_turn(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source, count=8)

    def _fake_team_run(self, message: str):
        resolved = self.members(team=self) if callable(self.members) else self.members
        by_name = {m.name: m for m in resolved}
        msg_lower = message.lower()

        if "review" in msg_lower or "s1" in msg_lower:
            member = by_name[TRANSCRIPT_REVIEW_AGENT_NAME]
            tools = {t.__name__: t for t in member.tools}
            if "propose" in msg_lower:
                out = tools["propose_edit"](0, "edited line 0", "phonetic loanword")
            else:
                out = tools["apply_change"](0, "approved S1", "agent_suggestion:S1")
            return _FakeTeamRunOutput(
                content=out,
                member_responses=[_FakeMemberRun(agent_name=member.name, content=out)],
            )

        if "cut" in msg_lower:
            member = by_name[FIND_AGENT_NAME]
            tools = {t.__name__: t for t in member.tools}
            out1 = tools["create_cut"](0, 6, "user requested cut 0-6")
            out2 = tools["finalize_cuts"]()
            out = f"{out1} | {out2}"
            return _FakeTeamRunOutput(
                content=out,
                member_responses=[_FakeMemberRun(agent_name=member.name, content=out)],
            )

        member = by_name[PANELS_AGENT_NAME]
        tools = {t.__name__: t for t in member.tools}
        out1 = tools["create_panels"](
            "C1",
            [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 6]],
            "user requested 6 panels for C1",
        )
        out2 = tools["finalize_panels"]()
        out = f"{out1} | {out2}"
        return _FakeTeamRunOutput(
            content=out,
            member_responses=[_FakeMemberRun(agent_name=member.name, content=out)],
        )

    monkeypatch.setattr(tmod.Team, "run", _fake_team_run)

    with pytest.raises(ValueError, match="message must not be empty"):
        run_team_turn("   ", source)

    team = build_kairo_team(source, session_id="shared-session")

    # Turn 1: propose a transcript review edit on the shared team instance.
    turn1 = run_team_turn("Please review and propose edits", source, team=team)
    assert turn1["member"] == TRANSCRIPT_REVIEW_AGENT_NAME
    assert "Proposed edit S1" in turn1["reply"]
    assert turn1["state"]["review"]["counts"]["pending"] == 1

    # Turn 2: approve S1 on the same team instance; dynamic member factory reloads S1 from disk.
    turn2 = run_team_turn("Approve S1", source, team=team)
    assert turn2["member"] == TRANSCRIPT_REVIEW_AGENT_NAME
    assert turn2["state"]["review"]["counts"]["applied"] == 1
    assert turn2["state"]["transcript"]["segments"][0]["text"] == "edited line 0"

    # Turn 3: create and finalize a cut.
    turn3 = run_team_turn("Create and finalize cut 0-6", source, team=team)
    assert turn3["member"] == FIND_AGENT_NAME
    assert turn3["state"]["find"]["counts"]["finalized"] == 1

    # Turn 4: create and finalize panels for C1.
    turn4 = run_team_turn("Select and finalize panels for C1", source, team=team)
    assert turn4["member"] == PANELS_AGENT_NAME
    assert turn4["state"]["panels"]["counts"]["finalized"] == 1
    assert len(turn4["state"]["panels"]["panels"][0]["panels"]) == 6
    assert "finalized panel sets in panels.json: 1 [C1]" in (team.additional_context or "")
