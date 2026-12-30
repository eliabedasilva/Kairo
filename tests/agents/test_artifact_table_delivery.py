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


def test_transcript_suggestion_tools_include_persisted_suggestions_table(tmp_path: Path):
    source = tmp_path / "clip.json"
    suggestions = tmp_path / "suggestions.json"
    reviewed = tmp_path / "reviewed.json"
    original = _write_transcript(source)
    tools, context = build_transcript_tools(source, suggestions, reviewed)

    assert "| segment_id | start | end | text |" in context
    assert "| 0 | 0.00s | 2.00s | short line number 0 here |" in context

    edit_message = tools["write_suggestion"](
        1,
        "short line number one here",
        "phonetic transcription fix",
    )
    expected = format_suggestions_table(_load(suggestions))
    assert expected in edit_message
    assert "| S1 | 1 | edit | short line number one here |" in edit_message
    assert "Proposed edit S1" in edit_message

    delete_message = tools["write_suggestion"](3, None, "weak closing line")
    expected = format_suggestions_table(_load(suggestions))
    assert expected in delete_message
    assert "| S2 | 3 | delete |" in delete_message
    assert "Proposed deletion S2" in delete_message
    assert _load(reviewed) == original

    _rebuilt_tools, rebuilt_context = build_transcript_tools(source, suggestions, reviewed)
    assert "SUGGESTIONS TABLE" in rebuilt_context
    assert format_suggestions_table(_load(suggestions)) in rebuilt_context


def test_transcript_apply_table_and_next_step_only_when_last_pending_resolved(
    tmp_path: Path,
):
    source = tmp_path / "clip.json"
    suggestions = tmp_path / "suggestions.json"
    reviewed = tmp_path / "reviewed.json"
    original = _write_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["write_suggestion"](1, "short line number one here", "phonetic fix")
    tools["write_suggestion"](3, None, "weak closing line")

    first = tools["edit_suggestion"]("S1", status="applied")
    expected = format_transcript_table(rehydrate_segments(original, _load(reviewed)))
    assert expected in first
    assert NEXT_STEP_AFTER_REVIEW not in first

    second = tools["edit_suggestion"]("S2", status="applied")
    persisted = _load(reviewed)
    assert len(persisted) == 3
    expected = format_transcript_table(rehydrate_segments(original, persisted))
    assert expected in second
    assert "short line number 3 here" not in second
    assert NEXT_STEP_AFTER_REVIEW in second


def test_transcript_direct_edit_and_reject_return_tables(tmp_path: Path):
    source = tmp_path / "clip.json"
    suggestions = tmp_path / "suggestions.json"
    reviewed = tmp_path / "reviewed.json"
    _write_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["write_suggestion"](1, "short line number one here", "phonetic fix")
    tools["write_suggestion"](2, "short line number two here", "another fix")

    first = tools["edit_suggestion"]("S1", status="rejected")
    expected = format_suggestions_table(_load(suggestions))
    assert expected in first
    assert "| S1 | 1 | edit |" in first and "| rejected |" in first
    assert NEXT_STEP_AFTER_REVIEW not in first

    second = tools["edit_suggestion"]("S2", status="rejected")
    expected = format_suggestions_table(_load(suggestions))
    assert expected in second
    assert "| S2 | 2 | edit |" in second and "| rejected |" in second
    assert NEXT_STEP_AFTER_REVIEW in second

    direct = tools["write_segment"](0, "edited line zero", "user request")
    expected = format_transcript_table(rehydrate_segments(_load(source), _load(reviewed)))
    assert "short line number 0 here" not in direct
    assert "edited line zero" in direct
    assert expected in direct


def test_find_tools_return_persisted_cuts_table_without_internal_details(tmp_path: Path):
    source = tmp_path / "clip.json"
    candidates = tmp_path / "candidates.json"
    cuts = tmp_path / "cuts.json"
    original = _write_transcript(source, count=8)
    tools, _context = build_find_tools(source, candidates, cuts)
    forbidden = [
        "write_cut",
        "edit_cut",
        "delete_cut",
        "propose_cut",
        "update_cut",
        "decide_cut",
        "create_cut",
        "finalize_cuts",
    ]

    write = tools["write_cut"](
        0,
        5,
        "Abertura",
        "linha 0",
        "complete arc",
        "proposed",
        "proposed for decision",
        [0, 5],
    )
    assert format_cuts_table(_load(candidates), original) in write
    assert "| id | segments | start_text | end_text | title | status |" in write
    _assert_no_internals(write, forbidden, tmp_path)

    edit = tools["edit_cut"](
        cut_id="C1",
        start_segment=0,
        end_segment=6,
        reason="user wanted a wider opening",
    )
    assert format_cuts_table(_load(candidates), original) in edit
    _assert_no_internals(edit, forbidden, tmp_path)

    confirm = tools["edit_cut"]("C1", reason="user approved C1", status="confirmed")
    assert format_cuts_table(_load(candidates), original) in confirm
    assert NEXT_STEP_AFTER_CUTS in confirm
    _assert_no_internals(confirm, forbidden, tmp_path)

    write_second = tools["write_cut"](
        1,
        7,
        "Full",
        "linha 1",
        "user requested range",
        "confirmed",
        "user asked for this full range",
    )
    assert format_cuts_table(_load(candidates), original) in write_second
    _assert_no_internals(write_second, forbidden, tmp_path)

    delete = tools["delete_cut"]("C1", "user removed C1")
    assert format_cuts_table(_load(candidates), original) in delete
    _assert_no_internals(delete, forbidden, tmp_path)


