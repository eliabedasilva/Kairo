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


def test_propose_cut_derives_text_and_time_and_registers_proposed(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    msg = tools["propose_cut"](
        start_segment=0,
        end_segment=5,
        title="Abertura",
        hook="linha 0",
        why="Tem começo, virada e fechamento.",
        evidence=[0, 3, 5],
    )
    assert "Proposed C1" in msg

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


def test_propose_cut_guardrails(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    with pytest.raises(ValueError, match="invalid segment range"):
        tools["propose_cut"](99, 100, "t", "h", "w", [99])
    with pytest.raises(ValueError, match="end_segment must be"):
        tools["propose_cut"](5, 0, "t", "h", "w", [5])
    with pytest.raises(ValueError, match="at least 6 active segments"):
        tools["propose_cut"](0, 4, "t", "h", "w", [0])
    with pytest.raises(ValueError, match="evidence must list"):
        tools["propose_cut"](0, 5, "t", "h", "w", [])
    with pytest.raises(ValueError, match="evidence outside"):
        tools["propose_cut"](0, 5, "t", "h", "w", [7])
    with pytest.raises(ValueError, match="title must not be empty"):
        tools["propose_cut"](0, 5, "  ", "h", "w", [0])
    with pytest.raises(ValueError, match="hook must not be empty"):
        tools["propose_cut"](0, 5, "t", "  ", "w", [0])
    with pytest.raises(ValueError, match="why must not be empty"):
        tools["propose_cut"](0, 5, "t", "h", "  ", [0])

    tools["propose_cut"](0, 5, "t", "h", "w", [0])
    with pytest.raises(ValueError, match="same range already exists"):
        tools["propose_cut"](0, 5, "t2", "h2", "w2", [0])


def test_propose_cut_candidate_limit(tmp_path: Path):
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
        tools["propose_cut"](idx, idx + 5, f"t{idx}", "h", "w", [idx])
    with pytest.raises(ValueError, match="candidate limit reached"):
        tools["propose_cut"](6, 11, "extra", "h", "w", [6])


def test_overlapping_ranges_are_allowed(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    tools["propose_cut"](0, 5, "A", "h", "w", [0])
    tools["propose_cut"](2, 7, "B", "h", "w", [2])
    assert [c["id"] for c in _load(candidates)] == ["C1", "C2"]


def test_update_cut_only_on_proposed_and_moves_borders(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    tools["propose_cut"](0, 5, "A", "h", "w", [0])
    msg = tools["update_cut"](
        cut_id="C1", start_segment=1, end_segment=6, reason="user asked to start later"
    )
    assert "Updated C1" in msg
    entry = _load(candidates)[0]
    assert entry["start_segment"] == 1
    assert entry["end_segment"] == 6
    assert entry["start"] == 2.0
    assert entry["text"].startswith("linha 1")

    tools["decide_cut"]("C1", "confirmed", "user approved")
    with pytest.raises(ValueError, match="is not proposed"):
        tools["update_cut"]("C1", 0, 5, "should fail")


def test_decide_cut_confirms_and_can_change_until_finalized(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    tools["propose_cut"](0, 5, "A", "h", "w", [0])
    tools["decide_cut"]("C1", "discarded", "user did not like it")
    assert _load(candidates)[0]["status"] == "discarded"
    tools["decide_cut"]("C1", "confirmed", "user changed their mind")
    assert _load(candidates)[0]["status"] == "confirmed"

    with pytest.raises(ValueError, match="decision must be"):
        tools["decide_cut"]("C1", "maybe", "invalid")
    with pytest.raises(ValueError, match="unknown cut_id"):
        tools["decide_cut"]("C99", "confirmed", "missing")


def test_create_cut_enters_confirmed_with_origin_user(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    msg = tools["create_cut"](0, 7, "user asked for this full cut")
    assert "Created and confirmed C1" in msg
    entry = _load(candidates)[0]
    assert entry["origin"] == "user"
    assert entry["status"] == "confirmed"
    assert entry["evidence"] == [0, 1, 2, 3, 4, 5, 6, 7]


def test_finalize_requires_confirmed_and_writes_cuts(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)
    tools, _context = build_find_tools(source, candidates, cuts)

    tools["propose_cut"](0, 5, "A", "h", "w", [0])
    with pytest.raises(ValueError, match="no confirmed cuts"):
        tools["finalize_cuts"]()

    tools["decide_cut"]("C1", "confirmed", "user approved")
    tools["propose_cut"](2, 7, "B", "h", "w", [2])
    msg = tools["finalize_cuts"]()
    assert "Finalized 1 cut(s)" in msg

    saved = _load(cuts)
    assert len(saved) == 1
    assert saved[0]["id"] == "C1"
    assert saved[0]["text"].startswith("linha 0")
    assert saved[0]["reason"] == "user approved"


def test_stateless_rebuild_rehydrates_without_duplicates(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    _write_transcript(source)

    t1, _ctx1 = build_find_tools(source, candidates, cuts)
    t1["propose_cut"](0, 5, "A", "h", "w", [0])
    t1["decide_cut"]("C1", "confirmed", "user approved")

    t2, ctx2 = build_find_tools(source, candidates, cuts)
    assert "C1 | segments 0-5" in ctx2
    assert "status=confirmed" in ctx2
    assert "Confirmed cuts ready to finalize: 1" in ctx2

    t2["finalize_cuts"]()
    assert len(_load(candidates)) == 1, "rebuild must not duplicate candidates"
    assert len(_load(cuts)) == 1


def test_reviewed_transcript_is_preferred_and_ids_stay_stable(tmp_path: Path):
    source, candidates, cuts = _paths(tmp_path)
    original = _write_transcript(source)
    # The reviewed transcript drops segments 2 and 3, like the Review Agent does.
    reviewed = [seg for idx, seg in enumerate(original) if idx not in (2, 3)]
    (tmp_path / "raw.reviewed.json").write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    tools, context = build_find_tools(source, candidates, cuts)

    assert "[segment_id=2]" not in context
    assert "[segment_id=3]" not in context
    assert "linha 2" not in context

    # Range 0-5 only has 4 active segments after the review, so it must fail.
    with pytest.raises(ValueError, match="at least 6 active segments"):
        tools["propose_cut"](0, 5, "A", "h", "w", [0])

    tools["propose_cut"](0, 7, "A", "h", "w", [0, 7])
    entry = _load(candidates)[0]
    assert entry["start_segment"] == 0
    assert entry["end_segment"] == 7
    assert entry["text"] == "linha 0 linha 1 linha 4 linha 5 linha 6 linha 7"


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
    assert tool_names == [
        "propose_cut",
        "update_cut",
        "decide_cut",
        "create_cut",
        "finalize_cuts",
    ]
    assert candidates.is_file()
    assert cuts.is_file()
