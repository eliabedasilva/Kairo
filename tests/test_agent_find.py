import json
from types import SimpleNamespace

import pytest

import kairo.agent_find as fmod
import kairo.retry as rmod
from kairo.agent_find import (
    build_blocks,
    find_candidates,
    find_cuts,
    resolve_block_range,
    save_candidates,
    save_cuts,
    segment_times,
)

TRANSCRIPT = [
    {"start": 0.0, "end": 2.0, "text": "Last week my boss called me into his office."},
    {"start": 2.0, "end": 4.0, "text": "I was sure I was getting fired."},
    {"start": 4.0, "end": 6.0, "text": "Turns out he wanted to promote me."},
    {"start": 9.0, "end": 11.0, "text": "But there was a catch."},
    {"start": 11.0, "end": 13.0, "text": "The new role was in another country."},
    {"start": 13.0, "end": 15.0, "text": "I had three days to decide everything."},
    {"start": 15.0, "end": 17.0, "text": "And I said yes before he finished."},
    {"start": 17.0, "end": 19.0, "text": "Everyone laughed at the decision."},
]


def _raw_candidate(block_start="B1", block_end="B2"):
    return {
        "id": "M1",
        "summary": "medo vira promoção",
        "why": "arco completo",
        "block_start": block_start,
        "block_end": block_end,
    }


class _FakeAgent:
    def __init__(self, raw):
        self._raw = raw

    def run(self, _payload):
        return SimpleNamespace(content=self._raw)


def test_build_blocks_cover_every_segment_once():
    blocks = build_blocks(TRANSCRIPT, max_words=12)
    assert len(blocks) > 1
    assert blocks[0].id == "B1"
    covered = []
    for block in blocks:
        covered.extend(range(block.start_segment, block.end_segment + 1))
    assert covered == list(range(len(TRANSCRIPT)))


def test_build_blocks_split_on_pause():
    blocks = build_blocks(TRANSCRIPT, pause_threshold=1.0, max_words=100)
    assert [b.id for b in blocks] == ["B1", "B2"]
    assert resolve_block_range(blocks, "B1", "B1") == (0, 2)


def test_resolve_block_range_rejects_unknown_and_reversed():
    blocks = build_blocks(TRANSCRIPT, max_words=12)
    assert resolve_block_range(blocks, "B1", "B99") is None
    assert resolve_block_range(blocks, blocks[-1].id, blocks[0].id) is None


def test_segment_times():
    assert segment_times(TRANSCRIPT, 0, 1) == (0.0, 4.0)


def test_save_candidates_writes_json(tmp_path):
    out = tmp_path / "candidates.json"
    candidates = [
        {
            "id": "M1",
            "summary": "s",
            "why": "w",
            "block_start": "B1",
            "block_end": "B1",
            "start_segment": 0,
            "end_segment": 1,
            "start": 0.0,
            "end": 4.0,
            "text": "hi there",
        }
    ]
    path = save_candidates(candidates, out)
    assert path == str(out)
    assert json.loads(out.read_text(encoding="utf-8")) == candidates


def test_save_candidates_rejects_invalid(tmp_path):
    with pytest.raises(ValueError):
        save_candidates([], tmp_path / "x.json")
    with pytest.raises(ValueError):
        save_candidates([{"id": "bad"}], tmp_path / "x.json")


def test_find_candidates_uses_agent_and_persists(tmp_path):
    out = tmp_path / "candidates.json"
    raw = {"analysis": "arco", "candidates": [_raw_candidate()]}
    candidates = find_candidates(TRANSCRIPT, agent=_FakeAgent(raw), output_path=out)
    assert len(candidates) == 1
    first = candidates[0]
    assert first["block_start"] == "B1"
    assert first["start_segment"] <= first["end_segment"]
    assert first["end"] > first["start"] >= 0
    assert first["text"]
    assert json.loads(out.read_text(encoding="utf-8")) == candidates


