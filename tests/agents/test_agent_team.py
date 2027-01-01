import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from agno.db.in_memory import InMemoryDb
from agno.exceptions import ModelRateLimitError
from agno.models.ollama import Ollama
from agno.team import TeamMode

import kairo.agents.agent_find as fmod
import kairo.agents.agent_panels as pmod
import kairo.agents.agent_team as tmod
import kairo.agents.agent_transcript as rmod
from kairo.agents.agent_team import (
    AUTONOMOUS_MODE_DIRECTIVE,
    OPENING_ASSISTANT_MESSAGE_HEADER,
    build_kairo_team,
    detect_autonomous_request,
    format_team_context,
    load_team_state,
    run_team_turn,
    run_team_turn_stream,
)
from kairo.agents.prompts import (
    FIND_AGENT_NAME,
    KAIRO_TEAM_INSTRUCTIONS,
    KAIRO_TEAM_NAME,
    KAIRO_TEAM_ROLE,
    PANELS_AGENT_NAME,
    TRANSCRIPT_REVIEW_AGENT_NAME,
)
from kairo.config.settings import Settings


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


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch):
    monkeypatch.setattr(tmod, "load_settings", lambda: Settings())


def _stub_models(monkeypatch) -> None:
    def fake(provider=None, model_id=None):
        return Ollama(id="fake-model")

    monkeypatch.setattr(rmod, "build_model", fake)
    monkeypatch.setattr(fmod, "build_model", fake)
    monkeypatch.setattr(pmod, "build_model", fake)
    monkeypatch.setattr(tmod, "build_model", fake)


def test_build_kairo_team_wires_stateful_coordinator_and_artifacts(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    original = _write_transcript(source)

    team = build_kairo_team(source, session_id="test-session-1")

    assert team.name == KAIRO_TEAM_NAME
    assert team.role == KAIRO_TEAM_ROLE
    assert team.mode == TeamMode.coordinate
    assert team.respond_directly is False
    assert team.determine_input_for_members is True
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
    assert (tmp_path / "suggestions.json").is_file()
    assert (tmp_path / "reviewed.json").is_file()
    assert (tmp_path / "candidates.json").is_file()
    assert (tmp_path / "cuts.json").is_file()
    assert (tmp_path / "panel_candidates.json").is_file()
    assert (tmp_path / "panels.json").is_file()
    assert json.loads(source.read_text(encoding="utf-8")) == original


def test_load_team_state_and_dynamic_member_refresh_reflect_all_three_stages(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source, count=8)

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
    r_tools["write_suggestion"](0, None, "low-narrative opening exclamation")
    r_tools["edit_suggestion"]("S1", status="applied")

    f_tools, _ = fmod.build_find_tools(source)
    f_tools["write_cut"](
        1,
        7,
        "Main Arc",
        "short line number 1 here",
        "complete arc",
        "confirmed",
        "user confirmed C1",
        [1, 7],
    )

    p_tools, _ = pmod.build_panels_tools(source)
    p_tools["write_panels"](
        "C1",
        [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 7]],
        "confirmed",
        "user confirmed panels",
        "6 beats across segments 1-7",
    )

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
                out = tools["write_suggestion"](0, "edited line 0", "phonetic loanword")
            else:
                out = tools["edit_suggestion"]("S1", status="applied")
            return _FakeTeamRunOutput(
                content=out,
                member_responses=[_FakeMemberRun(agent_name=member.name, content=out)],
            )

        if "cut" in msg_lower:
            member = by_name[FIND_AGENT_NAME]
            tools = {t.__name__: t for t in member.tools}
            out = tools["write_cut"](
                0,
                6,
                "Requested cut",
                "short line number 0 here",
                "user requested cut 0-6",
                "confirmed",
                "user requested cut 0-6",
            )
            return _FakeTeamRunOutput(
                content=out,
                member_responses=[_FakeMemberRun(agent_name=member.name, content=out)],
            )

        member = by_name[PANELS_AGENT_NAME]
        tools = {t.__name__: t for t in member.tools}
        out = tools["write_panels"](
            "C1",
            [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 6]],
            "confirmed",
            "user requested 6 panels for C1",
        )
        return _FakeTeamRunOutput(
            content=out,
            member_responses=[_FakeMemberRun(agent_name=member.name, content=out)],
        )

    monkeypatch.setattr(tmod.Team, "run", _fake_team_run)

    with pytest.raises(ValueError, match="message must not be empty"):
        run_team_turn("   ", source)

    team = build_kairo_team(source, session_id="shared-session")

    turn1 = run_team_turn("Please review and propose edits", source, team=team)
    assert turn1["member"] == TRANSCRIPT_REVIEW_AGENT_NAME
    assert "Proposed edit S1" in turn1["reply"]
    assert turn1["state"]["review"]["counts"]["pending"] == 1

    turn2 = run_team_turn("Approve S1", source, team=team)
    assert turn2["member"] == TRANSCRIPT_REVIEW_AGENT_NAME
    assert turn2["state"]["review"]["counts"]["applied"] == 1
    assert turn2["state"]["transcript"]["segments"][0]["text"] == "edited line 0"

    turn3 = run_team_turn("Create and confirm cut 0-6", source, team=team)
    assert turn3["member"] == FIND_AGENT_NAME
    assert turn3["state"]["find"]["counts"]["finalized"] == 1

    turn4 = run_team_turn("Confirm panels for C1", source, team=team)
    assert turn4["member"] == PANELS_AGENT_NAME
    assert turn4["state"]["panels"]["counts"]["finalized"] == 1
    assert len(turn4["state"]["panels"]["panels"][0]["panels"]) == 6
    assert "finalized panel sets in panels.json: 1 [C1]" in (team.additional_context or "")


