import json
from pathlib import Path

import pytest

import kairo.agents.agent_panels as pmod
from kairo.agents.agent_find import build_find_tools
from kairo.agents.agent_panels import (
    PANELS_COUNT,
    build_panels_agent,
    build_panels_tools,
)
from kairo.agents.prompts import (
    NEXT_STEP_AFTER_PANELS,
    PANELS_AGENT_INSTRUCTIONS,
    PANELS_AGENT_NAME,
    PANELS_AGENT_ROLE,
)


def _write_transcript(path: Path, count: int = 10) -> list[dict]:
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


def _write_cuts(path: Path) -> list[dict]:
    cuts = [
        {
            "id": "C1",
            "start_segment": 0,
            "end_segment": 7,
            "start": 0.0,
            "end": 16.0,
            "text": "cut 1 text",
            "title": "Opening Confrontation",
            "hook": "short line number 0 here",
            "reason": "user approved C1",
        },
        {
            "id": "C2",
            "start_segment": 2,
            "end_segment": 9,
            "start": 4.0,
            "end": 20.0,
            "text": "cut 2 text",
            "title": "Second Twist",
            "hook": "short line number 2 here",
            "reason": "user approved C2",
        },
    ]
    path.write_text(json.dumps(cuts, ensure_ascii=False, indent=2), encoding="utf-8")
    return cuts


