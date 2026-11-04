import json

import pytest

import kairo.agent_rank as rmod
from kairo.agent_rank import rank_cuts, save_rank


def _subs(start=68.0):
    words = [
        "one two three four five six",
        "seven eight nine ten eleven twelve",
        "alpha beta gamma delta epsilon zeta",
        "this is not meth my friend",
        "what the fuck is happening here",
        "money up front now please sir",
    ]
    return [{"text": w, "start": start + i * 4.0, "end": start + i * 4.0 + 4.0} for i, w in enumerate(words)]


def _detail(i, start):
    return {"id": i, "reason": f"motivo {i}", "subtitles": _subs(start)}


FAKE_RANK = {
    "ranked_ids": [2, 1],
    "winner_id": 2,
    "reason": "twist completo",
    "subtitles": _subs(68.0),
    "details": [_detail(2, 68.0), _detail(1, 0.0)],
}


class _FakeAgent:
    def __init__(self, rank):
        self._rank = rank

    def invoke(self, _payload):
        return dict(self._rank)


def test_save_rank_writes_json(tmp_path):
    out = tmp_path / "winner.json"
    path = save_rank(FAKE_RANK, out)
    assert path == str(out)
    assert json.loads(out.read_text(encoding="utf-8"))["winner_id"] == 2


def test_save_rank_rejects_bad(tmp_path):
    bad = dict(FAKE_RANK, subtitles=_subs()[:5])
    with pytest.raises(ValueError):
        save_rank(bad, tmp_path / "x.json")
    bad2 = dict(FAKE_RANK, winner_id=99)
    with pytest.raises(ValueError):
        save_rank(bad2, tmp_path / "x.json")
    bad3 = dict(FAKE_RANK, details=[_detail(2, 68.0)])
    with pytest.raises(ValueError):
        save_rank(bad3, tmp_path / "x.json")


def test_rank_cuts_uses_agent(tmp_path):
    out = tmp_path / "winner.json"
    cuts = [{"id": 2, "start": 68, "end": 92, "text": "t", "reason": "r"}]
    trans = [{"start": 68.0, "end": 92.0, "text": "t"}]
    rank = rank_cuts(cuts, trans, agent=_FakeAgent(FAKE_RANK), output_path=out)
    assert rank["winner_id"] == 2
    assert len(rank["subtitles"]) == 6
    assert len(rank["details"]) == 2


def test_rank_cuts_rejects_empty(tmp_path):
    with pytest.raises(ValueError):
        rank_cuts([], [], agent=_FakeAgent(FAKE_RANK), output_path=tmp_path / "x.json")


def test_build_model_unknown():
    with pytest.raises(ValueError):
        rmod._build_model("invalido")