@pytest.mark.parametrize(
    "message",
    [
        "faça tudo sozinho",
        "Faça tudo por conta própria, por favor",
        "pode fazer tudo sozinho do começo ao fim",
        "do it all yourself",
        "Please do everything yourself without asking",
        "run the whole pipeline yourself",
    ],
)
def test_detect_autonomous_request_accepts_explicit_requests(message: str):
    assert detect_autonomous_request(message) is True


@pytest.mark.parametrize(
    "message",
    [
        "",
        "review the transcript",
        "não faça tudo sozinho",
        "do not do everything yourself",
        "never do it all yourself",
        "you can't do it all",
    ],
)
def test_detect_autonomous_request_rejects_normal_and_negated_messages(message: str):
    assert detect_autonomous_request(message) is False


def test_format_team_context_includes_autonomous_directive_only_when_requested(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source)
    build_kairo_team(source)
    state = load_team_state(source)

    normal = format_team_context(state)
    autonomous = format_team_context(state, autonomous=True)
    initial = format_team_context(
        state, initial_message="Here is the current transcript:\n| 0 | hi |\nWhat next?"
    )

    assert "AUTONOMOUS MODE" not in normal
    assert OPENING_ASSISTANT_MESSAGE_HEADER not in normal
    assert AUTONOMOUS_MODE_DIRECTIVE in autonomous
    assert "Clear" in AUTONOMOUS_MODE_DIRECTIVE
    assert "confirmation" in AUTONOMOUS_MODE_DIRECTIVE
    assert OPENING_ASSISTANT_MESSAGE_HEADER in initial
    assert "Here is the current transcript:" in initial
    assert "What next?" in initial
    assert "AUTONOMOUS MODE" not in initial


def test_build_kairo_team_injects_opening_message_into_turns(tmp_path: Path, monkeypatch):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source)
    seen_contexts: list[str] = []

    def _capture_team_run(self, message: str):
        seen_contexts.append(self.additional_context or "")
        return _FakeTeamRunOutput(
            content="ok",
            member_responses=[_FakeMemberRun(agent_name=KAIRO_TEAM_NAME, content="ok")],
        )

    monkeypatch.setattr(tmod.Team, "run", _capture_team_run)
    opening = (
        "Esta é a transcrição atual:\n\n"
        "| segment_id | start | end | text |\n"
        "| --- | --- | --- | --- |\n"
        "| 0 | 0.00s | 2.00s | short line number 0 here |\n\n"
        "Deseja que eu procure erros de transcrição (ASR) e segmentos de baixo impacto?"
    )
    team = build_kairo_team(source, initial_message=opening)

    assert OPENING_ASSISTANT_MESSAGE_HEADER in (team.additional_context or "")
    assert opening in (team.additional_context or "")

    result = run_team_turn("Pode procurar", source, team=team)

    assert result["reply"] == "ok"
    assert len(seen_contexts) == 1
    assert OPENING_ASSISTANT_MESSAGE_HEADER in seen_contexts[0]
    assert opening in seen_contexts[0]
    assert opening in (team.additional_context or "")

    # Rebuilding members on the same team keeps the opening context.
    resolved = team.members(team=team)
    assert len(resolved) == 3
    assert OPENING_ASSISTANT_MESSAGE_HEADER in (team.additional_context or "")
    assert opening in (team.additional_context or "")