def test_panels_tools_return_persisted_table_without_internal_details(tmp_path: Path):
    source = tmp_path / "clip.json"
    cuts = tmp_path / "cuts.json"
    candidates = tmp_path / "panel_candidates.json"
    panels = tmp_path / "panels.json"
    _write_transcript(source, count=8)

    find_tools, _find_context = build_find_tools(
        source, tmp_path / "candidates.json", cuts
    )
    find_tools["write_cut"](
        0, 7, "Main", "linha 0", "complete arc", "confirmed", "user approved C1"
    )

    tools, _context = build_panels_tools(source, cuts, candidates, panels)
    forbidden = [
        "write_panels",
        "edit_panel",
        "delete_panels",
        "propose_panels",
        "update_panel",
        "decide_panels",
        "create_panels",
        "finalize_panels",
    ]

    write = tools["write_panels"](
        "C1",
        [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 6]],
        "proposed",
        "proposed for decision",
        "six ordered beats for the cut",
    )
    assert format_panels_table(_load(candidates)) in write
    assert "| C1 | proposed | P1 |" in write
    assert f"| P{PANELS_COUNT} |" in write
    _assert_no_internals(write, forbidden, tmp_path)

    edit = tools["edit_panel"](
        cut_id="C1",
        panel_index=6,
        start_segment=6,
        end_segment=7,
        reason="user wanted the last line included",
    )
    assert format_panels_table(_load(candidates)) in edit
    _assert_no_internals(edit, forbidden, tmp_path)

    confirm = tools["edit_panel"](
        "C1", 6, "user approved panels", status="confirmed"
    )
    assert format_panels_table(_load(candidates)) in confirm
    assert NEXT_STEP_AFTER_PANELS in confirm
    _assert_no_internals(confirm, forbidden, tmp_path)

    delete = tools["delete_panels"]("C1", "user removed panels")
    assert format_panels_table(_load(candidates)) in delete
    _assert_no_internals(delete, forbidden, tmp_path)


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


def test_prompts_cover_noop_guidance_and_autonomous_fresh_state_limits():
    transcript = " ".join(TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS).lower()
    find = " ".join(FIND_AGENT_INSTRUCTIONS).lower()
    panels = " ".join(PANELS_AGENT_INSTRUCTIONS).lower()
    team = " ".join(KAIRO_TEAM_INSTRUCTIONS).lower()

    assert "no change needed" in transcript
    assert "do not retry the same call" in transcript
    assert "already exists" in find
    assert "never create a replacement candidate" in find
    assert "do not call `delete_cut` again" in find
    assert "outside the cut" in panels
    assert "do not retry the same call" in panels
    assert "fresh state & one-pass execution" in team
    assert "never create extra cuts" in team
    assert "avoid retry loops" in team
    assert "429" in team
    assert "instead of retrying the same call" in team
    assert "review → cuts → panels" in team


def test_prompts_enforce_canonical_headers_review_rubric_and_implicit_finalization():
    transcript = " ".join(TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS)
    find = " ".join(FIND_AGENT_INSTRUCTIONS)
    panels = " ".join(PANELS_AGENT_INSTRUCTIONS)
    team = " ".join(KAIRO_TEAM_INSTRUCTIONS)

    for prompt in (transcript, find, panels, team):
        assert "never translate column names" in prompt.lower()
        assert "canonical table" in prompt.lower()
        assert "custom summary table" in prompt.lower()

    transcript_lower = transcript.lower()
    find_lower = find.lower()
    panels_lower = panels.lower()
    team_lower = team.lower()
    assert "scan every active segment" in transcript_lower
    assert "weak standalone caption" in transcript_lower
    assert "isolated acknowledgements" in transcript_lower
    assert "incomplete fragments" in transcript_lower
    assert "`write_suggestion`" in transcript
    assert "`write_segment`" in transcript
    assert "add a segment" in transcript_lower
    assert "automatically discard every other still-proposed candidate" in find_lower
    assert "explicitly approves a subset" in find_lower
    assert "automatically" in find_lower
    assert "`edit_cut`" in find
    assert (
        "automatically discard every other still-proposed panel candidate"
        in panels_lower
    )
    assert "explicitly approves a subset" in panels_lower
    assert "automatically" in panels_lower
    assert "`write_panels`" in panels
    assert "I like C1 and C2" in team
    assert "automatically discard the remaining proposed candidates" in team_lower
    assert "autonomous mode" in team_lower
    assert "clear" in team_lower and "confirmation" in team_lower
    assert "short follow-up replies" in team_lower
    assert "opening assistant message" in team_lower
    assert "already removes that segment" in transcript_lower
    assert "never also call `delete_segment`" in transcript_lower
    assert "only creates a new cut" in find_lower
    assert "never call `write_cut` again" in find_lower
    assert "do not also ask it to delete segments separately" in team_lower
    assert "never to recreate existing cuts or ranges with `write_cut`" in team_lower
    assert "if the user asks for a segment outside the cut" in panels_lower
    assert "cut must be expanded by the find agent first" in panels_lower
    assert "first delegate to find agent" in team_lower
    assert "do not run these two delegations in parallel" in team_lower
    assert "recreate the grid as `status='proposed'`" in team_lower
    assert "never call `edit_cut` without `cut_id`" in find_lower
    assert "always pass the existing `cut_id` explicitly" in find_lower
    assert "always name the target `cut_id`" in team_lower

    for prompt in (transcript, find, panels, team):
        for old_tool in (
            "propose_edit",
            "propose_deletion",
            "apply_change",
            "reject_suggestion",
            "propose_cut",
            "update_cut",
            "decide_cut",
            "create_cut",
            "finalize_cuts",
            "propose_panels",
            "update_panel",
            "decide_panels",
            "create_panels",
            "finalize_panels",
        ):
            assert old_tool not in prompt
