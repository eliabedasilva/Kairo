import json
from pathlib import Path

import pytest

import kairo.agents.agent_transcript as atmod
from kairo.agents.agent_transcript import (
    build_transcript_review_agent,
    build_transcript_tools,
    format_numbered_transcript,
)
from kairo.agents.prompts import (
    TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS,
    TRANSCRIPT_REVIEW_AGENT_NAME,
    TRANSCRIPT_REVIEW_AGENT_ROLE,
)


def _write_sample_transcript(path: Path) -> list[dict]:
    segments = [
        {
            "start": 0.0,
            "end": 2.4,
            "text": "olá tudo bem? olá tudo bem? olá tudo bem?",
        },
        {
            "start": 2.4,
            "end": 5.1,
            "text": "Foi quando decidi raquear você.",
        },
        {
            "start": 5.1,
            "end": 8.0,
            "text": "Ha ha ha!",
        },
        {
            "start": 8.0,
            "end": 10.0,
            "text": "Inscreva-se no canal e ative o sininho!",
        },
    ]
    path.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    return segments


def _paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    return (
        tmp_path / "raw.json",
        tmp_path / "raw.suggestions.json",
        tmp_path / "raw.reviewed.json",
    )


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_builder_initializes_both_artifacts_without_changing_original(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    original = _write_sample_transcript(source)

    _tools, context = build_transcript_tools(source, suggestions, reviewed)

    assert _load(suggestions) == []
    assert _load(reviewed) == original
    assert _load(source) == original
    assert "[segment_id=0]" in context
    assert "[segment_id=3]" in context
    assert "REVIEW STATE" in context
    assert "No suggestions exist yet." in context


def test_propose_edit_registers_pending_suggestion_without_touching_transcript(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    original = _write_sample_transcript(source)

    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    msg = tools["propose_edit"](
        1,
        "Foi quando decidi hackear você.",
        "Phonetic loanword mistranscription: raquear -> hackear",
    )
    assert "Proposed edit S1" in msg

    saved = _load(suggestions)
    assert len(saved) == 1
    assert saved[0] == {
        "id": "S1",
        "segment_id": 1,
        "type": "edit",
        "proposed_text": "Foi quando decidi hackear você.",
        "reason": "Phonetic loanword mistranscription: raquear -> hackear",
        "origin": "agent",
        "status": "pending",
    }
    assert _load(reviewed) == original
    assert _load(source) == original


def test_propose_deletion_registers_pending_suggestion(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    original = _write_sample_transcript(source)

    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    msg = tools["propose_deletion"](2, "Isolated laughter, weak 2x3 caption")
    assert "Proposed deletion S1" in msg
    saved = _load(suggestions)
    assert saved[0]["type"] == "delete"
    assert saved[0]["proposed_text"] is None
    assert saved[0]["status"] == "pending"
    assert _load(reviewed) == original


def test_propose_tools_enforce_guardrails(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    with pytest.raises(ValueError, match="invalid segment_id"):
        tools["propose_edit"](99, "texto", "reason")
    with pytest.raises(ValueError, match="proposed_text must not be empty"):
        tools["propose_edit"](0, "   ", "reason")
    with pytest.raises(ValueError, match="identical"):
        tools["propose_edit"](
            0,
            "olá tudo bem? olá tudo bem? olá tudo bem?",
            "no-op",
        )
    with pytest.raises(ValueError, match="reason must not be empty"):
        tools["propose_edit"](0, "olá tudo bem?", "  ")
    with pytest.raises(ValueError, match="reason must not be empty"):
        tools["propose_deletion"](2, "  ")


def test_reject_suggestion_marks_rejected_and_blocks_apply(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    original = _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_edit"](1, "Foi quando decidi hackear você.", "loanword")
    msg = tools["reject_suggestion"]("S1")
    assert "Rejected S1" in msg
    assert _load(suggestions)[0]["status"] == "rejected"

    with pytest.raises(ValueError, match="not pending"):
        tools["reject_suggestion"]("S1")
    with pytest.raises(ValueError, match="not pending"):
        tools["apply_change"](
            segment_id=1,
            reason="loanword",
            source="agent_suggestion:S1",
        )
    assert _load(reviewed) == original


def test_apply_approved_suggestion_omits_new_text_and_uses_stored_text(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_edit"](1, "Foi quando decidi hackear você.", "loanword")
    msg = tools["apply_change"](
        segment_id=1,
        reason="user approved S1",
        source="agent_suggestion:S1",
    )
    assert "Applied S1" in msg

    saved_suggestions = _load(suggestions)
    assert saved_suggestions[0]["status"] == "applied"
    assert saved_suggestions[0]["applied_text"] == "Foi quando decidi hackear você."
    saved_reviewed = _load(reviewed)
    assert saved_reviewed[1] == {
        "start": 2.4,
        "end": 5.1,
        "text": "Foi quando decidi hackear você.",
    }
    assert _load(source)[1]["text"] == "Foi quando decidi raquear você."


def test_apply_approved_suggestion_accepts_matching_new_text(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_edit"](1, "Foi quando decidi hackear você.", "loanword")
    tools["apply_change"](
        segment_id=1,
        reason="user approved S1",
        source="agent_suggestion:S1",
        new_text="Foi quando decidi hackear você.",
    )
    assert _load(reviewed)[1]["text"] == "Foi quando decidi hackear você."


def test_apply_change_rejects_new_text_diverging_from_suggestion(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_edit"](1, "Foi quando decidi hackear você.", "loanword")
    with pytest.raises(ValueError, match="must match"):
        tools["apply_change"](
            segment_id=1,
            reason="user approved S1",
            source="agent_suggestion:S1",
            new_text="texto diferente inventado",
        )
    assert _load(suggestions)[0]["status"] == "pending"
    assert _load(reviewed)[1]["text"] == "Foi quando decidi raquear você."


def test_apply_change_with_user_request_registers_and_applies_user_suggestion(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    msg = tools["apply_change"](
        segment_id=0,
        reason="user asked to collapse the loop repetition",
        source="user_request",
        new_text="olá tudo bem?",
    )
    assert "Applied S1" in msg

    saved_suggestions = _load(suggestions)
    assert len(saved_suggestions) == 1
    assert saved_suggestions[0]["origin"] == "user"
    assert saved_suggestions[0]["status"] == "applied"
    assert _load(reviewed)[0]["text"] == "olá tudo bem?"


def test_user_request_deletion_omits_new_text(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["apply_change"](
        segment_id=2,
        reason="user asked to remove the laughter",
        source="user_request",
    )
    assert len(_load(reviewed)) == 3
    assert _load(suggestions)[0]["type"] == "delete"


def test_apply_deletion_keeps_remaining_segment_ids_stable(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["propose_deletion"](2, "Isolated laughter, weak caption")
    tools["apply_change"](
        segment_id=2,
        reason="user approved S1",
        source="agent_suggestion:S1",
    )

    # segment_id=3 keeps its original ID even though segment 2 was removed
    msg = tools["apply_change"](
        segment_id=3,
        reason="user asked for a new edit",
        source="user_request",
        new_text="Texto final corrigido.",
    )
    assert "Applied S2" in msg

    saved_reviewed = _load(reviewed)
    assert len(saved_reviewed) == 3
    assert saved_reviewed[0]["start"] == 0.0
    assert saved_reviewed[1]["start"] == 2.4
    assert saved_reviewed[2] == {
        "start": 8.0,
        "end": 10.0,
        "text": "Texto final corrigido.",
    }


def test_apply_change_enforces_source_and_content_guardrails(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    with pytest.raises(ValueError, match="source must be"):
        tools["apply_change"](
            segment_id=0, reason="reason", source="agent_whim", new_text="novo texto"
        )
    with pytest.raises(ValueError, match="new_text=None"):
        tools["apply_change"](
            segment_id=0, reason="reason", source="user_request", new_text="   "
        )
    with pytest.raises(ValueError, match="unknown suggestion_id"):
        tools["apply_change"](segment_id=0, reason="reason", source="agent_suggestion:S999")

    tools["propose_edit"](0, "olá tudo bem?", "loop repetition")
    with pytest.raises(ValueError, match="targets another segment"):
        tools["apply_change"](segment_id=1, reason="reason", source="agent_suggestion:S1")

    tools["apply_change"](segment_id=0, reason="approved", source="agent_suggestion:S1")
    with pytest.raises(ValueError, match="not pending"):
        tools["apply_change"](segment_id=0, reason="again", source="agent_suggestion:S1")


def test_cannot_delete_the_last_remaining_segment(tmp_path: Path):
    source = tmp_path / "raw.json"
    source.write_text(
        json.dumps([{"start": 0.0, "end": 1.0, "text": "única fala"}], ensure_ascii=False),
        encoding="utf-8",
    )
    tools, _context = build_transcript_tools(source)
    with pytest.raises(ValueError, match="last remaining"):
        tools["apply_change"](segment_id=0, reason="reason", source="user_request")


def test_format_numbered_transcript_keeps_stable_ids_with_gaps():
    active = {
        0: {"start": 0.0, "end": 1.0, "text": "primeira"},
        2: {"start": 3.0, "end": 4.0, "text": "terceira"},
    }
    formatted = format_numbered_transcript(active)
    assert "[segment_id=0] (0.00s - 1.00s): primeira" in formatted
    assert "[segment_id=2] (3.00s - 4.00s): terceira" in formatted
    assert "[segment_id=1]" not in formatted


def test_stateless_rebuild_rehydrates_suggestions_and_applies_without_duplicates(
    tmp_path: Path,
):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)

    first_turn_tools, _ctx1 = build_transcript_tools(source, suggestions, reviewed)
    first_turn_tools["propose_edit"](1, "Foi quando decidi hackear você.", "loanword")
    first_turn_tools["propose_deletion"](2, "Isolated laughter")

    # Rebuild from scratch, as the chat does on every message.
    second_turn_tools, ctx2 = build_transcript_tools(source, suggestions, reviewed)
    assert "S1 | segment_id=1" in ctx2
    assert "S2 | segment_id=2" in ctx2
    assert "Pending suggestions awaiting the user's decision: 2" in ctx2
    assert _load(suggestions)[0]["status"] == "pending"

    second_turn_tools["apply_change"](
        segment_id=1, reason="user approved S1", source="agent_suggestion:S1"
    )
    second_turn_tools["apply_change"](
        segment_id=2, reason="user approved S2", source="agent_suggestion:S2"
    )

    final = _load(suggestions)
    assert len(final) == 2, "rebuild must not duplicate existing suggestions"
    assert [s["status"] for s in final] == ["applied", "applied"]
    assert len(_load(reviewed)) == 3
    assert _load(source)[1]["text"] == "Foi quando decidi raquear você."


def test_stateless_rebuild_after_deletion_keeps_stable_ids(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)

    t1, _ctx1 = build_transcript_tools(source, suggestions, reviewed)
    t1["propose_deletion"](2, "Isolated laughter")
    t1["apply_change"](
        segment_id=2, reason="approved", source="agent_suggestion:S1"
    )

    t2, ctx2 = build_transcript_tools(source, suggestions, reviewed)
    assert "Active segment_ids: 0, 1, 3" in ctx2
    assert "[segment_id=2]" not in ctx2

    # segment_id=3 is still 3 after rehydration from reviewed.json timestamps
    t2["apply_change"](
        segment_id=3,
        reason="user request",
        source="user_request",
        new_text="Texto final.",
    )
    saved = _load(reviewed)
    assert len(saved) == 3
    assert saved[2] == {"start": 8.0, "end": 10.0, "text": "Texto final."}


def test_rehydrate_rejects_reviewed_segment_without_original_match(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    reviewed.write_text(
        json.dumps([{"start": 99.0, "end": 100.0, "text": "fantasma"}]),
        encoding="utf-8",
    )
    suggestions.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="no matching original segment"):
        build_transcript_tools(source, suggestions, reviewed)


def test_build_transcript_review_agent_wires_prompts_context_and_tools(
    tmp_path: Path, monkeypatch
):
    from agno.models.ollama import Ollama

    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)

    monkeypatch.setattr(
        atmod,
        "build_model",
        lambda provider=None, model_id=None: Ollama(id="fake-model"),
    )

    agent = build_transcript_review_agent(
        source,
        suggestions_path=suggestions,
        reviewed_path=reviewed,
        provider="groq",
    )

    assert agent.name == TRANSCRIPT_REVIEW_AGENT_NAME
    assert agent.role == TRANSCRIPT_REVIEW_AGENT_ROLE
    assert agent.instructions == TRANSCRIPT_REVIEW_AGENT_INSTRUCTIONS
    assert agent.additional_context is not None
    assert agent.additional_context.startswith(
        "Numbered transcript segments (use `segment_id` when calling tools):"
    )
    assert "REVIEW STATE" in agent.additional_context
    assert agent.session_id is None
    assert agent.db is None
    assert agent.tools is not None
    tool_names = [getattr(t, "__name__", getattr(t, "name", "")) for t in agent.tools]
    assert tool_names == [
        "propose_edit",
        "propose_deletion",
        "apply_change",
        "reject_suggestion",
    ]
    assert suggestions.is_file()
    assert reviewed.is_file()