def test_run_team_turn_enables_autonomous_directive_for_one_turn_only(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source)
    seen: list[tuple[str, bool, str]] = []

    def _capture_team_run(self, message: str):
        seen.append(
            (
                message,
                bool(getattr(self, "_kairo_autonomous_mode", False)),
                self.additional_context or "",
            )
        )
        return _FakeTeamRunOutput(
            content="ok",
            member_responses=[_FakeMemberRun(agent_name=KAIRO_TEAM_NAME, content="ok")],
        )

    monkeypatch.setattr(tmod.Team, "run", _capture_team_run)

    team = build_kairo_team(source, session_id="autonomy-session")
    run_team_turn("faça tudo sozinho", source, team=team)
    run_team_turn("agora só revise a transcrição", source, team=team)

    assert seen[0][1] is True
    assert "AUTONOMOUS MODE" in seen[0][2]
    assert "Clear" in seen[0][2]
    assert seen[1][1] is False
    assert "AUTONOMOUS MODE" not in seen[1][2]
    assert "AUTONOMOUS MODE" not in (team.additional_context or "")
    assert getattr(team, "_kairo_autonomous_mode", False) is False


def test_autonomous_turn_refreshes_members_between_stages_in_the_same_run(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    monkeypatch.setattr(
        tmod, "load_settings", lambda: Settings(autonomous_tool_call_limit=6)
    )
    source = tmp_path / "clip.json"
    _write_transcript(source, count=8)

    def _fake_autonomous_run(self, message: str):
        # Agno resolves the members callable once at the start of the run; all
        # delegations in this turn reuse those same Agent instances.
        resolved = self.members(team=self) if callable(self.members) else self.members
        by_name = {m.name: m for m in resolved}
        assert self.tool_call_limit == 6
        assert getattr(self, "_kairo_autonomous_mode", False) is True

        review = by_name[TRANSCRIPT_REVIEW_AGENT_NAME]
        find = by_name[FIND_AGENT_NAME]
        panels = by_name[PANELS_AGENT_NAME]
        assert "No finalized cuts exist in cuts.json yet." in (
            panels.additional_context or ""
        )

        def _run_pre_hooks(member):
            for hook in member.pre_hooks or []:
                hook(agent=member)

        _run_pre_hooks(review)
        review_tools = {t.__name__: t for t in review.tools}
        review_tools["write_suggestion"](0, "edited line zero", "phonetic fix")
        review_tools["edit_suggestion"]("S1", status="applied")

        _run_pre_hooks(find)
        assert "edited line zero" in (find.additional_context or "")
        find_tools = {t.__name__: t for t in find.tools}
        find_tools["write_cut"](
            0,
            7,
            "Autonomous cut",
            "edited line zero",
            "complete arc",
            "confirmed",
            "autonomous mode",
            [0, 7],
        )

        _run_pre_hooks(panels)
        assert "Cut C1 [segments 0-7]" in (panels.additional_context or "")
        assert "edited line zero" in (panels.additional_context or "")
        panel_tools = {t.__name__: t for t in panels.tools}
        panel_out = panel_tools["write_panels"](
            "C1",
            [[0, 0], [1, 1], [2, 2], [3, 3], [4, 5], [6, 7]],
            "confirmed",
            "autonomous mode",
            "six beats",
        )
        assert "Saved 6 panels for C1" in panel_out

        return _FakeTeamRunOutput(
            content="all stages finished",
            member_responses=[
                _FakeMemberRun(agent_name=review.name, content="review done"),
                _FakeMemberRun(agent_name=find.name, content="cuts done"),
                _FakeMemberRun(agent_name=panels.name, content=panel_out),
            ],
        )

    monkeypatch.setattr(tmod.Team, "run", _fake_autonomous_run)
    team = build_kairo_team(source)
    result = run_team_turn("faça tudo sozinho", source, team=team)

    assert result["reply"] == "all stages finished"
    assert result["member"] is None
    assert result["state"]["transcript"]["segments"][0]["text"] == "edited line zero"
    assert result["state"]["review"]["counts"]["applied"] == 1
    assert result["state"]["find"]["counts"]["finalized"] == 1
    assert result["state"]["find"]["cuts"][0]["text"].startswith("edited line zero")
    assert result["state"]["panels"]["counts"]["finalized"] == 1
    assert team.tool_call_limit is None
    assert getattr(team, "_kairo_autonomous_mode", False) is False


def test_run_team_turn_propagates_rate_limit_preserving_completed_state(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source, count=8)
    calls: list[str] = []

    def _rate_limited_run(self, message: str):
        resolved = self.members(team=self) if callable(self.members) else self.members
        by_name = {m.name: m for m in resolved}
        find = by_name[FIND_AGENT_NAME]
        find_tools = {t.__name__: t for t in find.tools}
        find_tools["write_cut"](
            0,
            7,
            "Completed before failure",
            "short line number 0 here",
            "complete arc",
            "confirmed",
            "user approved",
            [0, 7],
        )
        calls.append("find")
        raise ModelRateLimitError("429 Too Many Requests")

    monkeypatch.setattr(tmod.Team, "run", _rate_limited_run)
    team = build_kairo_team(source)

    with pytest.raises(RuntimeError, match="rate limit") as exc_info:
        run_team_turn("faça tudo sozinho", source, team=team)

    message = str(exc_info.value)
    assert "429" in message
    assert "completed stages" in message.lower()
    assert calls == ["find"]
    state = load_team_state(source)
    assert state["find"]["counts"]["finalized"] == 1
    assert team.tool_call_limit is None
    assert getattr(team, "_kairo_autonomous_mode", False) is False


def test_run_team_turn_returns_member_only_for_a_single_member_response(
    tmp_path: Path, monkeypatch
):
    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source)

    def _multi_team_run(self, message: str):
        return _FakeTeamRunOutput(
            content="done",
            member_responses=[
                _FakeMemberRun(agent_name=TRANSCRIPT_REVIEW_AGENT_NAME, content="a"),
                _FakeMemberRun(agent_name=FIND_AGENT_NAME, content="b"),
            ],
        )

    monkeypatch.setattr(tmod.Team, "run", _multi_team_run)
    result = run_team_turn("do everything", source)
    assert result["member"] is None
    assert result["reply"] == "done"


