import json
from pathlib import Path

from kairo.agents.agent_find import build_find_tools
from kairo.agents.agent_panels import PANELS_COUNT, build_panels_tools
from kairo.agents.agent_transcript import build_transcript_tools
from kairo.agents.formatters import (
    format_cuts_table,
    format_panels_table,
    format_suggestions_table,
    format_transcript_table,
)
from kairo.agents.prompts import (
    FIND_AGENT_INSTRUCTIONS,
    KAIRO_TEAM_INSTRUCTIONS,
    NEXT_STEP_AFTER_CUTS,
    NEXT_STEP_AFTER_PANELS,
    NEXT_STEP_AFTER_REVIEW,
    PANELS_AGENT_INSTRUCTIONS,
    TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS,
)
from kairo.transcript.segments import rehydrate_segments


def _write_transcript(path: Path, count: int = 4) -> list[dict]:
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


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_no_internals(message: str, forbidden_names: list[str], tmp_path: Path) -> None:
    assert ".json" not in message
    assert str(tmp_path) not in message
    for name in forbidden_names:
        assert name not in message


def test_transcript_propose_tools_include_persisted_suggestions_table(tmp_path: Path):
    source = tmp_path / "clip.json"
    suggestions = tmp_path / "suggestions.json"
    reviewed = tmp_path / "reviewed.json"
    original = _write_transcript(source)
    tools, context = build_transcript_tools(source, suggestions, reviewed)

    assert "| segment_id | start | end | text |" in context
    assert "| 0 | 0.00s | 2.00s | short line number 0 here |" in context

    edit_message = tools["propose_edit"](
        1,
        "short line number one here",
        "phonetic transcription fix",
    )
    expected = format_suggestions_table(_load(suggestions))
    assert expected in edit_message
    assert "| S1 | 1 | edit | short line number one here |" in edit_message
    assert "Proposed edit S1" in edit_message

    delete_message = tools["propose_deletion"](3, "weak closing line")
    expected = format_suggestions_table(_load(suggestions))
    assert expected in delete_message
    assert "| S2 | 3 | delete |" in delete_message
    assert "Proposed deletion S2" in delete_message
    assert _load(reviewed) == original

    _rebuilt_tools, rebuilt_context = build_transcript_tools(source, suggestions, reviewed)
    assert "SUGGESTIONS TABLE" in rebuilt_context
    assert format_suggestions_table(_load(suggestions)) in rebuilt_context


def test_transcript_apply_change_table_and_next_step_only_when_last_pending_resolved(
    tmp_path: Path,
):
    source = tmp_path / "clip.json"
    suggestions = tmp_path / "suggestions.json"
    reviewed = tmp_path / "reviewed.json"
    original = _write_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_edit"](1, "short line number one here", "phonetic fix")
    tools["propose_deletion"](3, "weak closing line")

    first = tools["apply_change"](
        segment_id=1,
        reason="user approved S1",
        source="agent_suggestion:S1",
    )
    expected = format_transcript_table(rehydrate_segments(original, _load(reviewed)))
    assert expected in first
    assert NEXT_STEP_AFTER_REVIEW not in first

    second = tools["apply_change"](
        segment_id=3,
        reason="user approved S2",
        source="agent_suggestion:S2",
    )
    persisted = _load(reviewed)
    assert len(persisted) == 3
    expected = format_transcript_table(rehydrate_segments(original, persisted))
    assert expected in second
    assert "short line number 3 here" not in second
    assert NEXT_STEP_AFTER_REVIEW in second


def test_transcript_reject_returns_table_and_next_step_on_last_pending(tmp_path: Path):
    source = tmp_path / "clip.json"
    suggestions = tmp_path / "suggestions.json"
    reviewed = tmp_path / "reviewed.json"
    _write_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_edit"](1, "short line number one here", "phonetic fix")
    tools["propose_edit"](2, "short line number two here", "another fix")

    first = tools["reject_suggestion"]("S1")
    expected = format_suggestions_table(_load(suggestions))
    assert expected in first
    assert "| S1 | 1 | edit |" in first and "| rejected |" in first
    assert NEXT_STEP_AFTER_REVIEW not in first

    second = tools["reject_suggestion"]("S2")
    expected = format_suggestions_table(_load(suggestions))
    assert expected in second
    assert "| S2 | 2 | edit |" in second and "| rejected |" in second
    assert NEXT_STEP_AFTER_REVIEW in second


def test_find_tools_return_persisted_cuts_table_without_internal_details(tmp_path: Path):
    source = tmp_path / "clip.json"
    candidates = tmp_path / "candidates.json"
    cuts = tmp_path / "cuts.json"
    original = _write_transcript(source, count=8)
    tools, _context = build_find_tools(source, candidates, cuts)
    forbidden = [
        "propose_cut",
        "update_cut",
        "decide_cut",
        "create_cut",
        "finalize_cuts",
    ]

    propose = tools["propose_cut"](0, 5, "Abertura", "linha 0", "complete arc", [0, 5])
    assert format_cuts_table(_load(candidates), original) in propose
    assert "| id | segments | start_text | end_text | title | status |" in propose
    _assert_no_internals(propose, forbidden, tmp_path)

    tools["propose_cut"](2, 7, "Twist", "linha 2", "second arc", [2, 7])

    update = tools["update_cut"](
        cut_id="C1",
        start_segment=0,
        end_segment=6,
        reason="user wanted a wider opening",
    )
    assert format_cuts_table(_load(candidates), original) in update
    _assert_no_internals(update, forbidden, tmp_path)

    decide = tools["decide_cut"]("C1", "confirmed", "user approved C1")
    assert format_cuts_table(_load(candidates), original) in decide
    _assert_no_internals(decide, forbidden, tmp_path)

    create = tools["create_cut"](1, 7, "user asked for this full range")
    assert format_cuts_table(_load(candidates), original) in create
    _assert_no_internals(create, forbidden, tmp_path)

    finalize = tools["finalize_cuts"]()
    assert format_cuts_table(_load(candidates), original) in finalize
    assert NEXT_STEP_AFTER_CUTS in finalize
    _assert_no_internals(finalize, forbidden, tmp_path)


