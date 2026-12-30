import json
from pathlib import Path

import pytest

import kairo.agents.agent_find as fmod
from kairo.agents.agent_find import (
    FIND_MAX_CANDIDATES,
    build_find_agent,
    build_find_tools,
)
from kairo.agents.prompts import (
    FIND_AGENT_INSTRUCTIONS,
    FIND_AGENT_NAME,
    FIND_AGENT_ROLE,
    NEXT_STEP_AFTER_CUTS,
)


def _write_transcript(path: Path) -> list[dict]:
    segments = [
        {"start": float(i) * 2.0, "end": float(i) * 2.0 + 2.0, "text": f"linha {i}"}
        for i in range(8)
    ]
    path.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    return segments


def _paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    return (
        tmp_path / "raw.json",
        tmp_path / "raw.candidates.json",
        tmp_path / "raw.cuts.json",
    )


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_cut(tools, **overrides) -> str:
    values = {
        "start_segment": 0,
        "end_segment": 5,
        "title": "Abertura",
        "hook": "linha 0",
        "why": "Tem começo, virada e fechamento.",
        "status": "proposed",
        "reason": "proposed for user decision",
        "evidence": [0, 3, 5],
    }
    values.update(overrides)
    return tools["write_cut"](**values)


def test_build_initializes_artifacts_without_touching_transcript(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    original = _write_transcript(source)

    _tools, context = build_find_tools(source, candidates, cuts)

    assert _load(candidates) == []
    assert _load(cuts) == []
    assert _load(source) == original
    assert "[segment_id=0]" in context
    assert "CANDIDATE STATE" in context
    assert "No cuts exist yet." in context


def test_write_cut_derives_text_and_time_and_registers_proposed(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    msg = _write_cut(tools)
    assert "Saved C1" in msg
    assert "| id | segments | start_text | end_text | title | status |" in msg

    saved = _load(candidates)
    assert len(saved) == 1
    entry = saved[0]
    assert entry["id"] == "C1"
    assert entry["start_segment"] == 0
    assert entry["end_segment"] == 5
    assert entry["start"] == 0.0
    assert entry["end"] == 12.0
    assert entry["text"] == "linha 0 linha 1 linha 2 linha 3 linha 4 linha 5"
    assert entry["evidence"] == [0, 3, 5]
    assert entry["origin"] == "agent"
    assert entry["status"] == "proposed"
    assert _load(cuts) == []


def test_write_cut_guardrails(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    with pytest.raises(ValueError, match="invalid segment range"):
        _write_cut(tools, start_segment=99, end_segment=100, evidence=[99])
    with pytest.raises(ValueError, match="end_segment must be"):
        _write_cut(tools, start_segment=5, end_segment=0, evidence=[5])
    with pytest.raises(ValueError, match="at least 6 active segments"):
        _write_cut(tools, start_segment=0, end_segment=4, evidence=[0])
    with pytest.raises(ValueError, match="evidence must list"):
        _write_cut(tools, evidence=[])
    with pytest.raises(ValueError, match="evidence outside"):
        _write_cut(tools, evidence=[7])
    with pytest.raises(ValueError, match="title must not be empty"):
        _write_cut(tools, title="  ")
    with pytest.raises(ValueError, match="hook must not be empty"):
        _write_cut(tools, hook="  ")
    with pytest.raises(ValueError, match="why must not be empty"):
        _write_cut(tools, why="  ")
    with pytest.raises(ValueError, match="status must be"):
        _write_cut(tools, status="maybe")
    with pytest.raises(ValueError, match="reason must not be empty"):
        _write_cut(tools, reason="  ")

    _write_cut(tools)
    duplicate = _write_cut(tools, title="t2", hook="h2", why="w2")
    assert "already exists as C1" in duplicate
    assert len(_load(candidates)) == 1


def test_write_cut_candidate_limit(tmp_path: Path):
    source = tmp_path / "cap.json"
    candidates = tmp_path / "cap.candidates.json"
    cuts = tmp_path / "cap.cuts.json"
    segments = [
        {"start": float(i) * 2.0, "end": float(i) * 2.0 + 2.0, "text": f"s{i}"}
        for i in range(12)
    ]
    source.write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")
    tools, _context = build_find_tools(source, candidates, cuts)

    for idx in range(FIND_MAX_CANDIDATES):
        _write_cut(
            tools,
            start_segment=idx,
            end_segment=idx + 5,
            title=f"t{idx}",
            evidence=[idx],
        )
    limited = _write_cut(tools, start_segment=6, end_segment=11, title="extra", evidence=[6])
    assert "candidate limit" in limited
    assert len(_load(candidates)) == FIND_MAX_CANDIDATES


def test_overlapping_ranges_are_allowed(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    _write_cut(tools, start_segment=0, end_segment=5, title="A", evidence=[0])
    _write_cut(tools, start_segment=2, end_segment=7, title="B", evidence=[2])
    assert [c["id"] for c in _load(candidates)] == ["C1", "C2"]


def test_edit_cut_works_in_any_status_and_cuts_json_is_automatic(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    _write_cut(tools)
    msg = tools["edit_cut"](
        "C1",
        reason="user asked to start later",
        start_segment=1,
        end_segment=6,
    )
    assert "Updated C1 to segments 1-6" in msg
    entry = _load(candidates)[0]
    assert entry["id"] == "C1"
    assert entry["start_segment"] == 1
    assert entry["end_segment"] == 6
    assert entry["start"] == 2.0
    assert entry["text"].startswith("linha 1")
    assert _load(cuts) == []

    confirmed = tools["edit_cut"]("C1", reason="user approved", status="confirmed")
    assert "status=confirmed" in confirmed
    assert NEXT_STEP_AFTER_CUTS in confirmed
    saved_cuts = _load(cuts)
    assert len(saved_cuts) == 1
    assert saved_cuts[0]["id"] == "C1"
    assert saved_cuts[0]["start_segment"] == 1
    assert saved_cuts[0]["end_segment"] == 6

    # Confirmed cuts remain editable in any status and keep their id.
    edited = tools["edit_cut"](
        "C1",
        reason="user widened the approved cut",
        start_segment=0,
        end_segment=7,
    )
    assert "Updated C1 to segments 0-7" in edited
    entry = _load(candidates)[0]
    assert entry["id"] == "C1"
    assert entry["status"] == "confirmed"
    assert entry["start_segment"] == 0
    assert entry["end_segment"] == 7
    assert _load(cuts)[0]["end_segment"] == 7

    discarded = tools["edit_cut"]("C1", reason="user rejected", status="discarded")
    assert "status=discarded" in discarded
    assert _load(cuts) == []


def test_edit_cut_guardrails(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)
    _write_cut(tools)

    missing = tools["edit_cut"]("C99", reason="missing")
    assert "does not exist" in missing
    missing_id = tools["edit_cut"](reason="missing id")
    assert "cut_id is required" in missing_id
    _write_cut(tools, start_segment=2, end_segment=7, title="B", evidence=[2])
    duplicate = tools["edit_cut"](
        "C1", reason="duplicate", start_segment=2, end_segment=7
    )
    assert "already used by C2" in duplicate
    assert _load(candidates)[0]["end_segment"] == 5
    with pytest.raises(ValueError, match="reason must not be empty"):
        tools["edit_cut"]("C1", reason="  ", status="confirmed")
    with pytest.raises(ValueError, match="status must be"):
        tools["edit_cut"]("C1", reason="bad", status="maybe")


def test_delete_cut_any_status_removes_candidate_and_updates_cuts(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    _write_cut(tools, status="confirmed", reason="user requested")
    assert len(_load(cuts)) == 1
    msg = tools["delete_cut"]("C1", "user asked to remove it")
    assert "Deleted C1" in msg
    assert _load(candidates) == []
    assert _load(cuts) == []
    again = tools["delete_cut"]("C1", "already gone")
    assert "nothing to delete" in again
    no_id = tools["delete_cut"](reason="missing id")
    assert "cut_id is required" in no_id


def test_stateless_rebuild_rehydrates_without_duplicates(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)

    t1, _ctx1 = build_find_tools(source, candidates, cuts)
    _write_cut(t1)
    t1["edit_cut"]("C1", reason="user approved", status="confirmed")

    t2, ctx2 = build_find_tools(source, candidates, cuts)
    assert "C1 | segments 0-5" in ctx2
    assert "status=confirmed" in ctx2
    assert "Confirmed cuts saved automatically for the Panels Agent: 1" in ctx2

    t2["edit_cut"]("C1", reason="user adjusted", status="confirmed")
    assert len(_load(candidates)) == 1, "rebuild must not duplicate candidates"
    assert len(_load(cuts)) == 1


def test_reviewed_transcript_is_preferred_and_ids_stay_stable(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    original = _write_transcript(source)
    reviewed = [seg for idx, seg in enumerate(original) if idx not in (2, 3)]
    (tmp_path / "reviewed.json").write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    tools, context = build_find_tools(source, candidates, cuts)

    assert "[segment_id=2]" not in context
    assert "[segment_id=3]" not in context
    assert "linha 2" not in context

    with pytest.raises(ValueError, match="at least 6 active segments"):
        _write_cut(tools, start_segment=0, end_segment=5, evidence=[0])

    _write_cut(tools, start_segment=0, end_segment=7, evidence=[0, 7])
    entry = _load(candidates)[0]
    assert entry["start_segment"] == 0
    assert entry["end_segment"] == 7
    assert entry["text"] == "linha 0 linha 1 linha 4 linha 5 linha 6 linha 7"


def test_disallowed_state_modification_in_context_is_updated(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)
    _write_cut(tools)
    _rebuilt, context = build_find_tools(source, candidates, cuts)
    assert "write_cut" in context
    assert "edit_cut" in context
    assert "delete_cut" in context
    assert "propose_cut" not in context


def test_find_agent_pre_hook_and_tools_see_state_written_after_build(
    tmp_path: Path, monkeypatch
):
    from agno.models.ollama import Ollama

    source, candidates, cuts = _paths(tmp_path)
    original = _write_transcript(source)
    monkeypatch.setattr(
        fmod,
        "build_model",
        lambda provider=None, model_id=None: Ollama(id="fake-model"),
    )
    agent = build_find_agent(source, candidates, cuts)
    assert agent.pre_hooks
    assert "No cuts exist yet." in (agent.additional_context or "")

    reviewed = [dict(seg) for seg in original]
    reviewed[0]["text"] = "edited zero"
    (tmp_path / "reviewed.json").write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    other_tools, _ = build_find_tools(source, candidates, cuts)
    other_tools["write_cut"](
        0, 7, "Fresh", "edited zero", "arc", "confirmed", "ok", [0, 7]
    )

    for hook in agent.pre_hooks:
        hook(agent=agent)
    context = agent.additional_context or ""
    assert "C1 | segments 0-7" in context
    assert "status=confirmed" in context
    assert "edited zero" in context

    agent_tools = {t.__name__: t for t in agent.tools}
    duplicate = agent_tools["write_cut"](
        0, 7, "Dup", "x", "y", "proposed", "duplicate"
    )
    assert "already exists as C1" in duplicate
    saved = _load(candidates)
    assert len(saved) == 1
    assert "edited zero" in saved[0]["text"]


def test_build_find_agent_wires_prompts_context_and_tools(tmp_path: Path, monkeypatch):
    from agno.models.ollama import Ollama

    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)

    monkeypatch.setattr(
        fmod,
        "build_model",
        lambda provider=None, model_id=None: Ollama(id="fake-model"),
    )

    agent = build_find_agent(source, candidates, cuts)

    assert agent.name == FIND_AGENT_NAME
    assert agent.role == FIND_AGENT_ROLE
    assert agent.instructions == FIND_AGENT_INSTRUCTIONS
    assert agent.additional_context is not None
    assert "CANDIDATE STATE" in agent.additional_context
    assert agent.session_id is None
    assert agent.db is None
    assert agent.tools is not None
    tool_names = [getattr(t, "__name__", getattr(t, "name", "")) for t in agent.tools]
    assert tool_names == ["write_cut", "edit_cut", "delete_cut"]
    assert candidates.is_file()
    assert cuts.is_file()