def test_run_team_turn_stream_emits_agent_transitions_and_done(
    tmp_path: Path, monkeypatch
):
    from types import SimpleNamespace

    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source)

    def _fake_stream_run(self, message: str, **kwargs):
        assert kwargs == {
            "stream": True,
            "stream_events": True,
            "yield_run_output": True,
        }
        yield SimpleNamespace(event="TeamRunStarted", team_name=KAIRO_TEAM_NAME)
        yield SimpleNamespace(
            event="TeamToolCallStarted",
            tool=SimpleNamespace(
                tool_name="delegate_task_to_member",
                tool_args={"member_id": "find-agent", "task": "find cuts"},
            ),
        )
        yield SimpleNamespace(event="RunStarted", agent_name=FIND_AGENT_NAME)
        yield SimpleNamespace(
            event="RunContent", agent_name=FIND_AGENT_NAME, content="working"
        )
        yield SimpleNamespace(
            event="RunCompleted", agent_name=FIND_AGENT_NAME, content="done"
        )
        yield SimpleNamespace(
            event="TeamToolCallCompleted",
            tool=SimpleNamespace(
                tool_name="delegate_task_to_member",
                tool_args={"member_id": "find-agent"},
            ),
        )
        yield SimpleNamespace(
            event="TeamRunCompleted",
            content="done",
            member_responses=[
                _FakeMemberRun(agent_name=FIND_AGENT_NAME, content="done")
            ],
            run_id="run-123",
        )
        yield SimpleNamespace(
            content="done",
            member_responses=[
                _FakeMemberRun(agent_name=FIND_AGENT_NAME, content="done")
            ],
            run_id="run-123",
        )

    monkeypatch.setattr(tmod.Team, "run", _fake_stream_run)
    team = build_kairo_team(source)

    events = list(run_team_turn_stream("find cuts", source, team=team))

    assert [(event["type"], event.get("member")) for event in events] == [
        ("agent_start", KAIRO_TEAM_NAME),
        ("agent_end", KAIRO_TEAM_NAME),
        ("agent_start", FIND_AGENT_NAME),
        ("agent_end", FIND_AGENT_NAME),
        ("agent_start", KAIRO_TEAM_NAME),
        ("agent_end", KAIRO_TEAM_NAME),
        ("done", FIND_AGENT_NAME),
    ]
    done = events[-1]
    assert done["type"] == "done"
    assert done["reply"] == "done"
    assert done["member"] == FIND_AGENT_NAME
    assert done["_run_id"] == "run-123"
    assert isinstance(done["duration_ms"], int)
    assert done["state"]["find"]["counts"]["proposed"] == 0


def test_run_team_turn_stream_maps_provider_errors_and_restores_turn_flags(
    tmp_path: Path, monkeypatch
):
    from types import SimpleNamespace

    _stub_models(monkeypatch)
    source = tmp_path / "clip.json"
    _write_transcript(source)

    def _failing_stream_run(self, message: str, **kwargs):
        assert getattr(self, "_kairo_autonomous_mode", False) is True
        yield SimpleNamespace(event="TeamRunStarted", team_name=KAIRO_TEAM_NAME)
        yield SimpleNamespace(
            event="TeamRunError",
            content="429 Too Many Requests",
            error_type="ModelRateLimitError",
        )

    monkeypatch.setattr(tmod.Team, "run", _failing_stream_run)
    team = build_kairo_team(source)

    with pytest.raises(RuntimeError, match="rate limit"):
        list(run_team_turn_stream("faça tudo sozinho", source, team=team))

    assert team.tool_call_limit is None
    assert getattr(team, "_kairo_autonomous_mode", False) is False
