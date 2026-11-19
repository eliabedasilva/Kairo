import json
from pathlib import Path

import pytest

import kairo.agents.agent_panels as pmod
from kairo.agents.agent_panels import (
    PANELS_COUNT,
    build_panels_agent,
    build_panels_tools,
)
from kairo.agents.prompts import (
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


def test_propose_panels_derives_text_times_words_and_registers_proposed(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    msg = tools["propose_panels"](
        cut_id="C1",
        panel_ranges=_default_ranges(),
        why="P1 hooks on segment 0, P5 merges same speaker 4-5, P6 closes on 6.",
    )
    assert "Proposed 6 panels for C1" in msg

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


def test_propose_panels_guardrails(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    with pytest.raises(ValueError, match="unknown cut_id"):
        tools["propose_panels"]("C99", _default_ranges(), "why")
    with pytest.raises(ValueError, match="why must not be empty"):
        tools["propose_panels"]("C1", _default_ranges(), "   ")
    with pytest.raises(ValueError, match="exactly 6 items"):
        tools["propose_panels"]("C1", [[0, 0], [1, 1]], "why")
    with pytest.raises(ValueError, match="must be a \\[start_segment, end_segment\\] pair"):
        tools["propose_panels"]("C1", [[0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5]], "why")
    with pytest.raises(ValueError, match="end_segment must be >= start_segment"):
        tools["propose_panels"]("C1", [[1, 0], [2, 2], [3, 3], [4, 4], [5, 5], [6, 6]], "why")
    with pytest.raises(ValueError, match="outside cut C1"):
        tools["propose_panels"]("C1", [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [8, 8]], "why")
    with pytest.raises(ValueError, match="ordered and non-overlapping"):
        tools["propose_panels"]("C1", [[0, 1], [1, 2], [3, 3], [4, 4], [5, 5], [6, 6]], "why")
    with pytest.raises(ValueError, match="at most 2"):
        tools["propose_panels"]("C1", [[0, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7]], "why")

    tools["propose_panels"]("C1", _default_ranges(), "first proposal")
    with pytest.raises(ValueError, match="already exist"):
        tools["propose_panels"]("C1", _default_ranges(), "duplicate proposal")


def test_word_limit_blocks_multi_segment_above_20_words_but_allows_single_segment(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    segments = [
        {"start": float(i) * 2.0, "end": float(i) * 2.0 + 2.0, "text": f"w{i} " * 12}
        for i in range(8)
    ]
    # Segment 0 alone has 24 words (single segment > 20 words allowed so cut isn't deadlocked).
    segments[0]["text"] = " ".join(f"word{i}" for i in range(24))
    source.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_cuts(cuts)

    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    # Merging segments 4 and 5 produces 24 words across 2 segments -> rejected.
    with pytest.raises(ValueError, match="words across 2 segments"):
        tools["propose_panels"]("C1", [[0, 0], [1, 1], [2, 2], [3, 3], [4, 5], [6, 6]], "why")

    # Single segments (including segment 0 with 24 words) succeed.
    msg = tools["propose_panels"](
        "C1", [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5]], "single-segment panels"
    )
    assert "Proposed 6 panels for C1" in msg
    assert _load(candidates)[0]["panels"][0]["words"] == 24


def test_update_panel_only_on_proposed_and_revalidates_grid(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    tools["propose_panels"]("C1", _default_ranges(), "initial")
    msg = tools["update_panel"](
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

    with pytest.raises(ValueError, match="panel_index must be between 1 and 6"):
        tools["update_panel"]("C1", 7, 6, 7, "bad index")
    with pytest.raises(ValueError, match="ordered and non-overlapping"):
        tools["update_panel"]("C1", 6, 5, 7, "overlaps P5")

    tools["decide_panels"]("C1", "confirmed", "user approved")
    with pytest.raises(ValueError, match="are not proposed"):
        tools["update_panel"]("C1", 6, 6, 6, "cannot edit confirmed")


def test_decide_panels_confirms_and_can_change_until_finalized(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    tools["propose_panels"]("C1", _default_ranges(), "initial")
    tools["decide_panels"]("C1", "discarded", "user rejected")
    assert _load(candidates)[0]["status"] == "discarded"

    tools["decide_panels"]("C1", "confirmed", "user changed their mind")
    assert _load(candidates)[0]["status"] == "confirmed"

    with pytest.raises(ValueError, match="decision must be"):
        tools["decide_panels"]("C1", "maybe", "invalid")
    with pytest.raises(ValueError, match="no panel candidate exists"):
        tools["decide_panels"]("C2", "confirmed", "not proposed yet")


def test_create_panels_enters_confirmed_with_origin_user_and_can_replace_discarded(
    tmp_path: Path,
):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    msg = tools["create_panels"](
        cut_id="C2",
        panel_ranges=[[2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 8]],
        reason="user specified all 6 panels for C2",
    )
    assert "Created and confirmed 6 panels for C2" in msg
    entry = _load(candidates)[0]
    assert entry["cut_id"] == "C2"
    assert entry["origin"] == "user"
    assert entry["status"] == "confirmed"

    # Cannot overwrite an active proposed/confirmed entry with create_panels.
    with pytest.raises(ValueError, match="already exist"):
        tools["create_panels"](
            "C2", [[2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7]], "duplicate"
        )

    # If discarded first, create_panels can replace it with the user's grid.
    tools["decide_panels"]("C2", "discarded", "discard first")
    tools["create_panels"](
        "C2", [[2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [8, 9]], "user replaced discarded"
    )
    replaced = _load(candidates)[0]
    assert replaced["status"] == "confirmed"
    assert replaced["panels"][5]["start_segment"] == 8


def test_finalize_requires_confirmed_and_writes_ordered_panels_json(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)
    tools, _context = build_panels_tools(source, cuts, candidates, panels)

    tools["propose_panels"]("C2", [[2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7]], "c2")
    with pytest.raises(ValueError, match="no confirmed panel sets"):
        tools["finalize_panels"]()

    tools["propose_panels"]("C1", _default_ranges(), "c1")
    tools["decide_panels"]("C1", "confirmed", "approved C1")
    msg = tools["finalize_panels"]()
    assert "Finalized panels for 1 cut(s): C1" in msg

    saved = _load(panels)
    assert len(saved) == 1
    assert saved[0]["cut_id"] == "C1"
    assert saved[0]["reason"] == "approved C1"
    assert len(saved[0]["panels"]) == PANELS_COUNT


def test_stateless_rebuild_rehydrates_without_duplicates(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)
    _write_cuts(cuts)

    t1, _ctx1 = build_panels_tools(source, cuts, candidates, panels)
    t1["propose_panels"]("C1", _default_ranges(), "c1")
    t1["decide_panels"]("C1", "confirmed", "user approved")

    t2, ctx2 = build_panels_tools(source, cuts, candidates, panels)
    assert "C1 | segments 0-7 | status=confirmed" in ctx2
    assert "Confirmed cut panel sets ready to finalize: 1" in ctx2

    t2["finalize_panels"]()
    assert len(_load(candidates)) == 1
    assert len(_load(panels)) == 1


def test_reviewed_transcript_is_preferred_and_deleted_segments_are_handled(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    original = _write_transcript(source, count=10)
    # Delete segment 3 in reviewed.json (like breaking-bad cut C4 where segment 3 was deleted).
    reviewed = [seg for idx, seg in enumerate(original) if idx != 3]
    (tmp_path / "raw.reviewed.json").write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _write_cuts(cuts)

    tools, context = build_panels_tools(source, cuts, candidates, panels)
    assert "[segment_id=3]" not in context

    # Touching deleted segment 3 as an endpoint is rejected.
    with pytest.raises(ValueError, match="touches a deleted segment"):
        tools["propose_panels"](
            "C1", [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5]], "uses deleted 3"
        )

    # Spanning [2, 4] when 3 is deleted covers exactly 2 active segments (2 and 4) -> valid!
    tools["propose_panels"](
        "C1", [[0, 0], [1, 1], [2, 4], [5, 5], [6, 6], [7, 7]], "skips deleted 3"
    )
    p3 = _load(candidates)[0]["panels"][2]
    assert p3["start_segment"] == 2
    assert p3["end_segment"] == 4
    assert p3["text"] == "short line number 2 here short line number 4 here"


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
    assert tool_names == [
        "propose_panels",
        "update_panel",
        "decide_panels",
        "create_panels",
        "finalize_panels",
    ]
    assert candidates.is_file()
    assert panels.is_file()


def test_build_panels_tools_allows_missing_or_empty_cuts_and_tools_fail_fast(tmp_path: Path):
    source, cuts, candidates, panels = _paths(tmp_path)
    _write_transcript(source)

    # Missing cuts.json is allowed so the Panels Agent can be built on turn 1.
    tools_missing, ctx_missing = build_panels_tools(source, cuts, candidates, panels)
    assert "No finalized cuts exist in cuts.json yet." in ctx_missing
    assert "Cuts with panel candidates: 0/0" in ctx_missing
    with pytest.raises(ValueError, match="no finalized cuts exist in cuts\\.json"):
        tools_missing["propose_panels"]("C1", _default_ranges(), "why")
    with pytest.raises(ValueError, match="no finalized cuts exist in cuts\\.json"):
        tools_missing["decide_panels"]("C1", "confirmed", "why")

    # Empty cuts.json ([]) is also allowed.
    cuts.write_text("[]", encoding="utf-8")
    tools_empty, ctx_empty = build_panels_tools(source, cuts, candidates, panels)
    assert "No finalized cuts exist in cuts.json yet." in ctx_empty
    with pytest.raises(ValueError, match="no finalized cuts exist in cuts\\.json"):
        tools_empty["create_panels"]("C1", _default_ranges(), "why")