def _paths(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    return (
        tmp_path / "raw.json",
        tmp_path / "raw.cuts.json",
        tmp_path / "raw.panel_candidates.json",
        tmp_path / "raw.panels.json",
    )


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _default_ranges() -> list[list[int]]:
    return [[0, 0], [1, 1], [2, 2], [3, 3], [4, 5], [6, 6]]


def _write_panels(tools, cut_id: str = "C1", **overrides) -> str:
    values = {
        "cut_id": cut_id,
        "panel_ranges": _default_ranges(),
        "status": "proposed",
        "reason": "proposed for user decision",
        "why": "P1 hooks on segment 0, P5 merges same speaker 4-5, P6 closes on 6.",
    }
    values.update(overrides)
    return tools["write_panels"](**values)


def test_build_initializes_artifacts_without_touching_inputs(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    original_transcript = _write_transcript(source)
    original_cuts = _write_cuts(cuts)

    _tools, context = build_panels_tools(source, cuts, candidates, panels)

    assert _load(candidates) == []
    assert _load(panels) == []
    assert _load(source) == original_transcript
    assert _load(cuts) == original_cuts
    assert "Cut C1 [segments 0-7]" in context
    assert "PANELS STATE" in context
    assert "No panel proposals exist yet." in context


def test_write_panels_derives_text_times_words_and_registers_proposed(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    msg = _write_panels(tools)
    assert "Saved 6 panels for C1" in msg
    assert "| cut_id | status | panel | segments | start | end | text |" in msg

    saved = _load(candidates)
    assert len(saved) == 1
    entry = saved[0]
    assert entry["cut_id"] == "C1"
    assert entry["origin"] == "agent"
    assert entry["status"] == "proposed"
    assert len(entry["panels"]) == PANELS_COUNT

    p1 = entry["panels"][0]
    assert p1 == {
        "panel_index": 1,
        "start_segment": 0,
        "end_segment": 0,
        "start": 0.0,
        "end": 2.0,
        "words": 5,
        "text": "short line number 0 here",
    }
    p5 = entry["panels"][4]
    assert p5 == {
        "panel_index": 5,
        "start_segment": 4,
        "end_segment": 5,
        "start": 8.0,
        "end": 12.0,
        "words": 10,
        "text": "short line number 4 here short line number 5 here",
    }
    assert _load(panels) == []


def test_write_panels_guardrails_and_replacement_in_any_status(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    unknown_cut = _write_panels(tools, cut_id="C99")
    assert "not a finalized cut" in unknown_cut
    missing_cut = _write_panels(tools, cut_id="")
    assert "cut_id is required" in missing_cut
    with pytest.raises(ValueError, match="reason must not be empty"):
        _write_panels(tools, reason="   ")
    with pytest.raises(ValueError, match="status must be"):
        _write_panels(tools, status="maybe")
    with pytest.raises(ValueError, match="exactly 6 items"):
        _write_panels(tools, panel_ranges=[[0, 0], [1, 1]])
    with pytest.raises(ValueError, match="must be a \\[start_segment, end_segment\\] pair"):
        _write_panels(tools, panel_ranges=[[0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5]])
    with pytest.raises(ValueError, match="end_segment must be >= start_segment"):
        _write_panels(
            tools, panel_ranges=[[1, 0], [2, 2], [3, 3], [4, 4], [5, 5], [6, 6]]
        )
    outside = _write_panels(
        tools, panel_ranges=[[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [8, 8]]
    )
    assert "outside cut C1" in outside
    assert "expand" in outside
    assert _load(candidates) == []
    with pytest.raises(ValueError, match="ordered and non-overlapping"):
        _write_panels(
            tools, panel_ranges=[[0, 1], [1, 2], [3, 3], [4, 4], [5, 5], [6, 6]]
        )
    with pytest.raises(ValueError, match="at most 2"):
        _write_panels(
            tools, panel_ranges=[[0, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7]]
        )

    _write_panels(tools)
    # Any status can be overwritten/replaced.
    _write_panels(tools, status="confirmed", reason="user approved")
    assert len(_load(candidates)) == 1
    assert _load(candidates)[0]["status"] == "confirmed"
    _write_panels(tools, status="discarded", reason="user rejected")
    assert len(_load(candidates)) == 1
    assert _load(candidates)[0]["status"] == "discarded"
    assert _load(panels) == []


def test_word_limit_blocks_multi_segment_above_20_words_but_allows_single_segment(
    tmp_path: Path,
):
    source, cuts, candidates, panels = _paths(tmp_path)
    segments = [
        {"start": float(i) * 2.0, "end": float(i) * 2.0 + 2.0, "text": f"w{i} " * 12}
        for i in range(8)
    ]
    segments[0]["text"] = " ".join(f"word{i}" for i in range(24))
    source.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_cuts(cuts)

    tools, _context = build_panels_tools(source, cuts, candidates, panels)
    with pytest.raises(ValueError, match="words across 2 segments"):
        _write_panels(
            tools, panel_ranges=[[0, 0], [1, 1], [2, 2], [3, 3], [4, 5], [6, 6]]
        )
    msg = _write_panels(
        tools, panel_ranges=[[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5]]
    )
    assert "Saved 6 panels for C1" in msg
    assert _load(candidates)[0]["panels"][0]["words"] == 24


def test_edit_panel_works_in_any_status_and_updates_panels_json(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    _write_panels(tools)
    msg = tools["edit_panel"](
        cut_id="C1",
        panel_index=6,
        start_segment=6,
        end_segment=7,
        reason="user asked to include segment 7 in P6",
    )
    assert "Updated C1 P6 to segments 6-7" in msg
    p6 = _load(candidates)[0]["panels"][5]
    assert p6["start_segment"] == 6
    assert p6["end_segment"] == 7
    assert p6["end"] == 16.0

    confirmed = tools["edit_panel"](
        "C1", 6, "user approved the grid", status="confirmed"
    )
    assert NEXT_STEP_AFTER_PANELS in confirmed
    assert len(_load(panels)) == 1
    assert _load(panels)[0]["panels"][5]["start_segment"] == 6

    # Confirmed panels remain editable in any status.
    edited = tools["edit_panel"](
        cut_id="C1",
        panel_index=6,
        start_segment=6,
        end_segment=6,
        reason="user narrowed P6 after approval",
    )
    assert "status=confirmed" in edited
    assert _load(candidates)[0]["status"] == "confirmed"
    assert _load(panels)[0]["panels"][5]["end_segment"] == 6

    with pytest.raises(ValueError, match="panel_index must be between 1 and 6"):
        tools["edit_panel"]("C1", 7, "bad index", start_segment=6, end_segment=6)
    with pytest.raises(ValueError, match="ordered and non-overlapping"):
        tools["edit_panel"]("C1", 6, "overlaps P5", start_segment=5, end_segment=7)
    no_changes = tools["edit_panel"]("C1", 6, "nothing to change")
    assert "provide start_segment, end_segment, or status" in no_changes
    missing_panel = tools["edit_panel"]("C1", reason="missing index")
    assert "panel_index is required" in missing_panel
    missing_cut = tools["edit_panel"](panel_index=6, reason="missing cut")
    assert "cut_id is required" in missing_cut
    outside = tools["edit_panel"]("C1", 6, "outside", start_segment=6, end_segment=8)
    assert "outside cut C1" in outside
    with pytest.raises(ValueError, match="status must be"):
        tools["edit_panel"]("C1", 6, "bad status", status="maybe")


def test_delete_panels_any_status_removes_grid_and_updates_panels_json(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    _write_panels(tools, status="confirmed", reason="user approved")
    assert len(_load(panels)) == 1
    msg = tools["delete_panels"]("C1", "user asked to remove the grid")
    assert "Deleted panels for C1" in msg
    assert _load(candidates) == []
    assert _load(panels) == []
    again = tools["delete_panels"]("C1", "already gone")
    assert "nothing to delete" in again
    no_id = tools["delete_panels"](reason="missing id")
    assert "cut_id is required" in no_id


def test_write_panels_confirmed_persists_ordered_panels_json(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    _write_panels(
        tools,
        cut_id="C2",
        panel_ranges=[[2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7]],
        status="confirmed",
        reason="approved C2",
    )
    _write_panels(tools, cut_id="C1", status="confirmed", reason="approved C1")
    saved = _load(panels)
    assert [entry["cut_id"] for entry in saved] == ["C1", "C2"]
    assert saved[0]["reason"] == "approved C1"
    assert len(saved[0]["panels"]) == PANELS_COUNT

    # Switching a confirmed grid to discarded removes it from panels.json.
    _write_panels(tools, cut_id="C1", status="discarded", reason="revoked C1")
    assert [entry["cut_id"] for entry in _load(panels)] == ["C2"]


def test_stateless_rebuild_rehydrates_without_duplicates(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)

    t1, _ctx1 = build_panels_tools(source, cuts, candidates, panels)
    _write_panels(t1)
    t1["edit_panel"]("C1", 1, "user approved", status="confirmed")

    t2, ctx2 = build_panels_tools(source, cuts, candidates, panels)
    assert "C1 | segments 0-7 | status=confirmed" in ctx2
    assert "Confirmed cut panel sets saved automatically for rendering: 1" in ctx2

    t2["edit_panel"]("C1", 1, "still approved", status="confirmed")
    assert len(_load(candidates)) == 1
    assert len(_load(panels)) == 1


def test_reviewed_transcript_is_preferred_and_deleted_segments_are_handled(
    tmp_path: Path,
):
    source, cuts, candidates, panels = _paths(tmp_path)
    original = _write_transcript(source, count=10)
    reviewed = [seg for idx, seg in enumerate(original) if idx != 3]
    (tmp_path / "reviewed.json").write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _write_cuts(cuts)

    tools, context = build_panels_tools(source, cuts, candidates, panels)
    assert "[segment_id=3]" not in context
    with pytest.raises(ValueError, match="touches a deleted segment"):
        _write_panels(
            tools,
            panel_ranges=[[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5]],
        )
    _write_panels(
        tools, panel_ranges=[[0, 0], [1, 1], [2, 4], [5, 5], [6, 6], [7, 7]]
    )
    p3 = _load(candidates)[0]["panels"][2]
    assert p3["start_segment"] == 2
    assert p3["end_segment"] == 4
    assert p3["text"] == "short line number 2 here short line number 4 here"


def test_panels_tools_and_agent_see_cuts_written_after_build(tmp_path: Path, monkeypatch):
    from agno.models.ollama import Ollama

    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    monkeypatch.setattr(
        pmod,
        "build_model",
        lambda provider=None, model_id=None: Ollama(id="fake-model"),
    )
    agent = build_panels_agent(source, cuts, candidates, panels)
    assert agent.pre_hooks
    assert "No finalized cuts exist in cuts.json yet." in (agent.additional_context or "")

    find_tools, _ = build_find_tools(
        source, tmp_path / "raw.candidates.json", cuts
    )
    find_tools["write_cut"](
        0, 7, "Main", "short line number 0 here", "arc", "confirmed", "ok", [0, 7]
    )

    for hook in agent.pre_hooks:
        hook(agent=agent)
    context = agent.additional_context or ""
    assert "Cut C1 [segments 0-7]" in context
    assert "No finalized cuts exist in cuts.json yet." not in context

    agent_tools = {t.__name__: t for t in agent.tools}
    saved = agent_tools["write_panels"](
        "C1",
        _default_ranges(),
        "confirmed",
        "confirmed after cut was written",
        "six beats",
    )
    assert "Saved 6 panels for C1" in saved
    assert len(_load(panels)) == 1


def test_panels_tools_built_before_cuts_reload_cuts_on_write(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    panel_tools, context = build_panels_tools(source, cuts, candidates, panels)
    assert "No finalized cuts exist in cuts.json yet." in context
    missing = _write_panels(panel_tools)
    assert "confirm cuts with the Find Agent" in missing

    find_tools, _ = build_find_tools(source, tmp_path / "other.candidates.json", cuts)
    find_tools["write_cut"](
        0, 7, "Main", "short line number 0 here", "arc", "confirmed", "ok", [0, 7]
    )

    saved = _write_panels(panel_tools, status="proposed", reason="fresh cuts")
    assert "Saved 6 panels for C1" in saved
    assert len(_load(candidates)) == 1


def test_build_panels_agent_wires_prompts_context_and_tools(tmp_path: Path, monkeypatch):
    from agno.models.ollama import Ollama

    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)

    monkeypatch.setattr(
        pmod,
        "build_model",
        lambda provider=None, model_id=None: Ollama(id="fake-model"),
    )

    agent = build_panels_agent(source, cuts, candidates, panels)

    assert agent.name == PANELS_AGENT_NAME
    assert agent.role == PANELS_AGENT_ROLE
    assert agent.instructions == PANELS_AGENT_INSTRUCTIONS
    assert agent.additional_context is not None
    assert "PANELS STATE" in agent.additional_context
    assert agent.session_id is None
    assert agent.db is None
    assert agent.tools is not None
    tool_names = [getattr(t, "__name__", getattr(t, "name", "")) for t in agent.tools]
    assert tool_names == ["write_panels", "edit_panel", "delete_panels"]
    assert candidates.is_file()
    assert panels.is_file()


def test_build_panels_tools_allows_missing_or_empty_cuts_and_tools_fail_fast(
    tmp_path: Path,
):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)

    tools_missing, ctx_missing = build_panels_tools(source, cuts, candidates, panels)
    assert "No finalized cuts exist in cuts.json yet." in ctx_missing
    assert "Cuts with panel candidates: 0/0" in ctx_missing
    missing = _write_panels(tools_missing)
    assert "confirm cuts with the Find Agent" in missing
    edit_missing = tools_missing["edit_panel"]("C1", 1, "why", status="confirmed")
    assert "confirm cuts with the Find Agent" in edit_missing
    delete_missing = tools_missing["delete_panels"]("C1", "why")
    assert "nothing to delete" in delete_missing

    cuts.write_text("[]", encoding="utf-8")
    tools_empty, ctx_empty = build_panels_tools(source, cuts, candidates, panels)
    assert "No finalized cuts exist in cuts.json yet." in ctx_empty
    empty = _write_panels(tools_empty)
    assert "confirm cuts with the Find Agent" in empty