def test_panels_tools_return_persisted_table_without_internal_details(tmp_path: Path):
    source = tmp_path / "clip.json"
    cuts = tmp_path / "cuts.json"
    candidates = tmp_path / "panel_candidates.json"
    panels = tmp_path / "panels.json"
    _write_transcript(source, count=8)

    find_tools, _find_context = build_find_tools(
        source,
        tmp_path / "candidates.json",
        cuts,
    )
    find_tools["propose_cut"](0, 7, "Main", "linha 0", "complete arc", [0, 7])
    find_tools["decide_cut"]("C1", "confirmed", "user approved C1")
    find_tools["finalize_cuts"]()

    tools, _context = build_panels_tools(source, cuts, candidates, panels)
    forbidden = [
        "propose_panels",
        "update_panel",
        "decide_panels",
        "create_panels",
        "finalize_panels",
    ]

    propose = tools["propose_panels"](
        "C1",
        [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 6]],
        "six ordered beats for the cut",
    )
    assert format_panels_table(_load(candidates)) in propose
    assert "| C1 | proposed | P1 |" in propose
    assert f"| P{PANELS_COUNT} |" in propose
    _assert_no_internals(propose, forbidden, tmp_path)

    update = tools["update_panel"](
        cut_id="C1",
        panel_index=6,
        start_segment=6,
        end_segment=7,
        reason="user wanted the last line included",
    )
    assert format_panels_table(_load(candidates)) in update
    _assert_no_internals(update, forbidden, tmp_path)

    decide = tools["decide_panels"]("C1", "confirmed", "user approved panels")
    assert format_panels_table(_load(candidates)) in decide
    _assert_no_internals(decide, forbidden, tmp_path)

    finalize = tools["finalize_panels"]()
    assert format_panels_table(_load(candidates)) in finalize
    assert NEXT_STEP_AFTER_PANELS in finalize
    _assert_no_internals(finalize, forbidden, tmp_path)


def test_prompts_include_table_discipline_and_next_steps():
    all_prompts = [
        (" ".join(TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS)).lower(),
        (" ".join(FIND_AGENT_INSTRUCTIONS)).lower(),
        (" ".join(PANELS_AGENT_INSTRUCTIONS)).lower(),
        (" ".join(KAIRO_TEAM_INSTRUCTIONS)).lower(),
    ]

    for prompt in all_prompts:
        assert "markdown table" in prompt
        assert "omit tables" in prompt
        assert "never mention tool names" in prompt
        assert "json" in prompt
        assert "file paths" in prompt
        assert "parameter names" in prompt
        assert "be proactive" in prompt
        assert "next-step question" in prompt

    assert "previews tab" in all_prompts[2]
    assert "previews tab" in all_prompts[3]
    assert "finding story cuts" in all_prompts[0]
    assert "six panels" in all_prompts[1]
    assert "asr errors" in all_prompts[0]
    assert "low-impact" in all_prompts[0]

    assert NEXT_STEP_AFTER_REVIEW == "Next step: start finding story cuts."
    assert NEXT_STEP_AFTER_CUTS == "Next step: select the six panels for the finalized cuts."
    assert (
        NEXT_STEP_AFTER_PANELS
        == "Next step: open the Previews tab to generate and choose frames."
    )


def test_prompts_enforce_canonical_headers_review_rubric_and_implicit_finalization():
    transcript = " ".join(TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS)
    find = " ".join(FIND_AGENT_INSTRUCTIONS)
    panels = " ".join(PANELS_AGENT_INSTRUCTIONS)
    team = " ".join(KAIRO_TEAM_INSTRUCTIONS)

    for prompt in (transcript, find, panels, team):
        assert "never translate column names" in prompt.lower()

    transcript_lower = transcript.lower()
    find_lower = find.lower()
    panels_lower = panels.lower()
    team_lower = team.lower()
    assert "scan every active segment" in transcript_lower
    assert "weak standalone caption" in transcript_lower
    assert "isolated acknowledgements" in transcript_lower
    assert "incomplete fragments" in transcript_lower
    assert "`propose_deletion`" in transcript
    assert "add a segment" in transcript_lower
    assert "automatically discard every other still-proposed candidate" in find_lower
    assert "immediately call `finalize_cuts`" in find_lower
    assert "explicitly approves a subset" in find_lower
    assert (
        "automatically discard every other still-proposed panel candidate"
        in panels_lower
    )
    assert "immediately call `finalize_panels`" in panels_lower
    assert "I like C1 and C2" in team
    assert "automatically discard the remaining proposed candidates" in team_lower