def test_find_candidates_rejects_bad_block_range(tmp_path):
    raw = {"analysis": "arco", "candidates": [_raw_candidate("B1", "B99")]}
    with pytest.raises(ValueError):
        find_candidates(TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_find_candidates_rejects_empty_transcript(tmp_path):
    raw = {"analysis": "arco", "candidates": [_raw_candidate()]}
    with pytest.raises(ValueError):
        find_candidates([], agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_find_candidates_rejects_garbage(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    with pytest.raises(RuntimeError):
        find_candidates(TRANSCRIPT, agent=_FakeAgent(None), output_path=tmp_path / "x.json")


def _candidates():
    return [
        {
            "id": "M1",
            "summary": "s1",
            "why": "w1",
            "block_start": "B1",
            "block_end": "B1",
            "start_segment": 0,
            "end_segment": 2,
            "start": 0.0,
            "end": 6.0,
            "text": "a b",
        },
        {
            "id": "M2",
            "summary": "s2",
            "why": "w2",
            "block_start": "B2",
            "block_end": "B2",
            "start_segment": 3,
            "end_segment": 5,
            "start": 9.0,
            "end": 15.0,
            "text": "c d",
        },
    ]


def _raw_cuts():
    return {
        "cuts": [
            {
                "id": "C1",
                "sources": ["M1", "M2"],
                "start_segment": 0,
                "end_segment": 5,
                "reason": "fundido",
            }
        ],
        "rejected": [],
    }


def test_find_cuts_merges_and_derives(tmp_path):
    out = tmp_path / "cuts.json"
    final = find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(_raw_cuts()), output_path=out)
    assert set(final) == {"cuts", "rejected"}
    assert final["rejected"] == []
    (cut,) = final["cuts"]
    assert cut["id"] == "C1"
    assert cut["sources"] == ["M1", "M2"]
    assert (cut["start"], cut["end"]) == (0.0, 15.0)
    assert "Last week" in cut["text"]
    assert json.loads(out.read_text(encoding="utf-8")) == final


def test_find_cuts_rejects_short_cut(tmp_path):
    raw = {
        "cuts": [
            {"id": "C1", "sources": ["M1"], "start_segment": 0, "end_segment": 2, "reason": "x"}
        ],
        "rejected": [],
    }
    with pytest.raises(ValueError):
        find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_save_cuts_rejects_invalid(tmp_path):
    with pytest.raises(ValueError):
        save_cuts({"cuts": []}, tmp_path / "x.json")
    with pytest.raises(ValueError):
        save_cuts({"cuts": [{"id": "C1"}]}, tmp_path / "x.json")


def test_find_cuts_rejects_expansion_violation(tmp_path, monkeypatch):
    monkeypatch.setattr(fmod, "DEFAULT_MAX_EXPANSION", 0)
    raw = {
        "cuts": [
            {"id": "C1", "sources": ["M1"], "start_segment": 0, "end_segment": 7, "reason": "x"}
        ],
        "rejected": [],
    }
    with pytest.raises(ValueError):
        find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_find_cuts_rejects_unknown_source(tmp_path):
    raw = {
        "cuts": [
            {"id": "C1", "sources": ["M9"], "start_segment": 0, "end_segment": 1, "reason": "x"}
        ],
        "rejected": [],
    }
    with pytest.raises(ValueError):
        find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_find_cuts_rejects_duplicate_ids(tmp_path):
    raw = {
        "cuts": [
            {"id": "C1", "sources": ["M1"], "start_segment": 0, "end_segment": 1, "reason": "x"},
            {"id": "C1", "sources": ["M2"], "start_segment": 2, "end_segment": 3, "reason": "y"},
        ],
        "rejected": [],
    }
    with pytest.raises(ValueError):
        find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_find_cuts_rejects_bad_rejection(tmp_path):
    raw = {
        "cuts": [
            {"id": "C1", "sources": ["M1"], "start_segment": 0, "end_segment": 1, "reason": "x"}
        ],
        "rejected": [{"candidate_id": "M1", "reason": "usado e rejeitado"}],
    }
    with pytest.raises(ValueError):
        find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_find_cuts_rejects_empty_and_garbage(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    with pytest.raises(ValueError):
        find_cuts([], TRANSCRIPT, agent=_FakeAgent(_raw_cuts()), output_path=tmp_path / "x.json")
    with pytest.raises(RuntimeError):
        find_cuts(_candidates(), TRANSCRIPT, agent=_FakeAgent(None), output_path=tmp_path / "x.json")


class _FlakyAgent:
    def __init__(self, raw, failures=1):
        self._raw = raw
        self._failures = failures
        self.calls = 0

    def run(self, _payload):
        self.calls += 1
        if self.calls <= self._failures:
            raise ConnectionError("provider hiccup")
        return SimpleNamespace(content=self._raw)


def test_find_candidates_retries_transient_error(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    raw = {"analysis": "arco", "candidates": [_raw_candidate()]}
    agent = _FlakyAgent(raw, failures=1)
    candidates = find_candidates(TRANSCRIPT, agent=agent, output_path=tmp_path / "x.json")
    assert agent.calls == 2
    assert len(candidates) == 1


def test_find_cuts_gives_up_after_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    agent = _FlakyAgent(_raw_cuts(), failures=5)
    with pytest.raises(RuntimeError):
        find_cuts(_candidates(), TRANSCRIPT, agent=agent, output_path=tmp_path / "x.json")
    assert agent.calls == 2


class _FlakyEmptyAgent:
    def __init__(self, raw):
        self._raw = raw
        self.calls = 0

    def run(self, _payload):
        self.calls += 1
        if self.calls == 1:
            return SimpleNamespace(content=None)
        return SimpleNamespace(content=self._raw)


def test_find_candidates_retries_empty_extraction(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    raw = {"analysis": "arco", "candidates": [_raw_candidate()]}
    agent = _FlakyEmptyAgent(raw)
    candidates = find_candidates(TRANSCRIPT, agent=agent, output_path=tmp_path / "x.json")
    assert agent.calls == 2
    assert len(candidates) == 1


def test_find_cuts_retries_empty_extraction(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    agent = _FlakyEmptyAgent(_raw_cuts())
    final = find_cuts(_candidates(), TRANSCRIPT, agent=agent, output_path=tmp_path / "x.json")
    assert agent.calls == 2
    assert len(final["cuts"]) == 1
