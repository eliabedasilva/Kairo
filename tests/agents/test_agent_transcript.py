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


def test_write_suggestion_registers_pending_edit_and_deletion(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    original = _write_sample_transcript(source)

    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    edit_msg = tools["write_suggestion"](
        1,
        "Foi quando decidi hackear você.",
        "Phonetic loanword mistranscription: raquear -> hackear",
    )
    assert "Proposed edit S1" in edit_msg
    delete_msg = tools["write_suggestion"](2, None, "Isolated laughter, weak caption")
    assert "Proposed deletion S2" in delete_msg

    saved = _load(suggestions)
    assert saved[0] == {
        "id": "S1",
        "segment_id": 1,
        "type": "edit",
        "proposed_text": "Foi quando decidi hackear você.",
        "reason": "Phonetic loanword mistranscription: raquear -> hackear",
        "origin": "agent",
        "status": "pending",
    }
    assert saved[1]["type"] == "delete"
    assert saved[1]["proposed_text"] is None
    assert saved[1]["status"] == "pending"
    assert _load(reviewed) == original
    assert _load(source) == original


def test_write_suggestion_enforces_guardrails(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    with pytest.raises(ValueError, match="invalid segment_id"):
        tools["write_suggestion"](99, "texto", "reason")
    with pytest.raises(ValueError, match="proposed_text must not be empty"):
        tools["write_suggestion"](0, "   ", "reason")
    identical = tools["write_suggestion"](
        0,
        "olá tudo bem? olá tudo bem? olá tudo bem?",
        "no-op",
    )
    assert "No change needed" in identical
    assert _load(suggestions) == []
    with pytest.raises(ValueError, match="reason must not be empty"):
        tools["write_suggestion"](0, "olá tudo bem?", "  ")
    with pytest.raises(ValueError, match="reason must not be empty"):
        tools["write_suggestion"](2, None, "  ")

    first = tools["write_suggestion"](1, "Foi quando decidi hackear você.", "loanword")
    assert "Proposed edit S1" in first
    duplicate = tools["write_suggestion"](
        1, "Foi quando decidi hackear você.", "same edit again"
    )
    assert "No new suggestion needed" in duplicate
    assert "S1" in duplicate
    assert len(_load(suggestions)) == 1


def test_edit_suggestion_applies_rejects_and_adjusts_in_any_status(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["write_suggestion"](1, "Foi quando decidi hackear você.", "loanword")
    rejected = tools["edit_suggestion"]("S1", status="rejected", reason="user refused")
    assert "Rejected S1" in rejected
    assert _load(suggestions)[0]["status"] == "rejected"
    assert _load(reviewed)[1]["text"] == "Foi quando decidi raquear você."

    # Flexible: a rejected suggestion can be adjusted and later applied.
    tools["edit_suggestion"](
        "S1",
        proposed_text="Foi quando decidi hackear você mesmo.",
        reason="user changed their mind",
    )
    applied = tools["edit_suggestion"]("S1", status="applied")
    assert "Applied S1" in applied
    saved = _load(suggestions)[0]
    assert saved["status"] == "applied"
    assert saved["applied_text"] == "Foi quando decidi hackear você mesmo."
    assert _load(reviewed)[1]["text"] == "Foi quando decidi hackear você mesmo."
    assert _load(source)[1]["text"] == "Foi quando decidi raquear você."


def test_edit_suggestion_applies_delete_and_guardrails(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["write_suggestion"](2, None, "Isolated laughter")
    tools["edit_suggestion"]("S1", status="applied")
    assert len(_load(reviewed)) == 3
    assert _load(reviewed)[1]["start"] == 2.4
    assert _load(reviewed)[2]["start"] == 8.0

    unknown = tools["edit_suggestion"]("S999", status="applied")
    assert "does not exist" in unknown
    with pytest.raises(ValueError, match="status must be"):
        tools["edit_suggestion"]("S1", status="maybe")
    repeated = tools["edit_suggestion"]("S1", status="applied")
    assert "no further transcript change was needed" in repeated
    assert len(_load(reviewed)) == 3
    with pytest.raises(ValueError, match="cannot delete the last remaining"):
        source_one = tmp_path / "one.json"
        source_one.write_text(
            json.dumps([{"start": 0.0, "end": 1.0, "text": "única fala"}]),
            encoding="utf-8",
        )
        single_tools, _ = build_transcript_tools(source_one)
        single_tools["write_suggestion"](0, None, "drop")
        single_tools["edit_suggestion"]("S1", status="applied")


def test_delete_suggestion_removes_record_in_any_status(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    tools["write_suggestion"](1, "Foi quando decidi hackear você.", "loanword")
    tools["edit_suggestion"]("S1", status="applied")
    msg = tools["delete_suggestion"]("S1")
    assert "Removed suggestion S1" in msg
    assert _load(suggestions) == []
    assert _load(reviewed)[1]["text"] == "Foi quando decidi hackear você."


def test_direct_write_and_delete_segment_work_on_approved_artifacts(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    # Apply through a suggestion, then edit the already approved segment directly.
    tools["write_suggestion"](1, "Foi quando decidi hackear você.", "loanword")
    tools["edit_suggestion"]("S1", status="applied")
    edited = tools["edit_segment"](1, "Texto revisado novamente.", "user requested fix")
    assert "Applied S2" in edited
    assert _load(reviewed)[1]["text"] == "Texto revisado novamente."

    deleted = tools["delete_segment"](2, "user asked to remove the laughter")
    assert "Applied S3" in deleted
    assert len(_load(reviewed)) == 3
    assert [seg["start"] for seg in _load(reviewed)] == [0.0, 2.4, 8.0]
    saved = _load(suggestions)
    assert saved[-1]["origin"] == "user"
    assert saved[-1]["status"] == "applied"

    # segment_id=3 keeps its stable ID after segment 2 is deleted.
    msg = tools["write_segment"](3, "Texto final corrigido.", "user request")
    assert "Applied S4" in msg
    assert _load(reviewed)[2] == {
        "start": 8.0,
        "end": 10.0,
        "text": "Texto final corrigido.",
    }

    # A deleted segment can be restored through the same stable id.
    restored = tools["write_segment"](2, "Ha ha ha!", "user restored it")
    assert "Applied S5" in restored
    assert len(_load(reviewed)) == 4
    assert _load(reviewed)[2]["start"] == 5.1
    assert _load(source)[2]["text"] == "Ha ha ha!"


def test_direct_write_and_delete_guardrails(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)
    tools, _context = build_transcript_tools(source, suggestions, reviewed)

    with pytest.raises(ValueError, match="invalid segment_id"):
        tools["write_segment"](99, "texto", "reason")
    with pytest.raises(ValueError, match="text must not be empty"):
        tools["write_segment"](0, "   ", "reason")
    identical = tools["write_segment"](
        0, "olá tudo bem? olá tudo bem? olá tudo bem?", "no-op"
    )
    assert "No change needed" in identical
    with pytest.raises(ValueError, match="reason must not be empty"):
        tools["write_segment"](0, "novo", " ")
    tools["delete_segment"](2, "first")
    again = tools["delete_segment"](2, "second")
    assert "was already deleted" in again
    deleted_suggestion = tools["write_suggestion"](2, None, "propose on deleted")
    assert "was already deleted" in deleted_suggestion

    source_one = tmp_path / "one.json"
    source_one.write_text(
        json.dumps([{"start": 0.0, "end": 1.0, "text": "única fala"}]),
        encoding="utf-8",
    )
    single_tools, _ = build_transcript_tools(source_one)
    with pytest.raises(ValueError, match="last remaining"):
        single_tools["delete_segment"](0, "reason")


def test_stateless_rebuild_rehydrates_without_duplicates(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)

    first_tools, _ctx1 = build_transcript_tools(source, suggestions, reviewed)
    first_tools["write_suggestion"](1, "Foi quando decidi hackear você.", "loanword")
    first_tools["write_suggestion"](2, None, "Isolated laughter")

    second_tools, ctx2 = build_transcript_tools(source, suggestions, reviewed)
    assert "S1 | segment_id=1" in ctx2
    assert "S2 | segment_id=2" in ctx2
    assert "Pending suggestions awaiting the user's decision: 2" in ctx2
    assert _load(suggestions)[0]["status"] == "pending"

    second_tools["edit_suggestion"]("S1", status="applied")
    second_tools["edit_suggestion"]("S2", status="applied")
    final = _load(suggestions)
    assert len(final) == 2, "rebuild must not duplicate existing suggestions"
    assert [s["status"] for s in final] == ["applied", "applied"]
    assert len(_load(reviewed)) == 3
    assert _load(source)[1]["text"] == "Foi quando decidi raquear você."


def test_stateless_rebuild_after_deletion_keeps_stable_ids(tmp_path: Path):
    source, suggestions, reviewed = _paths(tmp_path)
    _write_sample_transcript(source)

    t1, _ctx1 = build_transcript_tools(source, suggestions, reviewed)
    t1["delete_segment"](2, "Isolated laughter")
    t2, ctx2 = build_transcript_tools(source, suggestions, reviewed)
    assert "Active segment_ids: 0, 1, 3" in ctx2
    assert "[segment_id=2]" not in ctx2

    t2["write_segment"](3, "Texto final.", "user request")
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


def test_format_numbered_transcript_keeps_stable_ids_with_gaps():
    active = {
        0: {"start": 0.0, "end": 1.0, "text": "primeira"},
        2: {"start": 3.0, "end": 4.0, "text": "terceira"},
    }
    formatted = format_numbered_transcript(active)
    assert "[segment_id=0] (0.00s - 1.00s): primeira" in formatted
    assert "[segment_id=2] (3.00s - 4.00s): terceira" in formatted
    assert "[segment_id=1]" not in formatted


def test_transcript_agent_pre_hook_and_tools_see_external_changes(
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
    agent = build_transcript_review_agent(source, suggestions, reviewed)
    assert agent.pre_hooks
    assert "No suggestions exist yet." in (agent.additional_context or "")

    other_tools, _ = build_transcript_tools(source, suggestions, reviewed)
    other_tools["write_suggestion"](1, "Foi quando decidi hackear você.", "loanword")
    other_tools["edit_suggestion"]("S1", status="applied")

    for hook in agent.pre_hooks:
        hook(agent=agent)
    context = agent.additional_context or ""
    assert "S1 | segment_id=1" in context
    assert "status=applied" in context
    assert "Foi quando decidi hackear você." in context

    agent_tools = {t.__name__: t for t in agent.tools}
    repeated = agent_tools["write_suggestion"](
        1, "Foi quando decidi hackear você.", "same edit"
    )
    assert "No change needed" in repeated
    assert len(_load(suggestions)) == 1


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
        "write_suggestion",
        "edit_suggestion",
        "delete_suggestion",
        "edit_segment",
        "write_segment",
        "delete_segment",
    ]
    assert suggestions.is_file()
    assert reviewed.is_file()
